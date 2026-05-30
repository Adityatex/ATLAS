"""Test all four Spotify play types.
Note: album and playlist now route to desktop automation (Ctrl+K -> Shift+Enter).
      Those tests will launch/interact with the Spotify desktop app.
      Track and artist tests still use the API as before."""
import os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for line in (ROOT / ".env").read_text().strip().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

from core.tools.spotify_agent import SpotifyAgent
agent = SpotifyAgent()
agent._refresh_access_token()

print("=== Test 1: mood/playlist (now uses DESKTOP AUTOMATION) ===")
print("NOTE: This will try to launch/interact with the Spotify desktop app.")
r = agent._handle_play("chill", media_type="playlist")
print(f"success={r['success']}, msg={r.get('message')}")

print("\n=== Test 2: album (now uses DESKTOP AUTOMATION) ===")
print("NOTE: This will try to launch/interact with the Spotify desktop app.")
r2 = agent._handle_play("Hurry Up Tomorrow", media_type="album", artist="The Weeknd")
print(f"success={r2['success']}, msg={r2.get('message')}")

print("\n=== Test 3: track with artist (API) ===")
r3 = agent._handle_play("CN Tower", media_type="track", artist="Drake")
print(f"success={r3['success']}, msg={r3.get('message')}")

print("\n=== Test 4: artist only (API) ===")
r4 = agent._handle_play("Drake", media_type="artist")
print(f"success={r4['success']}, msg={r4.get('message')}")
