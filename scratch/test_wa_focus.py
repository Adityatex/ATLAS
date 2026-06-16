import sys
import time
import urllib.request
import json
import ctypes
from ctypes import wintypes
import psutil

def main():
    print("Querying http://127.0.0.1:8080/browser/pid ...")
    try:
        req = urllib.request.urlopen("http://127.0.0.1:8080/browser/pid", timeout=2)
        resp = json.loads(req.read().decode())
        browser_pid = resp.get("pid")
        print(f"Browser PID retrieved: {browser_pid}")
    except Exception as e:
        print(f"Could not get PID: {e}. (Is the wa-bridge running?)")
        browser_pid = None

    user32 = ctypes.windll.user32
    hwnds = []

    def enum_callback(hwnd, lParam):
        if not user32.IsWindowVisible(hwnd):
            return True
        w_pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(w_pid))
        pid_val = w_pid.value

        matched = False
        if browser_pid is not None:
            try:
                proc = psutil.Process(pid_val)
                curr = proc
                while curr is not None:
                    if curr.pid == browser_pid:
                        hwnds.append(hwnd)
                        matched = True
                        print(f"Matched Window hwnd={hwnd} via PID hierarchy of {browser_pid}")
                        break
                    curr = curr.parent()
            except Exception:
                pass

        if not matched:
            length = user32.GetWindowTextLengthW(hwnd) + 1
            if length > 1:
                buf = ctypes.create_unicode_buffer(length)
                user32.GetWindowTextW(hwnd, buf, length)
                wt = buf.value.lower()
                if "whatsapp" in wt:
                    try:
                        proc = psutil.Process(pid_val)
                        if proc.name().lower() in ("chrome.exe", "chromium.exe"):
                            hwnds.append(hwnd)
                            print(f"Matched Window hwnd={hwnd} via fallback title/process check: {wt} ({proc.name()})")
                    except Exception:
                        pass
        return True

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(EnumWindowsProc(enum_callback), 0)

    if not hwnds:
        print("No matching windows found!")
        return

    print(f"Activating {len(hwnds)} windows...")
    for hwnd in hwnds:
        print(f"Restoring and setting focus to hwnd={hwnd}")
        user32.keybd_event(0x12, 0, 0, 0) # ALT down
        user32.keybd_event(0x12, 0, 2, 0) # ALT up
        user32.ShowWindow(hwnd, 9) # SW_RESTORE
        user32.ShowWindow(hwnd, 5) # SW_SHOW
        user32.SetForegroundWindow(hwnd)

if __name__ == "__main__":
    main()
