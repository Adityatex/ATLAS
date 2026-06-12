import json
from pathlib import Path
from typing import Optional

from core.logger import logger


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"


SYSTEM_PROMPT = """You are a WhatsApp message composer. Your task is to write natural, conversational messages.

Rules:
- Keep it natural and conversational — write like a real person texting
- Use appropriate emojis if the tone is casual
- Never include signatures like "Best regards" or "Sent from"
- Never include quotes around the message
- Output ONLY the message text, nothing else
- Keep it concise (under 200 characters unless the intent requires detail)
- Use the recipient's name naturally if known
- Do not include explanations or meta-commentary"""


class Composer:
    def __init__(self, config: dict):
        groq_cfg = config.get("groq", {})
        self._api_key = groq_cfg.get("api_key", "")
        self._model = groq_cfg.get("email_model", "meta-llama/llama-4-scout-17b-16e-instruct")
        self._available = bool(self._api_key)

    @property
    def available(self) -> bool:
        return self._available

    def draft_message(self, intent: str, contact: str = "", tone: str = "casual") -> Optional[str]:
        if not self._available:
            logger.error("Composer unavailable: no Groq API key")
            return None

        user_prompt = f"""Draft a WhatsApp message.

Recipient: {contact or "unspecified"}
Tone: {tone}
Intent: {intent}

Write the message:"""

        try:
            from groq import Groq
            client = Groq(api_key=self._api_key)
            completion = client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.8,
                max_tokens=200,
            )
            text = completion.choices[0].message.content.strip()
            text = text.strip('"\'')
            logger.info(f"Composer drafted ({tone}): {text[:80]}...")
            return text
        except Exception as e:
            logger.error(f"Composer failed: {e}")
            return None
