import re
import subprocess
import time
from pathlib import Path

from core.logger import logger


class AndroidAgent:
    def __init__(self, config_path=None, adb_path=None):
        self._adb_path = adb_path or self._find_adb()
        self._connected = False
        self._device_id = None
        logger.info(f"AndroidAgent: adb={self._adb_path}")

    def _find_adb(self):
        import shutil
        adb = shutil.which("adb")
        if adb:
            return adb
        candidates = [
            Path("C:/Program Files/Android/android-sdk/platform-tools/adb.exe"),
            Path("C:/Android/android-sdk/platform-tools/adb.exe"),
            Path.home() / "AppData/Local/Android/Sdk/platform-tools/adb.exe",
        ]
        for c in candidates:
            if c.exists():
                return str(c)
        return "adb"

    @property
    def available(self):
        return self._check_adb()

    def _check_adb(self):
        try:
            subprocess.run([self._adb_path, "version"], capture_output=True, timeout=5)
            return True
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    def _adb(self, *args, timeout=10):
        cmd = [self._adb_path]
        if self._device_id:
            cmd.extend(["-s", self._device_id])
        cmd.extend(args)
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            return result.stdout.strip(), result.returncode == 0
        except subprocess.TimeoutExpired:
            return "Command timed out", False
        except FileNotFoundError:
            return "ADB not found", False
        except Exception as e:
            return str(e), False

    def connect(self, device_id=None):
        if device_id:
            stdout, ok = self._adb("connect", device_id)
            if ok:
                self._device_id = device_id
                self._connected = True
                logger.info(f"Connected to Android device: {device_id}")
                return True
            return False

        stdout, ok = self._adb("devices")
        if not ok:
            return False
        lines = [l.strip() for l in stdout.split("\n") if l.strip() and not l.startswith("List") and not l.endswith("device")]
        for line in lines:
            parts = line.split("\t")
            if len(parts) == 2 and parts[1] == "device":
                self._device_id = parts[0]
                self._connected = True
                logger.info(f"Connected to Android device: {self._device_id}")
                return True
        return False

    def disconnect(self):
        if self._device_id:
            self._adb("disconnect", self._device_id)
        self._device_id = None
        self._connected = False

    def screenshot(self, output_path="data/tmp/android_screen.png"):
        stdout, ok = self._adb("exec-out", "screencap", "-p")
        if ok and stdout:
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            Path(output_path).write_bytes(stdout.encode("latin-1"))
            return output_path
        return None

    def tap(self, x, y):
        stdout, ok = self._adb("shell", "input", "tap", str(x), str(y))
        return ok

    def swipe(self, x1, y1, x2, y2, duration_ms=300):
        stdout, ok = self._adb("shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms))
        return ok

    def text(self, text):
        safe = text.replace(" ", "%s").replace("'", "")
        stdout, ok = self._adb("shell", "input", "text", safe)
        return ok

    def keyevent(self, keycode):
        stdout, ok = self._adb("shell", "input", "keyevent", str(keycode))
        return ok

    def press_home(self):
        return self.keyevent(3)

    def press_back(self):
        return self.keyevent(4)

    def press_recent(self):
        return self.keyevent(187)

    def open_app(self, package_name):
        stdout, ok = self._adb("shell", "monkey", "-p", package_name, "-c", "android.intent.category.LAUNCHER", "1")
        return ok

    def list_packages(self, filter_str=""):
        cmd = ["shell", "pm", "list", "packages"]
        if filter_str:
            cmd.extend(["-f", filter_str])
        stdout, ok = self._adb(*cmd)
        if ok:
            return [l.replace("package:", "") for l in stdout.split("\n") if l.startswith("package:")]
        return []

    def get_notifications(self):
        stdout, ok = self._adb("shell", "dumpsys", "notification", "--noredact")
        if ok:
            return stdout
        return ""

    def get_battery(self):
        stdout, ok = self._adb("shell", "dumpsys", "battery")
        if ok:
            levels = re.findall(r"level:\s*(\d+)", stdout)
            return int(levels[0]) if levels else None
        return None

    @property
    def stats(self):
        return {
            "available": self.available,
            "connected": self._connected,
            "device_id": self._device_id,
            "adb_path": self._adb_path,
        }
