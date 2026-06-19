import re
from typing import Optional

from core.logger import logger
from modules.whatsapp.state import WAState


CONFIRM_WORDS = {
    "yes", "yeah", "yep", "confirm", "send it", "proceed",
    "go ahead", "do it", "okay", "ok", "sure", "absolutely",
    "send", "send now",
}

CANCEL_WORDS = {
    "no", "nope", "cancel", "stop", "don't", "do not",
    "never mind", "forget it", "dismiss", "ignore", "don't send",
}


class ConfirmationManager:
    def __init__(self, agent):
        self._agent = agent

    def is_confirm(self, text: str) -> bool:
        lower = text.lower().strip()
        if lower in CONFIRM_WORDS:
            return True
        for word in CONFIRM_WORDS:
            if lower == word or lower.startswith(word + " ") or lower.endswith(" " + word):
                return True
        return False

    def is_cancel(self, text: str) -> bool:
        lower = text.lower().strip()
        if lower in CANCEL_WORDS:
            return True
        for word in CANCEL_WORDS:
            if lower == word or lower.startswith(word + " ") or lower.endswith(" " + word):
                return True
        return False

    def handle_voice_confirm(self) -> bool:
        """Handle a voice confirmation. Returns True if action was taken."""
        state = self._agent.context.state

        if state == WAState.MESSAGE_PREPARED:
            self._agent.cancel_draft_timeout_timer()
            return self._agent.confirm_browser_send()

        elif state == WAState.HUD_PENDING_CONFIRM:
            return self._agent._orchestrator.confirm_hud_send()

        return False

    def handle_voice_cancel(self) -> bool:
        """Handle a voice cancellation. Returns True if action was taken."""
        state = self._agent.context.state

        if state == WAState.MESSAGE_PREPARED:
            self._agent.cancel_draft_timeout_timer()
            # Clear browser composition box!
            try:
                self._agent._sync(self._agent.bridge.browser_type(""), timeout=5.0)
            except Exception:
                pass
            self._agent.cancel_prepared_message()
            if self._agent.speaker:
                self._agent.speaker.speak("Cancelled.")
            return True

        elif state == WAState.HUD_PENDING_CONFIRM:
            self._agent.context.state = WAState.IDLE
            self._agent.context.pending_message = None
            if self._agent.speaker:
                self._agent.speaker.speak("Cancelled.")
            return True

        return False

    def check_ws_confirmation(self, msg: dict) -> bool:
        """Called from the WS event handler when message_create fires.
        Detects physical click-send in the browser."""
        if not msg.get("fromMe"):
            return False
        if self._agent.context.state != WAState.MESSAGE_PREPARED:
            return False
        pending = self._agent.context.pending_message
        if not pending or pending.get("mode") != "browser":
            return False
        if msg.get("from") != pending.get("chat_id"):
            return False

        logger.info("WS detected manual send (physical click)")
        self._agent.cancel_draft_timeout_timer()
        self._agent.context.state = WAState.IDLE
        self._agent.context.pending_message = None
        
        # Clear core active context!
        if self._agent.core:
            self._agent.core.active_context = None
            self._agent.core.pending_input_task = None
            
        # Update HUD: "Sent."
        if self._agent.hud:
            self._agent.hud.clear_pending_action()
            self._agent.hud.add_event("whatsapp", "Sent.")
        self._agent._update_hud_state()
        return True
