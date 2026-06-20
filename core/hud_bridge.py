import json
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import yaml

from core.logger import logger


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"


class HudBridge:
    def __init__(self, core, config):
        self._core = core
        if isinstance(config, (str, Path)):
            with open(config, "r") as f:
                self._config = yaml.safe_load(f)
        else:
            self._config = config

        hud_cfg = self._config.get("hud", {})
        self._host = hud_cfg.get("host", "127.0.0.1")
        self._port = int(hud_cfg.get("port", 8765))

        self.on_command = None
        self.on_confirm = None
        self.on_deny = None

        self._conversation = []
        self._result_cards = []
        self._memory_notes = []
        self._recent_events = []
        self._pending_action = None
        self._microphone_state = {"active": False, "level": 12, "device": "Idle", "hot_mic": False}
        self._camera_state = {
            "label": "Camera offline",
            "status": "standby",
            "source": "Phone / webcam bridge",
        }
        self._browser_state = {
            "status": "idle",
            "target": "No active task",
            "result": "",
            "pip": False,
        }
        self._wa_state = {
            "status": "disconnected",
            "active_chat": "",
            "unread": 0,
            "last_message": "",
            "last_contact": "",
            "show_notifications": False,
        }
        self._system_state = {
            "cpu": 0.0,
            "memory": 0.0,
            "latency": 0.0,
            "model": "Initializing...",
        }
        self._last_active = time.time()
        self._server = None
        self._running = False
        self._lock = threading.Lock()

        logger.info(f"HudBridge initialized on {self._host}:{self._port}")

    def start(self):
        if self._running:
            return
        self._running = True
        self._server_thread = threading.Thread(target=self._run_server, daemon=True)
        self._server_thread.start()
        self._metrics_thread = threading.Thread(target=self._poll_metrics, daemon=True)
        self._metrics_thread.start()
        logger.info(f"HUD server started on http://{self._host}:{self._port}")

    def stop(self):
        self._running = False
        if self._server:
            try:
                self._server.shutdown()
            except Exception:
                pass
            self._server = None
        logger.info("HUD server stopped")

    def set_microphone(self, active=False, level=12, device="", hot_mic=False):
        with self._lock:
            self._microphone_state = {
                "active": active,
                "level": min(100, max(0, int(level))),
                "device": device or "Default",
                "hot_mic": hot_mic,
            }

    def set_camera(self, label="", status="", source=""):
        with self._lock:
            if label:
                self._camera_state["label"] = label
            if status:
                self._camera_state["status"] = status
            if source:
                self._camera_state["source"] = source

    def set_browser(self, status="", target="", result="", pip=False):
        with self._lock:
            if status:
                self._browser_state["status"] = status
            if target:
                self._browser_state["target"] = target
            if result:
                self._browser_state["result"] = result
            self._browser_state["pip"] = pip

    def set_wa_state(self, status="", active_chat="", unread=-1, last_message="", last_contact="", qr_code="", show_notifications=None):
        with self._lock:
            if status:
                self._wa_state["status"] = status
            self._wa_state["active_chat"] = active_chat
            if unread >= 0:
                self._wa_state["unread"] = unread
            if last_message:
                self._wa_state["last_message"] = last_message
            if last_contact:
                self._wa_state["last_contact"] = last_contact
            if qr_code:
                self._wa_state["qr_code"] = qr_code
            elif status == "connected" or status == "disconnected":
                self._wa_state["qr_code"] = ""
            if show_notifications is not None:
                self._wa_state["show_notifications"] = show_notifications
                
    def show_qr(self, qr_data):
        self.set_wa_state(status="qr", qr_code=qr_data)

    def hide_qr(self):
        self.set_wa_state(status="connected", qr_code="")

    def set_pending_action(self, command="", category="", title="", preview="", target=""):
        with self._lock:
            self._pending_action = {
                "command": command,
                "category": category,
                "title": title,
                "preview": preview,
                "target": target,
            }

    def clear_pending_action(self):
        with self._lock:
            self._pending_action = None

    def add_conversation(self, role, title, text):
        with self._lock:
            entry = {
                "role": role,
                "title": title,
                "text": text,
                "time": datetime.now().strftime("%I:%M %p"),
            }
            self._conversation.append(entry)
            if len(self._conversation) > 50:
                self._conversation = self._conversation[-50:]

    def add_result_card(self, title="", description="", status="", metadata=None):
        with self._lock:
            card = {
                "title": title,
                "description": description,
                "status": status,
                "metadata": metadata or {},
                "time": datetime.now().strftime("%I:%M %p"),
            }
            self._result_cards.append(card)
            if len(self._result_cards) > 20:
                self._result_cards = self._result_cards[-20:]

    def add_event(self, event_type, description):
        with self._lock:
            self._recent_events.append({
                "type": event_type,
                "description": description,
                "time": datetime.now().strftime("%I:%M %p"),
            })
            if len(self._recent_events) > 20:
                self._recent_events = self._recent_events[-20:]

    def add_memory_note(self, note):
        with self._lock:
            self._memory_notes.append(note)
            if len(self._memory_notes) > 10:
                self._memory_notes = self._memory_notes[-10:]

    def _get_state(self):
        with self._lock:
            try:
                current_time = time.time()
                idle_seconds = current_time - self._last_active
                latency = min(idle_seconds * 1000, 9999)
            except Exception:
                latency = 0

            wa_state = dict(self._wa_state)
            self._wa_state["show_notifications"] = False

            return {
                "connection": {
                    "status": "connected",
                    "transport": "http",
                    "port": self._port,
                },
                "microphone": dict(self._microphone_state),
                "camera": dict(self._camera_state),
                "browser": dict(self._browser_state),
                "system": {
                    "cpu": self._system_state.get("cpu", 0),
                    "memory": self._system_state.get("memory", 0),
                    "latency": round(latency, 1),
                    "model": self._system_state.get("model", "ATLAS"),
                },
                "conversation": list(self._conversation[-20:]),
                "memoryNotes": list(self._memory_notes),
                "resultCards": list(self._result_cards),
                "pendingAction": self._pending_action,
                "recentEvents": list(self._recent_events),
                "persona": self._core.persona.current if hasattr(self._core, "persona") else "butler",
                "emailSession": self._core.get_active_email_session() if hasattr(self._core, "get_active_email_session") else None,
                "whatsapp": wa_state,
            }

    def _run_server(self):
        try:
            from http.server import BaseHTTPRequestHandler, HTTPServer

            class HUDHandler(BaseHTTPRequestHandler):
                bridge = None

                def log_message(self, format, *args):
                    logger.debug(f"HUD HTTP: {format % args}")

                def _send_json(self, data, status=200):
                    body = json.dumps(data).encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    self.wfile.write(body)

                def _read_body(self):
                    length = int(self.headers.get("Content-Length", 0))
                    if length > 0:
                        return json.loads(self.rfile.read(length))
                    return {}

                def do_GET(self):
                    parsed = urlparse(self.path)
                    if parsed.path == "/api/state":
                        self._send_json(self.bridge._get_state())
                    elif parsed.path == "/api/health":
                        self._send_json({"status": "ok"})
                    else:
                        self._send_json({"error": "Not found"}, 404)

                def do_POST(self):
                    parsed = urlparse(self.path)
                    try:
                        body = self._read_body()
                    except (json.JSONDecodeError, ValueError):
                        self._send_json({"error": "Invalid JSON"}, 400)
                        return

                    if parsed.path == "/api/command":
                        command = body.get("command", "")
                        if command and self.bridge.on_command:
                            self.bridge._last_active = time.time()
                            threading.Thread(
                                target=self.bridge.on_command, args=(command,), daemon=True
                            ).start()
                        self._send_json(self.bridge._get_state())

                    elif parsed.path == "/api/confirm":
                        if self.bridge.on_confirm:
                            self.bridge._last_active = time.time()
                            threading.Thread(
                                target=self.bridge.on_confirm, daemon=True
                            ).start()
                        self._send_json(self.bridge._get_state())

                    elif parsed.path == "/api/deny":
                        if self.bridge.on_deny:
                            self.bridge._last_active = time.time()
                            threading.Thread(
                                target=self.bridge.on_deny, daemon=True
                            ).start()
                        self._send_json(self.bridge._get_state())

                    elif parsed.path == "/api/email-session/update":
                        if hasattr(self.bridge._core, "update_active_email_session"):
                            self.bridge._core.update_active_email_session(body)
                        self._send_json(self.bridge._get_state())

                    elif parsed.path == "/api/email-session/action":
                        action = body.get("action", "")
                        instruction = body.get("instruction", "")
                        if hasattr(self.bridge._core, "commit_active_email_session_action"):
                            self.bridge._core.commit_active_email_session_action(action, instruction)
                        self._send_json(self.bridge._get_state())

                    elif parsed.path == "/api/whatsapp/reply":
                        chat_id = body.get("chatId")
                        text = body.get("text")
                        
                        if hasattr(self.bridge._core, "whatsapp") and self.bridge._core.whatsapp.is_initialized:
                            def send_wa_msg():
                                try:
                                    if chat_id and ("@c.us" in chat_id or "@g.us" in chat_id):
                                        self.bridge._core.whatsapp.send_to_chat(chat_id, text)
                                    else:
                                        self.bridge._core.whatsapp.send_message_to_contact(chat_id, text)
                                except Exception as ex:
                                    logger.error(f"Error sending WhatsApp reply via HTTP API: {ex}")
                            threading.Thread(target=send_wa_msg, daemon=True).start()
                            self.bridge.add_event("whatsapp", f"Sending reply to {chat_id}")
                            
                        self._send_json(self.bridge._get_state())

                    else:
                        self._send_json({"error": "Not found"}, 404)

                def do_OPTIONS(self):
                    self.send_response(204)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                    self.send_header("Access-Control-Allow-Headers", "Content-Type")
                    self.end_headers()

            HUDHandler.bridge = self
            self._server = HTTPServer((self._host, self._port), HUDHandler)
            self._server.serve_forever()

        except OSError as e:
            logger.error(f"HUD server failed to bind {self._host}:{self._port}: {e}")
        except Exception as e:
            logger.error(f"HUD server error: {e}")

    def _poll_metrics(self):
        while self._running:
            try:
                import psutil
                cpu = psutil.cpu_percent(interval=None)
                memory = psutil.virtual_memory().percent
                with self._lock:
                    self._system_state["cpu"] = round(cpu, 1)
                    self._system_state["memory"] = round(memory, 1)
                    if self._core and hasattr(self._core, "brain"):
                        if self._core.brain.cloud_client.available:
                            self._system_state["model"] = self._core.brain.cloud_client.model
                        elif self._core.brain.local_client.available:
                            self._system_state["model"] = self._core.brain.local_client.model
            except ImportError:
                pass
            except Exception as e:
                logger.debug(f"Metrics poll error: {e}")
            time.sleep(2.0)
