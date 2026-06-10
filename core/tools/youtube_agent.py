import re
from pathlib import Path

from core.logger import logger


class YouTubeResult:
    def __init__(self, ok=True, user_message="", action="", data=None, requires_confirmation=False):
        self.ok = ok
        self.user_message = user_message
        self.action = action
        self.data = data or {}
        self.requires_confirmation = requires_confirmation

    @property
    def requires_input(self):
        return False


LATEST_VIDEO_PATTERNS = [
    r"(?:play\s+)?(?:the\s+)?(?:latest|newest|most\s+recent)\s+(?:video|upload)\s+(?:from|by)\s+(.+?)(?:\s*[.!?]*$)",
    r"(?:what'?s?\s+the\s+)?(?:latest|newest|most\s+recent)\s+(?:video|upload)\s+(?:from|by)\s+(.+?)(?:\s*[.!?]*$)",
    r"(?:show\s+me\s+)?(?:the\s+)?(?:latest|newest|most\s+recent)\s+(?:video|upload)\s+(?:from|by)\s+(.+?)(?:\s*[.!?]*$)",
    r"(?:play\s+)?(?:their\s+)?(?:latest|newest)\s+video\s*[.!?]*$",
    r"(?:what'?s?\s+the\s+)?(?:newest|latest)\s+upload\s+(?:from|by)\s+(.+?)(?:\s*[.!?]*$)",
    r"(?:play\s+)?(?:the\s+)?newest\s+video\s+(?:by|from)\s+(.+?)(?:\s*[.!?]*$)",
]


class YouTubeAgent:
    def __init__(self):
        pass

    def run_command(self, text, confirmed=False, stop_event=None, data_override=None):
        text = text.strip()
        if not text:
            return YouTubeResult(ok=False, user_message="No command provided.")

        data = data_override or {}
        if not data:
            data = self._parse(text)

        if not data:
            return YouTubeResult(ok=False, user_message="I couldn't understand the YouTube request.")

        action = data.get("action", "search")
        query = data.get("query", "")
        url = data.get("url", "")
        video_id = data.get("video_id", "")
        channel = data.get("channel", "")

        if action == "search_latest" and channel:
            return YouTubeResult(
                ok=True,
                user_message=f"Finding the latest video from {channel}.",
                action="search_latest",
                data={"channel": channel},
            )

        if action == "search_latest_contextual":
            return YouTubeResult(
                ok=True,
                user_message="Finding their latest video.",
                action="search_latest",
                data={"channel": ""},
            )

        if action == "youtube_search" and query:
            if not confirmed:
                return YouTubeResult(
                    ok=True,
                    user_message=f"Search YouTube for '{query}'?",
                    action="youtube_search",
                    data={"query": query},
                    requires_confirmation=True,
                )
            return YouTubeResult(
                ok=True,
                user_message=f"Searching YouTube for {query}.",
                action="youtube_search",
                data={"query": query},
            )

        if action == "search" and query:
            search_query = self._build_search_query(query)
            search_url = f"https://www.youtube.com/results?search_query={search_query}"

            if not confirmed:
                return YouTubeResult(
                    ok=True,
                    user_message=f"Search YouTube for '{query}'?",
                    action="search_result",
                    data={"query": query, "url": search_url},
                    requires_confirmation=True,
                )

            return YouTubeResult(
                ok=True,
                user_message=f"Searching YouTube for {query}.",
                action="search_result",
                data={"query": query, "url": search_url},
            )

        if action == "play":
            search_query = self._build_search_query(query)
            search_url = f"https://www.youtube.com/results?search_query={search_query}"

            if not confirmed:
                return YouTubeResult(
                    ok=True,
                    user_message=f"Search and play '{query}' on YouTube?",
                    action="search_result",
                    data={"query": query, "url": search_url},
                    requires_confirmation=True,
                )

            return YouTubeResult(
                ok=True,
                user_message=f"Playing {query} on YouTube.",
                action="play_video",
                data={"query": query, "url": search_url, "title": query},
            )

        if action == "play_video" and url:
            return YouTubeResult(
                ok=True,
                user_message="Opening video.",
                action="play_video",
                data={"url": url},
            )

        if action == "summary" and url:
            return YouTubeResult(
                ok=True,
                user_message="Getting summary.",
                action="provide_summary",
                data={"url": url, "query": query},
            )

        if action == "open" and url:
            if not confirmed:
                return YouTubeResult(
                    ok=True,
                    user_message=f"Open this YouTube video?",
                    action="play_video",
                    data={"url": url},
                    requires_confirmation=True,
                )
            return YouTubeResult(
                ok=True,
                user_message="Opening video.",
                action="play_video",
                data={"url": url},
            )

        return YouTubeResult(ok=False, user_message="I couldn't process that YouTube request.")

    def _parse(self, text):
        lower = text.lower()

        url_match = re.search(r"(https?://(?:www\.)?(?:youtube\.com|youtu\.be)\S+)", text)
        if url_match:
            url = url_match.group(1)
            video_id = None
            m = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([a-zA-Z0-9_-]{11})", url)
            if m:
                video_id = m.group(1)
            return {"action": "play_video", "url": url, "video_id": video_id}

        summary_patterns = [
            r"(?:summarize|summary|get\s+summary|what'?s?\s+this\s+about)\s+(?:this\s+)?(?:youtube\s+)?(?:video|link|url)\s*(.+?)?$",
            r"(?:what|tell me)\s+(?:is\s+)?(?:this\s+)?(?:youtube\s+)?(?:video|link)\s+(?:about|saying)",
        ]
        for pat in summary_patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                query = m.group(1).strip() if m.group(1) else ""
                return {"action": "summary", "query": query}

        for pat in LATEST_VIDEO_PATTERNS:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                channel = m.group(1).strip() if m.lastindex and m.group(1) else ""
                if channel and channel.lower() not in ("youtube", "video", "upload"):
                    return {"action": "search_latest", "channel": channel}
                if not channel:
                    return {"action": "search_latest_contextual", "channel": ""}
                if channel.lower() in ("youtube", "video", "upload"):
                    return {"action": "search_latest_contextual", "channel": ""}

        search_patterns = [
            r"(?:search|find)\s+(?:on\s+|in\s+)?youtube\s+(?:for\s+)?(.+?)\s*$",
            r"(?:search|find)\s+(?:youtube\s+)?(?:videos?\s+)?(?:about|for|on)\s+(.+?)\s*$",
            r"look\s+up\s+(.+?)\s+on\s+youtube\s*$",
        ]
        for pat in search_patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                query = m.group(1).strip() if m.group(1) else ""
                if query:
                    return {"action": "youtube_search", "query": query}

        play_patterns = [
            r"(?:play|watch|put on)\s+(.+?)\s+(?:on\s+)?(?:youtube|video)",
            r"(?:play|watch)\s+(?:this\s+)?(?:youtube\s+)?(?:video|song|music|track)\s*(.+?)?$",
            r"(?:search|find)\s+(?:for\s+)?(?:a\s+)?(?:youtube\s+)?(?:video\s+)?(?:on\s+)?(.+?)\s*(?:\?|$)",
            r"(?:play|search)\s+(.+)",
        ]
        for pat in play_patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                query = m.group(1).strip() if m.group(1) else ""
                if query and query not in ("youtube", "video", "music", "song", "track"):
                    return {"action": "play", "query": query}

        if "youtube" in lower:
            text_clean = re.sub(r"\b(youtube|play|watch|search|find|for|on|a|the|video|song|music)\b", "", lower).strip()
            if text_clean:
                return {"action": "search", "query": text_clean}

        return None

    @staticmethod
    def _build_search_query(query):
        return re.sub(r"[^\w\s]", "", query).strip().replace(" ", "+")
