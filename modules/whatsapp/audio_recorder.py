import os
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np
import sounddevice as sd
import soundfile as sf

from core.logger import logger


SAMPLE_RATE = 16000
CHANNELS = 1
TEMP_DIR = Path(tempfile.gettempdir()) / "atlas_wa_audio"


class AudioRecorder:
    def __init__(self):
        self._frames: list[np.ndarray] = []
        self._stream: Optional[sd.InputStream] = None
        self._recording = False
        TEMP_DIR.mkdir(parents=True, exist_ok=True)

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(self):
        if self._recording:
            return
        self._frames = []
        self._stream = sd.InputStream(
            channels=CHANNELS,
            samplerate=SAMPLE_RATE,
            callback=self._callback,
        )
        self._stream.start()
        self._recording = True
        logger.info("Voice note recording started")

    def stop(self) -> Optional[str]:
        if not self._recording or not self._stream:
            return None
        self._stream.stop()
        self._stream.close()
        self._stream = None
        self._recording = False

        if not self._frames:
            logger.warning("No audio captured for voice note")
            return None

        audio = np.concatenate(self._frames, axis=0)
        path = str(TEMP_DIR / "voice_note.ogg")
        sf.write(path, audio, SAMPLE_RATE, format="OGG", subtype="OPUS")
        logger.info(f"Voice note saved: {path} ({len(audio) / SAMPLE_RATE:.1f}s)")
        return path

    def _callback(self, indata: np.ndarray, frames: int, time_info, status):
        if status:
            logger.debug(f"Audio input status: {status}")
        self._frames.append(indata.copy())

    @staticmethod
    def cleanup(path: str):
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass
