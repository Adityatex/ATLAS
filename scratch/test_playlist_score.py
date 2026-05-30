"""Playlist/mix playback now uses desktop automation, not the API.
See test_infer_type.py for _infer_media_type tests.
See test_spotify_types.py for playback routing tests.

If you want to test the desktop automation path manually, run:
  from core.tools.spotify_agent import SpotifyAgent
  a = SpotifyAgent()
  a._play_via_desktop_app("chill evening mix", media_type="playlist")

This will launch/interact with the Spotify desktop app."""
import sys
print("_handle_play_playlist has been removed.")
print("Albums and playlists now route to _play_via_desktop_app.")
print("See test_spotify_types.py and test_infer_type.py for relevant tests.")
