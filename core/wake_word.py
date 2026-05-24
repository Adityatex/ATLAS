import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import yaml

from core.logger import logger


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"
DEFAULT_MODEL_PATH = ROOT / "models" / "Hey_Atlas_20260204_070916.onnx"


class ONNXInferenceEngine:
    def __init__(self, model_path):
        self.model_path = Path(model_path)
        if not self.model_path.is_absolute():
            self.model_path = ROOT / self.model_path
        self._model = None
        self._model_name = self.model_path.stem

    @property
    def available(self):
        return self.model_path.exists()

    def _load(self):
        if self._model is not None:
            return
        try:
            from openwakeword.model import Model

            self._model = Model(
                wakeword_models=[str(self.model_path)],
                inference_framework="onnx",
            )
            logger.info(f"Wake model loaded into openWakeWord: {self.model_path.name}")
        except ImportError:
            raise RuntimeError("openwakeword and onnxruntime are required for wake-word detection.")

    def predict(self, audio):
        self._load()
        if audio.dtype != np.int16:
            audio = np.clip(audio, -1.0, 1.0)
            audio = (audio * 32767).astype(np.int16)
        scores = self._model.predict(audio)
        return float(scores.get(self._model_name, 0.0))

    def reset(self):
        if self._model is not None:
            self._model.reset()


class ThresholdVAD:
    def __init__(self, energy_threshold=0.005, min_audio_duration=0.5):
        self.energy_threshold = energy_threshold
        self.min_samples = int(min_audio_duration * 16000)
    def is_audio_valid(self, audio):
        if len(audio) < self.min_samples:
            return False
        energy = np.sqrt(np.mean(audio ** 2))
        return energy > self.energy_threshold


class WakeWordEngine:
    def __init__(self, config, on_wake=None):
        self._on_wake = on_wake

        if isinstance(config, (str, Path)):
            with open(config, "r") as f:
                config = yaml.safe_load(f)

        ww_cfg = config.get("wake_word", {})
        self._model_path = Path(ww_cfg.get("model_path", DEFAULT_MODEL_PATH))
        self._sample_rate = int(ww_cfg.get("sample_rate", 16000))
        self._chunk_duration = float(ww_cfg.get("chunk_duration", 0.08))
        self._chunk_size = int(self._sample_rate * self._chunk_duration)
        self._threshold = float(ww_cfg.get("detection_threshold", 0.7))
        self._cooldown = float(ww_cfg.get("cooldown_seconds", 2.0))
        self._log_scores = bool(ww_cfg.get("log_scores", False))
        self._candidate_threshold = float(ww_cfg.get("candidate_log_threshold", 0.35))
        self._candidate_log_cooldown = float(ww_cfg.get("candidate_log_cooldown", 2.0))
        self._device = config.get("audio", {}).get("input_device", None)
        self._device_index = self._resolve_device(self._device)

        self._inference_engine = ONNXInferenceEngine(self._model_path)
        self._vad = ThresholdVAD()
        self._running = False
        self._paused = False
        self._stream = None
        self._thread = None
        self._last_detection = 0.0
        self._last_candidate_log = 0.0
        self._lock = threading.Lock()

        if self._inference_engine.available:
            logger.info(
                f"WakeWordEngine initialized: model={self._model_path.name}, "
                f"threshold={self._threshold}, device={self._device or 'default'} "
                f"(index={self._device_index})"
            )
        else:
            logger.warning(
                f"WakeWordEngine: model not found at {self._model_path}. "
                "Wake word disabled."
            )

    def start(self):
        if self._running or not self._inference_engine.available:
            return
        self._running = True
        self._paused = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        logger.info(
            f"Wake word detection started: listening for '{self._model_path.stem}', "
            f"threshold={self._threshold:.3f}"
        )

    def stop(self):
        self._running = False
        self._paused = False
        if self._stream is not None:
            try:
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None
        logger.info("Wake word detection stopped")

    def pause(self):
        with self._lock:
            self._paused = True
        logger.info("Wake word detection paused")

    def resume(self):
        with self._lock:
            self._inference_engine.reset()
            self._paused = False
        logger.info(f"Wake word detection resumed: active threshold={self._threshold:.3f}")

    def _run(self):
        def callback(indata, frames, time_info, status):
            if status:
                logger.debug(f"Wake mic status: {status}")
            with self._lock:
                if self._paused or not self._running:
                    return
            audio_chunk = indata[:, 0]
            self._classify_chunk(audio_chunk)

        try:
            self._stream = sd.InputStream(
                samplerate=self._sample_rate,
                device=self._device_index,
                channels=1,
                dtype=np.float32,
                blocksize=self._chunk_size,
                callback=callback,
            )
            with self._stream:
                logger.info(
                    f"Wake microphone stream open: sample_rate={self._sample_rate}, "
                    f"blocksize={self._chunk_size}, device_index={self._device_index}"
                )
                while self._running:
                    time.sleep(0.1)
        except Exception as e:
            logger.error(f"Wake word audio stream error: {e}")
        finally:
            self._stream = None

    def _classify_chunk(self, audio):
        try:
            score = self._inference_engine.predict(audio)
            now = time.time()
            if score >= self._threshold:
                if now - self._last_detection > self._cooldown:
                    self._last_detection = now
                    with self._lock:
                        self._paused = True
                    logger.info(f"Hey ATLAS detected (score={score:.3f}, threshold={self._threshold:.3f})")
                    if self._on_wake:
                        self._on_wake()
                else:
                    logger.info(
                        f"Wake trigger suppressed by cooldown: score={score:.3f}, "
                        f"threshold={self._threshold:.3f}"
                    )
            elif score >= self._candidate_threshold:
                if now - self._last_candidate_log > self._candidate_log_cooldown:
                    self._last_candidate_log = now
                    logger.info(
                        f"Possible Hey ATLAS below threshold "
                        f"(score={score:.3f}, threshold={self._threshold:.3f})"
                    )
            elif self._log_scores:
                logger.info(f"Wake score below: score={score:.3f}, threshold={self._threshold:.3f}")
        except Exception as e:
            logger.warning(f"Wake word classification error: {e}")

    def set_threshold(self, threshold):
        self._threshold = max(0.0, min(1.0, float(threshold)))
        logger.info(f"Detection threshold set to {self._threshold:.2f}")

    def test_detection(self, audio_file):
        import soundfile as sf
        audio, sr = sf.read(audio_file)
        if sr != self._sample_rate:
            import scipy.signal
            target_len = int(len(audio) * self._sample_rate / sr)
            audio = scipy.signal.resample(audio, target_len)
        if audio.ndim > 1:
            audio = audio[:, 0]
        if audio.dtype != np.int16:
            audio = np.clip(audio.astype(np.float32), -1.0, 1.0)
        score = self._inference_engine.predict(audio)
        return {
            "detected": score >= self._threshold,
            "score": round(score, 4),
            "threshold": self._threshold,
        }

    def _resolve_device(self, device):
        if device is None:
            return None
        device_text = str(device).strip()
        if not device_text or device_text.lower() in {"default", "system default"}:
            return None
        try:
            return int(device_text)
        except (ValueError, TypeError):
            pass
        try:
            devices = sd.query_devices()
            name_lower = device_text.lower()
            for i, dev in enumerate(devices):
                if dev["max_input_channels"] > 0 and name_lower in dev["name"].lower():
                    return i
        except Exception as exc:
            logger.warning(f"Could not resolve wake-word audio device '{device}': {exc}")
        logger.warning(f"Wake-word audio device '{device}' not found; using default input.")
        return None

    @property
    def stats(self):
        return {
            "running": self._running,
            "paused": self._paused,
            "model": self._model_path.name,
            "model_available": self._inference_engine.available,
            "threshold": self._threshold,
            "log_scores": self._log_scores,
            "candidate_log_threshold": self._candidate_threshold,
            "candidate_log_cooldown": self._candidate_log_cooldown,
            "sample_rate": self._sample_rate,
            "device": self._device or "default",
            "device_index": self._device_index,
        }
