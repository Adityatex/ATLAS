import json
import re
import time
from enum import Enum
from pathlib import Path

import yaml

from core.logger import logger


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"


class Intent(Enum):
    GENERAL_CHAT = "general_chat"
    STOP_ACTION = "stop_action"
    ROUTE_LOCAL_TOOL = "route_local_tool"
    ROUTE_CLOUD_COMPLEX = "route_cloud_complex"
    BROWSER_SEARCH = "browser_search"
    BROWSER_OPEN_URL = "browser_open_url"
    BROWSER_EXTRACT = "browser_extract"
    YOUTUBE_PLAY = "youtube_play"
    YOUTUBE_SEARCH = "youtube_search"
    GMAIL_CHECK = "gmail_check"
    GMAIL_SEND = "gmail_send"
    WHATSAPP_SEND = "whatsapp_send"
    SPOTIFY_PLAY = "spotify_play"
    SPOTIFY_LIKE = "spotify_like"
    SPOTIFY_CONTROL = "spotify_control"
    DESKTOP_LAUNCH = "desktop_launch"
    DESKTOP_CONTROL = "desktop_control"
    DESKTOP_VOLUME = "desktop_volume"
    DESKTOP_HOTKEY = "desktop_hotkey"
    DESKTOP_FILE = "desktop_file"
    DESKTOP_WORKFLOW = "desktop_workflow"
    VISION_SCREEN = "vision_screen"
    VISION_CAMERA = "vision_camera"
    MEMORY_SAVE = "memory_save"
    MEMORY_RECALL = "memory_recall"
    FAST_QUERY = "fast_query"
    SYSTEM_STATUS = "system_status"
    ANDROID_CONTROL = "android_control"
    PERSONA_SWITCH = "persona_switch"
    CLARIFICATION = "clarification"
    UNKNOWN = "unknown"


DANGEROUS_INTENTS = {
    Intent.DESKTOP_FILE,
    Intent.DESKTOP_HOTKEY,
    Intent.DESKTOP_WORKFLOW,
}

SAFE_INTENTS = {
    Intent.GENERAL_CHAT,
    Intent.STOP_ACTION,
    Intent.FAST_QUERY,
    Intent.SYSTEM_STATUS,
    Intent.MEMORY_SAVE,
    Intent.MEMORY_RECALL,
    Intent.PERSONA_SWITCH,
}

CLOUD_INTENTS = {
    Intent.ROUTE_CLOUD_COMPLEX,
    Intent.GENERAL_CHAT,
    Intent.BROWSER_SEARCH,
    Intent.BROWSER_OPEN_URL,
    Intent.BROWSER_EXTRACT,
}

LOCAL_TOOL_INTENTS = {
    Intent.ROUTE_LOCAL_TOOL,
    Intent.YOUTUBE_PLAY,
    Intent.YOUTUBE_SEARCH,
    Intent.GMAIL_CHECK,
    Intent.GMAIL_SEND,
    Intent.WHATSAPP_SEND,
    Intent.SPOTIFY_PLAY,
    Intent.SPOTIFY_LIKE,
    Intent.SPOTIFY_CONTROL,
    Intent.DESKTOP_LAUNCH,
    Intent.DESKTOP_CONTROL,
    Intent.DESKTOP_VOLUME,
    Intent.DESKTOP_HOTKEY,
    Intent.DESKTOP_FILE,
    Intent.DESKTOP_WORKFLOW,
    Intent.VISION_SCREEN,
    Intent.VISION_CAMERA,
    Intent.FAST_QUERY,
    Intent.SYSTEM_STATUS,
    Intent.ANDROID_CONTROL,
    Intent.PERSONA_SWITCH,
}


class KeywordRule:
    def __init__(self, name, patterns, intent, confidence=0.95, requires_confirmation=False, tool=None, data=None):
        self.name = name
        self.patterns = [re.compile(p, re.IGNORECASE) for p in patterns]
        self.intent = intent
        self.confidence = confidence
        self.requires_confirmation = requires_confirmation
        self.tool = tool
        self.data = data or {}

    def match(self, text):
        for pattern in self.patterns:
            m = pattern.search(text)
            if m:
                return m
        return None


class OllamaToolRouter:
    def __init__(self, host="http://127.0.0.1:11434", model="qwen2.5:3b"):
        self.host = host.rstrip("/")
        self.model = model
        self._available = None

    @property
    def available(self):
        if self._available is None:
            self._check()
        return self._available

    def _check(self):
        try:
            import requests
            r = requests.get(f"{self.host}/api/tags", timeout=3)
            self._available = r.status_code == 200
        except Exception:
            self._available = False

    def route(self, text):
        if not self.available:
            return {"intent": Intent.UNKNOWN.value, "confidence": 0.0, "clarification": False, "path": "unavailable"}

        prompt = (
            "You are ATLAS's local tool router. Convert the user's request into exactly one JSON object. "
            "Do not answer the user. Do not include markdown. Use null for missing optional fields.\n\n"
            "Available tools and required data:\n"
            "- general_chat: conversational requests or personal questions. data={}\n"
            "- browser_search: web search/factual lookup. data={\"query\": string}\n"
            "- browser_open_url: open a URL. data={\"url\": string}\n"
            "- youtube_play: play/search YouTube. data={\"action\":\"play\",\"query\": string}\n"
            "- spotify_play: play music. data={\"query\": song/artist/album/playlist, \"type\":\"track|album|playlist|artist\", \"artist\": optional string}\n"
            "- spotify_control: playback control. data={\"action\":\"pause|resume|next|previous|shuffle_on|shuffle_off\"}\n"
            "- whatsapp_send: WhatsApp message. data={\"action\":\"send\", \"recipient\": contact/person, \"message\": exact message body}\n"
            "- gmail_check: check email. data={}\n"
            "- gmail_send: email. data={\"recipient\": string, \"subject\": string, \"body\": string}\n"
            "- desktop_launch: open an app. data={\"app\": app name}\n"
            "- desktop_file: file/folder operation. data={\"action\":\"create_folder|delete|open_folder\", \"path\": string}\n"
            "- desktop_workflow: workflow. data={\"workflow\": string}\n"
            "- vision_screen: analyze screen. data={\"question\": original request}\n"
            "- vision_camera: use camera. data={\"question\": original request}\n"
            "- memory_save: remember a fact. data={\"fact\": string}\n"
            "- memory_recall: recall memory. data={\"query\": string}\n"
            "- fast_query: time/weather/date/calculation/conversion. data={\"query\": string}\n"
            "- system_status: system/PC status. data={}\n\n"
            "Rules:\n"
            "- Understand casual phrasing. Example: \"It's been a long day, put on some Childish Gambino\" "
            "=> spotify_play with query \"Childish Gambino\".\n"
            "- Extract only the actual message body for WhatsApp/email. Example: "
            "\"Can you tell Vakar on WhatsApp that the presentation date has been rescheduled to 17th\" "
            "=> recipient \"Vakar\", message \"The presentation date has been rescheduled to 17th\".\n"
            "- If the user is just talking to ATLAS, choose general_chat.\n"
            "- Return JSON with keys: intent, tool, confidence, data, clarification.\n\n"
            f"User request: {text}"
        )

        try:
            import requests
            r = requests.post(
                f"{self.host}/api/chat",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.0, "num_predict": 220},
                },
                timeout=15,
            )
            r.raise_for_status()
            content = r.json().get("message", {}).get("content", "").strip()
            payload = self._parse_json(content)
            tool = str(payload.get("tool") or "").strip().lower()
            raw_intent = str(payload.get("intent") or "").strip().lower()
            intent = raw_intent if raw_intent and raw_intent != Intent.UNKNOWN.value else tool
            valid_intents = {i.value for i in Intent}
            if intent not in valid_intents:
                intent = self._tool_to_intent(intent)
            if intent not in valid_intents:
                logger.debug(f"Tool router returned unknown intent: {payload}")
                intent = Intent.UNKNOWN.value
            tool = tool or intent
            if intent == Intent.UNKNOWN.value and tool in valid_intents:
                intent = tool
            data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
            return {
                "intent": intent,
                "tool": tool,
                "data": data,
                "confidence": float(payload.get("confidence", 0.75) or 0.75),
                "clarification": bool(payload.get("clarification", False)),
                "path": "llm_tool",
            }

        except Exception as e:
            logger.warning(f"Ollama tool router failed: {e}")
            return {"intent": Intent.UNKNOWN.value, "confidence": 0.0, "clarification": False, "path": "error"}

    @staticmethod
    def _parse_json(content):
        try:
            return json.loads(content)
        except Exception:
            match = re.search(r"\{.*\}", content, re.DOTALL)
            if match:
                return json.loads(match.group(0))
            raise

    @staticmethod
    def _tool_to_intent(tool):
        mapping = {
            "system_volume": Intent.DESKTOP_VOLUME.value,
            "system_hotkey": Intent.DESKTOP_HOTKEY.value,
            "media_control": Intent.DESKTOP_CONTROL.value,
            "app_launch": Intent.DESKTOP_LAUNCH.value,
        }
        return mapping.get(tool, tool)


class IntentRouter:
    def __init__(self, config_path=None):
        if config_path is None:
            config_path = DEFAULT_CONFIG_PATH
        if isinstance(config_path, (str, Path)):
            with open(config_path, "r") as f:
                self.config = yaml.safe_load(f)
        else:
            self.config = config_path

        ollama_cfg = self.config.get("ollama", {})
        tool_model = ollama_cfg.get("tool_model", ollama_cfg.get("brain_model", "qwen2.5:3b"))
        host = ollama_cfg.get("host", "http://127.0.0.1:11434")

        self._classifier = OllamaToolRouter(host, tool_model)
        self._rules = self._build_fast_rules()
        self._warmed_up = False

        logger.info(f"IntentRouter initialized: hybrid fast rules + tool model={tool_model}")

    def _build_fast_rules(self):
        return [
            KeywordRule(
                "stop",
                [r"^\s*(?:stop|cancel|abort|quiet|shut\s*up|never\s*mind)\s*[.!?]*$"],
                Intent.STOP_ACTION,
                tool="stop_action",
            ),
            KeywordRule(
                "volume_up",
                [r"^\s*(?:volume\s+up|vol\s+up|turn\s+it\s+up|raise\s+volume)\s*[.!?]*$"],
                Intent.DESKTOP_VOLUME,
                tool="desktop_volume",
                data={"app": "system", "action": "volume_up"},
            ),
            KeywordRule(
                "volume_down",
                [r"^\s*(?:volume\s+down|vol\s+down|turn\s+it\s+down|lower\s+volume)\s*[.!?]*$"],
                Intent.DESKTOP_VOLUME,
                tool="desktop_volume",
                data={"app": "system", "action": "volume_down"},
            ),
            KeywordRule(
                "mute",
                [r"^\s*mute\s*[.!?]*$"],
                Intent.DESKTOP_VOLUME,
                tool="desktop_volume",
                data={"app": "system", "action": "volume_mute"},
            ),
            KeywordRule(
                "unmute",
                [r"^\s*unmute\s*[.!?]*$"],
                Intent.DESKTOP_VOLUME,
                tool="desktop_volume",
                data={"app": "system", "action": "volume_unmute"},
            ),
            KeywordRule(
                "pause_media",
                [r"^\s*(?:pause|pause\s+music|pause\s+media)\s*[.!?]*$"],
                Intent.DESKTOP_CONTROL,
                tool="desktop_control",
                data={"app": "spotify", "action": "pause"},
            ),
            KeywordRule(
                "resume_media",
                [r"^\s*(?:resume|play|play\s+music|resume\s+music)\s*[.!?]*$"],
                Intent.DESKTOP_CONTROL,
                tool="desktop_control",
                data={"app": "spotify", "action": "resume"},
            ),
            KeywordRule(
                "next_track",
                [r"^\s*(?:next|skip|next\s+track|next\s+song)\s*[.!?]*$"],
                Intent.SPOTIFY_CONTROL,
                tool="spotify_control",
                data={"app": "spotify", "action": "next"},
            ),
            KeywordRule(
                "previous_track",
                [r"^\s*(?:previous|prev|previous\s+track|previous\s+song)\s*[.!?]*$"],
                Intent.SPOTIFY_CONTROL,
                tool="spotify_control",
                data={"app": "spotify", "action": "previous"},
            ),
            KeywordRule(
                "set_volume",
                [r"^\s*(?:set\s+)?volume\s+(?:to\s+)?(?P<level>\d{1,3})\s*%?\s*[.!?]*$"],
                Intent.DESKTOP_VOLUME,
                tool="desktop_volume",
            ),
            KeywordRule(
                "persona_butler",
                [
                    r"(?:initiate|activate|switch\s+to|enable)\s+(?:protocol\s+)?(?:butler|jarvis|formal)(?:\s+(?:mode|protocol))?",
                    r"protocol\s+(?:butler|jarvis)",
                ],
                Intent.PERSONA_SWITCH,
                tool="persona_switch",
                data={"persona": "butler"},
            ),
            KeywordRule(
                "persona_friend",
                [
                    r"(?:initiate|activate|switch\s+to|enable)\s+(?:protocol\s+)?(?:friend|friday|casual)(?:\s+(?:mode|protocol))?",
                    r"protocol\s+(?:friend|friday)",
                ],
                Intent.PERSONA_SWITCH,
                tool="persona_switch",
                data={"persona": "friend"},
            ),
        ]

    def classify(self, text):
        text = text.strip()
        if not text:
            return {"intent": Intent.UNKNOWN.value, "confidence": 0.0, "clarification": False}

        best_match = None
        highest_confidence = 0.0

        for rule in self._rules:
            match = rule.match(text)
            if match:
                if rule.confidence > highest_confidence:
                    highest_confidence = rule.confidence
                    best_match = rule
                    best_match_obj = match

        if best_match:
            data = dict(best_match.data)
            if best_match.name == "set_volume":
                level = max(0, min(100, int(best_match_obj.group("level"))))
                data = {"app": "system", "action": "volume_set", "level": level}
            result = {
                "intent": best_match.intent.value,
                "tool": best_match.tool or best_match.intent.value,
                "data": data,
                "confidence": best_match.confidence,
                "clarification": best_match.requires_confirmation,
                "matched_rule": best_match.name,
                "path": "fast",
            }
            logger.info(f"Fast route: {best_match.name} -> {best_match.intent.value}, data={data}")
            return result

        llm_result = self._classifier.route(text)
        logger.info(
            f"LLM tool route: intent={llm_result.get('intent')}, "
            f"tool={llm_result.get('tool')}, data={llm_result.get('data')}"
        )
        return llm_result

    def execute_permission_gate(self, intent_label):
        try:
            intent = Intent(intent_label)
        except ValueError:
            return True
        if intent in DANGEROUS_INTENTS:
            logger.info(f"Permission gate BLOCKED dangerous intent: {intent.value}")
            return False
        return True

    def requires_confirmation(self, intent_label):
        try:
            intent = Intent(intent_label)
        except ValueError:
            return False
        if intent in DANGEROUS_INTENTS:
            return True
        return False

    def is_cloud_intent(self, intent_label):
        try:
            intent = Intent(intent_label)
        except ValueError:
            return False
        return intent in CLOUD_INTENTS

    def is_local_tool_intent(self, intent_label):
        try:
            intent = Intent(intent_label)
        except ValueError:
            return False
        return intent in LOCAL_TOOL_INTENTS

    def warmup(self):
        if self._warmed_up:
            return
        if self._classifier.available:
            logger.info("Warming up intent classifier...")
            self.classify("Hello, how are you?")
            self._warmed_up = True
            logger.info("Intent classifier warmed up")
        else:
            logger.info("No warmup needed (classifier unavailable)")

    @property
    def stats(self):
        return {
            "classifier_available": self._classifier.available,
            "classifier_model": self._classifier.model,
            "fast_rules": len(self._rules),
            "warmed_up": self._warmed_up,
        }
