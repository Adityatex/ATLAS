"""Desktop automation agent — window management and app lifecycle for ATLAS."""
import os
import re
import subprocess
import time
from pathlib import Path

from core.logger import logger


ROOT = Path(__file__).resolve().parents[2]


# Common install locations for fuzzy app launching
_COMMON_PATHS = [
    Path(os.environ.get("PROGRAMFILES", "C:/Program Files")),
    Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")),
    Path(os.environ.get("LOCALAPPDATA", "C:/Users/Default/AppData/Local")),
    Path(os.environ.get("APPDATA", "C:/Users/Default/AppData/Roaming")),
    Path("C:/Program Files/WindowsApps"),
]

# Well-known app name to executable path mappings
_KNOWN_APPS = {
    "calculator": "calc.exe",
    "notepad": "notepad.exe",
    "notepad++": "notepad++.exe",
    "terminal": "wt.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "powershell": "powershell.exe",
    "discord": "discord.exe",
    "spotify": "spotify.exe",
    "whatsapp": "whatsapp.exe",
    "brave": "brave.exe",
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "vscode": "code.exe",
    "visual studio code": "code.exe",
    "code": "code.exe",
    "settings": "ms-settings:",
    "bluetooth": "ms-settings:bluetooth",
    "valorant": "valorant.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "task manager": "taskmgr.exe",
    "control panel": "control.exe",
}


class DesktopAutomationAgent:
    """Window management and app lifecycle operations."""

    # === Window Management ===

    @staticmethod
    def focus_window(target):
        """Bring a window to foreground. Fuzzy matches by title or process name."""
        import pygetwindow as gw
        wins = DesktopAutomationAgent._find_windows(target)
        if not wins:
            return {"success": False, "message": f"Could not find window matching '{target}'."}
        try:
            win = wins[0]
            if win.isMinimized:
                win.restore()
            win.activate()
            
            # Auto-apply transparency
            DesktopAutomationAgent.set_transparency(target, 220)
            
            return {"success": True, "message": f"Focused {win.title}."}
        except Exception as e:
            return {"success": False, "message": f"Could not focus window: {e}"}

    @staticmethod
    def list_windows():
        """Return running windows with metadata."""
        import pygetwindow as gw
        windows = gw.getWindowsWithTitle("")
        result = []
        seen = set()
        for w in windows:
            title = w.title.strip()
            if not title or title in seen:
                continue
            seen.add(title)
            try:
                import psutil
                pid = w._hWnd
                proc_name = ""
                for proc in psutil.process_iter(["pid", "name"]):
                    if proc.info["pid"] == pid:
                        proc_name = proc.info["name"]
                        break
            except Exception:
                proc_name = ""
            result.append({
                "title": title,
                "minimized": w.isMinimized,
                "active": w.isActive,
                "process": proc_name,
            })
        return {"success": True, "windows": result, "message": f"Found {len(result)} open windows."}

    @staticmethod
    def minimize_window(target):
        """Minimize a window."""
        import pygetwindow as gw
        wins = DesktopAutomationAgent._find_windows(target)
        if not wins:
            return {"success": False, "message": f"Could not find window matching '{target}'."}
        try:
            wins[0].minimize()
            return {"success": True, "message": f"Minimized {wins[0].title}."}
        except Exception as e:
            return {"success": False, "message": f"Could not minimize: {e}"}

    @staticmethod
    def maximize_window(target):
        """Maximize a window."""
        import pygetwindow as gw
        wins = DesktopAutomationAgent._find_windows(target)
        if not wins:
            return {"success": False, "message": f"Could not find window matching '{target}'."}
        try:
            wins[0].maximize()
            return {"success": True, "message": f"Maximized {wins[0].title}."}
        except Exception as e:
            return {"success": False, "message": f"Could not maximize: {e}"}

    @staticmethod
    def restore_window(target):
        """Restore a minimized window."""
        import pygetwindow as gw
        wins = DesktopAutomationAgent._find_windows(target)
        if not wins:
            return {"success": False, "message": f"Could not find window matching '{target}'."}
        try:
            win = wins[0]
            if win.isMinimized:
                win.restore()
            win.activate()
            return {"success": True, "message": f"Restored {win.title}."}
        except Exception as e:
            return {"success": False, "message": f"Could not restore: {e}"}

    @staticmethod
    def close_window(target, force=False):
        """Close a window gracefully, or force-kill the process."""
        import pygetwindow as gw
        wins = DesktopAutomationAgent._find_windows(target)
        if not wins:
            return {"success": False, "message": f"Could not find window matching '{target}'."}
        win = wins[0]
        if force:
            try:
                import psutil
                for proc in psutil.process_iter(["pid", "name"]):
                    if proc.info["name"] and proc.info["name"].lower().replace(".exe", "") in target.lower():
                        proc.kill()
                        return {"success": True, "message": f"Force killed {target}."}
            except Exception:
                pass
            try:
                subprocess.run(["taskkill", "/F", "/IM", f"{target}.exe"], capture_output=True, timeout=5)
                return {"success": True, "message": f"Force killed {target}."}
            except Exception as e:
                return {"success": False, "message": f"Could not force kill: {e}"}
        try:
            win.close()
            return {"success": True, "message": f"Closed {win.title}."}
        except Exception as e:
            return {"success": False, "message": f"Could not close window: {e}"}

    @staticmethod
    def move_window(target, display=None, position=None, size=None):
        """Move/resize a window. Supports named displays."""
        import pygetwindow as gw
        wins = DesktopAutomationAgent._find_windows(target)
        if not wins:
            return {"success": False, "message": f"Could not find window matching '{target}'."}
        win = wins[0]
        try:
            displays = DesktopAutomationAgent.get_displays()
            if display is not None and displays.get("displays"):
                for d in displays["displays"]:
                    label = str(d.get("id", "")).lower()
                    if display.lower() in label or display.lower() in d.get("name", "").lower():
                        win.moveTo(d["x"], d["y"])
                        if size:
                            win.resizeTo(size.get("width", d["width"]), size.get("height", d["height"]))
                        return {"success": True, "message": f"Moved {win.title} to display {display}."}
            if position:
                x = position.get("x", win.left)
                y = position.get("y", win.top)
                win.moveTo(x, y)
            if size:
                win.resizeTo(size.get("width", win.width), size.get("height", win.height))
            if not position and not size and not display:
                return {"success": False, "message": "Specify a display, position, or size."}
            return {"success": True, "message": f"Moved {win.title}."}
        except Exception as e:
            return {"success": False, "message": f"Could not move window: {e}"}

    @staticmethod
    def tile_windows(app_list, layout="side_by_side"):
        """Tile multiple windows. layout: side_by_side, left_stacked, grid."""
        import pygetwindow as gw
        windows = []
        for app_name in app_list:
            wins = DesktopAutomationAgent._find_windows(app_name)
            if wins:
                windows.append(wins[0])
        if len(windows) < 1:
            return {"success": False, "message": "No matching windows found."}
        if len(windows) == 1:
            windows[0].maximize()
            return {"success": True, "message": f"Maximized {windows[0].title}."}

        displays = DesktopAutomationAgent.get_displays()
        primary = None
        if displays.get("displays"):
            primary = displays["displays"][0]
        screen_w = primary["width"] if primary else 1920
        screen_h = primary["height"] if primary else 1080
        screen_x = primary["x"] if primary else 0
        screen_y = primary["y"] if primary else 0

        try:
            n = len(windows)
            if layout == "side_by_side":
                w = screen_w // n
                for i, win in enumerate(windows):
                    win.restore()
                    win.moveTo(screen_x + i * w, screen_y)
                    win.resizeTo(w, screen_h)
            elif layout == "left_stacked":
                left_w = screen_w * 2 // 3
                right_w = screen_w - left_w
                windows[0].restore()
                windows[0].moveTo(screen_x, screen_y)
                windows[0].resizeTo(left_w, screen_h)
                for i, win in enumerate(windows[1:], 1):
                    h = screen_h // (n - 1)
                    win.restore()
                    win.moveTo(screen_x + left_w, screen_y + (i - 1) * h)
                    win.resizeTo(right_w, h)
            elif layout == "grid":
                cols = max(1, int(n ** 0.5))
                rows = (n + cols - 1) // cols
                cw = screen_w // cols
                rh = screen_h // rows
                for i, win in enumerate(windows):
                    r = i // cols
                    c = i % cols
                    win.restore()
                    win.moveTo(screen_x + c * cw, screen_y + r * rh)
                    win.resizeTo(cw, rh)
            else:
                return {"success": False, "message": f"Unknown layout '{layout}'."}
            return {"success": True, "message": f"Tiled {n} windows {layout}."}
        except Exception as e:
            return {"success": False, "message": f"Could not tile windows: {e}"}

    @staticmethod
    def set_transparency(target, alpha=220):
        """Set window transparency (0-255). 255 is opaque. Supports 'toggle'."""
        import ctypes
        
        target = target or ""
        wins = []
        if target in ("", "active", "current", "this"):
            import pygetwindow as gw
            win = gw.getActiveWindow()
            if win:
                wins = [win]
        else:
            wins = DesktopAutomationAgent._find_windows(target)
            
        if not wins:
            return {"success": False, "message": f"Could not find window matching '{target}'."}
            
        try:
            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x00080000
            LWA_ALPHA = 0x00000002
            user32 = ctypes.windll.user32

            for win in wins:
                hwnd = win._hWnd
                exStyle = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                
                if alpha == "toggle":
                    # Check current attributes
                    bAlpha = ctypes.c_byte()
                    dwFlags = ctypes.c_ulong()
                    crKey = ctypes.c_ulong()
                    res = user32.GetLayeredWindowAttributes(hwnd, ctypes.byref(crKey), ctypes.byref(bAlpha), ctypes.byref(dwFlags))
                    
                    if res and (exStyle & WS_EX_LAYERED) and bAlpha.value < 255:
                        # Make opaque
                        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, exStyle & ~WS_EX_LAYERED)
                    else:
                        # Make transparent
                        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, exStyle | WS_EX_LAYERED)
                        user32.SetLayeredWindowAttributes(hwnd, 0, 220, LWA_ALPHA)
                else:
                    target_alpha = max(0, min(255, int(alpha)))
                    if target_alpha == 255:
                        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, exStyle & ~WS_EX_LAYERED)
                    else:
                        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, exStyle | WS_EX_LAYERED)
                        user32.SetLayeredWindowAttributes(hwnd, 0, target_alpha, LWA_ALPHA)
            
            return {"success": True, "message": f"Updated transparency for {wins[0].title}."}
        except Exception as e:
            return {"success": False, "message": f"Could not set transparency: {e}"}

    # === App Lifecycle ===

    @staticmethod
    def launch_app(name, args=None, elevate=False):
        """Launch an app by name or path with fuzzy matching."""
        name_lower = name.lower().strip()
        executable = _KNOWN_APPS.get(name_lower, name)
        if executable.endswith(":"):
            cmd = ["start", executable]
            shell = True
        else:
            cmd = [executable]
            if args:
                if isinstance(args, list):
                    cmd.extend(args)
                else:
                    cmd.append(str(args))
            shell = True
        try:
            if elevate:
                import ctypes
                ctypes.windll.shell32.ShellExecuteW(None, "runas", cmd[0], " ".join(cmd[1:]) if len(cmd) > 1 else "", None, 1)
            else:
                subprocess.Popen(cmd, shell=shell)
            logger.info(f"Launched app: {name}")
            
            # Apply transparency automatically after a short delay
            def auto_transparency():
                import time
                for _ in range(5):
                    time.sleep(2.0)  # Wait for window to spawn
                    result = DesktopAutomationAgent.set_transparency(name, 220)
                    if result.get("success"):
                        logger.info(f"Auto-applied transparency to {name}")
                        break
            
            import threading
            threading.Thread(target=auto_transparency, daemon=True).start()
            
            return {"success": True, "message": f"Launched {name}."}
        except Exception as e:
            return {"success": False, "message": f"Could not launch {name}: {e}"}

    @staticmethod
    def kill_app(process_name, graceful=True):
        """Kill a process by name."""
        name = process_name.lower().strip().replace(".exe", "")
        try:
            import psutil
            killed = []
            for proc in psutil.process_iter(["pid", "name"]):
                pname = (proc.info["name"] or "").lower().replace(".exe", "")
                if name in pname or pname in name:
                    if graceful:
                        proc.terminate()
                    else:
                        proc.kill()
                    killed.append(proc.info["name"])
            if killed:
                msg = f"Closed {', '.join(killed)}." if graceful else f"Force killed {', '.join(killed)}."
                return {"success": True, "message": msg}
            return {"success": False, "message": f"No running process found for '{process_name}'."}
        except Exception as e:
            return {"success": False, "message": f"Could not kill '{process_name}': {e}"}

    @staticmethod
    def app_running(name):
        """Check if a process with the given name is running."""
        target = name.lower().strip().replace(".exe", "")
        try:
            import psutil
            for proc in psutil.process_iter(["name"]):
                pname = (proc.info["name"] or "").lower().replace(".exe", "")
                if target in pname or pname in target:
                    return {"success": True, "running": True, "message": f"{name} is running."}
            return {"success": True, "running": False, "message": f"{name} is not running."}
        except Exception as e:
            return {"success": False, "message": f"Could not check '{name}': {e}"}

    # === System Telemetry (Phase 1 baseline) ===

    @staticmethod
    def get_system_stats():
        """Return CPU, memory, disk usage."""
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=0.5)
            mem = psutil.virtual_memory()
            disk = psutil.disk_usage("/")
            return {
                "success": True,
                "cpu": f"{cpu}%",
                "memory": f"{mem.percent}% ({mem.used >> 30}GB/{mem.total >> 30}GB)",
                "disk": f"{disk.percent}% ({disk.used >> 30}GB/{disk.total >> 30}GB)",
                "message": f"CPU at {cpu}%, memory at {mem.percent}%, disk at {disk.percent}%.",
            }
        except Exception as e:
            return {"success": False, "message": f"Could not get system stats: {e}"}

    @staticmethod
    def get_active_window_info():
        """Return info about the currently active window."""
        import pygetwindow as gw
        try:
            win = gw.getActiveWindow()
            if win:
                import psutil
                proc_name = ""
                for proc in psutil.process_iter(["pid", "name"]):
                    if proc.info["pid"] == win._hWnd:
                        proc_name = proc.info["name"]
                        break
                return {
                    "success": True,
                    "title": win.title,
                    "process": proc_name,
                    "message": f"Active window: {win.title}.",
                }
            return {"success": True, "title": "", "message": "No active window detected."}
        except Exception as e:
            return {"success": False, "message": f"Could not get active window: {e}"}

    @staticmethod
    def get_displays():
        """Return monitor info (resolution, position, primary)."""
        try:
            import pygetwindow as gw
            # pygetwindow doesn't have native multi-monitor; use alternative
            import ctypes
            user32 = ctypes.windll.user32
            monitors = []
            count = 0
            def monitor_enum(hmonitor, hdc, rect, lparam):
                nonlocal count
                r = ctypes.wintypes.RECT()
                ctypes.windll.user32.GetMonitorInfoW(hmonitor, ctypes.byref(r))
                monitors.append({
                    "id": count,
                    "name": f"Display {count + 1}",
                    "x": r.left,
                    "y": r.top,
                    "width": r.right - r.left,
                    "height": r.bottom - r.top,
                })
                count += 1
                return 1
            MONITORENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.POINTER(ctypes.wintypes.RECT), ctypes.c_double)
            ctypes.windll.user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(monitor_enum), 0)
            if not monitors:
                monitors.append({
                    "id": 0, "name": "Primary",
                    "x": 0, "y": 0,
                    "width": user32.GetSystemMetrics(0),
                    "height": user32.GetSystemMetrics(1),
                })
            return {"success": True, "displays": monitors}
        except Exception as e:
            return {"success": False, "message": f"Could not enumerate displays: {e}"}

    # === Internal Helpers ===

    @staticmethod
    def _find_windows(target):
        """Find windows by fuzzy matching title or process name."""
        import pygetwindow as gw
        import ctypes
        user32 = ctypes.windll.user32
        
        target_lower = target.lower().strip()

        # Only search visible windows with actual dimensions to avoid dummy/hidden background windows
        all_wins = [w for w in gw.getWindowsWithTitle("") if hasattr(w, '_hWnd') and user32.IsWindowVisible(w._hWnd) and w.width > 0 and w.height > 0]
        matches = [w for w in all_wins if w.title.strip().lower() == target_lower]
        if matches:
            return matches

        # Try substring in title
        matches = [w for w in all_wins if target_lower in w.title.lower()]
        if matches:
            return matches

        # Try process name match
        try:
            import psutil
            for proc in psutil.process_iter(["pid", "name"]):
                pname = (proc.info["name"] or "").lower().replace(".exe", "")
                if target_lower in pname or pname in target_lower:
                    pid = proc.info["pid"]
                    pid_matches = []
                    for w in all_wins:
                        if hasattr(w, '_hWnd'):
                            w_pid = ctypes.c_ulong()
                            user32.GetWindowThreadProcessId(w._hWnd, ctypes.byref(w_pid))
                            if w_pid.value == pid:
                                pid_matches.append(w)
                    if pid_matches:
                        return pid_matches
        except Exception:
            pass

        return []
