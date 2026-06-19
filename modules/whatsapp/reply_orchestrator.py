from typing import Optional

from core.logger import logger
from modules.whatsapp.state import WAState


class ReplyOrchestrator:
    def __init__(self, agent):
        self._agent = agent
        self._polling = False
        self._last_active_chat_id: Optional[str] = None

    # ── Flow A: Open browser from notification ──

    def open_from_notification(self) -> bool:
        notif = self._agent.context.last_notification
        if not notif:
            logger.warning("No notification to open from")
            return False

        chat_id = notif.get("chat_id", "")
        contact_name = notif.get("contact_name", "Unknown")
        phone = chat_id.replace("@c.us", "").replace("@g.us", "")

        if not phone:
            logger.error(f"Cannot navigate: no phone from chat_id={chat_id}")
            return False

        logger.info(f"Flow A: opening browser to {contact_name} ({phone})")
        self._agent.browser_navigate_to_chat(chat_id)
        self._agent.browser_show()

        self._agent.context.state = WAState.BROWSER_VISIBLE
        self._agent.context.active_chat_id = chat_id
        self._agent.context.active_chat_name = contact_name

        return True

    # ── Flow B: Prepare message in active browser chat ──

    def prepare_message_for_active_chat(self, text: str) -> bool:
        active = self._get_current_chat()
        if not active:
            logger.warning("No active chat detected in browser")
            return False

        chat_id = active.get("id") or self._agent.context.active_chat_id
        contact_name = active.get("name") or self._agent.context.active_chat_name or "Unknown"

        self._agent.browser_type_message(text)

        self._agent.context.state = WAState.MESSAGE_PREPARED
        self._agent.context.active_chat_id = chat_id
        self._agent.context.active_chat_name = contact_name
        self._agent.context.pending_message = {
            "text": text,
            "chat_id": chat_id,
            "contact_name": contact_name,
            "mode": "browser",
        }

        if self._agent.speaker:
            self._agent.speaker.speak(
                f"I've typed your message for {contact_name}. Say send it when ready, or click the send button."
            )
        logger.info(f"Flow B: message prepared for {contact_name}")
        return True

    # ── Flow C: Navigate to a specific contact (overrides current chat) ──

    def navigate_to_contact(self, contact_query: str) -> Optional[str]:
        resolved = self._agent.resolve_contact(contact_query)
        if resolved["status"] != "found":
            if resolved["status"] == "disambiguate":
                names = [c.get("name", "?") for c in resolved.get("alternatives", [])]
                if self._agent.speaker:
                    self._agent.speaker.speak(
                        f"I found multiple contacts. Did you mean {' or '.join(names)}?"
                    )
            elif self._agent.speaker:
                self._agent.speaker.speak(f"Could not find a contact named {contact_query}.")
            return None

        contact = resolved["contact"]
        target_id = contact["id"]
        target_name = contact.get("name", contact_query)
        phone = target_id.replace("@c.us", "").replace("@g.us", "")

        if self._agent.context.state == WAState.BROWSER_VISIBLE:
            current = self._get_current_chat()
            current_id = current.get("id") if current else None
            if current_id != target_id:
                self._agent.browser_navigate_to_chat(target_id)
        else:
            self._agent.browser_navigate_to_chat(target_id)
            self._agent.browser_show()

        self._agent.context.state = WAState.BROWSER_VISIBLE
        self._agent.context.active_chat_id = target_id
        self._agent.context.active_chat_name = target_name

        logger.info(f"Flow C: navigated to {target_name}")
        return target_id

    # ── Confirmation: send the prepared message ──

    def confirm_browser_send(self) -> bool:
        pending = self._agent.context.pending_message
        if not pending or pending.get("mode") != "browser":
            return False

        self._agent.browser_press_key("Enter")
        self._agent.context.state = WAState.IDLE
        self._agent.context.pending_message = None

        contact_name = pending.get("contact_name", "Unknown")
        if self._agent.speaker:
            self._agent.speaker.speak(f"Message sent to {contact_name}.")
        logger.info(f"Browser send confirmed via Enter for {contact_name}")
        return True

    def cancel_prepared_message(self):
        if self._agent.context.state == WAState.MESSAGE_PREPARED:
            self._agent.context.state = WAState.BROWSER_VISIBLE
            self._agent.context.pending_message = None
            logger.info("Prepared message cancelled")

    # ── Active Chat Polling (for BROWSER_VISIBLE state) ──

    def poll_active_chat(self) -> Optional[dict]:
        try:
            result = self._agent.get_active_chat()
        except Exception:
            return None

        current_id = result.get("id") if result else None
        current_name = result.get("name") if result else None
        
        previous_id = self._last_active_chat_id
        previous_name = self._agent.context.active_chat_name

        if (current_id and current_id != previous_id) or (current_name and current_name != previous_name):
            # User switched chats
            if self._agent.context.state == WAState.MESSAGE_PREPARED:
                self._agent.cancel_draft_timeout_timer()
                self.cancel_prepared_message()
                if self._agent.core:
                    self._agent.core.active_context = None
                    self._agent.core.pending_input_task = None
                if self._agent.speaker:
                    self._agent.speaker.speak("You switched chats. Please repeat your message.")

            self._agent.context.active_chat_id = current_id
            self._agent.context.active_chat_name = current_name
            logger.info(f"Active chat changed: {current_name} (id={current_id})")

        self._last_active_chat_id = current_id
        return result

    # ── Internal ──

    def _get_current_chat(self) -> Optional[dict]:
        try:
            raw = self._agent._sync(self._agent.bridge.get_active_chat(), timeout=10.0)
        except Exception:
            return None
        rtype = raw.get("type")
        if rtype == "name":
            name = raw.get("value", "")
            resolved = self._agent._resolver.resolve(name)
            if resolved["status"] == "found":
                return {"id": resolved["contact"]["id"], "name": name}
            return {"id": None, "name": name}
        elif rtype == "phone":
            phone = raw.get("value", "")
            return {"id": f"{phone}@c.us", "name": phone}
        return None
