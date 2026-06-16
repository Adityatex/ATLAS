import time
from collections import OrderedDict
from typing import Optional

from core.logger import logger


class NotificationManager:
    def __init__(self, agent):
        self._agent = agent
        self._queue: list[dict] = []
        self._seen_ids: set[str] = set()
        self._max_queue = 20
        self._last_tts_time: float = 0
        self._tts_cooldown = 3.0
        self._batched_names: list[str] = []
        self._last_batch_time: float = 0
        self._batch_window = 2.0

    @property
    def pending_count(self) -> int:
        return len(self._queue)

    @property
    def latest(self) -> Optional[dict]:
        return self._queue[-1] if self._queue else None

    def all(self) -> list[dict]:
        return list(self._queue)

    def pop_all(self) -> list[dict]:
        items = list(self._queue)
        self._queue.clear()
        self._batched_names.clear()
        return items

    def dismiss(self, chat_id: str) -> bool:
        before = len(self._queue)
        self._queue = [n for n in self._queue if n.get("chat_id") != chat_id]
        return len(self._queue) < before

    def handle_incoming(self, msg: dict):
        msg_id = msg.get("id")
        if not msg_id or msg_id in self._seen_ids:
            return
        self._seen_ids.add(msg_id)
        if len(self._seen_ids) > 500:
            self._seen_ids = set(list(self._seen_ids)[-250:])

        contact_name = self._resolve_contact_name(msg)
        notification = {
            "chat_id": msg.get("from"),
            "contact_name": contact_name,
            "msg_id": msg_id,
            "body": msg.get("body", ""),
            "timestamp": msg.get("timestamp", time.time()),
            "has_media": msg.get("hasMedia"),
            "is_group": msg.get("isGroup", False),
            "received_at": time.time(),
        }
        self._queue.append(notification)
        if len(self._queue) > self._max_queue:
            self._queue.pop(0)

        self._agent.context.last_notification = notification
        if self._agent.context.state is None or self._agent.context.state.value < 2:
            from modules.whatsapp.state import WAState
            self._agent.context.state = WAState.NOTIFICATION_PENDING

        if self._agent.hud:
            self._agent.hud.add_event(
                "whatsapp",
                f"New message from {contact_name}",
            )

        self._schedule_tts(contact_name)
        logger.info(f"WA notif queued: from={contact_name} body={msg.get('body', '')[:60]}")

    def _resolve_contact_name(self, msg: dict) -> str:
        if msg.get("contactName"):
            return msg["contactName"]
            
        from_number = msg.get("from", "").replace("@c.us", "").replace("@g.us", "").replace("@lid", "")
        name_fields = ["name", "pushname", "shortName", "number"]
        if self._agent.get_cached_contacts():
            for c in self._agent.get_cached_contacts():
                if c.get("id") == msg.get("from"):
                    for f in name_fields:
                        val = c.get(f)
                        if val:
                            return val
        return msg.get("author") or from_number or "Unknown"

    def _schedule_tts(self, contact_name: str):
        now = time.time()
        if now - self._last_tts_time < self._tts_cooldown:
            return

        self._batched_names.append(contact_name)
        self._last_batch_time = now

        if len(self._batched_names) == 1:
            text = f"You have a new message from {contact_name}."
        else:
            unique = list(OrderedDict.fromkeys(self._batched_names))
            if len(unique) == 1:
                text = f"New messages from {unique[0]}."
            elif len(unique) <= 3:
                text = f"New messages from {' and '.join(unique)}."
            else:
                text = f"You have new messages from {unique[0]} and {len(unique) - 1} others."

        self._last_tts_time = now
        if self._agent.speaker:
            self._agent.speaker.speak(text)
