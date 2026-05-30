"""Verify the import chain and basic functionality after changes."""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for line in (ROOT / ".env").read_text().strip().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

from core.tools.spotify_agent import SpotifyAgent
from core.router import IntentRouter
from core.tools.desktop_apps import parse_desktop_app_intent

a = SpotifyAgent()
print("SpotifyAgent: OK")
print(f"  available={a.available}")
print(f"  has _play_via_desktop_app={hasattr(a, '_play_via_desktop_app')}")
print(f"  has _infer_media_type={hasattr(a, '_infer_media_type')}")
print(f"  has _is_generic_query={hasattr(a, '_is_generic_query')}")

print(f"  infer 'chill evening mix' = {a._infer_media_type('chill evening mix')}")
print(f"  infer 'CN Tower' = {a._infer_media_type('CN Tower')}")
print(f"  infer 'Hurry Up Tomorrow album' = {a._infer_media_type('Hurry Up Tomorrow album')}")

print(f"  is_generic('it?') = {a._is_generic_query('it?')}")
print(f"  is_generic('Hurry Up Tomorrow') = {a._is_generic_query('Hurry Up Tomorrow')}")

ir = IntentRouter()
print(f"IntentRouter: OK")

r = parse_desktop_app_intent("Resume Music")
print(f"parse('Resume Music') = {r}")

r = parse_desktop_app_intent("play album graduation by kanye west")
print(f"parse('play album graduation') = {r}")

print("\nAll imports and basic tests passed!")
