"""Check what's actually in the user's Spotify library to find 'Chill Evening'."""
import os, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for line in (ROOT / ".env").read_text().strip().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
from core.tools.spotify_agent import SpotifyAgent
a = SpotifyAgent()
a._refresh_access_token()

target_uri = "spotify:playlist:37i9dQZF1EIe76PziPqqlD"

print("=== All user playlists ===")
offset = 0
all_playlists = []
while True:
    res = a._api("GET", "/me/playlists", params={"limit": 50, "offset": offset})
    items = [p for p in res.get("items", []) if p]
    all_playlists.extend(items)
    print(f"  Fetched {len(items)} at offset {offset}")
    for p in items:
        name = (p.get("name") or "").encode("ascii", "replace").decode()
        uri = p.get("uri", "")
        mark = " <-- TARGET" if uri == target_uri else ""
        print(f"    {uri} | {name}{mark}")
    if len(items) < 50:
        break
    offset += 50

print(f"\nTotal: {len(all_playlists)} playlists")
target = next((p for p in all_playlists if p.get("uri") == target_uri), None)
if target:
    print(f"[FOUND] Target playlist: {target.get('name')}")
else:
    print("[NOT FOUND] Target playlist not in library - it may be a 'Made for You' playlist")
    print("  Searching for 'chill evening' keywords in library...")
    for p in all_playlists:
        name = (p.get("name") or "").lower()
        if "chill" in name or "evening" in name:
            disp = (p.get("name") or "").encode("ascii", "replace").decode()
            print(f"    -> {p.get('uri')} | {disp}")
