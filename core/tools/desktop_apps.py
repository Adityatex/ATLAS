import re


APP_ALIASES = {
    "calculator": ["calc", "calculator"],
    "notepad": ["notepad", "notepad++", "editor"],
    "terminal": ["terminal", "cmd", "command prompt", "powershell", "console"],
    "discord": ["discord"],
    "spotify": ["spotify"],
    "whatsapp": ["whatsapp"],
    "valorant": ["valorant"],
    "brave": ["brave", "brave browser"],
    "vscode": ["vscode", "visual studio code", "code", "vs code"],
    "chrome": ["chrome", "google chrome", "browser"],
    "settings": ["settings", "control panel", "system settings"],
    "bluetooth": ["bluetooth settings", "bluetooth"],
}

HOTKEY_ALIASES = {
    "copy": ["copy"],
    "paste": ["paste"],
    "save": ["save"],
    "volume_up": ["volume up", "vol up"],
    "volume_down": ["volume down", "vol down"],
    "mute": ["mute", "volume mute"],
    "unmute": ["unmute"],
    "next_track": ["next track", "next song", "skip"],
    "prev_track": ["prev track", "previous track", "previous song"],
    "play_pause": ["play/pause", "play pause", "toggle play"],
    "enter": ["enter"],
}

WORKFLOW_ALIASES = {
    "quick note": ["quick note", "quicknote", "fast note"],
    "open browser": ["open browser", "launch browser", "start browser"],
}


class DesktopAppIntent:
    def __init__(self, app, action, data=None, original_text=""):
        self.app = app
        self.action = action
        self.data = data or {}
        self.original_text = original_text

    def to_dict(self):
        return {
            "app": self.app,
            "action": self.action,
            "data": dict(self.data),
            "original_text": self.original_text,
        }

    def __repr__(self):
        return f"DesktopAppIntent(app={self.app!r}, action={self.action!r}, data={self.data!r})"


def parse_desktop_app_intent(text):
    if not text or not text.strip():
        return None

    text_clean = text.strip()

    spotify_result = _parse_spotify(text_clean)
    if spotify_result:
        return spotify_result

    whatsapp_result = _parse_whatsapp(text_clean)
    if whatsapp_result:
        return whatsapp_result

    volume_result = _parse_volume(text_clean)
    if volume_result:
        return volume_result

    hotkey_result = _parse_hotkey(text_clean)
    if hotkey_result:
        return hotkey_result

    file_result = _parse_file_op(text_clean)
    if file_result:
        return file_result

    workflow_result = _parse_workflow(text_clean)
    if workflow_result:
        return workflow_result

    launch_result = _parse_app_launch(text_clean)
    if launch_result:
        return launch_result

    window_result = _parse_window_control(text_clean)
    if window_result:
        return window_result

    return None


def _parse_spotify(text):
    lower = text.lower()

    if re.search(r"\bplay\s+album\b", lower):
        m = re.search(r"\bplay\s+album\s+(.+?)(?:\s+by\s+|\s*$)", lower)
        if m:
            query = m.group(1).strip()
            artist = None
            if " by " in query:
                parts = query.split(" by ", 1)
                query = parts[0].strip()
                artist = parts[1].strip()
            data = {"query": query, "type": "album"}
            if artist:
                data["artist"] = artist
            return DesktopAppIntent("spotify", "play_album", data, text)

    m = re.search(r"\b(?:save|like|favorite)\s+album\s+(.+?)(?:\s+to\s+(?:my\s+)?library\s*)?$", lower)
    if m:
        return DesktopAppIntent("spotify", "save_album", {"query": m.group(1).strip()}, text)

    m = re.search(r"\b(?:remove|unlike|dislike)\s+album\s+(.+?)(?:\s+from\s+(?:my\s+)?library\s*)?$", lower)
    if m:
        return DesktopAppIntent("spotify", "remove_album", {"query": m.group(1).strip()}, text)

    if re.search(r"\b(?:like|save|favorite)\s+(?:this|the)\s+album\b", lower):
        return DesktopAppIntent("spotify", "save_album", {}, text)
    if re.search(r"\b(?:unlike|remove|dislike)\s+(?:this|the)\s+album\b", lower):
        return DesktopAppIntent("spotify", "remove_album", {}, text)

    like_song_triggers = [
        r"^(?:please\s+)?(?:could\s+you\s+)?(like|favorite|save)(?:\s+it)?$",
        r"\blike\s+(this|the)\s+(song|track)\b",
        r"\bfavorite\s+(this|the)\s+(song|track)\b",
        r"\bsave\s+(this|the)\s+(song|track)\b",
        r"\badd\s+(?:this\s+|the\s+)?(?:song\s+|track\s+|album\s+|it\s+)?(?:or\s+album\s+)?to\s+(my\s+)?(library|liked)\b",
    ]
    for pat in like_song_triggers:
        if re.search(pat, lower):
            return DesktopAppIntent("spotify", "like", {}, text)

    unlike_song_triggers = [
        r"^(?:please\s+)?(?:could\s+you\s+)?(unlike|dislike|remove)(?:\s+it)?$",
        r"\bunlike\s+(this|the)\s+(song|track)\b",
        r"\bdislike\s+(this|the)\s+(song|track)\b",
        r"\bremove\s+(this\s+|it\s+)?from\s+(my\s+)?(library|liked)\b",
    ]
    for pat in unlike_song_triggers:
        if re.search(pat, lower):
            return DesktopAppIntent("spotify", "unlike", {}, text)

    control_patterns = [
        (r"\bnext\s+(track|song)\b", "next"),
        (r"\bprevious\s+(track|song)\b", "previous"),
        (r"\bprev\s+(track|song)\b", "previous"),
        (r"\bshuffle\s+on\b", "shuffle_on"),
        (r"\bshuffle\s+off\b", "shuffle_off"),
        (r"\brepeat\s+on\b", "repeat_on"),
        (r"\brepeat\s+off\b", "repeat_off"),
    ]
    for pat, action in control_patterns:
        if re.search(pat, lower):
            return DesktopAppIntent("spotify", action, {}, text)

    play_patterns = [
        r"\bplay\s+(.+?)\s+by\s+(.+?)\s*$",
        r"\bopen\s+spotify\s+and\s+play\s+(.+?)\s*$",
        r"\bplay\s+(?:something|music|a\s+song)\s*(?:by\s+(.+?))?\s*$",
        r"\bplay\s+(.+?)\s*$",
        r"\bresume\s+(?:music|spotify|playback)?\s*$",
        r"\bplay\s+music\s*$",
        r"\bplay\s+spotify\s*$",
    ]
    is_spotify_mention = "spotify" in lower or "music" in lower or "song" in lower or "track" in lower or "play" in lower

    for pat in play_patterns:
        m = re.search(pat, lower)
        if m:
            groups = m.groups()
            if len(groups) >= 2 and groups[0] and groups[1]:
                return DesktopAppIntent(
                    "spotify", "play",
                    {"query": groups[0].strip(), "type": "track", "artist": groups[1].strip()},
                    text,
                )
            if len(groups) > 0 and groups[0] and groups[0].strip():
                query = groups[0].strip()
                return DesktopAppIntent(
                    "spotify", "play",
                    {"query": query, "type": "track"},
                    text,
                )

    if re.search(r"\b(resume|play)\b", lower) and is_spotify_mention:
        return DesktopAppIntent("spotify", "resume", {}, text)

    if re.search(r"\bpause\b", lower) and is_spotify_mention:
        return DesktopAppIntent("spotify", "pause", {}, text)

    if re.search(r"\bstop\b", lower) and is_spotify_mention:
        return DesktopAppIntent("spotify", "pause", {}, text)

    return None


def _parse_whatsapp(text):
    lower = text.lower()
    wa_keywords = {"whatsapp", "send", "message", "text", "reply", "whatsapp'd", "wa"}
    if not any(kw in lower for kw in wa_keywords):
        return None

    # Pattern 1: send a message/text to <recipient> saying/that <message>
    m = re.search(
        r"(?:send|message|text|reply|whatsapp)\s+(?:a\s+)?(?:whatsapp\s+)?(?:message|text|msg)\s+to\s+(.+?)\s+(?:saying|that)\s+(.+?)\s*$",
        text,
        re.IGNORECASE,
    )
    if m:
        recipient = m.group(1).strip()
        message = m.group(2).strip()
        return DesktopAppIntent(
            "whatsapp", "send",
            {"recipient": recipient, "message": message},
            text,
        )

    # Pattern 2: send/message/text/reply/whatsapp <recipient> saying/that <message>
    # (direct form, no "a message to" intermediary)
    m = re.search(
        r"(?:send|message|text|reply|whatsapp)\s+(.+?)\s+(?:saying|that)\s+(.+?)\s*$",
        text,
        re.IGNORECASE,
    )
    if m:
        recipient = m.group(1).strip()
        message = m.group(2).strip()
        return DesktopAppIntent(
            "whatsapp", "send",
            {"recipient": recipient, "message": message},
            text,
        )

    # Pattern 3: send/message a whatsapp message/text to <recipient> (no message body)
    m = re.search(
        r"(?:send|message)\s+(?:a\s+)?(?:whatsapp\s+)?(?:message|text)\s+to\s+(.+?)$",
        text,
        re.IGNORECASE,
    )
    if m:
        recipient = m.group(1).strip()
        return DesktopAppIntent(
            "whatsapp", "send",
            {"recipient": recipient, "message": ""},
            text,
        )

    # Pattern 4: send <quoted message> to <recipient> (requires actual quotes)
    m = re.search(
        r"(?:send|message|text)\s+(?:\"(.+?)\"|'(.+?)')\s+to\s+(.+?)$",
        text,
        re.IGNORECASE,
    )
    if m:
        message = m.group(1) or m.group(2)
        recipient = m.group(3).strip()
        return DesktopAppIntent(
            "whatsapp", "send",
            {"recipient": recipient, "message": message},
            text,
        )

    # Pattern 5: open/show/launch whatsapp
    if re.search(r"\b(?:open|show|launch)\s+whatsapp\b", lower):
        return DesktopAppIntent("whatsapp", "open", {}, text)

    # Pattern 5b: close/hide whatsapp
    if re.search(r"\b(?:close|hide|dismiss)\s+whatsapp\b", lower):
        return DesktopAppIntent("whatsapp", "close", {"action": "close"}, text)

    # Pattern 6: send <short> to <recipient> (fallback)
    m = re.search(r"\bsend\s+(.+?)\s+to\s+(.+?)$", text, re.IGNORECASE)
    if m:
        return DesktopAppIntent(
            "whatsapp", "send",
            {"recipient": m.group(2).strip(), "message": m.group(1).strip()},
            text,
        )

    return None


def _parse_volume(text):
    lower = text.lower()

    if re.search(r"\bmute\b", lower):
        return DesktopAppIntent("system", "volume_mute", {}, text)
    if re.search(r"\bunmute\b", lower):
        return DesktopAppIntent("system", "volume_unmute", {}, text)

    m = re.search(r"\bset\s+volume\s+to\s+(\d+)\s*%?", lower)
    if m:
        level = max(0, min(100, int(m.group(1))))
        return DesktopAppIntent("system", "volume_set", {"level": level}, text)

    if re.search(r"\bvolume\s+up\b", lower):
        return DesktopAppIntent("system", "volume_up", {}, text)
    if re.search(r"\bvolume\s+down\b", lower):
        return DesktopAppIntent("system", "volume_down", {}, text)

    return None


def _parse_hotkey(text):
    lower = text.lower()
    m = re.search(r"\bpress\s+(.+?)$", lower)
    if not m:
        return None
    key = m.group(1).strip()
    for canonical, aliases in HOTKEY_ALIASES.items():
        if key in aliases:
            return DesktopAppIntent("system", "hotkey", {"key": canonical}, text)
    return DesktopAppIntent("system", "hotkey", {"key": key}, text)


def _parse_file_op(text):
    lower = text.lower()

    m = re.search(r"\bcreate\s+(?:folder|directory)\s+(?:named\s+|called\s+)?(.+?)$", lower)
    if m:
        return DesktopAppIntent("filesystem", "create_folder", {"name": m.group(1).strip()}, text)

    m = re.search(r"\bdelete\s+(?:file|folder|directory)\s+(?:named\s+|called\s+)?(.+?)$", lower)
    if m:
        return DesktopAppIntent("filesystem", "delete", {"path": m.group(1).strip()}, text)

    m = re.search(r"\b(?:open|launch)\s+(?:folder|directory)\s+(?:named\s+|called\s+)?(.+?)$", lower)
    if m:
        return DesktopAppIntent("filesystem", "open_folder", {"path": m.group(1).strip()}, text)

    return None


def _parse_workflow(text):
    lower = text.lower()
    m = re.search(r"\blaunch\s+workflow\s+(.+?)$", lower)
    if m:
        name = m.group(1).strip()
        for canonical, aliases in WORKFLOW_ALIASES.items():
            if name in aliases:
                return DesktopAppIntent("system", "workflow", {"workflow": canonical}, text)
        return DesktopAppIntent("system", "workflow", {"workflow": name}, text)
    return None


def _parse_app_launch(text):
    lower = text.lower()

    m = re.search(r"\bopen\s+(.+?)$", lower)
    if not m:
        return None

    app_query = m.group(1).strip()
    for canonical, aliases in APP_ALIASES.items():
        if app_query in aliases or app_query == canonical:
            return DesktopAppIntent("app", "launch", {"app": canonical}, text)

    if app_query:
        return DesktopAppIntent("app", "launch", {"app": app_query}, text)

    return None


def _parse_window_control(text):
    lower = text.lower()
    
    # Transparency
    m = re.search(r"\b(?:make|turn|set)\b.*\b(?:transparent|transparency|opacity|opaque)\b", lower)
    if m:
        alpha = 220
        if "opaque" in lower or "off" in lower or "disable" in lower:
            alpha = 255
        elif "toggle" in lower:
            alpha = "toggle"
            
        target = "active"
        if "spotify" in lower:
            target = "spotify"
        elif "browser" in lower or "chrome" in lower or "brave" in lower:
            target = "browser"
            
        return DesktopAppIntent("desktop", "set_transparency", {"target": target, "alpha": alpha}, text)
        
    if re.search(r"\btoggle\b.*\b(?:transparent|transparency|opacity)\b", lower):
        return DesktopAppIntent("desktop", "set_transparency", {"target": "active", "alpha": "toggle"}, text)
        
    return None

