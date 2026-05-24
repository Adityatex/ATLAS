import sys
from pathlib import Path
from pprint import pprint

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.tools.desktop_apps import parse_desktop_app_intent


examples = [
    "Play Highest in the Room by Travis Scott",
    "Open Spotify and play something chill",
    "Pause music",
    "Send 'Hi' to Noel on WhatsApp",
    "Send a WhatsApp message to +919876543210 saying Hello there",
    "Open WhatsApp",
    "Open Notepad and write Buy milk",
    "Open VS Code",
    "Open bluetooth settings",
]

for text in examples:
    print(f"\n--- {text} ---")
    intent = parse_desktop_app_intent(text)
    pprint(intent.to_dict() if intent else None)
