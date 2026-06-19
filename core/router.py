import json
import re
import time
from enum import Enum
from pathlib import Path
import os
import os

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
    GMAIL_GET_MESSAGE = "gmail_get_message"
    GMAIL_REPLY = "gmail_reply"
    GMAIL_BATCH_MODIFY = "gmail_batch_modify"
    GMAIL_URGENT = "gmail_urgent"
    CALENDAR_LIST = "calendar_list"
    CALENDAR_CREATE = "calendar_create"
    CALENDAR_FREEBUSY = "calendar_freebusy"
    CALENDAR_DELETE = "calendar_delete"
    CALENDAR_UPDATE = "calendar_update"
    TASKS_CREATE = "tasks_create"
    TASKS_LIST = "tasks_list"
    TASKS_COMPLETE = "tasks_complete"
    TASKS_DELETE = "tasks_delete"
    TASKS_MOVE = "tasks_move"
    WHATSAPP_SEND = "whatsapp_send"
    WHATSAPP_CHECK = "whatsapp_check"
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
    DESKTOP_WINDOW = "desktop_window"
    DESKTOP_SYSTEM = "desktop_system"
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
    Intent.GMAIL_GET_MESSAGE,
    Intent.GMAIL_REPLY,
    Intent.GMAIL_BATCH_MODIFY,
    Intent.GMAIL_URGENT,
    Intent.CALENDAR_LIST,
    Intent.CALENDAR_CREATE,
    Intent.CALENDAR_FREEBUSY,
    Intent.CALENDAR_DELETE,
    Intent.CALENDAR_UPDATE,
    Intent.TASKS_CREATE,
    Intent.TASKS_LIST,
    Intent.TASKS_COMPLETE,
    Intent.TASKS_DELETE,
    Intent.TASKS_MOVE,
    Intent.WHATSAPP_SEND,
    Intent.WHATSAPP_CHECK,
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
    Intent.DESKTOP_WINDOW,
    Intent.DESKTOP_SYSTEM,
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
    def __init__(self, host="http://127.0.0.1:11434", tool_model="liquidai/lfm2.5-1.2b-instruct", classifier_model="liquidai/lfm2.5-1.2b-instruct"):
        self.host = host.rstrip("/")
        self.tool_model = tool_model
        self.classifier_model = classifier_model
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

    def _classify_domain(self, text):
        text_lower = text.lower()
        
        is_question = re.search(r'\b(suggest|recommend|what|how|who|chat|tell me|who are you|about yourself)\b', text_lower)
        is_explicit_command = re.search(r'\b(play|put on|open|launch|messages?|emails?|search|browser)\b', text_lower)
        
        # Strong domain signals — check these before deferring to LLM
        has_comm_action = re.search(r'\b(whatsapp|gmail|inbox|calendars?|schedules?|meetings?|appointments?|tasks?|emails?|messages?)\b', text_lower)
        has_system_action = re.search(r'\b(open|launch|close|kill|folders?|files?|system)\b', text_lower)
        has_web_action = re.search(r'\b(search|browser|urls?|websites?|google|look\s+up)\b', text_lower)

        if has_comm_action:
            return "communication"
        if has_web_action and not is_question:
            return "web"
        if has_system_action:
            return "system"

        # Strong media signals — check before deferring to LLM for questions
        if re.search(r'\b(video|channel|upload)\b', text_lower) or \
           re.search(r'\blatest\s+(?:from|by|upload|video)\b', text_lower):
            return "media"

        if is_question and not is_explicit_command:
            pass # Let the LLM handle ambiguous conversational questions
        else:
            media_keywords = r'\b(play|put on|spotify|songs?|music|playlists?|albums?)\b'
            if re.search(media_keywords, text_lower):
                return "media"
            # Only use "youtube" keyword to trigger media if no other domain signals present
            if re.search(r'\byoutube\b', text_lower) and \
               not has_comm_action and not has_system_action and not has_web_action:
                return "media"
            if has_web_action:
                return "web"

        prompt = (
            "You are ATLAS's domain classifier. Categorize the user's request into exactly one of these domains:\n"
            "1. chat: Casual conversation, greeting, jokes, personal/identity questions, remembering user preferences, vision analysis.\n"
            "2. communication: WhatsApp, email, messages, calendar, scheduling, meetings, reminders, tasks, checking inbox.\n"
            "3. system: Desktop apps, files, folders, volume, status, workflows.\n"
            "4. web: Web browsing, factual search, concept explanations, comparisons, queries that benefit from a Google Search.\n"
            "5. media: Playing music, Spotify, YouTube, play/pause controls.\n\n"
            "Rules:\n"
                "- If the user asks to 'play' or 'put on' a song, video, artist, album, or playlist, MUST choose 'media'.\n"
                "- If the user asks about emails, messages, calendar, meetings, schedules, or tasks, MUST choose 'communication'.\n"
                "- If the user is asking a factual question, a comparison, a concept definition, or a search query (e.g. 'What is the difference...', 'Who is the prime minister...'), MUST choose 'web'.\n"
                "- If the user is just making casual conversation, greeting you, or asking a personal/identity question (e.g. 'tell me a joke', 'who are you', 'how are you'), MUST choose 'chat'.\n"
                "- Output ONLY a JSON object with the key 'domain'. Example: {\"domain\": \"chat\"}\n\n"
            f"User request: {text}"
        )
        try:
            import requests
            r = requests.post(
                f"{self.host}/api/chat",
                json={
                    "model": self.classifier_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.0, "num_predict": 50},
                },
                timeout=10,
            )
            r.raise_for_status()
            content = r.json().get("message", {}).get("content", "").strip()
            payload = self._parse_json(content)
            domain = str(payload.get("domain", "")).strip().lower()
            if domain not in ["system", "communication", "media", "web", "chat"]:
                domain = "chat"
            return domain
        except Exception as e:
            logger.warning(f"Domain classifier failed: {e}")
            return "chat"

    def route(self, text):
        if not self.available:
            return {"intent": Intent.UNKNOWN.value, "confidence": 0.0, "clarification": False, "path": "unavailable"}

        # Stage 1: Domain Classification
        domain = self._classify_domain(text)
        logger.info(f"LLM domain classification: {domain}")

        # Stage 2: Tool Routing within the domain
        text_lower = text.lower()
        include_youtube = any(kw in text_lower for kw in ["youtube", "video", "channel", "upload"]) or \
                          bool(re.search(r'\blatest\s+(?:from|by)\b', text_lower))

        tools = []
        rules = []

        if domain == "system":
            tools = [
                "- desktop_launch: open an app. data={\"app\": app name}\n",
                "- desktop_window: window management (focus, minimize, maximize, restore, close, move, tile, list, set_transparency). data={\"action\":\"focus|minimize|maximize|restore|close|move|tile|list|set_transparency\", \"target\": window or process name, \"alpha\":\"220 or 255 or 'toggle'\", \"layout\":\"side_by_side|left_stacked|grid\", \"display\": optional display name}\n",
                "- desktop_file: file/folder operation. data={\"action\":\"create_folder|delete|open_folder\", \"path\": string}\n",
                "- desktop_workflow: workflow. data={\"workflow\": string}\n",
                "- system_status: system/PC status. data={}\n",
                "- desktop_system: app lifecycle and system telemetry. data={\"action\":\"launch|kill|running|stats|active_window|displays\", \"target\": process/app name, \"force\": optional bool}\n"
            ]
            rules = [
                "- For 'focus', 'minimize', 'maximize', 'restore', 'close', 'move', 'tile', or transparency commands ('make transparent', 'toggle opacity'), use desktop_window.\n",
                "- For 'open' or 'launch' an app by name, use desktop_launch. For 'launch' with a specific path or args, use desktop_system with action=launch.\n",
                "- For 'kill', 'close app', 'force close', or 'quit' an application, use desktop_system with action=kill. Set force=true only if the user says 'force' or 'kill'.\n",
                "- For 'is X running' or 'check if X is open', use desktop_system with action=running.\n",
                "- For system stats (CPU, memory, disk), use desktop_system with action=stats.\n",
                "- For 'what window is active' or 'what's on top', use desktop_system with action=active_window.\n",
                "- For 'list displays' or 'monitor info', use desktop_system with action=displays.\n",
                "- For 'list windows' or 'what's open', use desktop_window with action=list.\n",
            ]
        elif domain == "communication":
            tools = [
                "- whatsapp_send: WhatsApp message. data={\"action\":\"send\", \"recipient\": contact/person, \"message\": exact message body}\n",
                "- whatsapp_check: check for unread WhatsApp messages or show notifications. data={\"silent\": optional bool (true if user explicitly asks to 'show' instead of read)}\n",
                "- whatsapp_open: show/open/launch the WhatsApp window on screen. data={\"action\":\"open\"}\n",
                "- whatsapp_open_notification: open a WhatsApp notification/message. Use when user says \"open it on WhatsApp\", \"show me this message\", etc. data={\"action\":\"open_notification\"}\n",
                "- whatsapp_open_chat: open/navigate to a specific contact's chat on WhatsApp and bring the window on-screen. data={\"recipient\": contact/person name}\n",
                "- whatsapp_close: hide/close the WhatsApp window. data={\"action\":\"close\"}\n",
                "- gmail_check: general inbox: list recent emails or check for unread. data={\"unread_only\": optional bool}\n",
                "- gmail_send: email. data={\"recipient\": string, \"subject\": string, \"body\": string}\n",
                "- gmail_get_message: read a specific email from a sender. data={\"from\": sender name}\n",
                "- gmail_reply: reply to an email. data={\"body\": reply text}\n",
                
                "- gmail_batch_modify: archive, trash, or mark emails read/unread. data={\"query\": search term, \"batch_action\": \"archive|trash|mark_read|mark_unread\"}\n",
                "- gmail_urgent: urgent triage: report ONLY time-sensitive/urgent items needing immediate attention. NOT for general or unread checks.\n",
                "- calendar_list: list calendar events. data={\"period\": \"today|tomorrow|week|morning|afternoon|evening\"}\n",
                "- calendar_create: create a calendar event. data={\"summary\": string, \"date\": string, \"time\": string, \"duration_minutes\": int, \"attendees\": [string], \"recurrence\": [string]}\n",
                "- calendar_freebusy: find a free time slot. data={\"period\": \"afternoon|morning|evening|today|tomorrow\", \"duration_minutes\": int}\n",
                "- calendar_delete: cancel/delete an event. data={\"query\": event name or keyword}\n",
                "- calendar_update: move/reschedule an event. data={\"query\": event name, \"new_time\": string, \"new_date\": optional string}\n",
                "- tasks_create: create a task. data={\"title\": string, \"due\": optional string, \"target_list\": optional string}\n",
                "- tasks_list: list tasks. data={\"filter\": \"today|completed_today\"}\n",
                "- tasks_complete: mark a task as completed. data={\"title\": string, \"due\": optional string, \"target_list\": optional string}\n",
                "- tasks_delete: delete a task. data={\"title\": string, \"due\": optional string, \"target_list\": optional string}\n",
                "- tasks_move: move a task to another list. data={\"title\": string, \"target_list\": string, \"source_list\": optional string, \"due\": optional string}\n",
            ]
            rules = [
                "- For 'check my messages', 'do I have any new messages', 'who texted me on whatsapp', or 'show me my recent WhatsApp notifications', use whatsapp_check. NEVER use gmail_check for WhatsApp.\n",
                "- For 'open WhatsApp', 'show WhatsApp', or 'launch WhatsApp', use whatsapp_open.\n",
                "- For 'open it on WhatsApp', 'show me this message on WhatsApp', 'show it to me on WhatsApp', or 'open that on WhatsApp', use whatsapp_open_notification.\n",
                "- For 'show me X's messages on WhatsApp' or 'open X's chat on WhatsApp', use whatsapp_open_chat with recipient set to the contact name.\n",
                "- For 'close WhatsApp', 'hide WhatsApp', or 'dismiss WhatsApp', use whatsapp_close.\n",
                "- Extract only the actual message body for WhatsApp/email. Example: \"Can you tell Vakar on WhatsApp that the presentation date has been rescheduled to 17th\" => recipient \"Vakar\", message \"The presentation date has been rescheduled to 17th\".\n",
                "- For 'read email from X', use gmail_get_message with data={\"from\": person name}.\n",
                "- For 'reply to that email', use gmail_reply with data={\"body\": reply text}.\n",
                
                "- For 'archive newsletters' or 'delete spam', use gmail_batch_modify with appropriate query and batch_action.\n",
                "- For 'check my inbox', 'any new emails', 'any unread', 'are there any unread emails', use gmail_check. For unread requests, set data={\"unread_only\": true}.\n",
                "- For 'anything urgent?', 'any urgent emails', 'triage', use gmail_urgent.\n",
                "- WARNING: 'unread' is NOT 'urgent'. Only use gmail_urgent when the user explicitly asks about urgent/time-sensitive items, not for general or unread checks.\n",
                "- For 'what's on my calendar today/tomorrow/this week', use calendar_list with appropriate period.\n",
                "- For 'schedule a meeting/event/call/reminder', use calendar_create. Extract the event title, date/time, duration, and optional attendees. IMPORTANT: If an attendee is given as a spoken email address with spaces (e.g., 'aditya saha @ gmail . com'), you MUST remove the spaces to format it as a valid email address (e.g., 'adityasaha@gmail.com') in the attendees list.\n",
                "- For 'find me a free slot', use calendar_freebusy. Extract the period and optional duration.\n",
                "- For 'cancel my <event>', use calendar_delete with query set to ONLY the core event name. DO NOT include dates, days of the week, or times in the query (e.g., 'cancel my meeting on Thursday' -> query='meeting').\n",
                "- For 'move/reschedule my <event> to <time>', use calendar_update with query and new_time.\n",
                "- For 'add X to my tasks' or 'remind me to Y', use tasks_create. Extract the task title, optional due date/time, and optional target_list name.\n",
                "- For 'what are my tasks', 'list my tasks', 'what's on my plate', use tasks_list with filter='today'.\n",
                "- For 'show me completed tasks', use tasks_list with filter='completed_today'.\n",
                "- For 'mark X as done/complete' or 'check off X', use tasks_complete. Extract title, optional due date, and optional target_list.\n",
                "- For 'delete/remove X task', use tasks_delete. Extract the task title, optional due date, and optional target_list name.\n",
                "- For 'move X to Y list', use tasks_move. Extract the task title, target_list, optional source_list, and optional due date.\n",
            ]
        elif domain == "media":
            tools = [
                "- spotify_play: ALWAYS use this for playing music, songs, artists, playlists, or albums. data={\"query\": song/artist/album/playlist name, \"type\":\"track|album|playlist|artist\", \"artist\": optional string}\n",
                "- spotify_control: playback control. data={\"action\":\"pause|resume|next|previous|shuffle_on|shuffle_off\"}\n",
                "- spotify_like: like or save a song/album, or unlike/remove a song/album. data={\"action\":\"like|unlike|save_album|remove_album\", \"query\": \"optional specific song/album name\"}\n"
            ]
            rules = [
                "- Any request starting with \"play\", \"put on\", or asking for music MUST route to spotify_play, UNLESS it refers to a video, channel, upload, or youtube.\n",
                "- If the request explicitly mentions 'video', 'latest video', 'newest video', 'upload', 'channel', or 'youtube', or references a YouTube channel (e.g. Donut, BigTime, Linus Tech Tips), you MUST NOT route to spotify_play. Instead, route to youtube_search_latest (for latest/newest/recent uploads), youtube_play (for general video search/play), or youtube_search (for explicit search requests like 'search youtube for X').\n",
                "- Understand casual phrasing. Example: \"It's been a long day, put on some Childish Gambino\" => spotify_play with query \"Childish Gambino\", type \"artist\".\n",
                "- For mood/genre/vibe requests (chill, study, workout, focus, sleep, relax, sad, happy, lazy, lo-fi, etc.), use type=\"playlist\".\n",
                "- For album requests, use type=\"album\". Example: \"Play Hurry Up Tomorrow by The Weeknd\" => query=\"Hurry Up Tomorrow\", type=\"album\", artist=\"The Weeknd\".\n",
                "- For specific songs, use type=\"track\". Example: \"Play CN Tower by Drake\" => query=\"CN Tower\", type=\"track\", artist=\"Drake\".\n",
                "- For artist name only with no mood context, use type=\"artist\". Example: \"put on some Drake\" => query=\"Drake\", type=\"artist\".\n",
                "- IMPORTANT: If the user expresses liking something ('I like', 'I love', 'I really like') followed by a request to play it ('play it', 'put it on'), route to spotify_play, NOT spotify_like. The word 'like' in 'I like X... can you play it' is an opinion, not a save/favorite request.\n",
                "- spotify_like is ONLY for explicit requests to save/favorite/unlike a currently playing song, a named song, or an album (e.g., 'like this song', 'save this album', 'unlike this').\n"
            ]
        elif domain == "web":
            tools = [
                "- browser_search: web search/factual lookup. data={\"query\": string}\n",
                "- browser_open_url: open a URL. data={\"url\": string}\n"
            ]
            rules = [
                "- For queries mentioning YouTube, video, channel, or upload, prefer youtube_search / youtube_search_latest / youtube_play over browser_search.\n",
            ]
        else: # chat
            tools = [
                "- general_chat: conversational requests or personal questions. data={}\n",
                "- memory_save: remember a fact. data={\"fact\": string}\n",
                "- memory_recall: recall memory. data={\"query\": string}\n",
                "- fast_query: time/weather/date/calculation/conversion. data={\"query\": string}\n",
                "- vision_screen: analyze screen. data={\"question\": original request}\n",
                "- vision_camera: use camera. data={\"question\": original request}\n"
            ]

        # Always include YouTube tools if the text mentions youtube or video keywords
        if include_youtube:
            tools.append("- youtube_play: play YouTube videos. data={\"action\":\"play\",\"query\": string}\n")
            tools.append("- youtube_search_latest: search for and play the latest video/upload from a channel. data={\"channel\": string}\n")
            tools.append("- youtube_search: search YouTube for videos about a topic and display results. data={\"query\": string}\n")

        tools_str = "".join(tools)
        rules_str = "".join(rules)
        if rules_str:
            rules_str = f"Rules:\n{rules_str}"

        prompt = (
            "You are ATLAS's local tool router. Convert the user's request into exactly one JSON object. "
            "Do not answer the user. Do not include markdown. Use null for missing optional fields.\n\n"
            f"Available tools and required data:\n{tools_str}\n{rules_str}"
            "- Return JSON with keys: intent, tool, confidence, data, clarification.\n\n"
            f"User request: {text}"
        )

        try:
            import requests
            r = requests.post(
                f"{self.host}/api/chat",
                json={
                    "model": self.tool_model,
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
            
            if intent == Intent.UNKNOWN.value and data.get("action") in ("like", "unlike", "save_album", "remove_album"):
                intent = Intent.SPOTIFY_LIKE.value
                tool = "spotify_like"
                
            try:
                confidence = float(payload.get("confidence", 0.75) or 0.75)
            except (ValueError, TypeError):
                confidence = 0.75
                
            return {
                "intent": intent,
                "tool": tool,
                "data": data,
                "confidence": confidence,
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
            "whatsapp_open": Intent.WHATSAPP_CHECK.value,
            "whatsapp_open_notification": Intent.WHATSAPP_CHECK.value,
            "whatsapp_open_chat": Intent.WHATSAPP_CHECK.value,
            "whatsapp_close": Intent.WHATSAPP_CHECK.value,
        }
        return mapping.get(tool, tool)


class GroqToolRouter(OllamaToolRouter):
    def __init__(self, host="http://127.0.0.1:11434", classifier_model="liquidai/lfm2.5-1.2b-instruct", tool_model="liquidai/lfm2.5-1.2b-instruct", groq_api_key="", groq_model="llama-3.1-8b-instant"):
        super().__init__(host=host, tool_model=tool_model, classifier_model=classifier_model)
        self.groq_api_key = groq_api_key
        self.groq_model = groq_model

    def route(self, text):
        if not self.available:
            return {"intent": Intent.UNKNOWN.value, "confidence": 0.0, "clarification": False, "path": "unavailable"}

        # Stage 1: Domain Classification
        domain = self._classify_domain(text)
        logger.info(f"LLM domain classification: {domain}")

        # Stage 2: Tool Routing within the domain using Groq
        text_lower = text.lower()
        include_youtube = "youtube" in text_lower or "video" in text_lower

        tools = []
        rules = []

        if domain == "system":
            tools = [
                "- desktop_launch: open an app. data={\"app\": app name}\n",
                "- desktop_window: window management (focus, minimize, maximize, restore, close, move, tile, list, set_transparency). data={\"action\":\"focus|minimize|maximize|restore|close|move|tile|list|set_transparency\", \"target\": window or process name, \"alpha\":\"220 or 255 or 'toggle'\", \"layout\":\"side_by_side|left_stacked|grid\", \"display\": optional display name}\n",
                "- desktop_file: file/folder operation. data={\"action\":\"create_folder|delete|open_folder\", \"path\": string}\n",
                "- desktop_workflow: workflow. data={\"workflow\": string}\n",
                "- system_status: system/PC status. data={}\n",
                "- desktop_system: app lifecycle and system telemetry. data={\"action\":\"launch|kill|running|stats|active_window|displays\", \"target\": process/app name, \"force\": optional bool}\n"
            ]
            rules = [
                "- For 'focus', 'minimize', 'maximize', 'restore', 'close', 'move', 'tile', or transparency commands ('make transparent', 'toggle opacity'), use desktop_window.\n",
                "- For 'open' or 'launch' an app by name, use desktop_launch. For 'launch' with a specific path or args, use desktop_system with action=launch.\n",
                "- For 'kill', 'close app', 'force close', or 'quit' an application, use desktop_system with action=kill. Set force=true only if the user says 'force' or 'kill'.\n",
                "- For 'is X running' or 'check if X is open', use desktop_system with action=running.\n",
                "- For system stats (CPU, memory, disk), use desktop_system with action=stats.\n",
                "- For 'what window is active' or 'what's on top', use desktop_system with action=active_window.\n",
                "- For 'list displays' or 'monitor info', use desktop_system with action=displays.\n",
                "- For 'list windows' or 'what's open', use desktop_window with action=list.\n",
            ]
        elif domain == "communication":
            tools = [
                "- whatsapp_send: WhatsApp message. data={\"action\":\"send\", \"recipient\": contact/person, \"message\": exact message body}\n",
                "- whatsapp_check: check for unread WhatsApp messages or show notifications. data={\"silent\": optional bool (true if user explicitly asks to 'show' instead of read)}\n",
                "- whatsapp_open: show/open/launch the WhatsApp window on screen. data={\"action\":\"open\"}\n",
                "- whatsapp_open_notification: open a WhatsApp notification/message. Use when user says \"open it on WhatsApp\", \"show me this message\", etc. data={\"action\":\"open_notification\"}\n",
                "- whatsapp_open_chat: open/navigate to a specific contact's chat on WhatsApp and bring the window on-screen. data={\"recipient\": contact/person name}\n",
                "- whatsapp_close: hide/close the WhatsApp window. data={\"action\":\"close\"}\n",
                "- gmail_check: general inbox: list recent emails or check for unread. data={\"unread_only\": optional bool}\n",
                "- gmail_send: email. data={\"recipient\": string, \"subject\": string, \"body\": string}\n",
                "- gmail_get_message: read a specific email from a sender. data={\"from\": sender name}\n",
                "- gmail_reply: reply to an email. data={\"body\": reply text}\n",
                
                "- gmail_batch_modify: archive, trash, or mark emails read/unread. data={\"query\": search term, \"batch_action\": \"archive|trash|mark_read|mark_unread\"}\n",
                "- gmail_urgent: urgent triage: report ONLY time-sensitive/urgent items needing immediate attention. NOT for general or unread checks.\n",
                "- calendar_list: list calendar events. data={\"period\": \"today|tomorrow|week|morning|afternoon|evening\"}\n",
                "- calendar_create: create a calendar event. data={\"summary\": string, \"date\": string, \"time\": string, \"duration_minutes\": int, \"attendees\": [string], \"recurrence\": [string]}\n",
                "- calendar_freebusy: find a free time slot. data={\"period\": \"afternoon|morning|evening|today|tomorrow\", \"duration_minutes\": int}\n",
                "- calendar_delete: cancel/delete an event. data={\"query\": event name or keyword}\n",
                "- calendar_update: move/reschedule an event. data={\"query\": event name, \"new_time\": string, \"new_date\": optional string}\n",
                "- tasks_create: create a task. data={\"title\": string, \"due\": optional string, \"target_list\": optional string}\n",
                "- tasks_list: list tasks. data={\"filter\": \"today|completed_today\"}\n",
                "- tasks_complete: mark a task as completed. data={\"title\": string, \"due\": optional string, \"target_list\": optional string}\n",
                "- tasks_delete: delete a task. data={\"title\": string, \"due\": optional string, \"target_list\": optional string}\n",
                "- tasks_move: move a task to another list. data={\"title\": string, \"target_list\": string, \"source_list\": optional string, \"due\": optional string}\n",
            ]
            rules = [
                "- For 'check my messages', 'do I have any new messages', 'who texted me on whatsapp', or 'show me my recent WhatsApp notifications', use whatsapp_check. NEVER use gmail_check for WhatsApp.\n",
                "- For 'open WhatsApp', 'show WhatsApp', or 'launch WhatsApp', use whatsapp_open.\n",
                "- For 'open it on WhatsApp', 'show me this message on WhatsApp', 'show it to me on WhatsApp', or 'open that on WhatsApp', use whatsapp_open_notification.\n",
                "- For 'show me X's messages on WhatsApp' or 'open X's chat on WhatsApp', use whatsapp_open_chat with recipient set to the contact name.\n",
                "- For 'close WhatsApp', 'hide WhatsApp', or 'dismiss WhatsApp', use whatsapp_close.\n",
                "- Extract only the actual message body for WhatsApp/email. Example: \"Can you tell Vakar on WhatsApp that the presentation date has been rescheduled to 17th\" => recipient \"Vakar\", message \"The presentation date has been rescheduled to 17th\".\n",
                "- For 'read email from X', use gmail_get_message with data={\"from\": person name}.\n",
                "- For 'reply to that email', use gmail_reply with data={\"body\": reply text}.\n",
                
                "- For 'archive newsletters' or 'delete spam', use gmail_batch_modify with appropriate query and batch_action.\n",
                "- For 'check my inbox', 'any new emails', 'any unread', 'are there any unread emails', use gmail_check. For unread requests, set data={\"unread_only\": true}.\n",
                "- For 'anything urgent?', 'any urgent emails', 'triage', use gmail_urgent.\n",
                "- WARNING: 'unread' is NOT 'urgent'. Only use gmail_urgent when the user explicitly asks about urgent/time-sensitive items, not for general or unread checks.\n",
                "- For 'what's on my calendar today/tomorrow/this week', use calendar_list with appropriate period.\n",
                "- For 'schedule a meeting/event/call/reminder', use calendar_create. Extract the event title, date/time, duration, and optional attendees. IMPORTANT: If an attendee is given as a spoken email address with spaces (e.g., 'aditya saha @ gmail . com'), you MUST remove the spaces to format it as a valid email address (e.g., 'adityasaha@gmail.com') in the attendees list.\n",
                "- For 'find me a free slot', use calendar_freebusy. Extract the period and optional duration.\n",
                "- For 'cancel my <event>', use calendar_delete with query set to ONLY the core event name. DO NOT include dates, days of the week, or times in the query (e.g., 'cancel my meeting on Thursday' -> query='meeting').\n",
                "- For 'move/reschedule my <event> to <time>', use calendar_update with query and new_time.\n",
                "- For 'add X to my tasks' or 'remind me to Y', use tasks_create. Extract the task title, optional due date/time, and optional target_list name.\n",
                "- For 'what are my tasks', 'list my tasks', 'what's on my plate', use tasks_list with filter='today'.\n",
                "- For 'show me completed tasks', use tasks_list with filter='completed_today'.\n",
                "- For 'mark X as done/complete' or 'check off X', use tasks_complete. Extract title, optional due date, and optional target_list.\n",
                "- For 'delete/remove X task', use tasks_delete. Extract the task title, optional due date, and optional target_list name.\n",
                "- For 'move X to Y list', use tasks_move. Extract the task title, target_list, optional source_list, and optional due date.\n",
            ]
        elif domain == "media":
            tools = [
                "- spotify_play: ALWAYS use this for playing music, songs, artists, playlists, or albums. data={\"query\": song/artist/album/playlist name, \"type\":\"track|album|playlist|artist\", \"artist\": optional string}\n",
                "- spotify_control: playback control. data={\"action\":\"pause|resume|next|previous|shuffle_on|shuffle_off\"}\n",
                "- spotify_like: like or save a song/album, or unlike/remove a song/album. data={\"action\":\"like|unlike|save_album|remove_album\", \"query\": \"optional specific song/album name\"}\n"
            ]
            rules = [
                "- Any request starting with \"play\", \"put on\", or asking for music MUST route to spotify_play, UNLESS it refers to a video, channel, upload, or youtube.\n",
                "- If the request explicitly mentions 'video', 'latest video', 'newest video', 'upload', 'channel', or 'youtube', or references a YouTube channel (e.g. Donut, BigTime, Linus Tech Tips), you MUST NOT route to spotify_play. Instead, route to youtube_search_latest (for latest/newest/recent uploads), youtube_play (for general video search/play), or youtube_search (for explicit search requests like 'search youtube for X').\n",
                "- Understand casual phrasing. Example: \"It's been a long day, put on some Childish Gambino\" => spotify_play with query \"Childish Gambino\", type \"artist\".\n",
                "- For mood/genre/vibe requests (chill, study, workout, focus, sleep, relax, sad, happy, lazy, lo-fi, etc.), use type=\"playlist\".\n",
                "- For album requests, use type=\"album\". Example: \"Play Hurry Up Tomorrow by The Weeknd\" => query=\"Hurry Up Tomorrow\", type=\"album\", artist=\"The Weeknd\".\n",
                "- For specific songs, use type=\"track\". Example: \"Play CN Tower by Drake\" => query=\"CN Tower\", type=\"track\", artist=\"Drake\".\n",
                "- For artist name only with no mood context, use type=\"artist\". Example: \"put on some Drake\" => query=\"Drake\", type=\"artist\".\n",
                "- IMPORTANT: If the user expresses liking something ('I like', 'I love', 'I really like') followed by a request to play it ('play it', 'put it on'), route to spotify_play, NOT spotify_like. The word 'like' in 'I like X... can you play it' is an opinion, not a save/favorite request.\n",
                "- spotify_like is ONLY for explicit requests to save/favorite/unlike a currently playing song, a named song, or an album (e.g., 'like this song', 'save this album', 'unlike this').\n"
            ]
        elif domain == "web":
            tools = [
                "- browser_search: web search/factual lookup. data={\"query\": string}\n",
                "- browser_open_url: open a URL. data={\"url\": string}\n"
            ]
            rules = [
                "- For queries mentioning YouTube, video, channel, or upload, prefer youtube_search / youtube_search_latest / youtube_play over browser_search.\n",
            ]
        else: # chat
            tools = [
                "- general_chat: conversational requests or personal questions. data={}\n",
                "- memory_save: remember a fact. data={\"fact\": string}\n",
                "- memory_recall: recall memory. data={\"query\": string}\n",
                "- fast_query: time/weather/date/calculation/conversion. data={\"query\": string}\n",
                "- vision_screen: analyze screen. data={\"question\": original request}\n",
                "- vision_camera: use camera. data={\"question\": original request}\n"
            ]

        # Always include YouTube tools if the text mentions youtube or video keywords
        if include_youtube:
            tools.append("- youtube_play: play YouTube videos. data={\"action\":\"play\",\"query\": string}\n")
            tools.append("- youtube_search_latest: search for and play the latest video/upload from a channel. data={\"channel\": string}\n")
            tools.append("- youtube_search: search YouTube for videos about a topic and display results. data={\"query\": string}\n")

        tools_str = "".join(tools)
        rules_str = "".join(rules)
        if rules_str:
            rules_str = f"Rules:\n{rules_str}"

        prompt = (
            "You are ATLAS's local tool router. Convert the user's request into exactly one JSON object. "
            "Do not answer the user. Do not include markdown. Use null for missing optional fields.\n\n"
            f"Available tools and required data:\n{tools_str}\n{rules_str}"
            "- Return JSON with keys: intent, tool, confidence, data, clarification.\n\n"
        )

        try:
            if not self.groq_api_key:
                raise ValueError("No Groq API key provided for GroqToolRouter.")
                
            from groq import Groq
            client = Groq(api_key=self.groq_api_key, max_retries=3)
            
            completion = client.chat.completions.create(
                model=self.groq_model,
                messages=[
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": text}
                ],
                temperature=0.0,
                response_format={"type": "json_object"},
            )
            content = completion.choices[0].message.content.strip()
            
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
            
            if intent == Intent.UNKNOWN.value and data.get("action") in ("like", "unlike", "save_album", "remove_album"):
                intent = Intent.SPOTIFY_LIKE.value
                tool = "spotify_like"
                
            return {
                "intent": intent,
                "tool": tool,
                "data": data,
                "confidence": float(payload.get("confidence", 0.75) or 0.75),
                "clarification": bool(payload.get("clarification", False)),
                "path": "llm_tool",
            }

        except Exception as e:
            logger.warning(f"Groq tool router failed: {e}. Falling back to offline tool extraction.")
            fallback_res = super().route(text)
            if fallback_res.get("intent") != Intent.UNKNOWN.value:
                return fallback_res
            return {"intent": Intent.UNKNOWN.value, "confidence": 0.0, "clarification": False, "path": "error"}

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
        groq_cfg = self.config.get("groq", {})
        classifier_model = ollama_cfg.get("classifier_model", "liquidai/lfm2.5-1.2b-instruct")
        tool_model = ollama_cfg.get("tool_model", "liquidai/lfm2.5-1.2b-instruct")
        host = ollama_cfg.get("host", "http://127.0.0.1:11434")

        groq_api_key = os.environ.get("GROQ_API_KEY") or groq_cfg.get("api_key", "")
        groq_model = groq_cfg.get("tool_model", "llama-3.1-8b-instant")

        self._classifier = GroqToolRouter(
            host=host, 
            classifier_model=classifier_model, 
            tool_model=tool_model,
            groq_api_key=groq_api_key, 
            groq_model=groq_model
        )
        
        self._rules = self._build_fast_rules()
        self._warmed_up = False

        logger.info(f"IntentRouter initialized: hybrid fast rules + classifier={classifier_model}, groq_tool={groq_model}")

    def _build_fast_rules(self):
        return [
            KeywordRule(
                "whatsapp_check",
                [r"^\s*(?:check\s+(?:my\s+)?messages|do\s+i\s+have\s+(?:any\s+)?(?:new\s+)?messages|any\s+(?:whatsapp\s+)?messages|who\s+texted\s+me|did\s+anyone\s+message\s+me(?:\s+on\s+whatsapp)?)\s*[.!?]*$"],
                Intent.WHATSAPP_CHECK,
                tool="whatsapp_check"
            ),
            KeywordRule(
                "whatsapp_show",
                [r"^\s*(?:show\s+me\s+(?:my\s+)?(?:recent\s+)?(?:whatsapp\s+)?notifications)\s*[.!?]*$"],
                Intent.WHATSAPP_CHECK,
                tool="whatsapp_check",
                data={"silent": True}
            ),
            KeywordRule(
                "whatsapp_open",
                [r"^\s*(?:show|open|launch)\s+whatsapp\s*[.!?]*$"],
                Intent.WHATSAPP_CHECK,
                confidence=0.98,
                tool="whatsapp_check",
                data={"action": "open"}
            ),
            KeywordRule(
                "whatsapp_open_notification",
                [
                    r"^\s*(?:open|show)\s+(?:it|this|that)\s+(?:to\s+me\s+)?(?:message\s+)?(?:on\s+)?whatsapp\s*[.!?]*$",
                    r"^\s*show\s+me\s+(?:this|that)\s+message\s+(?:on\s+)?whatsapp\s*[.!?]*$",
                ],
                Intent.WHATSAPP_CHECK,
                confidence=0.97,
                tool="whatsapp_check",
                data={"action": "open_notification"}
            ),
            KeywordRule(
                "whatsapp_open_chat",
                [r"^\s*show\s+me\s+(.+?)'s\s+messages\s+(?:on\s+)?whatsapp\s*[.!?]*$"],
                Intent.WHATSAPP_CHECK,
                confidence=0.96,
                tool="whatsapp_check",
                data={"action": "open_chat"}
            ),
            KeywordRule(
                "whatsapp_hide",
                [r"^\s*(?:close|hide|dismiss)\s+whatsapp\s*[.!?]*$"],
                Intent.WHATSAPP_CHECK,
                tool="whatsapp_check",
                data={"silent": True, "action": "close"}
            ),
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
                "save_album",
                [
                    r"^\s*(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?\b(?:like|save|favorite)\b\s+(?:this|the)\s+album\s*[.!?]*$",
                    r"^\s*(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?\badd\b\s+(?:this\s+|the\s+)?album\s+to\s+(?:my\s+)?(?:library|liked\s*songs?|like\s*songs?|liked|favorites)\s*[.!?]*$"
                ],
                Intent.SPOTIFY_LIKE,
                tool="spotify_save_album",
                data={"app": "spotify", "action": "save_album"},
            ),
            KeywordRule(
                "remove_album",
                [
                    r"^\s*(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?\b(?:unlike|remove|delete)\b\s+(?:this|the)\s+album\s*[.!?]*$",
                    r"^\s*(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?\bremove\b\s+(?:this\s+|the\s+)?album\s+from\s+(?:my\s+)?(?:library|liked\s*songs?|like\s*songs?|liked|favorites)\s*[.!?]*$"
                ],
                Intent.SPOTIFY_LIKE,
                tool="spotify_remove_album",
                data={"app": "spotify", "action": "remove_album"},
            ),
            KeywordRule(
                "like_song",
                [
                    r"^\s*(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?\b(?:like|favorite|save)\b(?:\s+it|\s+this\s+song|\s+the\s+song|\s+this\s+track|\s+the\s+track|\s+this|\s+that)?\s*[.!?]*$",
                    r"^\s*(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?\badd\b\s+(?:this\s+|the\s+)?(?:song\s+|track\s+|it\s+)?to\s+(?:my\s+)?(?:library|liked\s*songs?|like\s*songs?|liked|favorites)\s*[.!?]*$"
                ],
                Intent.SPOTIFY_LIKE,
                tool="spotify_like",
                data={"app": "spotify", "action": "like"},
            ),
            KeywordRule(
                "unlike_song",
                [
                    r"^\s*(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?\b(?:unlike|dislike|remove)\b(?:\s+it|\s+this\s+song|\s+the\s+song|\s+this\s+track|\s+the\s+track|\s+this|\s+that)?\s*[.!?]*$",
                    r"^\s*(?:please\s+)?(?:can\s+you\s+|could\s+you\s+)?\bremove\b\s+(?:this\s+|the\s+)?(?:song\s+|track\s+|it\s+)?from\s+(?:my\s+)?(?:library|liked\s*songs?|like\s*songs?|liked|favorites)\s*[.!?]*$"
                ],
                Intent.SPOTIFY_LIKE,
                tool="spotify_unlike",
                data={"app": "spotify", "action": "unlike"},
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
            KeywordRule(
                "calendar_list_fast",
                [
                    r"^\s*(?:what's|what\s+is)\s+on\s+(?:my\s+)?calendar(?:\s+today|\s+tomorrow|\s+this\s+week)?\s*\?*$",
                    r"^\s*(?:do\s+i\s+have\s+anything\s+on\s+my\s+calendar|check\s+my\s+calendar)\s*[.!?]*$",
                    r"^\s*(?:show|read)\s+(?:me\s+)?(?:my\s+)?calendar\s*[.!?]*$",
                ],
                Intent.CALENDAR_LIST,
                tool="calendar_list",
            ),
            KeywordRule(
                "browser_search_latest",
                [
                    r"(?:latest|recent|current)\s+.+\s+(?:news|updates|trends|developments|headlines)\s*$",
                    r"(?:latest|recent|current)\s+.+\s+in\s+.+\s*$",
                ],
                Intent.BROWSER_SEARCH,
                tool="browser_search",
            ),
            KeywordRule(
                "browser_search_next",
                [
                    r"(?:next|upcoming)\s+.+\s+(?:match|game|fixture|concert|event|show|movie|release)\s*$",
                    r"(?:when\s+(?:is|will|does|are))\s+.+",
                ],
                Intent.BROWSER_SEARCH,
                tool="browser_search",
            ),
            KeywordRule(
                "browser_search_explicit",
                [
                    r"^(?:search|google|look\s+up|find|research)\s+.+",
                    r"^(?:what\s+is|who\s+is|where\s+is|what's|what\s+are)\s+.+\?*$",
                    r"^(?:how\s+(?:does|do|can|is|are|long|far|tall|much|many))\s+.+",
                    r"^(?:tell\s+me\s+about)\s+.+",
                    r"^(?:explain|define)\s+.+",
                ],
                Intent.BROWSER_SEARCH,
                tool="browser_search",
            ),
            KeywordRule(
                "youtube_latest_video",
                [
                    r"^\s*(?:can\s+you\s+|could\s+you\s+|would\s+you\s+|please\s+|hey\s+atlas,?\s+)?(?:search\s+for\s+)?(?:play\s+)?(?:the\s+)?(?:latest|newest|most\s+recent)\s+(?:video|upload)\s+(?:from|by)\s+(.+?)\s*[.!?]*$",
                    r"^\s*(?:can\s+you\s+|could\s+you\s+|would\s+you\s+|please\s+|hey\s+atlas,?\s+)?(?:search\s+for\s+)?(?:what'?s?\s+the\s+)?(?:latest|newest|most\s+recent)\s+(?:video|upload)\s+(?:from|by)\s+(.+?)\s*[.!?]*$",
                    r"^\s*(?:can\s+you\s+|could\s+you\s+|would\s+you\s+|please\s+|hey\s+atlas,?\s+)?(?:search\s+for\s+)?(?:show\s+me\s+)?(?:the\s+)?(?:latest|newest|most\s+recent)\s+(?:video|upload)\s+(?:from|by)\s+(.+?)\s*[.!?]*$",
                ],
                Intent.YOUTUBE_SEARCH,
                confidence=0.98,
                tool="youtube_search_latest",
            ),
            KeywordRule(
                "youtube_latest_contextual",
                [
                    r"^\s*play\s+(?:their\s+)?latest\s+video\s*[.!?]*$",
                ],
                Intent.YOUTUBE_SEARCH,
                confidence=0.98,
                tool="youtube_search_latest",
                data={"contextual": True},
            ),
            KeywordRule(
                "youtube_search_general",
                [
                    r"^\s*(?:search|find)\s+(?:on\s+|in\s+)?youtube\s+(?:for\s+)?(.+?)\s*[.!?]*$",
                    r"^\s*look\s+up\s+(.+?)\s+on\s+youtube\s*[.!?]*$",
                ],
                Intent.YOUTUBE_SEARCH,
                confidence=0.98,
                tool="youtube_search",
            ),
            KeywordRule(
                "youtube_hot_mic_refine",
                [
                    r"(?i)(?:actually|search\s+for|find|look\s+for).*?(?:from|by)\s+(.+?)\s*[.!?]*$",
                ],
                Intent.YOUTUBE_SEARCH,
                confidence=0.98,
                tool="youtube_search_latest",
                data={"hot_mic": True},
            ),
            KeywordRule(
                "youtube_hot_mic_refine_simple",
                [
                    r"(?i)(?:actually|search\s+for|(?:find(?!\s+out\b))|look\s+for)\s+(?:the\s+)?(?:latest\s+)?(?:video\s+)?(?:from|by)?\s*(.+?)\s*[.!?]*$",
                ],
                Intent.YOUTUBE_SEARCH,
                confidence=0.98,
                tool="youtube_search_latest",
                data={"hot_mic": True},
            ),
            KeywordRule(
                "youtube_hot_mic_no",
                [
                    r"(?i)^(?:no|nah|nope|don'?t|skip|cancel)\b.*$",
                    r"(?i)\b(?:not\s+this\s+one|don'?t\s+need\s+to\s+play\s+it)\b"
                ],
                Intent.YOUTUBE_SEARCH,
                confidence=0.98,
                tool="youtube_stay_results",
                data={"hot_mic": True},
            ),
            KeywordRule(
                "youtube_hot_mic_yes",
                [
                    r"(?i)^(?:yes|yeah|yep|sure|ok|okay)\b.*$",
                    r"(?i)\b(?:play\s+it|that\s+one)\b"
                ],
                Intent.YOUTUBE_PLAY,
                confidence=0.98,
                tool="youtube_play_pip",
                data={"hot_mic": True},
            ),
            KeywordRule(
                "youtube_search_select_number",
                [
                    r"(?i)(?:play|open|the|pick|select|show|get)\s*(?:number\s*)?(\d+)(?:st|nd|rd|th)?\s*(?:one|result|video|option)?\s*$",
                    r"(?i)^(?:show\s+me\s+)?(?:the\s+)?(\d+)(?:st|nd|rd|th)?\s+(?:one|result|video|option)\s*$",
                    r"(?i)^(?:play\s+|open\s+|show\s+|pick\s+|select\s+)?(?:the\s+)?(?:number\s+)?(\d+)\s*$",
                    r"(?i)^(?:play\s+|open\s+|show\s+|pick\s+|select\s+)?(?:the\s+)?(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+(?:one|result|video|option)?\s*$",
                    r"(?i)^(?:the\s+)?(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+(?:one|result|video|option)?\s*$",
                ],
                Intent.YOUTUBE_SEARCH,
                confidence=0.95,
                tool="youtube_search_select",
                data={"hot_mic": True},
            ),
            KeywordRule(
                "youtube_pause_playback",
                [
                    r"^\s*pause\s+(?:the\s+)?(?:video|youtube)\s*[.!?]*$",
                ],
                Intent.YOUTUBE_PLAY,
                tool="youtube_pause",
            ),
            KeywordRule(
                "youtube_resume_playback",
                [
                    r"^\s*(?:resume|play)\s+(?:the\s+)?(?:video|youtube)\s*[.!?]*$",
                ],
                Intent.YOUTUBE_PLAY,
                tool="youtube_resume",
            ),
            KeywordRule(
                "youtube_next_video",
                [
                    r"^\s*(?:next|skip)\s+(?:video|youtube\s+video)\s*[.!?]*$",
                ],
                Intent.YOUTUBE_PLAY,
                tool="youtube_next",
            ),
            KeywordRule(
                "youtube_prev_video",
                [
                    r"^\s*(?:previous|prev)\s+(?:video|youtube\s+video)\s*[.!?]*$",
                ],
                Intent.YOUTUBE_PLAY,
                tool="youtube_prev",
            ),
            KeywordRule(
                "basic_chat",
                [
                    r"^\s*(?:hello|hi|hey|greetings|how\s*are\s*you|who\s*are\s*you|introduce\s*yourself|what\s*is\s*your\s*name|thanks|thank\s*you|good\s*(?:morning|afternoon|evening|night)|what's\s*up)\s*[.!?]*$",
                    r"^\s*(?:tell\s+me\s+about\s+yourself|who\s+am\s+i\s+talking\s+to|what\s+can\s+you\s+do)\s*[.!?]*$"
                ],
                Intent.GENERAL_CHAT,
                tool="general_chat",
            ),
            # === Window Management Fast Rules ===
            KeywordRule(
                "focus_window",
                [r"^\s*(?:focus|switch\s+to|open)\s+(.+?)\s*$"],
                Intent.DESKTOP_WINDOW,
                tool="desktop_window",
                data={"action": "focus"},
            ),
            KeywordRule(
                "minimize_window",
                [r"^\s*minimize\s+(.+?)\s*$", r"^\s*minimize\s*$"],
                Intent.DESKTOP_WINDOW,
                tool="desktop_window",
                data={"action": "minimize"},
            ),
            KeywordRule(
                "maximize_window",
                [r"^\s*maximize\s+(.+?)\s*$", r"^\s*maximize\s*$"],
                Intent.DESKTOP_WINDOW,
                tool="desktop_window",
                data={"action": "maximize"},
            ),
            KeywordRule(
                "restore_window",
                [r"^\s*restore\s+(.+?)\s*$", r"^\s*restore\s*$"],
                Intent.DESKTOP_WINDOW,
                tool="desktop_window",
                data={"action": "restore"},
            ),
            KeywordRule(
                "close_window",
                [r"^\s*close\s+(.+?)\s*$"],
                Intent.DESKTOP_WINDOW,
                tool="desktop_window",
                data={"action": "close"},
            ),
            KeywordRule(
                "list_windows",
                [r"^\s*(?:list|show)\s+(?:windows?|open\s+windows?|running\s+apps?)\s*$", r"^\s*what(?:'s| is)\s+(?:open|running)\s*$"],
                Intent.DESKTOP_WINDOW,
                tool="desktop_window",
                data={"action": "list"},
            ),
            KeywordRule(
                "tile_windows",
                [r"^\s*tile\s+(.+?)\s*$"],
                Intent.DESKTOP_WINDOW,
                tool="desktop_window",
                data={"action": "tile"},
            ),
            KeywordRule(
                "transparency_window",
                [r"^\s*(?:make|turn|set|toggle)\s+(?:the\s+)?(?:window\s+)?(?:transparent|transparency|opacity|opaque)\s*(?:on|off)?\s*[.!?]*$"],
                Intent.DESKTOP_WINDOW,
                tool="desktop_window",
                data={"action": "set_transparency", "alpha": "toggle"},
            ),
            # === System Telemetry Fast Rules ===
            KeywordRule(
                "system_stats",
                [r"^\s*(?:system\s+stats|pc\s+stats|cpu|memory|disk\s+usage|how\s+is\s+(?:my\s+)?(?:pc|system|computer))\s*[.!?]*$"],
                Intent.DESKTOP_SYSTEM,
                tool="desktop_system",
                data={"action": "stats"},
            ),
            KeywordRule(
                "active_window",
                [r"^\s*(?:what(?:'s| is)\s+(?:the\s+)?(?:active|current|foreground)\s+window|what(?:'s| is)\s+(?:on\s+top|running|open))\s*[.!?]*$"],
                Intent.DESKTOP_SYSTEM,
                tool="desktop_system",
                data={"action": "active_window"},
            ),
            KeywordRule(
                "app_running",
                [r"^\s*is\s+(.+?)\s+(?:running|open)\s*\??$"],
                Intent.DESKTOP_SYSTEM,
                tool="desktop_system",
                data={"action": "running"},
            ),
            # === Gmail Fast Rules ===
            KeywordRule(
                "gmail_check_inbox",
                [                r"^\s*(?:do\s+i\s+have\s+any\s+(?:new\s+)?(?:emails?|mail)|(?:any|new)\s+(?:emails?|mail)|check\s+(?:my\s+)?(?:inbox|emails?|mail)|(?:read|show)\s+(?:my\s+)?(?:inbox|emails?)|what'?s?\s+(?:in\s+)?(?:my\s+)?inbox)\s*[.!?]*$",
                r"^\s*check\s+(?:my\s+)?(?:inbox|emails?|mail)\b"],
                Intent.GMAIL_CHECK,
                tool="gmail_check",
            ),
            KeywordRule(
                "gmail_urgent",
                [r"^\s*(?:anything\s+urgent|is\s+there\s+anything\s+urgent|what'?s?\s+urgent|any\s+urgent\s+(?:email|mail)|triage)\s*[.!?]*$"],
                Intent.GMAIL_URGENT,
                tool="gmail_urgent",
            ),
            KeywordRule(
                "gmail_check_unread",
                [r"^\s*(?:are\s+there\s+any\s+unread\s+(?:emails?|mail)|(?:any|some)\s+unread\s+(?:emails?|mail)|do\s+i\s+have\s+any\s+unread\s+(?:emails?|mail)|show\s+(?:me\s+)?(?:my\s+)?unread\s+(?:emails?|mail)|check\s+(?:my\s+)?unread\s+(?:emails?|mail))\s*[.!?]*$"],
                Intent.GMAIL_CHECK,
                tool="gmail_check",
                data={"unread_only": True},
            ),
            KeywordRule(
                "gmail_read_email",
                [r"^\s*read\s+(?:me\s+)?(?:the\s+)?(?:latest|most\s+recent)?\s*email\s+from\s+(.+?)\s*[.!?]*$"],
                Intent.GMAIL_GET_MESSAGE,
                tool="gmail_get_message",
            ),
            KeywordRule(
                "gmail_reply",
                [r"^\s*reply\s+to\s+(?:that|this|the|an?\s+)email\s*(?:saying\s+(.+?))?\s*[.!?]*$"],
                Intent.GMAIL_REPLY,
                tool="gmail_reply",
            ),
            KeywordRule(
                "gmail_archive",
                [
                    r"^\s*(?:archive|trash)\s+(?:all\s+)?(.+?)\s*[.!?]*$",
                    r"^\s*delete\s+(?:all\s+)?(?:emails?|messages?|spam|newsletters?|promotions?)(?:\s+(?:from|about|with)\s+(.+?))?\s*[.!?]*$"
                ],
                Intent.GMAIL_BATCH_MODIFY,
                tool="gmail_batch_modify",
            ),
            # === Calendar Fast Rules ===
            KeywordRule(
                "calendar_today",
                [
                    r"^\s*(?:what(?:'s| is)\s+on|what\s+do\s+i\s+have|show|list)\s+(?:my\s+)?(?:calendar|schedule)\s+(?:today|for\s+today)\s*[.!?]*$",
                    r"^\s*(?:what|any)\s+(?:meetings|events|appointments)\s+(?:do\s+i\s+have\s+)?today\s*[.!?]*$",
                ],
                Intent.CALENDAR_LIST,
                tool="calendar_list",
                data={"action": "list_events", "period": "today"},
            ),
            KeywordRule(
                "calendar_tomorrow",
                [
                    r"^\s*(?:what(?:'s| is)\s+on|what\s+do\s+i\s+have|show|list)\s+(?:my\s+)?(?:calendar|schedule)\s+(?:tomorrow|for\s+tomorrow)\s*[.!?]*$",
                    r"^\s*(?:what|any)\s+(?:meetings|events|appointments)\s+(?:do\s+i\s+have\s+)?tomorrow\s*[.!?]*$",
                ],
                Intent.CALENDAR_LIST,
                tool="calendar_list",
                data={"action": "list_events", "period": "tomorrow"},
            ),
            KeywordRule(
                "calendar_this_week",
                [r"^\s*(?:what(?:'s| is)\s+on|what\s+do\s+i\s+have|show|list)\s+(?:my\s+)?(?:calendar|schedule)\s+(?:this\s+week|for\s+the\s+week)\s*[.!?]*$"],
                Intent.CALENDAR_LIST,
                tool="calendar_list",
                data={"action": "list_events", "period": "week"},
            ),
            KeywordRule(
                "calendar_free_slot",
                [r"^\s*(?:find|show|check)\s+(?:me\s+)?(?:a\s+|an?\s+)?free\s+(?:slot|time|hour|period|window)\s*[.!?]*$"],
                Intent.CALENDAR_FREEBUSY,
                tool="calendar_freebusy",
                data={"action": "freebusy", "period": "afternoon", "duration_minutes": 60},
            ),
            KeywordRule(
                "calendar_cancel",
                [r"^\s*(?:cancel|delete|remove|kill)\s+(?:my\s+|the\s+)?(.+?(?:meeting|event|call|appointment|standup|sync))\s*[.!?]*$"],
                Intent.CALENDAR_DELETE,
                tool="calendar_delete",
            ),
            KeywordRule(
                "calendar_create",
                [r"^\s*(?:schedule|create|set\s+up|book|plan|add|block)\s+.+(?:meeting|event|call|appointment|sync|standup|focus)\s*[.!?]*$"],
                Intent.CALENDAR_CREATE,
                tool="calendar_create",
                data={"action": "create_event"},
            ),
            KeywordRule(
                "calendar_set_reminder",
                [r"^\s*(?:remind|alert|notify)\s+me\s+(\d+)\s*(?:minute|min|minutes)s?\s+before\s+(?:my\s+)?(?:next\s+)?(?:meeting|event|call|appointment)\s*[.!?]*$"],
                Intent.CALENDAR_UPDATE,
                tool="calendar_update",
            ),
            KeywordRule(
                "tasks_create_fast",
                [
                    r"^\s*(?:add|create|make|put)\s+(.+?)\s+to\s+(?:my\s+)?tasks(?:\s+(?:due|by|for)\s+(.+?))?\s*[.!?]*$",
                ],
                Intent.TASKS_CREATE,
                tool="tasks_create",
            ),
            KeywordRule(
                "tasks_list_fast",
                [
                    r"^\s*(?:what\s+do\s+i\s+have\s+on\s+my\s+plate|what\s+are\s+my\s+tasks|list\s+(?:my\s+)?tasks)\s*[.!?]*$",
                ],
                Intent.TASKS_LIST,
                tool="tasks_list",
                data={"filter": "today"},
            ),
            KeywordRule(
                "tasks_list_completed_fast",
                [
                    r"^\s*show\s+(?:me\s+)?completed\s+tasks\s*[.!?]*$",
                ],
                Intent.TASKS_LIST,
                tool="tasks_list",
                data={"filter": "completed_today"},
            ),
            KeywordRule(
                "tasks_complete_fast",
                [
                    r"^\s*(?:mark|set|complete|check\s+off)\s+(.+?)\s+(?:as\s+)?(?:done|completed|finished|checked|off)\s*[.!?]*$",
                ],
                Intent.TASKS_COMPLETE,
                tool="tasks_complete",
            ),
            KeywordRule(
                "tasks_delete_fast",
                [
                    r"^\s*(?:delete|remove|kill|erase)\s+(?:the\s+|that\s+)?(?:task\s+(?:called\s+|named\s+|titled\s+)?)?['\"]?(.+?)['\"]?\s+task\s*[.!?]*$",
                    r"^\s*(?:delete|remove|kill|erase)\s+(?:the\s+|that\s+)?task\s+(?:called\s+|named\s+|titled\s+)?['\"]?(.+?)['\"]?\s*[.!?]*$",
                ],
                Intent.TASKS_DELETE,
                tool="tasks_delete",
            ),
            KeywordRule(
                "tasks_move_fast",
                [
                    r"^\s*(?:move|transfer)\s+(.+?)\s+to\s+(?:my\s+)?(.+?)\s+list\s*[.!?]*$",
                ],
                Intent.TASKS_MOVE,
                tool="tasks_move",
            ),
        ]

    URGENT_RULES = {
        "stop",
        "pause_media", "resume_media", "next_track", "previous_track",
        "volume_up", "volume_down", "mute", "unmute",
        "youtube_pause_playback", "youtube_resume_playback",
        "youtube_next_video", "youtube_prev_video",
        "basic_chat",
        "persona_butler", "persona_friend",
        "whatsapp_open", "whatsapp_hide",
    }

    def _match_rules(self, text, rule_names=None):
        best_match = None
        highest_confidence = 0.0
        best_match_obj = None

        rules_to_check = (
            [r for r in self._rules if r.name in rule_names]
            if rule_names
            else self._rules
        )

        for rule in rules_to_check:
            match = rule.match(text)
            if match and rule.confidence > highest_confidence:
                highest_confidence = rule.confidence
                best_match = rule
                best_match_obj = match

        return best_match, best_match_obj

    def _extract_rule_data(self, best_match, best_match_obj, text):
        data = dict(best_match.data)
        if best_match.name == "set_volume":
            level = max(0, min(100, int(best_match_obj.group("level"))))
            data = {"app": "system", "action": "volume_set", "level": level}
        elif best_match.name == "whatsapp_open_chat":
            recipient = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            data = {"action": "open_chat", "recipient": recipient}
        elif best_match.name in ("focus_window", "minimize_window", "maximize_window", "restore_window", "close_window"):
            target = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            data = {"action": data.get("action"), "target": target}
        elif best_match.name == "tile_windows":
            apps = [a.strip() for a in best_match_obj.group(1).split(" and ")]
            data = {"action": "tile", "targets": apps}
        elif best_match.name == "app_running":
            target = best_match_obj.group(1).strip()
            data = {"action": "running", "target": target}
        elif best_match.name == "gmail_read_email":
            from_addr = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            data = {"action": "get_message", "from": from_addr}
        elif best_match.name == "gmail_reply":
            body = best_match_obj.group(1).strip() if best_match_obj.lastindex and best_match_obj.group(1) else ""
            data = {"action": "reply"}
            if body:
                data["body"] = body
        elif best_match.name == "gmail_archive":
            query = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            data = {"action": "batch_modify", "query": query, "batch_action": "archive"}
            if "trash" in text.lower() or "delete" in text.lower():
                data["batch_action"] = "trash"
        elif best_match.name == "calendar_cancel":
            query = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            data = {"action": "delete_event", "query": query}
        elif best_match.name == "calendar_set_reminder":
            minutes = int(best_match_obj.group(1)) if best_match_obj.lastindex else 15
            data = {"action": "set_reminder", "minutes_before": minutes}
        elif best_match.name == "tasks_create_fast":
            title = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            due = best_match_obj.group(2).strip() if best_match_obj.lastindex and len(best_match_obj.groups()) >= 2 and best_match_obj.group(2) else ""
            data = {"action": "create_task", "title": title}
            if due:
                data["due"] = due
        elif best_match.name == "tasks_complete_fast":
            title = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            data = {"action": "complete_task", "title": title}
        elif best_match.name == "tasks_delete_fast":
            title = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            data = {"action": "delete_task", "title": title}
        elif best_match.name == "tasks_move_fast":
            title = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            target_list = best_match_obj.group(2).strip() if best_match_obj.lastindex and len(best_match_obj.groups()) >= 2 and best_match_obj.group(2) else ""
            data = {"action": "move_task", "title": title, "target_list": target_list}
        elif best_match.name == "youtube_latest_video":
            channel = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            data = {"channel": channel}
        elif best_match.name in ("youtube_hot_mic_refine", "youtube_hot_mic_refine_simple"):
            channel = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            data = {"channel": channel, "hot_mic": True}
        elif best_match.name == "youtube_search_general":
            query = best_match_obj.group(1).strip() if best_match_obj.lastindex else ""
            data = {"query": query}
        elif best_match.name == "youtube_search_select_number":
            ordinal_map = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
                           "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}
            if best_match_obj.lastindex:
                raw = best_match_obj.group(1).strip().lower() if best_match_obj.group(1) else ""
                if raw in ordinal_map:
                    data["result_num"] = ordinal_map[raw]
                elif raw.isdigit():
                    data["result_num"] = int(raw)
        return data

    def _build_fast_result(self, best_match, data, text):
        if text and best_match.name in ("pause_media", "youtube_pause_playback"):
            return {
                "intent": Intent.YOUTUBE_PLAY.value,
                "tool": "youtube_pause",
                "data": {},
                "confidence": best_match.confidence,
                "clarification": best_match.requires_confirmation,
                "matched_rule": best_match.name,
                "path": "fast",
            }
        if text and best_match.name in ("resume_media", "youtube_resume_playback"):
            return {
                "intent": Intent.YOUTUBE_PLAY.value,
                "tool": "youtube_resume",
                "data": {},
                "confidence": best_match.confidence,
                "clarification": best_match.requires_confirmation,
                "matched_rule": best_match.name,
                "path": "fast",
            }
        if text and best_match.name in ("next_track", "youtube_next_video"):
            return {
                "intent": Intent.YOUTUBE_PLAY.value,
                "tool": "youtube_next",
                "data": {},
                "confidence": best_match.confidence,
                "clarification": best_match.requires_confirmation,
                "matched_rule": best_match.name,
                "path": "fast",
            }
        if text and best_match.name in ("previous_track", "youtube_prev_video"):
            return {
                "intent": Intent.YOUTUBE_PLAY.value,
                "tool": "youtube_prev",
                "data": {},
                "confidence": best_match.confidence,
                "clarification": best_match.requires_confirmation,
                "matched_rule": best_match.name,
                "path": "fast",
            }
        return None

    def classify(self, text, hot_mic=False, youtube_active=False):
        text = text.strip()
        if not text:
            return {"intent": Intent.UNKNOWN.value, "confidence": 0.0, "clarification": False}

        # Hot-mic path: fast rules only (need instant yes/no/refine during active session)
        if hot_mic:
            hot_mic_rules = {"youtube_hot_mic_yes", "youtube_hot_mic_no",
                             "youtube_hot_mic_refine", "youtube_hot_mic_refine_simple",
                             "youtube_search_select_number"}
            best_match, best_match_obj = self._match_rules(text, hot_mic_rules)
            if best_match:
                data = self._extract_rule_data(best_match, best_match_obj, text)
                logger.info(f"Hot-mic fast route: {best_match.name} -> {best_match.intent.value}, data={data}")
                return {
                    "intent": best_match.intent.value,
                    "tool": best_match.tool or best_match.intent.value,
                    "data": data,
                    "confidence": best_match.confidence,
                    "clarification": best_match.requires_confirmation,
                    "matched_rule": best_match.name,
                    "path": "fast",
                }
            return {
                "intent": Intent.CLARIFICATION.value,
                "tool": "youtube_ambiguous",
                "data": {},
                "confidence": 1.0,
                "clarification": True,
                "matched_rule": "youtube_hot_mic_ambiguous",
                "path": "fast",
            }

        # Non-hot-mic: LLM first, fast rules as fallback

        # Step 1: Check urgent fast rules (stop, playback controls, volume, chat)
        urgent_match, urgent_obj = self._match_rules(text, self.URGENT_RULES)
        if urgent_match:
            data = self._extract_rule_data(urgent_match, urgent_obj, text)
            # Check if this is a YouTube playback control while video is active
            if youtube_active:
                result = self._build_fast_result(urgent_match, data, text)
                if result:
                    return result
            logger.info(f"Urgent fast route: {urgent_match.name} -> {urgent_match.intent.value}, data={data}")
            return {
                "intent": urgent_match.intent.value,
                "tool": urgent_match.tool or urgent_match.intent.value,
                "data": data,
                "confidence": urgent_match.confidence,
                "clarification": urgent_match.requires_confirmation,
                "matched_rule": urgent_match.name,
                "path": "fast",
            }

        # Step 2: Consult LLM (Groq)
        llm_result = self._classifier.route(text)
        logger.info(
            f"LLM tool route: intent={llm_result.get('intent')}, "
            f"tool={llm_result.get('tool')}, data={llm_result.get('data')}"
        )

        llm_intent = llm_result.get("intent", Intent.UNKNOWN.value)
        llm_confidence = llm_result.get("confidence", 0.0)

        # Step 3: If LLM is confident, use its result
        known_tools = {"youtube_search_latest", "youtube_search", "youtube_play",
                       "browser_search", "browser_open_url",
                       "spotify_play", "spotify_control", "spotify_like",
                       "whatsapp_open", "whatsapp_close",
                       "whatsapp_open_notification", "whatsapp_open_chat"}
        llm_tool = llm_result.get("tool", "")
        is_known_tool = llm_tool in known_tools
        if (llm_intent != Intent.UNKNOWN.value and llm_confidence >= 0.7) or \
           (is_known_tool and llm_confidence >= 0.7):
            return llm_result

        # Step 4: LLM failed or low confidence — fall back to fast rules
        logger.info(f"LLM confidence too low ({llm_confidence}), falling back to fast rules...")
        fallback_match, fallback_obj = self._match_rules(text)
        if fallback_match:
            data = self._extract_rule_data(fallback_match, fallback_obj, text)
            if youtube_active:
                result = self._build_fast_result(fallback_match, data, text)
                if result:
                    return result
            logger.info(f"Fallback fast route: {fallback_match.name} -> {fallback_match.intent.value}, data={data}")
            return {
                "intent": fallback_match.intent.value,
                "tool": fallback_match.tool or fallback_match.intent.value,
                "data": data,
                "confidence": fallback_match.confidence,
                "clarification": fallback_match.requires_confirmation,
                "matched_rule": fallback_match.name,
                "path": "fast_fallback",
            }

        # Step 5: Nothing worked — return LLM result as-is (even if low confidence)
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
