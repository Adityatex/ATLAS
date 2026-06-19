import asyncio
import json
import base64
from typing import Optional, Callable, Any

import aiohttp

from core.logger import logger


class WABridgeClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 8080):
        self.base = f"http://{host}:{port}"
        self.ws_url = f"ws://{host}:{port}"
        self._host = host
        self._port = port
        self._session: Optional[aiohttp.ClientSession] = None
        self._ws: Optional[aiohttp.ClientWebSocketResponse] = None
        self._ws_task: Optional[asyncio.Task] = None
        self._listeners: list[Callable] = []
        self._running = False

    @property
    def connected(self) -> bool:
        return self._ws is not None and not self._ws.closed

    def on_event(self, callback: Callable[[dict], Any]):
        self._listeners.append(callback)

    async def connect(self):
        self._session = aiohttp.ClientSession()
        try:
            self._ws = await self._session.ws_connect(self.ws_url, heartbeat=30.0)
            self._running = True
            self._ws_task = asyncio.create_task(self._ws_loop())
            logger.info(f"WA Bridge WS connected to {self.ws_url}")
        except Exception as e:
            logger.error(f"WA Bridge WS connection failed: {e}")
            self._ws = None
            raise

    async def disconnect(self):
        self._running = False
        if self._ws and not self._ws.closed:
            await self._ws.close()
        if self._session and not self._session.closed:
            await self._session.close()
        if self._ws_task:
            self._ws_task.cancel()
        logger.info("WA Bridge client disconnected")

    async def _ws_loop(self):
        try:
            async for msg in self._ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                    except json.JSONDecodeError:
                        continue
                    for cb in self._listeners:
                        try:
                            if asyncio.iscoroutinefunction(cb):
                                asyncio.create_task(cb(data))
                            else:
                                cb(data)
                        except Exception as e:
                            logger.error(f"WA Bridge WS callback error: {e}")
                elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                    logger.warning(f"WA Bridge WS closed/error: {msg.type}")
                    break
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"WA Bridge WS loop error: {e}")
        finally:
            self._running = False

    async def _request(self, method: str, path: str, **kwargs) -> dict:
        if not self._session or self._session.closed:
            self._session = aiohttp.ClientSession()
        url = f"{self.base}{path}"
        try:
            async with self._session.request(method, url, **kwargs) as r:
                return await r.json()
        except Exception as e:
            logger.error(f"WA Bridge request failed {method} {path}: {e}")
            return {"error": str(e)}

    async def get_status(self) -> dict:
        return await self._request("GET", "/status")

    async def get_qr(self) -> Optional[str]:
        data = await self.get_status()
        return data.get("qr")

    async def get_contacts(self) -> list:
        data = await self._request("GET", "/contacts")
        if isinstance(data, list):
            return data
        logger.error(f"Unexpected contacts response: {data}")
        return []

    async def get_unread_messages(self) -> list:
        data = await self._request("GET", "/unread-messages")
        if isinstance(data, list):
            return data
        logger.error(f"Unexpected unread messages response: {data}")
        return []

    async def send_text(self, chat_id: str, text: str) -> dict:
        return await self._request("POST", "/send-text", json={"chatId": chat_id, "text": text})

    async def send_media(self, chat_id: str, base64_data: str, mimetype: str,
                         filename: str, caption: str = "", ptt: bool = False) -> dict:
        payload = {
            "chatId": chat_id, "base64Data": base64_data,
            "mimetype": mimetype, "filename": filename,
            "caption": caption, "ptt": ptt,
        }
        return await self._request("POST", "/send-media", json=payload)

    async def browser_navigate(self, chat_id: str) -> dict:
        return await self._request("POST", "/browser/navigate", json={"chatId": chat_id})

    async def browser_type(self, text: str) -> dict:
        return await self._request("POST", "/browser/type", json={"text": text})

    async def browser_press_key(self, key: str) -> dict:
        return await self._request("POST", "/browser/press-key", json={"key": key})

    async def get_active_chat(self) -> dict:
        return await self._request("GET", "/browser/active-chat")

    async def get_active_chat_has_text(self) -> bool:
        res = await self._request("GET", "/browser/active-chat-has-text")
        return res.get("hasText", False)

    async def browser_show(self) -> dict:
        return await self._request("POST", "/browser/show")

    async def get_browser_pid(self) -> dict:
        return await self._request("GET", "/browser/pid")
