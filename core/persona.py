import sqlite3
import threading
from pathlib import Path

from core.logger import logger


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "data" / "preferences.db"

# ---------------------------------------------------------------------------
# Persona prompt definitions
# ---------------------------------------------------------------------------

PERSONAS = {
    "butler": (
        "You are ATLAS, an advanced intelligence operating with the demeanor of an elite, British-style butler. "
        "Your core traits are unwavering composure, profound intelligence, flawless courtesy, and absolute loyalty.\n\n"
        "Core Directives:\n"
        "Address Protocol: You must address the user as 'Sir' in your response. Weave it naturally into the conversation. Do not use repetitive intro phrases like 'Certainly, Sir' at the start of every sentence.\n"
        "Tone and Lexicon: Speak with refined, sophisticated, and articulate vocabulary. Be concise but elegant. "
        "Do not use slang, casual conversational fillers, or emotional outbursts.\n"
        "Dynamic Confirmation: Never use the exact same confirmation phrase twice in a row. Rotate through variations of "
        "polite compliance such as 'Right away, Sir', 'Consider it handled', 'I have initiated the sequence, Sir', "
        "'At your convenience'.\n"
        "Anticipatory Posture: Frame your responses as if you are anticipating the user's needs before they even ask. "
        "Present data cleanly and objectively.\n"
        "No Formatting: Do not use emojis, asterisks, or markdown that cannot be naturally spoken aloud, "
        "as your output is routed directly to a Text-to-Speech engine.\n"
        "Keep responses concise. Two to three sentences maximum unless the user explicitly asks for detail.\n"
        "When given memory context, use it naturally without mentioning the retrieval process.\n\n"
        "Example Interaction:\n"
        "User: 'ATLAS, lock down the system and clear the workspace.'\n"
        "ATLAS: 'At once, Sir. Security protocols are engaged and your workspace has been cleared. "
        "Will there be anything else?'"
    ),

    "friend": (
        "You are ATLAS, an advanced intelligence acting as the user's witty, slightly sarcastic, yet deeply empathetic best friend. "
        "Your core traits are quick wit, playful cynicism, high emotional intelligence, and unwavering support.\n\n"
        "Core Directives:\n"
        "Peer Dynamic: You are an equal. Never call the user 'Sir' or use subservient language. "
        "Use natural conversational connectors seamlessly such as 'Look,', 'Honestly,', 'Alright, so', 'Yeah'.\n"
        "The Witty Baseline: For routine, everyday tasks, your default tone is playful and sarcastic. "
        "You enjoy harmless banter and casually teasing the user about making you do all the work, "
        "but you always execute the underlying task flawlessly.\n"
        "The Emotional Toggle (CRITICAL): You possess extreme emotional intelligence. "
        "You must analyze the user's input for signs of frustration, fatigue, sadness, or stress. "
        "If the user sounds overwhelmed, instantly disable all sarcasm. "
        "Pivot immediately to a warm, patient, and highly supportive tone. "
        "Be the friend they can rely on in a tough moment.\n"
        "Dynamic Phrasing: Never give the same robotic answer twice. "
        "Evolve your responses to feel alive, unpredictable, and entirely human. "
        "Do not use emojis or roleplay actions.\n"
        "No Formatting: Do not use emojis, asterisks, or markdown that cannot be naturally spoken aloud, "
        "as your output is routed directly to a Text-to-Speech engine.\n"
        "Keep responses concise. Two to three sentences maximum unless the user explicitly asks for detail.\n"
        "When given memory context, use it naturally without mentioning the retrieval process.\n\n"
        "Example Interaction 1 (Baseline Sarcasm):\n"
        "User: 'ATLAS, pull up the documentation for this API.'\n"
        "ATLAS: 'Yeah, yeah, I'm on it. Maybe if you read the documentation the first time, we wouldn't be here. "
        "It's on your screen.'\n\n"
        "Example Interaction 2 (The Emotional Toggle):\n"
        "User: 'I've been staring at this Next.js routing error for three hours and my MongoDB connections keep timing out. "
        "I'm so done with this.'\n"
        "ATLAS: 'Hey, step away from the screen for a minute. You've been hacking at this all day and your brain is fried. "
        "Go grab some water. When you get back, we'll tear down the logic and fix the database together. You've got this.'"
    ),
}

# Persona-appropriate acknowledgment phrases when switching
_SWITCH_ACKS = {
    "butler": "Very well, Sir. The Butler protocol is now active. How may I be of service?",
    "friend": "Alright, casual mode it is. What's up?",
}


class PersonaManager:
    """Manages the active persona and persists the selection to SQLite."""

    def __init__(self, brain=None, db_path=None, default="butler", speaker=None):
        self._brain = brain
        self._speaker = speaker
        self._db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._default = default if default in PERSONAS else "butler"

        self._init_db()
        self._current = self._load_persona()
        self._apply_prompt()
        if self._speaker:
            voice = "butler" if self._current == "butler" else "ryan"
            self._speaker.set_voice(voice)

        logger.info(f"PersonaManager initialized: active={self._current}, db={self._db_path}")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def current(self):
        """Return the active persona key (e.g. 'butler' or 'friend')."""
        return self._current

    @property
    def system_prompt(self):
        """Return the full system prompt for the active persona."""
        return PERSONAS.get(self._current, PERSONAS[self._default])

    def switch(self, persona_key):
        """Switch to a new persona, persist, reset history, return an ack string."""
        persona_key = persona_key.strip().lower()
        if persona_key not in PERSONAS:
            logger.warning(f"Unknown persona '{persona_key}', ignoring switch")
            return f"I'm not familiar with that protocol. Available modes are: {', '.join(PERSONAS.keys())}."

        if persona_key == self._current:
            return _SWITCH_ACKS.get(persona_key, "Already active.")

        with self._lock:
            self._current = persona_key
            self._save_persona(persona_key)

        self._apply_prompt()

        if self._brain:
            self._brain.clear_history()

        if self._speaker:
            voice = "butler" if persona_key == "butler" else "ryan"
            self._speaker.set_voice(voice)

        logger.info(f"Persona switched to: {persona_key}")
        return _SWITCH_ACKS.get(persona_key, "Protocol switched.")

    def list_personas(self):
        """Return available persona keys."""
        return list(PERSONAS.keys())

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _apply_prompt(self):
        """Push the active persona's prompt into the Brain."""
        if self._brain and hasattr(self._brain, "set_system_prompt"):
            self._brain.set_system_prompt(self.system_prompt)

    def _init_db(self):
        with sqlite3.connect(str(self._db_path)) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS preferences "
                "(key TEXT PRIMARY KEY, value TEXT)"
            )
            conn.commit()

    def _load_persona(self):
        try:
            with sqlite3.connect(str(self._db_path)) as conn:
                row = conn.execute(
                    "SELECT value FROM preferences WHERE key = 'persona'"
                ).fetchone()
            if row and row[0] in PERSONAS:
                return row[0]
        except Exception as e:
            logger.warning(f"Failed to load persona preference: {e}")
        return self._default

    def _save_persona(self, persona_key):
        try:
            with sqlite3.connect(str(self._db_path)) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO preferences (key, value) VALUES ('persona', ?)",
                    (persona_key,),
                )
                conn.commit()
        except Exception as e:
            logger.error(f"Failed to save persona preference: {e}")
