from enum import Enum, auto
from dataclasses import dataclass, field
from typing import Optional


class WAState(Enum):
    IDLE = auto()
    NOTIFICATION_PENDING = auto()
    BROWSER_VISIBLE = auto()
    MESSAGE_PREPARED = auto()
    HUD_REPLY_COMPOSING = auto()
    HUD_PENDING_CONFIRM = auto()
    QR_DISPLAYED = auto()


@dataclass
class WAContext:
    state: WAState = WAState.IDLE
    last_notification: Optional[dict] = None
    active_chat_id: Optional[str] = None
    active_chat_name: Optional[str] = None
    pending_message: Optional[dict] = None
    last_stt_text: str = ""
