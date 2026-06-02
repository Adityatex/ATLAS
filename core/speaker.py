import os
import queue
import re
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
import asyncio
import io

import edge_tts
import numpy as np
import sounddevice as sd
import soundfile as sf
import yaml
from scipy.signal import resample_poly

from core.logger import logger

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"

DEFAULT_PIPER_MODEL = ROOT / "models" / "piper" / "en_US-ryan-medium.onnx"
DEFAULT_BUTLER_MODEL = ROOT / "models" / "piper" / "en_US-hfc_male-medium.onnx"
DEFAULT_PIPER_EXE = ROOT / "bin" / "piper" / "piper.exe"
DEFAULT_ESPEAK_DATA = ROOT / "bin" / "piper" / "espeak-ng-data"


class PiperEngine:
    def __init__(self, model_path, exe_path=None, espeak_data=None):
        self.model_path = Path(model_path)
        self.exe_path = Path(exe_path) if exe_path else DEFAULT_PIPER_EXE
        self.espeak_data = Path(espeak_data) if espeak_data else DEFAULT_ESPEAK_DATA
        if not self.model_path.is_absolute():
            self.model_path = ROOT / self.model_path
        if not self.exe_path.is_absolute():
            self.exe_path = ROOT / self.exe_path
        if not self.espeak_data.is_absolute():
            self.espeak_data = ROOT / self.espeak_data

    @property
    def available(self):
        return self.exe_path.exists() and self.model_path.exists()

    def synthesize(self, text):
        if not self.available:
            raise RuntimeError("Piper engine unavailable")

        command = [
            str(self.exe_path),
            "--model",
            str(self.model_path),
            "--output_file",
            None,
            "--sentence_silence",
            "0.05",
            "--quiet",
        ]
        if self.espeak_data.exists():
            command.extend(["--espeak_data", str(self.espeak_data)])

        env = os.environ.copy()
        env["PATH"] = str(self.exe_path.parent) + os.pathsep + env.get("PATH", "")

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_file:
                temp_path = Path(temp_file.name)
            command[4] = str(temp_path)
            proc = subprocess.run(
                command,
                input=text.encode("utf-8"),
                capture_output=True,
                env=env,
                timeout=30,
            )
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f"Piper synthesis timed out: {e}") from e

        if proc.returncode != 0 or not temp_path or not temp_path.exists() or temp_path.stat().st_size == 0:
            error = (proc.stderr or b"").decode("utf-8", errors="ignore").strip()
            raise RuntimeError(f"Piper synthesis failed: {error or 'no audio output'}")

        try:
            with wave.open(str(temp_path), "rb") as wav:
                sample_rate = wav.getframerate()
                channels = wav.getnchannels()
                sample_width = wav.getsampwidth()
                frames = wav.readframes(wav.getnframes())
        finally:
            try:
                if temp_path and temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass

        if sample_width != 2:
            raise RuntimeError(f"Unsupported Piper sample width: {sample_width}")

        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if channels > 1:
            audio = audio.reshape(-1, channels).mean(axis=1)
        return audio, sample_rate


class BeepEngine:
    sample_rate = 22050

    @property
    def available(self):
        return True

    def synthesize(self, text):
        duration = 0.12
        t = np.linspace(0, duration, int(self.sample_rate * duration), endpoint=False)
        freq = 440
        audio = 0.3 * np.sin(2 * np.pi * freq * t)
        fade_len = int(self.sample_rate * 0.02)
        if fade_len > 0:
            audio[:fade_len] *= np.linspace(0, 1, fade_len)
            audio[-fade_len:] *= np.linspace(1, 0, fade_len)
        return audio, self.sample_rate
class EdgeTTSEngine:
    def __init__(self, voice="en-US-AriaNeural", fallback_engine=None):
        self.voice = voice
        self.fallback_engine = fallback_engine

    @property
    def available(self):
        return True

    def synthesize(self, text):
        async def _synthesize():
            communicate = edge_tts.Communicate(text, self.voice)
            audio_data = b""
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_data += chunk["data"]
            return audio_data

        try:
            audio_data = asyncio.run(_synthesize())
            if not audio_data:
                raise RuntimeError("No audio data received")
            with io.BytesIO(audio_data) as f:
                audio, sample_rate = sf.read(f)
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
                
            # Trim the excessive baked-in silence from edge-tts
            threshold = 0.005
            non_silent = np.where(np.abs(audio) > threshold)[0]
            if len(non_silent) > 0:
                audio = audio[non_silent[0]:non_silent[-1]+1]
                # Add a perfectly tuned 0.25 second pause at the end of the sentence
                pause_samples = int(sample_rate * 0.25)
                audio = np.concatenate((audio, np.zeros(pause_samples, dtype=np.float32)))

            return audio.astype(np.float32), sample_rate
        except Exception as e:
            if self.fallback_engine and self.fallback_engine.available:
                logger.warning(f"Edge TTS failed, falling back to Piper: {e}")
                return self.fallback_engine.synthesize(text)
            raise RuntimeError(f"Edge TTS synthesis failed and fallback unavailable: {e}") from e


class Speaker:
    def __init__(self, config_path=None):
        if config_path is None:
            config_path = DEFAULT_CONFIG_PATH
        if isinstance(config_path, (str, Path)):
            with open(config_path, "r") as f:
                self.config = yaml.safe_load(f)
        else:
            self.config = config_path

        tts_cfg = self.config.get("tts", {})
        piper_cfg = tts_cfg.get("piper", {})

        piper_model = Path(piper_cfg.get("model_path", DEFAULT_PIPER_MODEL))
        butler_model = Path(piper_cfg.get("butler_model_path", DEFAULT_BUTLER_MODEL))
        piper_exe = Path(piper_cfg.get("exe_path", DEFAULT_PIPER_EXE))
        espeak_data = Path(piper_cfg.get("espeak_data", DEFAULT_ESPEAK_DATA))

        self._volume = float(tts_cfg.get("volume", 0.8))
        self._max_peak = float(tts_cfg.get("max_peak", 0.95))
        self._rate = float(tts_cfg.get("rate", 1.0))
        self._output_sample_rate = self._resolve_output_sample_rate(tts_cfg.get("output_sample_rate", "auto"))

        piper_butler = PiperEngine(butler_model, exe_path=piper_exe, espeak_data=espeak_data)
        piper_friend = PiperEngine(piper_model, exe_path=piper_exe, espeak_data=espeak_data)

        self._engines = [
            EdgeTTSEngine("en-GB-RyanNeural", fallback_engine=piper_butler),
            EdgeTTSEngine("en-US-GuyNeural", fallback_engine=piper_friend),
            piper_butler,
            piper_friend,
            BeepEngine(),
        ]

        self._active_engine = None
        for engine in self._engines:
            if engine.available:
                self._active_engine = engine
                break

        if self._active_engine is None:
            self._active_engine = self._engines[-1]

        engine_name = type(self._active_engine).__name__.replace("Engine", "")
        logger.info(
            f"Speaker initialized: {engine_name} "
            f"(rate={self._rate}, volume={self._volume}, output_sr={self._output_sample_rate})"
        )

        self._play_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._current_stream = None

    def speak(self, text):
        if not text or not text.strip():
            return
        text = self._sanitize(text)
        logger.info(f"ATLAS says: {text}")
        self._stop_event.clear()
        
        audio_queue = queue.Queue()

        def producer():
            if hasattr(self._active_engine, "synthesize_stream"):
                try:
                    for audio, sample_rate in self._active_engine.synthesize_stream(text):
                        if self._stop_event.is_set():
                            break
                        sample_rate = int(sample_rate)
                        audio, sample_rate = self._prepare_audio(audio, sample_rate)
                        audio_queue.put((audio, sample_rate))
                except Exception as e:
                    logger.error(f"TTS stream failed: {e}")
            else:
                sentences = self._split_sentences(text)
                if not sentences:
                    audio_queue.put(None)
                    return
                for sentence in sentences:
                    if self._stop_event.is_set():
                        break
                    try:
                        audio, sample_rate = self._active_engine.synthesize(sentence)
                        sample_rate = int(sample_rate)
                        audio, sample_rate = self._prepare_audio(audio, sample_rate)
                        audio_queue.put((audio, sample_rate))
                    except Exception as e:
                        logger.error(f"TTS synthesis failed for chunk: {e}")
                        break
            audio_queue.put(None)

        prod_thread = threading.Thread(target=producer, daemon=True)
        prod_thread.start()

        try:
            while not self._stop_event.is_set():
                item = audio_queue.get()
                if item is None:
                    break
                audio, sample_rate = item
                if self._stop_event.is_set():
                    break
                sd.play(audio, samplerate=sample_rate)
                while not self._stop_event.is_set():
                    stream = sd.get_stream()
                    if stream is None or not stream.active:
                        break
                    time.sleep(0.02)
                if self._stop_event.is_set():
                    sd.stop()
                else:
                    sd.wait()
        except Exception as e:
            logger.error(f"TTS playback queue error: {e}")
            self._fallback_beep()

    def speak_async(self, text):
        thread = threading.Thread(target=self.speak, args=(text,), daemon=True)
        thread.start()

    def speak_to_file(self, text, output_path):
        if not text or not text.strip():
            return
        text = self._sanitize(text)
        try:
            audio, sample_rate = self._active_engine.synthesize(text)
            sample_rate = int(sample_rate)
            audio, sample_rate = self._prepare_audio(audio, sample_rate)
            import soundfile as sf
            sf.write(str(output_path), audio, sample_rate)
            logger.info(f"Speech saved to {output_path}")
        except Exception as e:
            logger.error(f"TTS to file failed: {e}")

    def stop(self):
        self._stop_event.set()
        sd.stop()

    @property
    def is_speaking(self):
        return sd.get_stream() is not None and sd.get_stream().active

    def set_voice(self, voice_name):
        voice_name_lower = voice_name.lower().strip()

        if voice_name_lower == "butler":
            self._active_engine = self._engines[0] if self._engines[0].available else self._engines[-1]
            logger.info("Voice switched to: edge butler")
        elif voice_name_lower == "friend" or voice_name_lower == "ryan":
            self._active_engine = self._engines[1] if self._engines[1].available else self._engines[-1]
            logger.info("Voice switched to: edge friend")
        elif voice_name_lower == "piper_butler":
            self._active_engine = self._engines[2] if self._engines[2].available else self._engines[-1]
            logger.info("Voice switched to: piper butler")
        elif voice_name_lower == "piper_friend":
            self._active_engine = self._engines[3] if self._engines[3].available else self._engines[-1]
            logger.info("Voice switched to: piper friend")
        elif voice_name_lower == "beep":
            self._active_engine = self._engines[-1]
            logger.info("Voice switched to: beep")
        else:
            logger.info(f"Voice switched to fallback: {voice_name}")

    def set_volume(self, volume):
        self._volume = max(0.0, min(1.0, float(volume)))
        logger.info(f"Volume set to {self._volume:.2f}")

    def set_rate(self, rate):
        self._rate = max(0.5, min(2.0, float(rate)))
        logger.info(f"Speech rate set to {self._rate:.2f}")

    def list_engines(self):
        return [
            {
                "name": type(engine).__name__.replace("Engine", "").lower(),
                "available": engine.available,
                "active": engine is self._active_engine,
            }
            for engine in self._engines
        ]

    @staticmethod
    def _sanitize(text):
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        text = re.sub(r"[•●▪➢]", "", text)
        text = re.sub(r"[*_~`]", "", text)
        text = re.sub(r"\[.*?\]\(.*?\)", "", text)
        text = re.sub(r"(\d+)\.(\d+)", r"\1 point \2", text)
        text = text.replace("°C", " degrees Celsius")
        text = text.replace("°F", " degrees Fahrenheit")
        blocks = re.split(r"[#]{3,}|[-]{3,}|[_]{3,}", text)
        text = blocks[0] if blocks else text
        return text.strip()

    @staticmethod
    def _split_sentences(text):
        sentences = re.split(r'([.!?]+|\n+)', text)
        result = []
        current = ""
        for i in range(len(sentences)):
            if i % 2 == 0:
                current += sentences[i]
            else:
                current += sentences[i]
                if current.strip():
                    result.append(current.strip())
                current = ""
        if current.strip():
            result.append(current.strip())
        return result

    @staticmethod
    def _apply_rate(audio, rate):
        orig_len = len(audio)
        new_len = int(orig_len / rate)
        indices = np.linspace(0, orig_len - 1, new_len)
        return np.interp(indices, np.arange(orig_len), audio)

    def _prepare_audio(self, audio, sample_rate):
        sample_rate = int(sample_rate)
        if self._rate != 1.0:
            audio = self._apply_rate(audio, self._rate)
        audio = np.asarray(audio, dtype=np.float32)
        if self._output_sample_rate and sample_rate != self._output_sample_rate:
            audio = self._resample(audio, sample_rate, self._output_sample_rate)
            sample_rate = self._output_sample_rate
        audio = np.clip(audio, -1.0, 1.0)
        audio = self._fade_edges(audio, sample_rate=sample_rate)
        audio = np.clip(audio * self._volume, -1.0, 1.0).astype(np.float32)
        audio = self._limit_peak(audio, self._max_peak)
        return audio, sample_rate

    @staticmethod
    def _resample(audio, source_rate, target_rate):
        gcd = np.gcd(int(source_rate), int(target_rate))
        up = int(target_rate) // gcd
        down = int(source_rate) // gcd
        return resample_poly(audio, up, down).astype(np.float32)

    @staticmethod
    def _fade_edges(audio, duration=0.008, sample_rate=44100):
        fade_len = min(int(duration * sample_rate), len(audio) // 2)
        if fade_len <= 1:
            return audio
        faded = audio.copy()
        faded[:fade_len] *= np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
        faded[-fade_len:] *= np.linspace(1.0, 0.0, fade_len, dtype=np.float32)
        return faded

    @staticmethod
    def _limit_peak(audio, max_peak):
        max_peak = max(0.05, min(1.0, float(max_peak)))
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if peak > max_peak:
            audio = audio * (max_peak / peak)
        return audio.astype(np.float32, copy=False)

    @staticmethod
    def _resolve_output_sample_rate(value):
        if str(value).lower() != "auto":
            return int(value)
        try:
            device = sd.query_devices(kind="output")
            return int(device.get("default_samplerate", 44100))
        except Exception as e:
            logger.warning(f"Could not resolve output sample rate: {e}")
            return 44100

    def _fallback_beep(self):
        try:
            fs = 22050
            duration = 0.15
            t = np.linspace(0, duration, int(fs * duration), endpoint=False)
            tone = np.sin(2 * np.pi * 660 * t) * 0.3
            sd.play(tone.astype(np.float32), samplerate=fs)
            sd.wait()
        except Exception:
            pass
