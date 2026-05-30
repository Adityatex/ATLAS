import json
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import yaml

from core.logger import logger


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"
DEFAULT_PIPER_MODEL = ROOT / "models" / "piper" / "en_US-ryan-medium.onnx"
DEFAULT_PIPER_CONFIG = ROOT / "models" / "piper" / "en_US-ryan-medium.onnx.json"
DEFAULT_BUTLER_MODEL = ROOT / "models" / "piper" / "en_GB-northern_english_male-medium.onnx"
DEFAULT_BUTLER_CONFIG = ROOT / "models" / "piper" / "en_GB-northern_english_male-medium.onnx.json"
DEFAULT_PIPER_EXE = ROOT / "bin" / "piper" / "piper.exe"
DEFAULT_ESPEAK_EXE = ROOT / "bin" / "piper" / "espeak-ng.exe"
DEFAULT_ESPEAK_DATA = ROOT / "bin" / "piper" / "espeak-ng-data"


class PiperEngine:
    def __init__(self, model_path, config_path=None, lazy=False):
        self.model_path = Path(model_path)
        self.config_path = Path(config_path) if config_path else self.model_path.with_suffix(".onnx.json")
        if not self.model_path.is_absolute():
            self.model_path = ROOT / self.model_path
        if not self.config_path.is_absolute():
            self.config_path = ROOT / self.config_path
        self._sample_rate = None
        self._voice = None
        if not lazy:
            self._load_model()

    def _load_model(self):
        if self.available and self._voice is None:
            try:
                from piper import PiperVoice
                logger.info(f"Loading Piper model from {self.model_path}...")
                self._voice = PiperVoice.load(str(self.model_path), str(self.config_path))
                logger.info("Piper model loaded successfully")
            except ImportError:
                logger.error("piper-tts is not installed. Run 'pip install piper-tts'")
            except Exception as e:
                logger.error(f"Failed to load Piper model: {e}")

    @property
    def available(self):
        return self.model_path.exists() and self.config_path.exists()

    @property
    def sample_rate(self):
        if self._sample_rate is not None:
            return self._sample_rate
        if self._voice:
            return self._voice.config.sample_rate
        try:
            import json
            with open(self.config_path, "r") as f:
                cfg = json.load(f)
            self._sample_rate = int(cfg.get("audio", {}).get("sample_rate", 22050))
        except Exception:
            self._sample_rate = 22050
        return self._sample_rate

    def synthesize(self, text):
        if not self.available:
            raise RuntimeError("Piper engine unavailable")
        if self._voice is None:
            self._load_model()
        
        audio_stream = self._voice.synthesize(text)
        chunks = list(audio_stream)
        if not chunks:
            raise RuntimeError("Piper produced no audio output")
        
        raw = b''.join([c.audio_int16_bytes for c in chunks])
        import numpy as np
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        return audio, self.sample_rate

    def synthesize_stream(self, text):
        if not self.available:
            raise RuntimeError("Piper engine unavailable")
        if self._voice is None:
            self._load_model()
            
        import queue
        import threading
        import numpy as np
        q = queue.Queue()

        def _run_stream():
            try:
                audio_stream = self._voice.synthesize(text)
                for chunk in audio_stream:
                    audio_array = np.frombuffer(chunk.audio_int16_bytes, dtype=np.int16).astype(np.float32) / 32768.0
                    q.put(("chunk", audio_array))
                q.put(("done", None))
            except Exception as e:
                q.put(("error", e))

        t = threading.Thread(target=_run_stream, daemon=True)
        t.start()

        while True:
            msg_type, payload = q.get()
            if msg_type == "chunk":
                yield payload, self.sample_rate
            elif msg_type == "done":
                break
            elif msg_type == "error":
                raise payload


class EspeakEngine:
    def __init__(self, exe_path=None, data_path=None):
        self.exe_path = Path(exe_path) if exe_path else DEFAULT_ESPEAK_EXE
        self.data_path = Path(data_path) if data_path else DEFAULT_ESPEAK_DATA
        self._sample_rate = 22050

    @property
    def available(self):
        return self.exe_path.exists()

    @property
    def sample_rate(self):
        return self._sample_rate

    def synthesize(self, text):
        if not self.available:
            raise RuntimeError("espeak-ng engine unavailable")
        env = os.environ.copy()
        env["ESPEAK_DATA_PATH"] = str(self.data_path)
        proc = subprocess.Popen(
            [
                str(self.exe_path),
                "-v", "en-us",
                "-s", "150",
                "-p", "50",
                "--stdout",
                text,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        wav_bytes, _ = proc.communicate(timeout=30)
        if not wav_bytes:
            raise RuntimeError("espeak-ng produced no audio output")
        import struct
        header_size = 44
        if len(wav_bytes) < header_size:
            raise RuntimeError("espeak-ng output too small")
        data = wav_bytes[header_size:]
        audio = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
        return audio, self._sample_rate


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
        piper_exe = Path(piper_cfg.get("exe_path", DEFAULT_PIPER_EXE))
        piper_config = piper_model.with_suffix(".onnx.json")

        espeak_exe = Path(tts_cfg.get("espeak_exe", DEFAULT_ESPEAK_EXE))
        espeak_data = Path(tts_cfg.get("espeak_data", DEFAULT_ESPEAK_DATA))

        self._volume = float(tts_cfg.get("volume", 0.8))
        self._rate = float(tts_cfg.get("rate", 1.0))

        butler_model = Path(piper_cfg.get("butler_model_path", DEFAULT_BUTLER_MODEL))
        butler_config = butler_model.with_suffix(".onnx.json")

        self._engines = [
            PiperEngine(butler_model, butler_config, lazy=False),
            PiperEngine(piper_model, piper_config, lazy=True),
            EspeakEngine(espeak_exe, espeak_data),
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
        logger.info(f"Speaker initialized: {engine_name} (rate={self._rate}, volume={self._volume})")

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
                        if self._rate != 1.0:
                            audio = self._apply_rate(audio, self._rate)
                        audio = np.clip(audio * self._volume, -1.0, 1.0).astype(np.float32)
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
                        if self._rate != 1.0:
                            audio = self._apply_rate(audio, self._rate)
                        audio = np.clip(audio * self._volume, -1.0, 1.0).astype(np.float32)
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
                
                while sd.get_stream() is not None and sd.get_stream().active:
                    if self._stop_event.is_set():
                        sd.stop()
                        break
                    time.sleep(0.02)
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
            audio = np.clip(audio * self._volume, -1.0, 1.0).astype(np.float32)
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
            self._active_engine = self._engines[0] if self._engines[0].available else self._engines[1]
            logger.info("Voice switched to: piper butler (hfc_male)")
        elif voice_name_lower == "friend" or voice_name_lower == "ryan":
            self._active_engine = self._engines[1] if self._engines[1].available else self._engines[0]
            logger.info("Voice switched to: piper friend (ryan)")
        elif voice_name_lower == "espeak":
            self._active_engine = self._engines[2]
            logger.info("Voice switched to: espeak")
        elif voice_name_lower == "beep":
            self._active_engine = self._engines[3]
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
