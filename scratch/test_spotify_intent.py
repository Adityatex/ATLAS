import sys
import os
# Adjust path to include the current project root
sys.path.append(os.getcwd())
from core.tools.desktop_apps import parse_desktop_app_intent

tests = [
    "Play Music",
    "Resume Music",
    "Resume",
    "Play",
    "play music on spotify",
    "play something by taylor swift",
    "play highest in the room",
    "like this song",
    "favorite this track",
    "unlike this",
    "remove from liked",
    "save this song to my library",
    "remove this song from liked songs",
    "play album graduation by kanye west",
    "save album graduation to my library",
    "save this album to my library",
    "next track",
    "previous track",
    "shuffle on",
    "shuffle off",
]

for t in tests:
    intent = parse_desktop_app_intent(t)
    print(f"'{t}' -> {intent}")
