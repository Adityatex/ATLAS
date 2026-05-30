import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for line in (ROOT / ".env").read_text().strip().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
from core.tools.spotify_agent import SpotifyAgent
a = SpotifyAgent()
tests = [
    ("chill evening mix", "playlist"),
    ("chill", "playlist"),
    ("study", "playlist"),
    ("workout mix", "playlist"),
    ("Hurry Up Tomorrow album", "album"),
    ("CN Tower", "track"),
    ("Drake", "track"),
    ("lofi beats", "playlist"),
    ("morning vibes", "playlist"),
    ("Not Like Us", "track"),
    ("Chill Music Playlist", "playlist"),
]
all_pass = True
for query, expected in tests:
    got = a._infer_media_type(query)
    status = "OK" if got == expected else "FAIL"
    if status == "FAIL": all_pass = False
    print(f"[{status}] '{query}' -> {got} (expected {expected})")
print()
print("All passed!" if all_pass else "Some FAILED.")
