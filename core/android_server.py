import json
import socket
import threading
import time
from datetime import datetime
from pathlib import Path

import yaml

from core.logger import logger


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"

_event_callback = None
_server_instance = None


def set_event_callback(callback):
    global _event_callback
    _event_callback = callback
    logger.debug("Android event callback registered")


def start_android_server(config_path=None):
    global _server_instance

    if config_path is None:
        config_path = DEFAULT_CONFIG_PATH
    if isinstance(config_path, (str, Path)):
        with open(config_path, "r") as f:
            config = yaml.safe_load(f)
    else:
        config = config_path

    android_cfg = config.get("android", {})
    host = android_cfg.get("host", "0.0.0.0")
    port = int(android_cfg.get("port", 9090))

    _server_instance = AndroidServer(host, port)
    _server_instance.start()
    return _server_instance


def stop_android_server():
    global _server_instance
    if _server_instance:
        _server_instance.stop()
        _server_instance = None


def send_to_device(message_type, payload=None):
    global _server_instance
    if _server_instance:
        return _server_instance.send({"type": message_type, "payload": payload or {}})
    return False


class AndroidClient:
    def __init__(self, conn, addr):
        self.conn = conn
        self.addr = addr
        self._buffer = ""
        self._connected = True

    def send(self, data):
        if not self._connected:
            return False
        try:
            message = json.dumps(data) + "\n"
            self.conn.sendall(message.encode("utf-8"))
            return True
        except (BrokenPipeError, ConnectionResetError, OSError):
            self._connected = False
            return False

    def recv(self):
        if not self._connected:
            return None
        try:
            data = self.conn.recv(4096)
            if not data:
                self._connected = False
                return None
            self._buffer += data.decode("utf-8", errors="replace")
            messages = []
            while "\n" in self._buffer:
                line, self._buffer = self._buffer.split("\n", 1)
                line = line.strip()
                if line:
                    try:
                        messages.append(json.loads(line))
                    except json.JSONDecodeError:
                        logger.debug(f"Invalid JSON from {self.addr}: {line[:100]}")
            return messages
        except (BlockingIOError, socket.timeout):
            return None
        except (ConnectionResetError, BrokenPipeError, OSError) as e:
            logger.debug(f"Client {self.addr} disconnected: {e}")
            self._connected = False
            return None

    def close(self):
        self._connected = False
        try:
            self.conn.close()
        except Exception:
            pass

    @property
    def is_connected(self):
        return self._connected


class AndroidServer:
    def __init__(self, host="0.0.0.0", port=9090):
        self.host = host
        self.port = port
        self._running = False
        self._server_socket = None
        self._clients = []
        self._lock = threading.Lock()

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        logger.info(f"Android server listening on {self.host}:{self.port}")

    def stop(self):
        self._running = False
        with self._lock:
            for client in self._clients:
                client.close()
            self._clients.clear()
        if self._server_socket:
            try:
                self._server_socket.close()
            except Exception:
                pass
            self._server_socket = None
        logger.info("Android server stopped")

    def send(self, data):
        delivered = 0
        with self._lock:
            for client in self._clients[:]:
                if client.send(data):
                    delivered += 1
                else:
                    self._clients.remove(client)
        return delivered > 0

    @property
    def client_count(self):
        with self._lock:
            return len(self._clients)

    def _accept_loop(self):
        self._server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_socket.settimeout(1.0)
        try:
            self._server_socket.bind((self.host, self.port))
            self._server_socket.listen(5)
        except OSError as e:
            logger.error(f"Android server bind failed: {e}")
            self._running = False
            return

        while self._running:
            try:
                conn, addr = self._server_socket.accept()
                conn.settimeout(0.5)
                client = AndroidClient(conn, addr)
                with self._lock:
                    self._clients.append(client)
                logger.info(f"Android client connected: {addr}")
                threading.Thread(
                    target=self._handle_client,
                    args=(client,),
                    daemon=True,
                ).start()
            except socket.timeout:
                continue
            except OSError:
                break
            except Exception as e:
                logger.error(f"Accept error: {e}")

    def _handle_client(self, client):
        while self._running and client.is_connected:
            try:
                messages = client.recv()
                if messages is None:
                    break
                if messages:
                    for msg in messages:
                        self._process_message(msg, client)
            except Exception as e:
                logger.error(f"Client handler error: {e}")
                break

        client.close()
        with self._lock:
            if client in self._clients:
                self._clients.remove(client)
        logger.info(f"Android client disconnected: {client.addr}")

    def _process_message(self, msg, client):
        msg_type = msg.get("type", "")
        payload = msg.get("payload", {})
        logger.debug(f"Android msg: {msg_type}")

        if msg_type == "ping":
            client.send({"type": "pong"})
            return

        if msg_type == "auth":
            client.send({
                "type": "auth_response",
                "payload": {"status": "ok", "server": "ATLAS", "version": "1.0"},
            })
            return

        if _event_callback:
            try:
                _event_callback(msg_type, payload)
            except Exception as e:
                logger.error(f"Event callback error: {e}")

        if msg_type in ("notification", "sms", "call"):
            logger.info(f"Android {msg_type}: {payload.get('title', '')} - {payload.get('text', '')[:60]}")
