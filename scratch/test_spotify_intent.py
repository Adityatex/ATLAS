import sys
import os
sys.path.append(os.getcwd())
from core.tools.desktop_apps import parse_desktop_app_intent

tests = [
    # Existing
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
    # Disambiguation: "like" followed by "play" -> should be spotify_play, NOT spotify_like
    "I really like Hurry Up Tomorrow album by The Weeknd. Can you play it?",
    "I love this chill mix, put it on",
    "I really like this album, play it",
    # Standard "like" should still work
    "like this song",
    "save this album",
    "please like it",
]

for t in tests:
    try:
        intent = parse_desktop_app_intent(t)
        print(f"'{t}' -> {intent}")
    except Exception as e:
        print(f"ERROR on '{t}': {e}")
