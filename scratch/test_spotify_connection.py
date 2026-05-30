"""Quick test to verify Spotify credentials and desktop app connectivity."""

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

dotenv_path = ROOT / ".env"
if dotenv_path.exists():
    for line in dotenv_path.read_text().strip().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

from core.tools.spotify_agent import SpotifyAgent


def test():
    agent = SpotifyAgent()

    if not agent.available:
        print("[FAIL] Missing credentials - check SPOTIFY_CLIENT_ID / SECRET / REFRESH_TOKEN in .env")
        return

    print(">>> Refreshing access token...")
    ok = agent._refresh_access_token()
    if not ok:
        print("[FAIL] Token refresh FAILED (expired / invalid refresh token)")
        return
    expires_in = int(agent._token_expires - time.time())
    print(f"[OK] Token refreshed (expires in ~{expires_in}s)")

    print("\n>>> Fetching user profile...")
    profile = agent.get_user_profile()
    if "error" in profile:
        print(f"[FAIL] Profile API failed: {profile['error']}")
        return
    print(f"[OK] Logged in as: {profile.get('display_name', '?')} ({profile.get('email', '?')})")

    print("\n>>> Checking available devices...")
    devices = agent.get_devices()
    if "error" in devices:
        print(f"[FAIL] Devices API failed: {devices['error']}")
        return
    dev_list = devices.get("devices", [])
    if not dev_list:
        print("[WARN] No devices found - desktop Spotify app may not be open / signed in")
    else:
        for d in dev_list:
            active = "(active)" if d.get("is_active") else ""
            print(f"  [OK] {d['name']} ({d['type']}) {active}".strip())
        if any(d.get("is_active") for d in dev_list):
            print("[OK] Desktop app is connected and active!")
        else:
            print("[INFO] Desktop app found but not currently active (open it and play something)")

    print("\n>>> Checking what's playing...")
    now = agent.currently_playing()
    if "item" in now:
        t = now["item"]
        artist = t["artists"][0]["name"]
        print(f"[OK] Now playing: {t['name']} by {artist}")
    elif "error" in now:
        if "204" in str(now):
            print("[INFO] Nothing playing right now")
        else:
            print(f"[FAIL] {now['error']}")
    else:
        print("[INFO] Nothing playing right now")

    print("\n=== All checks passed ===")


if __name__ == "__main__":
    test()
