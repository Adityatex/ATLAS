import io
import threading
import time
from pathlib import Path

import numpy as np

from core.logger import logger


ROOT = Path(__file__).resolve().parents[2]


class VisionAgent:
    def __init__(self):
        self._model = None
        self._streaming = False
        self._stream_thread = None
        self._latest_frame = None
        self._fps = 1
        self._lock = threading.Lock()

    @property
    def available(self):
        try:
            import moondream
            return True
        except ImportError:
            return False

    def start_stream(self, fps=2):
        if self._streaming:
            logger.info("Vision stream already running")
            return
        self._fps = fps
        self._streaming = True
        self._stream_thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._stream_thread.start()
        logger.info(f"Vision stream started at {fps} FPS")

    def stop_stream(self):
        if not self._streaming and self._stream_thread is None:
            return
        self._streaming = False
        if self._stream_thread:
            self._stream_thread.join(timeout=3)
            self._stream_thread = None
        logger.info("Vision stream stopped")

    def _capture_loop(self):
        try:
            import mss
            with mss.mss() as sct:
                monitor = sct.monitors[1]
                while self._streaming:
                    frame = sct.grab(monitor)
                    img = np.array(frame)
                    with self._lock:
                        self._latest_frame = img
                    time.sleep(1.0 / self._fps)
        except ImportError:
            logger.warning("mss not available, screen capture disabled")
        except Exception as e:
            logger.error(f"Screen capture error: {e}")

    def describe_screen(self, prompt="What do you see on this screen?"):
        logger.info(f"Vision screen request: {prompt}")
        frame = self._get_frame()
        if frame is None:
            frame = self.capture_screen_once()
        if frame is None:
            return "I don't have access to screen capture right now."
        return self._analyze(frame, prompt)

    def describe_camera(self, camera_id=0):
        try:
            import cv2
            cap = cv2.VideoCapture(camera_id)
            if not cap.isOpened():
                return "Could not open camera."
            ret, frame = cap.read()
            cap.release()
            if not ret:
                return "Could not capture from camera."
            return self._analyze(frame, "What do you see in this image?")
        except ImportError:
            return "Camera capture requires OpenCV (cv2)."
        except Exception as e:
            return f"Camera error: {e}"

    def query_frame(self, question):
        logger.info(f"Vision frame query: {question}")
        frame = self._get_frame()
        if frame is None:
            frame = self.capture_screen_once()
        if frame is None:
            return "No screen frame available."
        return self._analyze(frame, question)

    def capture_screen_once(self):
        try:
            import mss
            with mss.mss() as sct:
                monitor = sct.monitors[1]
                frame = sct.grab(monitor)
                img = np.array(frame)
                with self._lock:
                    self._latest_frame = img
                logger.info("Vision captured one screen frame")
                return img
        except ImportError:
            logger.warning("mss not available, screen capture disabled")
        except Exception as e:
            logger.error(f"Single screen capture error: {e}")
        return None

    def _analyze(self, image, prompt):
        model = self._load_model()
        if model is None:
            return "Moondream model is not available."
        try:
            import moondream as md
            if isinstance(image, np.ndarray):
                encoded = md.encode_image(image)
            else:
                encoded = model.encode_image(image)
            answer = model.query(encoded, prompt)["answer"]
            return answer
        except Exception as e:
            logger.error(f"Vision analysis error: {e}")
            return "I had trouble analyzing that image."

    def _load_model(self):
        if self._model is not None:
            return self._model
        try:
            import moondream as md
            model_path = ROOT / "models" / "moondream"
            if model_path.exists():
                self._model = md.vl(model=str(model_path))
            else:
                self._model = md.vl()
            logger.info("Moondream model loaded")
            return self._model
        except Exception as e:
            logger.error(f"Failed to load Moondream: {e}")
            return None

    def _get_frame(self):
        with self._lock:
            if self._latest_frame is not None:
                return self._latest_frame.copy()
        return None

    @property
    def stats(self):
        return {
            "available": self.available,
            "streaming": self._streaming,
            "fps": self._fps,
            "has_frame": self._latest_frame is not None,
        }
