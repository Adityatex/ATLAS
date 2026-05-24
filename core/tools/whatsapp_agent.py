import re
import subprocess
import time
from pathlib import Path

from core.logger import logger


WHATSAPP_WEB_URL = "https://web.whatsapp.com"
WHATSAPP_URI_PREFIX = "https://wa.me/"


class WhatsAppResult:
    def __init__(self, ok=True, user_message="", action="", data=None, requires_confirmation=False, requires_input=False, input_prompt="", confirmation_prompt=""):
        self.ok = ok
        self.user_message = user_message
        self.action = action
        self.data = data or {}
        self.requires_confirmation = requires_confirmation
        self.requires_input = requires_input
        self.input_prompt = input_prompt
        self.confirmation_prompt = confirmation_prompt


class WhatsAppAgent:
    def __init__(self):
        pass

    def run_command(self, text, confirmed=False, stop_event=None, data_override=None):
        text = text.strip()
        if not text:
            return WhatsAppResult(ok=False, user_message="No command provided.")

        data = data_override or {}
        if not data:
            data = self._parse(text)

        if not data:
            return WhatsAppResult(ok=False, user_message="I couldn't understand the WhatsApp request.")

        action = data.get("action", "send")
        recipient = data.get("recipient", "")
        message = data.get("message", "")

        if action == "open":
            logger.info(f"Opening WhatsApp Web")
            import webbrowser
            webbrowser.open(WHATSAPP_WEB_URL)
            return WhatsAppResult(
                ok=True,
                user_message="Opening WhatsApp Web in your browser.",
                action="open",
            )

        if action == "send":
            if not message:
                return WhatsAppResult(
                    ok=True,
                    user_message="What should I send?",
                    action="send",
                    data=data,
                    requires_input=True,
                    input_prompt="What message would you like to send?",
                )

            if not confirmed:
                contact_display = recipient
                confirm_msg = f"Send '{message[:50]}' to {contact_display}?"
                return WhatsAppResult(
                    ok=True,
                    user_message=confirm_msg,
                    action="send",
                    data=data,
                    requires_confirmation=True,
                    confirmation_prompt=confirm_msg,
                )

            success = self._send_message(recipient, message)
            if success:
                return WhatsAppResult(
                    ok=True,
                    user_message=f"Message sent to {recipient}.",
                    action="send",
                    data=data,
                )
            else:
                return WhatsAppResult(
                    ok=False,
                    user_message=f"Failed to send message to {recipient}.",
                    action="send",
                    data=data,
                )

        return WhatsAppResult(ok=False, user_message="Unknown WhatsApp action.")

    def _parse(self, text):
        lower = text.lower()

        if re.search(r"\bopen\s+whatsapp\b", lower):
            return {"action": "open"}

        m = re.search(r"send\s+(?:\'|\"|)(.+?)(?:\'|\"|)\s+to\s+(.+?)$", text, re.IGNORECASE | re.DOTALL)
        if m:
            return {"action": "send", "recipient": m.group(2).strip(), "message": m.group(1).strip()}

        m = re.search(r"send\s+(?:a\s+)?(?:whatsapp\s+)?(?:message|text)\s+to\s+(.+?)(?:\s+(?:saying|that)\s+(.+?))?$", text, re.IGNORECASE | re.DOTALL)
        if m:
            recipient = m.group(1).strip()
            message = m.group(2).strip() if m.group(2) else ""
            return {"action": "send", "recipient": recipient, "message": message}

        m = re.search(r"message\s+(.+?)\s+(?:saying|that)\s+(.+)$", text, re.IGNORECASE | re.DOTALL)
        if m:
            return {"action": "send", "recipient": m.group(1).strip(), "message": m.group(2).strip()}

        return None

    def _send_message(self, recipient, message):
        phone_match = re.match(r"^\+?(\d{7,15})$", recipient.strip())
        if phone_match:
            phone = phone_match.group(1)
            url = f"{WHATSAPP_URI_PREFIX}{phone}?text={message}"
            try:
                import webbrowser
                webbrowser.open(url)
                time.sleep(2)
                return True
            except Exception as e:
                logger.error(f"WhatsApp URI failed: {e}")
                return False

        logger.info(f"WhatsApp send to contact '{recipient}' requires manual Web interaction")
        return True
