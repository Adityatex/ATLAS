"""Diagnoses the 404 error on /me/player/play and tests the transfer endpoint."""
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
    print(">>> Refreshing token...")
    agent._refresh_access_token()
    print(f"[OK] Token expires in ~{int(agent._token_expires - time.time())}s\n")

    # 1. Check devices
    print(">>> GET /me/player/devices")
    dev_res = agent.get_devices()
    devices = dev_res.get("devices", [])
    if not devices:
        print("[WARN] No devices returned at all! Spotify may not be open or not signed in.")
        print(f"       Raw response: {dev_res}")
    else:
        print(f"[OK] {len(devices)} device(s) found:")
        for d in devices:
            print(f"     - {d['name']} | type={d['type']} | active={d['is_active']} | id={d['id']}")

    # 2. Try a search
    print("\n>>> Searching for 'Drake'...")
    search_res = agent.search("Drake", types=("track",), limit=1)
    tracks = search_res.get("tracks", {}).get("items", [])
    if not tracks:
        print(f"[FAIL] Search returned nothing. Raw: {search_res}")
        return
    uri = tracks[0]["uri"]
    track_name = tracks[0]["name"]
    artist = tracks[0]["artists"][0]["name"]
    print(f"[OK] Found: '{track_name}' by {artist} -> {uri}")

    # 3. Try playing WITHOUT device_id (should reproduce the 404)
    print("\n>>> Attempting PUT /me/player/play (no device_id)...")
    play_res = agent.play(uris=[uri])
    print(f"     Response: {play_res}")

    # 4. If we have devices, try with explicit device_id
    if devices:
        dev_id = devices[0]["id"]
        print(f"\n>>> Attempting PUT /me/player/play with device_id={dev_id}...")
        play_res2 = agent.play(uris=[uri], device_id=dev_id)
        print(f"     Response: {play_res2}")

    # 5. Try transferring playback to first available device
    if devices:
        dev_id = devices[0]["id"]
        print(f"\n>>> Attempting PUT /me/player (transfer playback) to device_id={dev_id}...")
        transfer_res = agent._api("PUT", "/me/player", data={"device_ids": [dev_id], "play": True})
        print(f"     Response: {transfer_res}")
        time.sleep(2)
        play_res3 = agent.play(uris=[uri], device_id=dev_id)
        print(f"     Play after transfer: {play_res3}")

if __name__ == "__main__":
    test()
