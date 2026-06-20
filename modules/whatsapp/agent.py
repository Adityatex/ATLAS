import asyncio
import re
import subprocess
import threading
import time
from concurrent.futures import TimeoutError
from pathlib import Path
from typing import Optional, Callable, Any

import aiohttp

from core.logger import logger
from modules.whatsapp.state import WAState, WAContext
from modules.whatsapp.bridge_client import WABridgeClient
from modules.whatsapp.contact_resolver import ContactResolver
from modules.whatsapp.notification_manager import NotificationManager
from modules.whatsapp.reply_orchestrator import ReplyOrchestrator
from modules.whatsapp.confirmation import ConfirmationManager
from modules.whatsapp.composer import Composer
from modules.whatsapp.audio_recorder import AudioRecorder


ROOT = Path(__file__).resolve().parents[2]
BRIDGE_DIR = ROOT / "services" / "wa-bridge"
BRIDGE_SCRIPT = BRIDGE_DIR / "index.js"
_BRIDGE_READY_TIMEOUT = 45.0


class WhatsAppAgent:
    def __init__(self, config: dict, hud=None, brain=None, speaker=None):
        wa_cfg = config.get("wa_bridge", {})
        self._host = wa_cfg.get("host", "127.0.0.1")
        self._port = int(wa_cfg.get("port", 8080))
        self._auto_start = wa_cfg.get("auto_start", True)
        self._invisible = wa_cfg.get("invisible_mode", True)

        self.bridge = WABridgeClient(host=self._host, port=self._port)
        self.context = WAContext()
        self._initialized = False

        self.hud = hud
        self.brain = brain
        self.speaker = speaker
        self.core = None

        self._bridge_process: Optional[subprocess.Popen] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_thread: Optional[threading.Thread] = None

        self._draft_timeout_timer: Optional[threading.Timer] = None
        self._user_typed_manually = False

        self._resolver = ContactResolver()
        self._notifier = NotificationManager(self)
        self._orchestrator = ReplyOrchestrator(self)
        self._confirmer = ConfirmationManager(self)
        self._composer = Composer(config)
        self._audio = AudioRecorder()
        self._subclass_installed = False
        self._original_wndproc: Optional[int] = None
        self._subclass_callback = None
        self._subclassed_hwnd: Optional[int] = None
        self._cached_hwnd: Optional[int] = None
        self._contact_cache: list = []
        self._contact_cache_time: float = 0
        self._polling_running = False
        self._polling_thread: Optional[threading.Thread] = None

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    # ── Lifecycle (synchronous, called from main thread) ──

    def start(self):
        if self._loop is not None:
            logger.warning("WhatsApp agent already started")
            return

        if self._auto_start:
            self._start_bridge_process()

        if not self._wait_for_bridge():
            logger.error("WA bridge did not start, WhatsApp agent unavailable")
            return

        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(target=self._run_event_loop, daemon=True, name="wa-agent-loop")
        self._loop_thread.start()

        future = asyncio.run_coroutine_threadsafe(self._async_init(), self._loop)
        try:
            future.result(timeout=60.0)
        except TimeoutError:
            logger.error("WhatsApp agent initialization timed out")
        except Exception as e:
            logger.error(f"WhatsApp agent initialization failed: {e}")

        # Start a background poller to ensure the window is hidden and subclassed as soon as it appears
        threading.Thread(target=self._subclass_poller_loop, daemon=True, name="wa-subclass-poll").start()

        # Start active chat polling
        self.start_active_chat_polling()

    def stop(self):
        self._polling_running = False
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._async_shutdown(), self._loop)
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._loop_thread:
            self._loop_thread.join(timeout=5)
            self._loop_thread = None
        if self._loop and not self._loop.is_closed():
            self._loop.close()
            self._loop = None
        if self._bridge_process:
            try:
                import urllib.request
                req = urllib.request.Request(f"http://{self._host}:{self._port}/shutdown", method="POST")
                urllib.request.urlopen(req, timeout=2)
            except Exception as e:
                logger.debug(f"WA bridge shutdown request failed: {e}")
            
            self._bridge_process.terminate()
            try:
                self._bridge_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._bridge_process.kill()
            self._bridge_process = None
        logger.info("WhatsApp agent stopped")

    def _run_event_loop(self):
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_forever()
        finally:
            self._loop.close()

    async def _async_init(self):
        await self.bridge.connect()
        self.bridge.on_event(self._on_ws_event)
        success = await self.initialize_session()
        if not success:
            logger.warning("WhatsApp session not yet ready, will retry in background")
        return success

    async def _async_shutdown(self):
        await self.bridge.disconnect()
        self._loop.stop()

    # ── Bridge Process Management ──

    def _start_bridge_process(self):
        if self._bridge_process and self._bridge_process.poll() is None:
            return

        import psutil
        try:
            for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
                try:
                    name = proc.info['name']
                    if name and 'node' in name.lower():
                        cmdline = proc.info.get('cmdline', [])
                        if cmdline and any(BRIDGE_SCRIPT.name in arg for arg in cmdline):
                            logger.info(f"Killing dangling WA bridge process (PID {proc.info['pid']})")
                            proc.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    pass
        except Exception as e:
            logger.debug(f"Failed to scan for dangling node processes: {e}")

        try:
            for conn in psutil.net_connections():
                if conn.laddr.port == self._port and conn.status == 'LISTEN':
                    if conn.pid:
                        try:
                            p = psutil.Process(conn.pid)
                            logger.info(f"Port {self._port} still in use by PID {conn.pid} ({p.name()}), killing it.")
                            p.kill()
                        except Exception:
                            pass
        except Exception:
            pass

        logger.info(f"Starting WA bridge: node {BRIDGE_SCRIPT}")
        self._bridge_process = subprocess.Popen(
            ["node", str(BRIDGE_SCRIPT)],
            cwd=str(BRIDGE_DIR),
            env={"WA_BRIDGE_PORT": str(self._port), "WA_INVISIBLE": str(self._invisible).lower(), **__import__("os").environ},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace"
        )
        logger.info(f"WA bridge PID: {self._bridge_process.pid}")
        
        def log_stream(stream, log_fn, prefix):
            try:
                for line in iter(stream.readline, ""):
                    if not line:
                        break
                    log_fn(f"{prefix} {line.strip()}")
            except Exception as ex:
                logger.debug(f"Error reading bridge stream: {ex}")
            finally:
                try:
                    stream.close()
                except Exception:
                    pass
                    
        threading.Thread(target=log_stream, args=(self._bridge_process.stdout, logger.info, "[WA Bridge]"), daemon=True).start()
        threading.Thread(target=log_stream, args=(self._bridge_process.stderr, logger.error, "[WA Bridge ERR]"), daemon=True).start()

    def _wait_for_bridge(self) -> bool:
        start = time.time()
        while time.time() - start < _BRIDGE_READY_TIMEOUT:
            try:
                import urllib.request
                resp = urllib.request.urlopen(f"http://{self._host}:{self._port}/status", timeout=2)
                if resp.status == 200:
                    logger.info("WA bridge is ready")
                    return True
            except Exception:
                pass
            time.sleep(0.5)
        logger.error("WA bridge did not become ready within timeout")
        return False

    # ── Window Management (Win32 subclassing & position) ──

    def _find_whatsapp_hwnd(self) -> Optional[int]:
        import ctypes
        from ctypes import wintypes
        import psutil

        user32 = ctypes.windll.user32

        if self._cached_hwnd is not None and user32.IsWindow(self._cached_hwnd):
            return self._cached_hwnd

        browser_pid = None
        try:
            res = self._sync(self.bridge.get_browser_pid(), timeout=2.0)
            browser_pid = res.get("pid")
        except Exception:
            pass

        target_pids = set()
        if browser_pid is not None:
            target_pids.add(browser_pid)
            try:
                parent = psutil.Process(browser_pid)
                for child in parent.children(recursive=True):
                    target_pids.add(child.pid)
            except Exception:
                pass

        found = []

        def enum_callback(hwnd, lParam):
            w_pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(w_pid))
            pid_val = w_pid.value

            if browser_pid is not None:
                if pid_val in target_pids:
                    c_buf = ctypes.create_unicode_buffer(256)
                    user32.GetClassNameW(hwnd, c_buf, 256)
                    if c_buf.value == "Chrome_WidgetWin_1":
                        found.append(hwnd)
                        return False  # Stop enumerating
            else:
                length = user32.GetWindowTextLengthW(hwnd) + 1
                if length > 1:
                    buf = ctypes.create_unicode_buffer(length)
                    user32.GetWindowTextW(hwnd, buf, length)
                    wt = buf.value.lower()
                    if "whatsapp" in wt:
                        try:
                            proc = psutil.Process(pid_val)
                            if proc.name().lower() in ("chrome.exe", "chromium.exe"):
                                found.append(hwnd)
                                return False  # Stop enumerating
                        except Exception:
                            pass
            return True

        EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows(EnumWindowsProc(enum_callback), 0)
        hwnd = found[0] if found else None
        if hwnd is not None:
            self._cached_hwnd = hwnd
        return hwnd

    def _ensure_window_subclass(self) -> bool:
        if self._subclass_installed:
            return True
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = self._find_whatsapp_hwnd()
        if not hwnd:
            logger.warning("Cannot subclass: WhatsApp HWND not found")
            return False

        if self._subclassed_hwnd and self._subclassed_hwnd != hwnd and self._original_wndproc:
            user32.SetWindowLongPtrW(self._subclassed_hwnd, -4, self._original_wndproc)
            self._original_wndproc = None

        if self._subclassed_hwnd == hwnd:
            self._subclass_installed = True
            return True

        WM_CLOSE = 0x0010
        WM_SYSCOMMAND = 0x0112
        SC_CLOSE = 0xF060
        GWLP_WNDPROC = -4

        WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_int64, wintypes.HWND, ctypes.c_uint,
            ctypes.c_uint64, ctypes.c_int64
        )

        user32.CallWindowProcW.argtypes = [
            ctypes.c_int64, wintypes.HWND, wintypes.UINT,
            wintypes.WPARAM, wintypes.LPARAM
        ]
        user32.CallWindowProcW.restype = ctypes.c_int64
        user32.SetWindowLongPtrW.argtypes = [
            wintypes.HWND, ctypes.c_int, WNDPROC
        ]
        user32.SetWindowLongPtrW.restype = ctypes.c_int64

        @WNDPROC
        def new_wndproc(hWnd, msg, wParam, lParam):
            if msg == WM_CLOSE:
                user32.MoveWindow(hWnd, -3000, 0, 1280, 800, True)
                user32.ShowWindow(hWnd, 0)
                return 0
            if msg == WM_SYSCOMMAND and (wParam & 0xFFF0) == SC_CLOSE:
                user32.MoveWindow(hWnd, -3000, 0, 1280, 800, True)
                user32.ShowWindow(hWnd, 0)
                return 0
            return user32.CallWindowProcW(
                self._original_wndproc, hWnd, msg, wParam, lParam
            )

        old = user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, new_wndproc)
        self._original_wndproc = old
        self._subclass_callback = new_wndproc
        self._subclassed_hwnd = hwnd
        self._subclass_installed = True
        logger.info("Window subclass installed: WM_CLOSE hides instead of closing")
        if self._invisible:
            self._hide_window_immediate(hwnd)
            logger.info("WhatsApp window hidden on launch")
        return True

    def _hide_window_immediate(self, hwnd: int):
        import ctypes
        user32 = ctypes.windll.user32
        user32.MoveWindow(hwnd, -3000, 0, 1280, 800, True)
        user32.ShowWindow(hwnd, 0)

    def _subclass_poller_loop(self):
        # Poll periodically for up to 60 seconds on launch until the window is found and subclassed
        logger.info("WhatsApp window subclass poller started")
        for i in range(60):
            if self._subclass_installed:
                logger.info("Subclass poller: WhatsApp window already subclassed, stopping poller")
                break
            if self._ensure_window_subclass():
                logger.info("Subclass poller: Successfully subclassed and hid WhatsApp window")
                break
            time.sleep(1.0)

    # ── Session Initialization ──

    async def initialize_session(self) -> bool:
        try:
            status = await self.bridge.get_status()
        except Exception as e:
            logger.error(f"Failed to get WA bridge status: {e}")
            return False

        state = status.get("state", "")

        if state == "CONNECTED":
            logger.info("WhatsApp session already connected")
            self.context.state = WAState.IDLE
            self._initialized = True
            import threading
            threading.Timer(5.0, self.refresh_contacts).start()
            threading.Timer(2.0, self._ensure_window_subclass).start()
            self._update_hud_state()
            return True

        elif state == "QR_REQUIRED":
            self.context.state = WAState.QR_DISPLAYED
            qr_data = status.get("qr")
            if qr_data and self.hud and hasattr(self.hud, "show_qr"):
                self.hud.show_qr(qr_data)
            if self.speaker:
                self.speaker.speak("Please scan the QR code on screen to link WhatsApp.")

            while True:
                await asyncio.sleep(3)
                s = await self.bridge.get_status()
                if s.get("state") == "CONNECTED":
                    break

            if self.hud and hasattr(self.hud, "hide_qr"):
                self.hud.hide_qr()
            self.context.state = WAState.IDLE
            self._initialized = True
            import threading
            threading.Timer(5.0, self.refresh_contacts).start()
            threading.Timer(2.0, self._ensure_window_subclass).start()
            logger.info("WhatsApp session established via QR")
            return True

        elif state == "DISCONNECTED":
            logger.error("WhatsApp phone is disconnected")
            if self.speaker:
                self.speaker.speak("WhatsApp is disconnected. Please check your phone.")
            return False

        else:
            logger.info(f"WA bridge state: {state}, waiting for QR or connection")
            return False

    # ── Synchronous Helpers (call from any thread) ──

    def _sync(self, coro, timeout: float = 15.0):
        if self._loop is None or not self._loop.is_running():
            raise RuntimeError("WhatsApp agent event loop is not running")
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result(timeout=timeout)

    # ── Contact Cache & Resolver ──

    def refresh_contacts(self, force: bool = False) -> list:
        now = time.time()
        if not force and self._contact_cache and (now - self._contact_cache_time) < 300:
            return self._contact_cache
        try:
            self._contact_cache = self._sync(self.bridge.get_contacts(), timeout=60.0)
            self._contact_cache_time = now
            self._resolver.rebuild(self._contact_cache)
            logger.info(f"Refreshed {len(self._contact_cache)} contacts")
        except Exception as e:
            logger.error(f"Failed to refresh contacts: {e}")
        return self._contact_cache

    def get_cached_contacts(self) -> list:
        return self._contact_cache

    def resolve_contact(self, query: str) -> dict:
        """Three-layer fuzzy + phonetic contact resolution.

        Returns: {status: 'found'|'disambiguate'|'none', contact: ..., alternatives: [...]}
        """
        if not self._contact_cache:
            self.refresh_contacts()
        return self._resolver.resolve(query)

    # ── Event Handler (runs in event loop thread) ──

    async def _on_ws_event(self, data: dict):
        event_type = data.get("type")
        if event_type == "message_incoming":
            await self._handle_incoming_message(data.get("data", {}))
        elif event_type == "message_create":
            await self._handle_message_create(data.get("data", {}))
        elif event_type == "state":
            await self._handle_state_change(data.get("state"), data.get("reason"))
        elif event_type == "qr":
            await self._handle_qr_event(data.get("data"))
        elif event_type == "user_typing":
            await self._handle_user_typing()

    async def _handle_incoming_message(self, msg: dict):
        self._notifier.handle_incoming(msg)
        self._update_hud_state(show_notifications=True)

    async def _handle_message_create(self, msg: dict):
        self._confirmer.check_ws_confirmation(msg)

    async def _handle_user_typing(self):
        logger.info("WhatsApp agent received user_typing event")
        self._user_typed_manually = True
        if self.context.state == WAState.MESSAGE_PREPARED:
            self.cancel_draft_timeout_timer()
            if self.hud:
                self.hud.clear_pending_action()
            self.cancel_prepared_message()
            if self.speaker:
                self.speaker.speak("You started typing. I'll let you handle this.")
            if self.core:
                self.core.active_context = None
                self.core.pending_input_task = None
            self._update_hud_state()

    def start_draft_timeout_timer(self):
        self.cancel_draft_timeout_timer()
        def on_timeout():
            if self.context.state == WAState.MESSAGE_PREPARED:
                logger.info("Draft timeout expired (30s)")
                try:
                    self._sync(self.bridge.browser_type(""), timeout=5.0)
                except Exception:
                    pass
                self.context.state = WAState.IDLE
                self.context.pending_message = None
                if self.hud:
                    self.hud.clear_pending_action()
                    self.hud.add_event("whatsapp", "Message draft timed out. Cleared.")
                if self.core:
                    self.core.active_context = None
                    self.core.pending_input_task = None
                self._update_hud_state()
                
        self._draft_timeout_timer = threading.Timer(30.0, on_timeout)
        self._draft_timeout_timer.daemon = True
        self._draft_timeout_timer.start()
        logger.info("Started 30s draft timeout timer")

    def cancel_draft_timeout_timer(self):
        if self._draft_timeout_timer:
            self._draft_timeout_timer.cancel()
            self._draft_timeout_timer = None
            logger.info("Cancelled draft timeout timer")

    async def _handle_state_change(self, state: str, reason: Optional[str] = None):
        logger.info(f"WA bridge state changed: {state} reason={reason}")
        if state == "DISCONNECTED":
            self._initialized = False
            self.context.state = WAState.IDLE
            if self.speaker:
                self.speaker.speak("Your phone appears offline. WhatsApp is unavailable.")
        elif state == "CONNECTED" and not self._initialized:
            self._initialized = True
            self.context.state = WAState.IDLE
            import threading
            threading.Timer(10.0, self.refresh_contacts).start()
            threading.Timer(3.0, self._ensure_window_subclass).start()
        self._update_hud_state()

    async def _handle_qr_event(self, qr_data: str):
        if qr_data:
            self.context.state = WAState.QR_DISPLAYED
            if self.hud and hasattr(self.hud, "show_qr"):
                self.hud.show_qr(qr_data)

    # ── Send Actions (thread-safe) ──

    def send_text(self, chat_id: str, text: str) -> dict:
        return self._sync(self.bridge.send_text(chat_id, text))

    def send_media(self, chat_id: str, base64_data: str, mimetype: str,
                   filename: str, caption: str = "", ptt: bool = False) -> dict:
        return self._sync(
            self.bridge.send_media(chat_id, base64_data, mimetype, filename, caption, ptt)
        )

    def send_to_chat(self, chat_id: str, text: str, contact_name: str = "") -> dict:
        """Send text to a known chat_id. Logs and returns the result."""
        logger.info(f"Sending WA message to {contact_name or chat_id}: {text[:60]}")
        result = self.send_text(chat_id, text)
        if result.get("status") == "sent":
            self.hud.add_event("whatsapp", f"Message sent to {contact_name or chat_id}")
            self._update_hud_state()
        return result

    def send_message_to_contact(self, query: str, text: str) -> dict:
        """Resolve a contact name, then send a message to them.

        Returns: send result if found, or resolve dict if ambiguous/missing.
        """
        resolved = self.resolve_contact(query)
        if resolved["status"] != "found":
            logger.warning(f"Contact resolve failed for '{query}': {resolved['status']}")
            return resolved
        contact = resolved["contact"]
        return self.send_to_chat(contact["id"], text, contact_name=contact.get("name", query))

    # ── Browser Actions (thread-safe) ──

    def browser_navigate_to_chat(self, chat_id: str):
        self._sync(self.bridge.browser_navigate(chat_id))

    def browser_type_message(self, text: str) -> bool:
        try:
            res = self._sync(self.bridge.browser_type(text), timeout=30.0)
            if isinstance(res, dict) and not res.get("success", False):
                logger.warning(f"Browser typing failed: {res.get('error')}")
                return False
            return True
        except Exception as e:
            logger.error(f"Browser typing error: {e}")
            return False

    def browser_press_key(self, key: str):
        self._sync(self.bridge.browser_press_key(key))

    def get_active_chat(self) -> Optional[dict]:
        try:
            result = self._sync(self.bridge.get_active_chat())
        except Exception:
            return None
        rtype = result.get("type")
        if rtype == "name":
            return {"id": None, "name": result.get("value")}
        elif rtype == "phone":
            return {"id": f"{result.get('value')}@c.us", "name": result.get("value")}
        return None

    def browser_show(self):
        try:
            self._ensure_window_subclass()

            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32

            hwnd = self._find_whatsapp_hwnd()
            if not hwnd:
                logger.warning("No WhatsApp window found to show")
                return False

            logger.info(f"Showing WhatsApp window (hwnd={hwnd})")

            SWP_SHOWWINDOW = 0x0040
            SWP_NOSIZE = 0x0001
            SWP_NOZORDER = 0x0004
            flags = SWP_SHOWWINDOW | SWP_NOZORDER
            user32.SetWindowPos(hwnd, 0, 0, 0, 1280, 800, flags)
            user32.SetForegroundWindow(hwnd)

            RDW_INVALIDATE = 0x0001
            RDW_UPDATENOW = 0x0100
            RDW_ALLCHILDREN = 0x0080
            user32.RedrawWindow(hwnd, None, None, RDW_INVALIDATE | RDW_UPDATENOW | RDW_ALLCHILDREN)

            self.context.state = WAState.BROWSER_VISIBLE
            logger.info("WhatsApp window shown on-screen")
            return True
        except Exception as e:
            logger.error(f"Failed to show WhatsApp browser: {e}")
            return False

    def browser_hide(self):
        try:
            import ctypes
            user32 = ctypes.windll.user32

            hwnd = self._find_whatsapp_hwnd()
            if not hwnd:
                logger.warning("No WhatsApp window found to hide")
                return False

            logger.info(f"Hiding WhatsApp window (hwnd={hwnd})")
            user32.MoveWindow(hwnd, -3000, 0, 1280, 800, True)
            user32.ShowWindow(hwnd, 0)

            self.context.state = WAState.IDLE
            logger.info("WhatsApp window hidden off-screen")
            return True
        except Exception as e:
            logger.error(f"Failed to hide WhatsApp browser: {e}")
            return False

    # ── Active Chat Polling ──

    def start_active_chat_polling(self):
        if self._polling_running:
            return
        self._polling_running = True
        self._polling_thread = threading.Thread(target=self._polling_loop, daemon=True, name="wa-poll")
        self._polling_thread.start()
        logger.info("Active chat polling started")

    def stop_active_chat_polling(self):
        self._polling_running = False

    def _polling_loop(self):
        while self._polling_running:
            try:
                import ctypes
                from ctypes import wintypes
                user32 = ctypes.windll.user32
                hwnd = self._find_whatsapp_hwnd()
                
                is_active = False
                if hwnd and user32.IsWindow(hwnd):
                    # Check if hidden/offscreen
                    rect = wintypes.RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(rect))
                    is_hidden_offscreen = rect.left < -1000
                    
                    if not user32.IsWindowVisible(hwnd) or is_hidden_offscreen:
                        if self.context.state in (WAState.BROWSER_VISIBLE, WAState.MESSAGE_PREPARED):
                            logger.info("WhatsApp window is hidden/offscreen. Setting state to IDLE.")
                            self.context.state = WAState.IDLE
                            self.cancel_draft_timeout_timer()
                            if self.hud:
                                self.hud.clear_pending_action()
                    else:
                        fg = user32.GetForegroundWindow()
                        if fg == hwnd:
                            is_active = True
                            if self.context.state == WAState.IDLE:
                                logger.info("WhatsApp window detected in foreground. Setting state to BROWSER_VISIBLE.")
                                self.context.state = WAState.BROWSER_VISIBLE
                                
                if is_active or self.context.state in (WAState.BROWSER_VISIBLE, WAState.MESSAGE_PREPARED):
                    self._orchestrator.poll_active_chat()
                time.sleep(2.0)
            except Exception as e:
                logger.debug(f"Active chat poll error: {e}")
                time.sleep(2.0)

    # ── Orchestrator Delegation (thread-safe) ──

    def open_browser_to_notification(self) -> bool:
        return self._orchestrator.open_from_notification()

    def prepare_message_in_active_chat(self, text: str) -> bool:
        return self._orchestrator.prepare_message_for_active_chat(text)

    def navigate_to_contact(self, contact_query: str) -> Optional[str]:
        return self._orchestrator.navigate_to_contact(contact_query)

    def confirm_browser_send(self) -> bool:
        return self._orchestrator.confirm_browser_send()

    def cancel_prepared_message(self):
        self._orchestrator.cancel_prepared_message()

    # ── Confirmation ──

    def handle_confirm(self, text: str) -> bool:
        if self._confirmer.is_confirm(text):
            return self._confirmer.handle_voice_confirm()
        return False

    def handle_cancel(self, text: str) -> bool:
        if self._confirmer.is_cancel(text):
            return self._confirmer.handle_voice_cancel()
        return False

    # ── Composer ──

    def draft_message(self, intent: str, contact: str = "", tone: str = "casual") -> Optional[str]:
        return self._composer.draft_message(intent, contact, tone)

    # ── Audio Recording ──

    def start_voice_note(self):
        self._audio.start()

    def stop_voice_note(self) -> Optional[str]:
        return self._audio.stop()

    # ── Flow D: HUD Reply Mode ──

    def prepare_hud_reply(self, text: str) -> bool:
        notif = self.context.last_notification
        if not notif:
            logger.warning("No notification for HUD reply")
            return False

        chat_id = notif.get("chat_id", "")
        contact_name = notif.get("contact_name", "Unknown")

        self.context.state = WAState.HUD_REPLY_COMPOSING
        self.context.pending_message = {
            "text": text,
            "chat_id": chat_id,
            "contact_name": contact_name,
            "mode": "hud",
            "attachments": [],
            "audio_path": None,
        }

        if self.speaker:
            self.speaker.speak(
                f"Reply ready for {contact_name}. Say send it, or use the attach and audio buttons on the HUD."
            )
        logger.info(f"Flow D: HUD reply prepared for {contact_name}")
        return True

    def confirm_hud_send(self) -> bool:
        pending = self.context.pending_message
        if not pending or pending.get("mode") != "hud":
            return False

        chat_id = pending["chat_id"]
        text = pending.get("text", "")
        audio_path = pending.get("audio_path")
        contact_name = pending.get("contact_name", "Unknown")

        try:
            if audio_path:
                import base64
                with open(audio_path, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode()
                self.send_media(chat_id, b64, "audio/ogg; codecs=opus", "voice.ogg", ptt=True)
                AudioRecorder.cleanup(audio_path)
            elif pending.get("attachments"):
                import base64
                for att in pending["attachments"]:
                    with open(att["path"], "rb") as f:
                        b64 = base64.b64encode(f.read()).decode()
                    self.send_media(chat_id, b64, att["mimetype"], att["filename"], caption=text)
            else:
                self.send_text(chat_id, text)

            self.context.state = WAState.IDLE
            self.context.pending_message = None
            if self.speaker:
                self.speaker.speak(f"Sent to {contact_name}.")
            self._update_hud_state()
            logger.info(f"HUD send confirmed for {contact_name}")
            return True
        except Exception as e:
            logger.error(f"HUD send failed: {e}")
            return False

    # ── Flow E: LLM Compose ──

    def create_and_send_message(self, intent: str, contact_query: str, tone: str = "casual") -> Optional[str]:
        drafted = self.draft_message(intent, contact_query, tone)
        if not drafted:
            if self.speaker:
                self.speaker.speak("I had trouble composing that message.")
            return None

        if self.speaker:
            self.speaker.speak(
                f"I've drafted a message. It says: {drafted[:100]}..."
            )

        resolved = self.resolve_contact(contact_query)
        if resolved["status"] != "found":
            if resolved["status"] == "disambiguate":
                names = [c.get("name", "?") for c in resolved.get("alternatives", [])]
                if self.speaker:
                    self.speaker.speak(
                        f"I found multiple contacts named {contact_query}. "
                        f"Did you mean {' or '.join(names)}?"
                    )
            return drafted

        contact = resolved["contact"]
        target_id = contact["id"]
        target_name = contact.get("name", contact_query)
        phone = target_id.replace("@c.us", "").replace("@g.us", "")

        self.browser_navigate_to_chat(target_id)
        self.browser_type_message(drafted)

        self.context.state = WAState.MESSAGE_PREPARED
        self.context.active_chat_id = target_id
        self.context.active_chat_name = target_name
        self.context.pending_message = {
            "text": drafted,
            "chat_id": target_id,
            "contact_name": target_name,
            "mode": "browser",
        }

        if self.speaker:
            self.speaker.speak(
                f"I've typed the message for {target_name}. Say send it when ready."
            )
        return drafted

    def check_unread_messages(self, silent=False) -> str:
        try:
            bridge_msgs = self._sync(self.bridge.get_unread_messages(), timeout=60.0)
        except Exception as e:
            logger.error(f"Failed to fetch unread messages: {e}")
            bridge_msgs = []

        local_msgs = self._notifier.all()

        cutoff = time.time() - (24 * 3600)
        
        seen_ids = set()
        pending = []
        for msg in bridge_msgs + local_msgs:
            ts = msg.get("timestamp", 0)
            if isinstance(ts, (int, float)) and ts < cutoff:
                continue
            msg_id = msg.get("id")
            if msg_id and msg_id not in seen_ids:
                seen_ids.add(msg_id)
                pending.append(msg)
            elif not msg_id:
                pending.append(msg)

        if not pending:
            self._update_hud_state(show_notifications=True if silent else None, unread_override=0, last_message_override="")
            return "" if silent else "No new messages."

        from collections import OrderedDict
        senders = OrderedDict()
        for msg in pending:
            is_group = msg.get("isGroup", False)
            name = msg.get("contactName", msg.get("contact_name", "Unknown"))
            # For 1:1 chats, try to resolve raw phone numbers to saved names
            if not is_group and re.match(r"^\+?\d{7,15}$", name.replace(" ", "")):
                resolved = self._resolver.resolve_by_number(name)
                if resolved:
                    name = resolved["matched_on"]
            senders[name] = senders.get(name, 0) + 1

        names = list(senders.keys())
        count = len(pending)

        if len(names) == 1:
            sender_str = names[0]
        elif len(names) == 2:
            sender_str = f"{names[0]} and {names[1]}"
        elif len(names) > 2:
            sender_str = f"{', '.join(names[:-1])}, and {names[-1]}"
        else:
            sender_str = ""

        text = f"You have {count} new message{'s' if count > 1 else ''} from {sender_str}."

        last_msg = pending[-1]
        last_body = last_msg.get("body", "")
        last_name = last_msg.get("contactName", last_msg.get("contact_name", ""))

        self._update_hud_state(
            show_notifications=True if silent else None,
            unread_override=count,
            last_message_override=last_body,
            last_contact_override=last_name
        )

        return "" if silent else text

    # ── HUD State Sync ──

    def _get_wa_status(self) -> str:
        if self.context.state == WAState.QR_DISPLAYED:
            return "qr"
        if self._initialized:
            return "connected"
        return "disconnected"

    def _update_hud_state(self, show_notifications=None, unread_override=None, last_message_override=None, last_contact_override=None):
        if not self.hud:
            return
        try:
            unread = self._notifier.pending_count if unread_override is None else unread_override
            
            last_msg = ""
            last_contact = ""
            if last_message_override is not None:
                last_msg = last_message_override
                last_contact = last_contact_override or ""
            else:
                last_msg = self.context.last_notification.get("body", "") if self.context.last_notification else ""
                last_contact = self.context.last_notification.get("contact_name", "") if self.context.last_notification else ""

            self.hud.set_wa_state(
                status=self._get_wa_status(),
                active_chat=self.context.active_chat_name or "",
                unread=unread,
                last_message=last_msg,
                last_contact=last_contact,
                show_notifications=show_notifications
            )
        except Exception as e:
            logger.debug(f"HUD WA state update failed: {e}")
