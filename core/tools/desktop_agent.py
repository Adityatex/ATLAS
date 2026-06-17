import json
import os
import re
import subprocess
import threading
import time
import webbrowser
from collections import namedtuple
from datetime import datetime
from pathlib import Path

import yaml

from core.logger import logger
from core.tools.desktop_apps import parse_desktop_app_intent, DesktopAppIntent

_DESKTOP_ACTIONS = {
    "focus", "minimize", "maximize", "restore", "close", "move", "tile",
    "list", "launch", "kill", "running",
    "stats", "active_window", "displays", "set_transparency"
}


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"
LOG_DIR = ROOT / "data" / "logs"


DesktopResult = namedtuple("DesktopResult", [
    "ok", "action", "app", "data", "target",
    "requires_input", "requires_confirmation",
    "input_prompt", "confirmation_prompt",
    "user_message", "speech_text",
    "confirmation_timeout",
])


def _make_result(ok=True, action="", app="", data=None, target="",
                  requires_input=False, requires_confirmation=False,
                  input_prompt="", confirmation_prompt="",
                  user_message="", speech_text="",
                  confirmation_timeout=0):
    return DesktopResult(
        ok=ok, action=action, app=app, data=data or {},
        target=target, requires_input=requires_input,
        requires_confirmation=requires_confirmation,
        input_prompt=input_prompt,
        confirmation_prompt=confirmation_prompt,
        user_message=user_message,
        speech_text=speech_text or user_message,
        confirmation_timeout=confirmation_timeout,
    )


class DesktopBridge:
    def __init__(self):
        self._ahk_process = None
        self._persistent_ahk_process = None

    def launch_app(self, app_name):
        app_map = {
            "calculator": "calc.exe",
            "notepad": "notepad.exe",
            "terminal": "cmd.exe",
            "discord": "discord",
            "spotify": "spotify",
            "whatsapp": "whatsapp",
            "brave": "brave",
            "vscode": "code",
            "chrome": "chrome",
            "settings": "ms-settings:",
            "bluetooth": "ms-settings:bluetooth",
        }
        executable = app_map.get(app_name, app_name)
        try:
            if executable.endswith(":"):
                subprocess.Popen(["start", executable], shell=True)
            else:
                subprocess.Popen(executable, shell=True)
            logger.info(f"Launched app: {app_name}")
            return True
        except Exception as e:
            logger.error(f"Launch failed: {app_name} - {e}")
            return False

    def send_hotkey(self, key):
        import pyautogui
        key_map = {
            "copy": ("ctrl", "c"),
            "paste": ("ctrl", "v"),
            "save": ("ctrl", "s"),
            "enter": "enter",
            "volume_up": "volumeup",
            "volume_down": "volumedown",
            "mute": "volumemute",
            "unmute": "volumemute",
            "next_track": "nexttrack",
            "prev_track": "prevtrack",
            "play_pause": "playpause",
        }
        mapped = key_map.get(key, key)
        if isinstance(mapped, tuple):
            pyautogui.hotkey(*mapped)
        else:
            pyautogui.press(mapped)
        logger.info(f"Sent hotkey: {key}")
        return True

    def set_volume(self, level):
        try:
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            scalar = max(0.0, min(1.0, level / 100.0))
            volume.SetMasterVolumeLevelScalar(scalar, None)
            logger.info(f"Volume set to {level}%")
            return True
        except ImportError:
            logger.warning("pycaw not available for volume control")
            return False
        except Exception as e:
            logger.error(f"Volume control error: {e}")
            return False

    def execute_ahk_script(self, script):
        if self._ahk_process and self._ahk_process.poll() is None:
            self._ahk_process.terminate()
            self._ahk_process.wait(timeout=3)
        try:
            ahk_path = self._find_ahk()
            if not ahk_path:
                return False
            script_file = ROOT / "data" / "tmp" / "ahk" / f"atlas_{int(time.time())}.ahk"
            script_file.parent.mkdir(parents=True, exist_ok=True)
            script_file.write_text(script, encoding="utf-8")
            self._ahk_process = subprocess.Popen([str(ahk_path), str(script_file)])
            logger.info(f"Executed AHK script: {script_file.name}")
            return True
        except Exception as e:
            logger.error(f"AHK execution error: {e}")
            return False

    def start_persistent_ahk(self, script):
        self.stop_persistent_ahk()
        try:
            ahk_path = self._find_ahk()
            if not ahk_path:
                return False
            script_file = ROOT / "data" / "tmp" / "ahk" / "persistent_atlas.ahk"
            script_file.parent.mkdir(parents=True, exist_ok=True)
            script_file.write_text(script, encoding="utf-8")
            self._persistent_ahk_process = subprocess.Popen([str(ahk_path), str(script_file)])
            logger.info("Started persistent AHK script.")
            return True
        except Exception as e:
            logger.error(f"Persistent AHK execution error: {e}")
            return False

    def stop_persistent_ahk(self):
        if self._persistent_ahk_process and self._persistent_ahk_process.poll() is None:
            self._persistent_ahk_process.terminate()
            self._persistent_ahk_process.wait(timeout=3)
            self._persistent_ahk_process = None
            logger.info("Stopped persistent AHK script.")

    def _find_ahk(self):
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            ROOT / "bin" / "AutoHotkey64.exe",
            ROOT / "bin" / "AutoHotkey32.exe",
            ROOT / "bin" / "autohotkey64.exe",
            Path("C:/Program Files/AutoHotkey/AutoHotkey64.exe"),
            Path("C:/Program Files/AutoHotkey/AutoHotkey32.exe"),
            Path("C:/Program Files/AutoHotkey/v2/AutoHotkey64.exe"),
        ]
        if local_appdata:
            candidates.extend([
                Path(local_appdata) / "Programs" / "AutoHotkey" / "v2" / "AutoHotkey64.exe",
                Path(local_appdata) / "Programs" / "AutoHotkey" / "AutoHotkey64.exe",
                Path(local_appdata) / "Programs" / "AutoHotkey" / "UX" / "AutoHotkeyUX.exe",
            ])
        for c in candidates:
            if c.exists():
                return c
        ahk = os.environ.get("AUTOHOTKEY_PATH", "")
        if ahk and Path(ahk).exists():
            return Path(ahk)
        return None


class DesktopToolWrapper:
    def __init__(self, config_path=None):
        if config_path is None:
            config_path = DEFAULT_CONFIG_PATH
        if isinstance(config_path, (str, Path)):
            with open(config_path, "r") as f:
                self.config = yaml.safe_load(f)
        else:
            self.config = config_path

        self._core = None
        self.bridge = DesktopBridge()
        desktop_cfg = self.config.get("desktop", {})

        self._safe_roots = [Path(r).resolve() for r in desktop_cfg.get("safe_file_roots", [])]
        self._app_allowlist = desktop_cfg.get("app_allowlist", [])
        self._hotkey_allowlist = desktop_cfg.get("hotkey_allowlist", [])
        self._workflow_allowlist = desktop_cfg.get("workflow_allowlist", [])
        self._workflow_requires_confirmation = desktop_cfg.get("workflow_requires_confirmation", True)
        self._confirmation_timeout = desktop_cfg.get("confirmation_timeout", 15)

        LOG_DIR.mkdir(parents=True, exist_ok=True)
        self._log_path = LOG_DIR / "desktop_actions.jsonl"

        logger.info(f"DesktopToolWrapper initialized: {len(self._app_allowlist)} apps allowlisted")

    def set_core(self, core):
        self._core = core

    def run_command(self, text, confirmed=False, stop_event=None, data_override=None):
        intent = None
        if data_override:
            intent = self._intent_from_tool_data(text, data_override)
            
        if intent is None:
            intent = parse_desktop_app_intent(text)
            
        if intent is None:
            return _make_result(
                ok=False, user_message="I couldn't understand that desktop command.",
            )

        if data_override:
            intent.data.update(data_override)

        app = intent.app
        action = intent.action
        data = intent.data

        if app == "spotify":
            return self._route_spotify(text, data, confirmed)

        if app == "whatsapp":
            return self._route_whatsapp(text, data, confirmed)

        if app == "filesystem":
            return self._route_filesystem(action, data, confirmed)

        if app in ("system",) and action in ("volume_mute", "volume_unmute", "volume_set", "volume_up", "volume_down"):
            return self._route_volume(action, data)

        if app == "system" and action == "hotkey":
            return self._route_hotkey(data, confirmed)

        if app == "system" and action == "workflow":
            return self._route_workflow(data, confirmed)

        if app == "app" and action == "launch":
            return self._route_app_launch(data)

        if app == "desktop":
            return self._route_desktop(action, data, confirmed)

        return _make_result(
            ok=False, user_message="Unsupported desktop command.",
        )

    def _intent_from_tool_data(self, text, data):
        app = data.get("app", "")
        action = data.get("action", "")

        if app and action:
            return DesktopAppIntent(app, action, dict(data), text)

        if app and app in self._app_allowlist:
            return DesktopAppIntent("app", "launch", dict(data), text)

        if action in ("create_folder", "delete", "open_folder"):
            payload = dict(data)
            if "path" not in payload and "name" in payload:
                payload["path"] = payload["name"]
            return DesktopAppIntent("filesystem", action, payload, text)

        if data.get("workflow"):
            return DesktopAppIntent("system", "workflow", dict(data), text)

        if data.get("key"):
            return DesktopAppIntent("system", "hotkey", dict(data), text)

        if "level" in data:
            return DesktopAppIntent("system", "volume_set", dict(data), text)

        if data.get("query"):
            return DesktopAppIntent("spotify", "play", dict(data), text)

        if data.get("recipient") is not None:
            payload = dict(data)
            payload.setdefault("action", "send")
            return DesktopAppIntent("whatsapp", "send", payload, text)

        if action in _DESKTOP_ACTIONS:
            return DesktopAppIntent("desktop", action, dict(data), text)

        return None

    def run_app_task(self, intent, stop_event=None):
        if isinstance(intent, dict):
            intent = DesktopAppIntent(
                app=intent.get("app", ""),
                action=intent.get("action", ""),
                data=intent.get("data", {}),
            )
        return self.run_command(intent.original_text or str(intent.data), stop_event=stop_event)

    def format_speech_output(self, result):
        if isinstance(result, DesktopResult):
            return result.speech_text or result.user_message
        if isinstance(result, dict):
            return result.get("message", result.get("user_message", ""))
        return str(result)

    def start_background_services(self):
        logger.info("Desktop background services started")
        
        # Start the global transparency hotkey
        ahk_script = """#Requires AutoHotkey v2.0
^!RButton::
{
    hwnd := WinExist("A")
    if !hwnd
        return
    
    currentTransparency := WinGetTransparent(hwnd)
    
    if (currentTransparency = "")
    {
        WinSetTransparent(220, hwnd)
    }
    else
    {
        WinSetTransparent("Off", hwnd)
    }
}
"""
        self.bridge.start_persistent_ahk(ahk_script)

    def stop_background_services(self):
        logger.info("Desktop background services stopped")
        self.bridge.stop_persistent_ahk()

    def _log_action(self, app, action, data, success):
        entry = {
            "timestamp": datetime.now().isoformat(),
            "app": app,
            "action": action,
            "data": data,
            "success": success,
        }
        try:
            with open(self._log_path, "a") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception:
            pass

    def _get_spotify_agent(self):
        if not hasattr(self, "_spotify_agent") or self._spotify_agent is None:
            from .spotify_agent import SpotifyAgent
            client_id = self.config.get("spotify", {}).get("client_id", "")
            client_secret = self.config.get("spotify", {}).get("client_secret", "")
            refresh_token = self.config.get("spotify", {}).get("refresh_token", "")

            self._spotify_agent = SpotifyAgent(
                client_id=client_id or os.getenv("SPOTIFY_CLIENT_ID"),
                client_secret=client_secret or os.getenv("SPOTIFY_CLIENT_SECRET"),
                refresh_token=refresh_token or os.getenv("SPOTIFY_REFRESH_TOKEN"),
            )
        return self._spotify_agent

    def _route_spotify(self, text, data, confirmed):
        agent = self._get_spotify_agent()

        if agent.available:
            result = agent.run_command(text, confirmed=confirmed, data_override=data)
            self._log_action("spotify", result.get("action", "unknown"), data, result.get("success", False))
            
            if not result.get("success"):
                if result.get("needs_launch"):
                    self.bridge.launch_app("spotify")
                    import time
                    time.sleep(8)
                    retry_result = agent.run_command(text, confirmed=confirmed, data_override=data)
                    self._log_action("spotify", retry_result.get("action", "unknown"), data, retry_result.get("success", False))
                    if retry_result.get("success"):
                        return _make_result(ok=True, action=retry_result.get("action", ""), app="spotify", user_message="I've opened Spotify and started your music.")
                    else:
                        return _make_result(ok=True, action="launch", app="spotify", user_message="I opened Spotify, but couldn't start the music. You might need to press play manually once.")
                return _make_result(ok=False, user_message=result.get("message", "Spotify command failed."))
                
            return _make_result(
                ok=True, action=result.get("action", ""), app="spotify",
                user_message=result.get("message", "Done."),
            )

        self.bridge.launch_app("spotify")
        return _make_result(
            ok=True, action="launch", app="spotify",
            user_message="Opening Spotify. Web API not configured for full control.",
        )

    def _route_whatsapp(self, text, data, confirmed):
        action = data.get("action", "send")
        recipient = data.get("recipient", "")
        message = data.get("message", "")

        if action == "open":
            if self._core and hasattr(self._core, "whatsapp"):
                if self._core.whatsapp.browser_show():
                    self._log_action("whatsapp", "open", data, True)
                    return _make_result(
                        ok=True, action="open", app="whatsapp",
                        user_message="Opening WhatsApp.",
                    )
            webbrowser.open("https://web.whatsapp.com")
            self._log_action("whatsapp", "open", data, True)
            return _make_result(
                ok=True, action="open", app="whatsapp",
                user_message="Opening WhatsApp Web in your browser.",
            )

        if action == "open_notification":
            if self._core and hasattr(self._core, "whatsapp") and self._core.whatsapp.is_initialized:
                wa = self._core.whatsapp
                if wa.context.last_notification is not None:
                    wa.open_browser_to_notification()
                    name = wa.context.active_chat_name or "Unknown"
                    self._log_action("whatsapp", "open_notification", data, True)
                    return _make_result(
                        ok=True, action="open_notification", app="whatsapp",
                        user_message=f"Opening {name}'s chat.",
                    )
                else:
                    msg = "I'm not sure which message you mean. You have no recent notifications."
                    self._log_action("whatsapp", "open_notification", data, False)
                    return _make_result(
                        ok=False, action="open_notification", app="whatsapp",
                        user_message=msg,
                    )
            self._log_action("whatsapp", "open_notification", data, False)
            return _make_result(
                ok=False, action="open_notification", app="whatsapp",
                user_message="WhatsApp is not connected.",
            )

        if action == "open_chat":
            recipient = data.get("recipient", "")
            if not recipient:
                return _make_result(
                    ok=False, action="open_chat", app="whatsapp",
                    user_message="Which chat would you like to open?",
                )
            if self._core and hasattr(self._core, "whatsapp") and self._core.whatsapp.is_initialized:
                wa = self._core.whatsapp
                result = wa.navigate_to_contact(recipient)
                if result:
                    name = wa.context.active_chat_name or recipient
                    self._log_action("whatsapp", "open_chat", {"recipient": recipient}, True)
                    return _make_result(
                        ok=True, action="open_chat", app="whatsapp",
                        user_message=f"Opening {name}'s chat.",
                    )
                else:
                    msg = f"Could not find a contact named {recipient}."
                    self._log_action("whatsapp", "open_chat", {"recipient": recipient}, False)
                    return _make_result(
                        ok=False, action="open_chat", app="whatsapp",
                        user_message=msg,
                    )
            self._log_action("whatsapp", "open_chat", {"recipient": recipient}, False)
            return _make_result(
                ok=False, action="open_chat", app="whatsapp",
                user_message="WhatsApp is not connected.",
            )

        if action in ("close", "hide"):
            if self._core and hasattr(self._core, "whatsapp") and self._core.whatsapp.is_initialized:
                self._core.whatsapp.browser_hide()
                self._log_action("whatsapp", "close", data, True)
                return _make_result(
                    ok=True, action="close", app="whatsapp",
                    user_message="Hiding WhatsApp.",
                )
            self._log_action("whatsapp", "close", data, False)
            return _make_result(
                ok=False, action="close", app="whatsapp",
                user_message="WhatsApp is not open.",
            )

        if action == "check":
            if self._core and hasattr(self._core, "whatsapp") and self._core.whatsapp.is_initialized:
                silent = data.get("silent", False)
                res_msg = self._core.whatsapp.check_unread_messages(silent=silent)
                self._log_action("whatsapp", "check", data, True)
                return _make_result(
                    ok=True, action="check", app="whatsapp",
                    user_message=res_msg,
                )
            self._log_action("whatsapp", "check", data, False)
            return _make_result(
                ok=False, action="check", app="whatsapp",
                user_message="WhatsApp is not connected.",
            )

        if not recipient:
            return _make_result(
                ok=False, action="send", app="whatsapp",
                user_message="I couldn't find a contact to send to.",
            )

        if not message:
            return _make_result(
                ok=True, action="whatsapp_send", app="whatsapp",
                data={"recipient": recipient, "message": ""},
                requires_input=True,
                input_prompt="What message would you like to send?",
                user_message="What should I send?",
            )

        if not confirmed:
            confirm_msg = f"Send '{message[:80]}' to {recipient}?"
            return _make_result(
                ok=True, action="whatsapp_send", app="whatsapp",
                data={"recipient": recipient, "message": message},
                requires_confirmation=True,
                confirmation_prompt=confirm_msg,
                user_message=confirm_msg,
                target=recipient,
            )

        if self._core and hasattr(self._core, "whatsapp") and self._core.whatsapp.is_initialized:
            wa = self._core.whatsapp
            result = wa.send_message_to_contact(recipient, message)
            if result.get("status") == "sent":
                target_name = result.get("contact_name", recipient)
                res = _make_result(
                    ok=True, action="send", app="whatsapp",
                    data={"recipient": recipient, "message": message},
                    user_message=f"Message sent to {recipient}.",
                    target=recipient,
                )
                self._log_action("whatsapp", "send", {"recipient": recipient, "message": message[:60]}, True)
                return res
            else:
                resolve_status = result.get("status", "unknown")
                return _make_result(
                    ok=False, action="send", app="whatsapp",
                    user_message=f"Could not send message: {resolve_status}.",
                )

        self._log_action("whatsapp", "send", {"recipient": recipient, "message": message[:60]}, False)
        return _make_result(
            ok=False, action="send", app="whatsapp",
            user_message="WhatsApp agent is not initialized. Please make sure WhatsApp is connected.",
        )

    def _route_filesystem(self, action, data, confirmed):
        from .filesystem_agent import FilesystemAgent
        agent = FilesystemAgent(safe_roots=[str(r) for r in self._safe_roots])

        if action in ("delete",):
            if not confirmed:
                return _make_result(
                    ok=True, action=action, app="filesystem",
                    data=data, requires_confirmation=True,
                    confirmation_prompt=f"Delete {data.get('path', data.get('name', ''))}?",
                    user_message=f"Are you sure you want to delete {data.get('path', data.get('name', ''))}?",
                )

        path = data.get("path", data.get("name", ""))
        if action == "create_folder":
            result = agent.create_folder(path)
        elif action == "delete":
            result = agent.delete(path)
        elif action == "open_folder":
            result = agent.list_directory(path)
        else:
            return _make_result(ok=False, user_message="Unknown file operation.")

        self._log_action("filesystem", action, data, result.ok)
        return _make_result(
            ok=result.ok,
            action=action,
            app="filesystem",
            user_message=result.message or result.error,
        )

    def _route_volume(self, action, data):
        if action == "volume_mute":
            self.bridge.send_hotkey("mute")
            return _make_result(ok=True, action="volume_mute", app="system", user_message="Muted.")
        if action == "volume_unmute":
            self.bridge.send_hotkey("unmute")
            return _make_result(ok=True, action="volume_unmute", app="system", user_message="Unmuted.")
        if action == "volume_set":
            level = data.get("level", 50)
            self.bridge.set_volume(level)
            return _make_result(ok=True, action="volume_set", app="system", data={"level": level}, user_message=f"Volume set to {level} percent.")
        if action == "volume_up":
            self.bridge.send_hotkey("volume_up")
            return _make_result(ok=True, action="volume_up", app="system", user_message="Volume up.")
        if action == "volume_down":
            self.bridge.send_hotkey("volume_down")
            return _make_result(ok=True, action="volume_down", app="system", user_message="Volume down.")

    def _route_hotkey(self, data, confirmed):
        key = data.get("key", "")
        if key not in self._hotkey_allowlist:
            return _make_result(ok=False, user_message=f"'{key}' is not in the allowed hotkeys list.")

        if key in ("paste", "enter") and not confirmed:
            return _make_result(
                ok=True, action="hotkey", app="system",
                data=data, requires_confirmation=True,
                confirmation_prompt=f"Press {key}?",
                user_message=f"Press {key}?",
            )

        self.bridge.send_hotkey(key)
        self._log_action("system", f"hotkey:{key}", data, True)
        return _make_result(ok=True, action="hotkey", app="system", user_message=f"Pressed {key}.")

    def _route_workflow(self, data, confirmed):
        workflow = data.get("workflow", "")

        if not confirmed and self._workflow_requires_confirmation:
            return _make_result(
                ok=True, action="workflow", app="system",
                data=data, requires_confirmation=True,
                confirmation_prompt=f"Run workflow '{workflow}'?",
                user_message=f"Run the {workflow} workflow?",
            )

        if workflow == "quick note":
            self.bridge.launch_app("notepad")
            return _make_result(ok=True, action="workflow", app="system", user_message="Opened Notepad for a quick note.")
        if workflow == "open browser":
            self.bridge.launch_app("chrome")
            return _make_result(ok=True, action="workflow", app="system", user_message="Opening browser.")

        return _make_result(ok=False, user_message=f"Workflow '{workflow}' not found.")

    def _route_app_launch(self, data):
        app_name = data.get("app", "")
        if app_name not in self._app_allowlist:
            return _make_result(ok=False, user_message=f"'{app_name}' is not in the allowed apps list.")

        success = self.bridge.launch_app(app_name)
        self._log_action("app", f"launch:{app_name}", data, success)
        if success:
            return _make_result(ok=True, action="launch", app="app", target=app_name, user_message=f"Opening {app_name}.")
        return _make_result(ok=False, user_message=f"Could not open {app_name}.")

    def _route_desktop(self, action, data, confirmed):
        from .desktop_automation import DesktopAutomationAgent
        agent = DesktopAutomationAgent()

        action_map = {
            "focus": lambda: agent.focus_window(target),
            "minimize": lambda: agent.minimize_window(target),
            "maximize": lambda: agent.maximize_window(target),
            "restore": lambda: agent.restore_window(target),
            "close": lambda: agent.close_window(target, force=force),
            "move": lambda: agent.move_window(target, display=data.get("display"), position=data.get("position"), size=data.get("size")),
            "tile": lambda: agent.tile_windows(app_list, layout=data.get("layout", "side_by_side")),
            "list": lambda: agent.list_windows(),
            "launch": lambda: agent.launch_app(target, args=data.get("args"), elevate=data.get("elevate", False)),
            "kill": lambda: agent.kill_app(target, graceful=not force),
            "running": lambda: agent.app_running(target),
            "stats": lambda: agent.get_system_stats(),
            "active_window": lambda: agent.get_active_window_info(),
            "displays": lambda: agent.get_displays(),
            "set_transparency": lambda: agent.set_transparency(target, alpha=data.get("alpha", 220)),
        }

        target = data.get("target") or data.get("query") or ""
        app_list = data.get("app_list") or data.get("targets") or ([target] if target else [])
        force = data.get("force") or data.get("elevate") or False
        needs_confirmation = action in ("close", "kill", "tile") and not confirmed

        handler = action_map.get(action)
        if handler is None:
            return _make_result(ok=False, user_message=f"Unknown desktop action '{action}'.")

        if needs_confirmation:
            action_verb = {"close": "close", "kill": "force close", "tile": "tile windows of"}.get(action, action)
            msg = f"Are you sure you want to {action_verb} {target or app_list}?"
            return _make_result(
                ok=True, action=action, app="desktop", data=data,
                requires_confirmation=True, confirmation_prompt=msg,
                user_message=msg, confirmation_timeout=self._confirmation_timeout,
            )

        result = handler()
        self._log_action("desktop", action, data, result.get("success", False))
        msg = result.get("message", "Done.")
        return _make_result(
            ok=result.get("success", False),
            action=action, app="desktop",
            user_message=msg,
            speech_text=msg,
        )
