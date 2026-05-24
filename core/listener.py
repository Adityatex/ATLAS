import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
import yaml

from core.logger import logger


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"
DEFAULT_WHISPER_MODEL = ROOT / "models" / "whisper" / "ggml-base.en.bin"
DEFAULT_WHISPER_EXE = ROOT / "bin" / "whisper.cpp" / "Release" / "whisper-cli.exe"


class WhisperBackend:
    def __init__(self, model_path=None, exe_path=None):
        self.model_path = Path(model_path) if model_path else DEFAULT_WHISPER_MODEL
        self.exe_path = Path(exe_path) if exe_path else DEFAULT_WHISPER_EXE
        if not self.model_path.is_absolute():
            self.model_path = ROOT / self.model_path
        if not self.exe_path.is_absolute():
            self.exe_path = ROOT / self.exe_path
        self.exe_path = self._resolve_whisper_cpp_exe(self.exe_path)
        self._model = None
        self._backend_name = None
        logger.info(
            f"STT backend initialized: model={self.model_path}, "
            f"whisper_cpp={self.exe_path if self.exe_path else 'missing'}"
        )

    @property
    def available(self):
        if self._try_whisper_cpp():
            return True
        return self._try_openai_whisper()

    def _try_openai_whisper(self):
        if self.model_path.suffix.lower() == ".bin":
            return False
        try:
            import whisper
            return True
        except ImportError:
            return False

    def _try_whisper_cpp(self):
        return self.exe_path is not None and self.exe_path.exists() and self.model_path.exists()

    def transcribe(self, audio_path):
        if self._try_whisper_cpp():
            return self._transcribe_whisper_cpp(audio_path)
        if self._try_openai_whisper():
            return self._transcribe_openai(audio_path)
        raise RuntimeError("No transcription backend available")

    def _transcribe_openai(self, audio_path):
        import whisper
        if self._model is None:
            model_name = str(self.model_path)
            if self.model_path.suffix == "" and not self.model_path.exists():
                model_name = self.model_path.name
            logger.info(f"Loading OpenAI Whisper model: {model_name}")
            self._model = whisper.load_model(model_name)
        result = self._model.transcribe(str(audio_path), language="en")
        return result.get("text", "").strip()

    def _transcribe_whisper_cpp(self, audio_path):
        logger.info(f"Running whisper.cpp STT: exe={self.exe_path.name}, model={self.model_path.name}")
        proc = subprocess.Popen(
            [
                str(self.exe_path),
                "-m", str(self.model_path),
                "-f", str(audio_path),
                "-otxt",
                "-nt",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        stdout, stderr = proc.communicate(timeout=120)
        if proc.returncode != 0:
            raise RuntimeError(f"whisper.cpp failed with exit code {proc.returncode}: {stderr.strip()}")
        txt_path = audio_path.with_suffix(".txt")
        if txt_path.exists():
            text = txt_path.read_text(encoding="utf-8").strip()
            txt_path.unlink(missing_ok=True)
            return text
        output = stdout.strip()
        lines = [l for l in output.split("\n") if l.strip() and not l.startswith("[")]
        return " ".join(lines).strip()

    def _resolve_whisper_cpp_exe(self, configured_path):
        candidates = [
            configured_path,
            ROOT / "bin" / "whisper.cpp" / "Release" / "whisper-cli.exe",
            ROOT / "bin" / "whisper.cpp" / "Release" / "main.exe",
            ROOT / "bin" / "whisper.cpp" / "whisper-cli.exe",
            ROOT / "bin" / "whisper.cpp" / "main.exe",
        ]
        for candidate in candidates:
            if candidate and candidate.exists():
                return candidate
        return configured_path


class Listener:
    def __init__(self, config_path=None):
        if config_path is None:
            config_path = DEFAULT_CONFIG_PATH
        if isinstance(config_path, (str, Path)):
            with open(config_path, "r") as f:
                self.config = yaml.safe_load(f)
        else:
            self.config = config_path

        audio_cfg = self.config.get("audio", {})
        self._sample_rate = int(audio_cfg.get("sample_rate", 16000))
        self._channels = int(audio_cfg.get("channels", 1))
        self._dtype = np.float32
        self._blocksize = int(audio_cfg.get("blocksize", 1024))
        self._device = audio_cfg.get("input_device", None)
        self._device_index = self._resolve_device(self._device)

        whisper_cfg = self.config.get("stt", {}).get("whisper", {})
        whisper_model = Path(whisper_cfg.get("model_path", DEFAULT_WHISPER_MODEL))
        whisper_exe = Path(whisper_cfg.get("exe_path", DEFAULT_WHISPER_EXE))

        self._backend = WhisperBackend(whisper_model, whisper_exe)
        self._audio_buffer = []
        self._recording = False
        self._temp_dir = Path(tempfile.gettempdir()) / "atlas_audio"
        self._temp_dir.mkdir(parents=True, exist_ok=True)

        logger.info(
            f"Listener initialized: device={self._device or 'default'} "
            f"(index={self._device_index}), rate={self._sample_rate}Hz"
        )

    def record_until_silence(self, stop_event=None, vad=None):
        self._audio_buffer = []
        self._recording = True
        detected_speech = False
        logger.info(
            f"Recording started: device={self._device or 'default'} "
            f"(index={self._device_index}), rate={self._sample_rate}Hz, blocksize={self._blocksize}"
        )

        def callback(indata, frames, time_info, status):
            if status:
                logger.debug(f"Audio input status: {status}")
            nonlocal detected_speech
            frame = indata[:, 0]
            self._audio_buffer.append(frame.copy())
            if vad is not None:
                if vad.is_speech(frame):
                    if not detected_speech:
                        logger.info("VAD speech start detected")
                    detected_speech = True
                should_stop = vad.process_frame(frame, self._sample_rate)
                if should_stop:
                    logger.info(f"VAD requested recording stop: {getattr(vad, 'stats', {})}")
                    raise sd.CallbackStop

        try:
            stream = sd.InputStream(
                samplerate=self._sample_rate,
                device=self._device_index,
                channels=self._channels,
                dtype=self._dtype,
                blocksize=self._blocksize,
                callback=callback,
            )
            with stream:
                if stop_event is not None:
                    deadline = time.time() + 30
                    while stream.active and time.time() < deadline:
                        if stop_event.is_set():
                            stream.stop()
                            break
                        time.sleep(0.05)
                else:
                    while stream.active:
                        time.sleep(0.05)
        except sd.CallbackStop:
            pass
        except Exception as e:
            logger.error(f"Recording error: {e}")
            self._recording = False
            return False

        self._recording = False
        samples = sum(len(chunk) for chunk in self._audio_buffer)
        logger.info(
            f"Recording stopped: detected_speech={detected_speech}, "
            f"samples={samples}, duration={samples / self._sample_rate:.2f}s"
        )
        return detected_speech

    def transcribe(self):
        if not self._audio_buffer:
            logger.info("Transcription skipped: audio buffer is empty")
            return ""

        audio = np.concatenate(self._audio_buffer)
        if len(audio) < self._sample_rate * 0.3:
            logger.debug("Audio too short for transcription")
            return ""

        audio = np.clip(audio, -1.0, 1.0).astype(np.float32)
        temp_path = self._temp_dir / f"rec_{int(time.time() * 1000)}.wav"
        try:
            logger.info(f"Transcribing {len(audio) / self._sample_rate:.2f}s of microphone audio")
            sf.write(str(temp_path), audio, self._sample_rate)
            text = self._backend.transcribe(temp_path)
            logger.info(f"Transcription result: {text or '<empty>'}")
            self._audio_buffer = []
            return text
        except Exception as e:
            logger.error(f"Transcription failed: {e}")
            return ""
        finally:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass

    def transcribe_file(self, audio_path):
        return self._backend.transcribe(Path(audio_path))

    def record_to_file(self, duration, output_path=None):
        if output_path is None:
            output_path = self._temp_dir / f"rec_{int(time.time() * 1000)}.wav"
        try:
            audio = sd.rec(
                int(duration * self._sample_rate),
                samplerate=self._sample_rate,
                channels=self._channels,
                dtype=self._dtype,
                device=self._device_index,
            )
            sd.wait()
            sf.write(str(output_path), audio, self._sample_rate)
            return str(output_path)
        except Exception as e:
            logger.error(f"Record to file failed: {e}")
            return None

    @property
    def is_recording(self):
        return self._recording

    @property
    def sample_rate(self):
        return self._sample_rate

    @property
    def device_name(self):
        return self._device or "default"

    def list_devices(self):
        devices = sd.query_devices()
        inputs = []
        for i, dev in enumerate(devices):
            if dev["max_input_channels"] > 0:
                inputs.append({
                    "index": i,
                    "name": dev["name"],
                    "channels": dev["max_input_channels"],
                    "default_rate": dev["default_samplerate"],
                })
        return inputs

    def set_device(self, device_identifier):
        self._device = device_identifier
        self._device_index = self._resolve_device(device_identifier)
        logger.info(f"Audio device set to: {device_identifier} (index={self._device_index})")

    def _resolve_device(self, device):
        if device is None:
            return None
        try:
            return int(device)
        except (ValueError, TypeError):
            pass
        devices = sd.query_devices()
        name_lower = str(device).strip().lower()
        for i, dev in enumerate(devices):
            if name_lower in dev["name"].lower():
                return i
        return None
