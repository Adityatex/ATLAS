import base64
import hashlib
import os
import random
import re
import time
from pathlib import Path

import requests

from core.logger import logger


ROOT = Path(__file__).resolve().parents[2]


class SpotifyAgent:
    def __init__(self, client_id=None, client_secret=None, refresh_token=None):
        self._client_id = client_id or os.getenv("SPOTIFY_CLIENT_ID", "")
        self._client_secret = client_secret or os.getenv("SPOTIFY_CLIENT_SECRET", "")
        self._refresh_token = refresh_token or os.getenv("SPOTIFY_REFRESH_TOKEN", "")
        self._access_token = None
        self._token_expires = 0
        self._user_id = None

    @property
    def available(self):
        return bool(self._client_id and self._client_secret and self._refresh_token)

    def _refresh_access_token(self):
        if not self.available:
            return False
        try:
            auth = base64.b64encode(f"{self._client_id}:{self._client_secret}".encode()).decode()
            r = requests.post(
                "https://accounts.spotify.com/api/token",
                headers={"Authorization": f"Basic {auth}"},
                data={"grant_type": "refresh_token", "refresh_token": self._refresh_token},
                timeout=10,
            )
            r.raise_for_status()
            data = r.json()
            self._access_token = data["access_token"]
            self._token_expires = time.time() + data.get("expires_in", 3600)
            return True
        except Exception as e:
            logger.error(f"Spotify token refresh failed: {e}")
            return False

    def _api(self, method, path, data=None, params=None):
        if time.time() >= self._token_expires - 60:
            self._refresh_access_token()
        if not self._access_token:
            return {"error": "Not authenticated"}
        headers = {"Authorization": f"Bearer {self._access_token}"}
        url = f"https://api.spotify.com/v1{path}"
        try:
            r = requests.request(method, url, headers=headers, json=data, params=params, timeout=10)
            if r.status_code == 401:
                self._refresh_access_token()
                headers["Authorization"] = f"Bearer {self._access_token}"
                r = requests.request(method, url, headers=headers, json=data, params=params, timeout=10)
            r.raise_for_status()
            if r.status_code == 204 or not r.text.strip():
                return {}
            try:
                return r.json()
            except ValueError:
                return {}
        except requests.HTTPError as e:
            logger.error(f"Spotify API error: {e}")
            return {"error": str(e)}
        except Exception as e:
            logger.error(f"Spotify API error: {e}")
            return {"error": str(e)}

    def search(self, query, types=("track", "album", "playlist"), limit=5):
        result = self._api("GET", "/search", params={"q": query, "type": ",".join(types), "limit": limit})
        return result

    def play(self, query=None, context_uri=None, uris=None, device_id=None):
        body = {}
        if context_uri:
            body["context_uri"] = context_uri
        elif uris:
            body["uris"] = uris
        elif query:
            search = self.search(query, types=("track",), limit=1)
            tracks = search.get("tracks", {}).get("items", [])
            if tracks:
                body["uris"] = [tracks[0]["uri"]]
            else:
                return {"error": f"No results for '{query}'"}
        params = {}
        if device_id:
            params["device_id"] = device_id
        return self._api("PUT", "/me/player/play", data=body, params=params)

    def pause(self, device_id=None):
        params = {"device_id": device_id} if device_id else {}
        return self._api("PUT", "/me/player/pause", params=params)

    def next_track(self, device_id=None):
        params = {"device_id": device_id} if device_id else {}
        return self._api("POST", "/me/player/next", params=params)

    def previous_track(self, device_id=None):
        params = {"device_id": device_id} if device_id else {}
        return self._api("POST", "/me/player/previous", params=params)

    def like(self, track_ids):
        if isinstance(track_ids, str):
            track_ids = [track_ids]
        uris = [f"spotify:track:{tid}" for tid in track_ids]
        return self._api("PUT", "/me/library", params={"uris": ",".join(uris)})

    def unlike(self, track_ids):
        if isinstance(track_ids, str):
            track_ids = [track_ids]
        uris = [f"spotify:track:{tid}" for tid in track_ids]
        return self._api("DELETE", "/me/library", params={"uris": ",".join(uris)})

    def get_liked(self, limit=20):
        return self._api("GET", "/me/tracks", params={"limit": limit})

    def save_album(self, album_ids):
        if isinstance(album_ids, str):
            album_ids = [album_ids]
        uris = [f"spotify:album:{aid}" for aid in album_ids]
        return self._api("PUT", "/me/library", params={"uris": ",".join(uris)})

    def remove_album(self, album_ids):
        if isinstance(album_ids, str):
            album_ids = [album_ids]
        uris = [f"spotify:album:{aid}" for aid in album_ids]
        return self._api("DELETE", "/me/library", params={"uris": ",".join(uris)})

    def currently_playing(self):
        return self._api("GET", "/me/player/currently-playing")

    def get_devices(self):
        return self._api("GET", "/me/player/devices")

    def shuffle(self, state=True, device_id=None):
        params = {"state": str(state).lower()}
        if device_id:
            params["device_id"] = device_id
        return self._api("PUT", "/me/player/shuffle", params=params)

    def get_user_profile(self):
        if self._user_id:
            return {"id": self._user_id}
        result = self._api("GET", "/me")
        if "id" in result:
            self._user_id = result["id"]
        return result

    def run_command(self, text, confirmed=False, stop_event=None, data_override=None):
        from .desktop_apps import parse_desktop_app_intent, DesktopAppIntent

        data = data_override or {}
        action = data.get("action")
        
        if not action:
            intent = parse_desktop_app_intent(text)
            if intent is None:
                intent = DesktopAppIntent("spotify", "play", {"query": text}, text)
            action = intent.action
            data = intent.data

        if action in ("like",):
            return self._handle_like(data.get("query", ""))

        if action in ("unlike",):
            return self._handle_unlike(data.get("query", ""))

        if action in ("save_album",):
            return self._handle_save_album(data.get("query", ""))

        if action in ("remove_album",):
            return self._handle_remove_album(data.get("query", ""))

        if action in ("play", "play_album", "resume"):
            query = data.get("query", "")
            media_type = data.get("type", "")
            artist = data.get("artist", "")
            
            # Recover hallucinated drops from the small 3B model
            if " by " in text.lower() and " by " not in query.lower() and not artist:
                match = re.search(r'(?:play|put\s+on)\s+(.+?)(?:\s+on\s+spotify)?\s*[.!?]*$', text, re.IGNORECASE)
                if match:
                    query = match.group(1).strip()
                    logger.info(f"LLM dropped 'by X'. Recovered raw query from text: {query}")
                    if media_type == "artist":
                        media_type = "track"

            if action == "play_album":
                media_type = "album"
            # If the LLM didn't give us a type, infer it from the query
            if not media_type:
                media_type = self._infer_media_type(query)

            # Guard: if the LLM gave a generic placeholder ("it", "this"), recover from text
            if self._is_generic_query(query):
                match = re.search(r'(?:play|put\s+on)\s+(.+?)(?:\s+on\s+spotify)?\s*[.!?]*$', text, re.IGNORECASE)
                if match:
                    recovered = match.group(1).strip()
                    if not self._is_generic_query(recovered):
                        query = recovered
                        logger.info(f"Recovered generic query from text: {query}")

            if query and not self._is_generic_query(query):
                return self._handle_play(query, media_type=media_type, artist=artist)
            return self._handle_resume()

        if action == "pause":
            res = self.pause()
            if "error" in res and "404" in res["error"]:
                dev_id = self._get_fallback_device()
                if dev_id: res = self.pause(device_id=dev_id)
            if "error" in res:
                if "404" in res["error"]: return {"success": False, "needs_launch": True, "message": "Spotify is not active. I will open it for you."}
                return {"success": False, "message": f"Could not pause: {res['error']}"}
            return {"success": True, "message": "Paused."}

        if action in ("next",):
            res = self.next_track()
            if "error" in res and "404" in res["error"]:
                dev_id = self._get_fallback_device()
                if dev_id: res = self.next_track(device_id=dev_id)
            if "error" in res:
                if "404" in res["error"]: return {"success": False, "needs_launch": True, "message": "Spotify is not active. I will open it for you."}
                return {"success": False, "message": f"Could not skip: {res['error']}"}
            return {"success": True, "message": "Skipped to next."}

        if action in ("previous",):
            res = self.previous_track()
            if "error" in res and "404" in res["error"]:
                dev_id = self._get_fallback_device()
                if dev_id: res = self.previous_track(device_id=dev_id)
            if "error" in res:
                if "404" in res["error"]: return {"success": False, "needs_launch": True, "message": "Spotify is not active. I will open it for you."}
                return {"success": False, "message": f"Could not go back: {res['error']}"}
            return {"success": True, "message": "Went back."}

        if action == "shuffle_on":
            res = self.shuffle(True)
            if "error" in res and "404" in res["error"]:
                dev_id = self._get_fallback_device()
                if dev_id: res = self.shuffle(True, device_id=dev_id)
            if "error" in res:
                if "404" in res["error"]: return {"success": False, "needs_launch": True, "message": "Spotify is not active. I will open it for you."}
                return {"success": False, "message": f"Could not turn shuffle on: {res['error']}"}
            return {"success": True, "message": "Shuffle on."}

        if action == "shuffle_off":
            res = self.shuffle(False)
            if "error" in res and "404" in res["error"]:
                dev_id = self._get_fallback_device()
                if dev_id: res = self.shuffle(False, device_id=dev_id)
            if "error" in res:
                if "404" in res["error"]: return {"success": False, "needs_launch": True, "message": "Spotify is not active. I will open it for you."}
                return {"success": False, "message": f"Could not turn shuffle off: {res['error']}"}
            return {"success": True, "message": "Shuffle off."}

        return {"success": False, "message": "Unknown Spotify action."}

    def _is_generic_query(self, query):
        if not query:
            return True
        q = query.lower().strip().rstrip(".!?")
        if q in ("this", "it", "this song", "this track", "this album", "the song", "the track", "the album", "music", "some music", "my music", "spotify"):
            return True
        if re.search(r"^(?:the\s+)?(?:current(?:ly)?\s+(?:playing\s+)?(?:song|track|album)|(?:song|track|album)\s+(?:that\s+is\s+)?playing(?:\s+right\s+now)?)$", q):
            return True
        return False

    def _is_liked_songs_query(self, query):
        if not query:
            return False
        normalized = re.sub(r"[^a-z0-9]+", " ", query.lower()).strip()
        return bool(re.search(r"\bliked\s+songs?\b", normalized))

    def _handle_like(self, query=""):
        if self._is_generic_query(query):
            current = self.currently_playing()
            if "item" in current:
                track_id = current["item"].get("id")
                if track_id:
                    res = self.like(track_id)
                    if "error" in res:
                        return {"success": False, "message": f"Failed to like: {res['error']}. Check your API scopes."}
                    track_name = current["item"].get("name", "this track")
                    return {"success": True, "action": "like", "message": f"Liked {track_name}."}
            return {"success": False, "message": "Nothing is currently playing to like."}
            
        search = self.search(query, types=("track",), limit=1)
        tracks = search.get("tracks", {}).get("items", [])
        if tracks:
            res = self.like(tracks[0]["id"])
            if "error" in res:
                return {"success": False, "message": f"Failed to like: {res['error']}."}
            return {"success": True, "action": "like", "message": f"Liked '{tracks[0]['name']}'."}
        return {"success": False, "message": f"Song '{query}' not found."}

    def _handle_unlike(self, query=""):
        if self._is_generic_query(query):
            current = self.currently_playing()
            if "item" in current:
                track_id = current["item"].get("id")
                if track_id:
                    res = self.unlike(track_id)
                    if "error" in res:
                        return {"success": False, "message": f"Failed to unlike: {res['error']}."}
                    track_name = current["item"].get("name", "this track")
                    return {"success": True, "action": "unlike", "message": f"Removed {track_name} from likes."}
            return {"success": False, "message": "Nothing is currently playing."}
            
        search = self.search(query, types=("track",), limit=1)
        tracks = search.get("tracks", {}).get("items", [])
        if tracks:
            res = self.unlike(tracks[0]["id"])
            if "error" in res:
                return {"success": False, "message": f"Failed to unlike: {res['error']}."}
            return {"success": True, "action": "unlike", "message": f"Removed '{tracks[0]['name']}' from likes."}
        return {"success": False, "message": f"Song '{query}' not found."}

    def _handle_save_album(self, query=""):
        if self._is_generic_query(query):
            current = self.currently_playing()
            if "item" in current:
                album = current["item"].get("album", {})
                album_id = album.get("id")
                if album_id:
                    res = self.save_album(album_id)
                    if "error" in res:
                        return {"success": False, "message": f"Failed to save album: {res['error']}."}
                    return {"success": True, "message": f"Saved album '{album.get('name', '')}'."}
            return {"success": False, "message": "No album to save."}
        search = self.search(query, types=("album",), limit=1)
        albums = search.get("albums", {}).get("items", [])
        if albums:
            res = self.save_album(albums[0]["id"])
            if "error" in res:
                return {"success": False, "message": f"Failed to save album: {res['error']}."}
            return {"success": True, "message": f"Saved album '{albums[0]['name']}'."}
        return {"success": False, "message": f"Album '{query}' not found."}

    def _handle_remove_album(self, query=""):
        if self._is_generic_query(query):
            current = self.currently_playing()
            if "item" in current:
                album = current["item"].get("album", {})
                album_id = album.get("id")
                if album_id:
                    res = self.remove_album(album_id)
                    if "error" in res:
                        return {"success": False, "message": f"Failed to remove album: {res['error']}."}
                    return {"success": True, "message": f"Removed album '{album.get('name', '')}'."}
            return {"success": False, "message": "No album to remove."}
        search = self.search(query, types=("album",), limit=1)
        albums = search.get("albums", {}).get("items", [])
        if albums:
            res = self.remove_album(albums[0]["id"])
            if "error" in res:
                return {"success": False, "message": f"Failed to remove album: {res['error']}."}
            return {"success": True, "message": f"Removed album '{albums[0]['name']}'."}
        return {"success": False, "message": f"Album '{query}' not found."}

    # Mood/genre keywords that should trigger a playlist search
    _PLAYLIST_KEYWORDS = {
        "chill", "chilling", "chilled", "relaxing", "relax", "relaxed",
        "study", "studying", "focus", "focused", "concentration", "concentrate",
        "workout", "gym", "exercise", "running", "cardio",
        "sleep", "sleeping", "bedtime", "wind down", "winding down",
        "sad", "heartbreak", "breakup", "melancholy", "emo",
        "happy", "hype", "party", "pump up", "energize", "energetic",
        "lo-fi", "lofi", "lo fi", "ambient", "background",
        "morning", "evening", "night", "late night", "afternoon",
        "jazz", "classical", "acoustic", "indie", "hip hop", "rap",
        "r&b", "rnb", "soul", "funk", "pop", "rock", "metal",
        "instrumental", "piano", "vibes", "vibe", "mood",
        "lazy", "lazy day", "rainy", "rain",
        "motivation", "motivational", "inspired", "inspiration",
        "mix", "playlist", "radio",
    }

    def _infer_media_type(self, query):
        """Infer the Spotify media type from the query text using keyword heuristics."""
        if not query:
            return "track"
        q_lower = query.lower()
        # Spotify's "This Is X" curated playlists should take precedence over album
        if "this is " in q_lower:
            return "playlist"
        # Check for album-specific keywords
        if "album" in q_lower:
            return "album"
        # "Liked Songs" or "my library" requests -> playlist
        if "liked" in q_lower or "library" in q_lower:
            return "playlist"
        # Check for playlist/mood keywords
        tokens = set(q_lower.replace("-", " ").split())
        if tokens & self._PLAYLIST_KEYWORDS:
            return "playlist"
        # Check for multi-word playlist phrases
        for kw in self._PLAYLIST_KEYWORDS:
            if kw in q_lower:
                return "playlist"
        return "track"

    def _get_fallback_device(self):
        res = self.get_devices()
        devices = res.get("devices", [])
        logger.info(f"Spotify devices available: {[(d['name'], d['type'], d['is_active']) for d in devices]}")
        if not devices:
            return None
        for d in devices:
            if d.get("is_active"):
                return d["id"]
        for d in devices:
            if d.get("type", "").lower() == "computer":
                return d["id"]
        return devices[0]["id"]

    def _transfer_and_play(self, device_id, uri=None, context_uri=None):
        """Transfer playback to a device and start playing."""
        self._api("PUT", "/me/player", data={"device_ids": [device_id], "play": False})
        time.sleep(0.5)
        if context_uri:
            return self.play(context_uri=context_uri, device_id=device_id)
        elif uri:
            return self.play(uris=[uri], device_id=device_id)
        else:
            return self.play(device_id=device_id)

    def _play_uri(self, uri, is_context=False):
        """Play a URI, always routing through an explicit device when possible."""
        dev_id = self._get_fallback_device()
        logger.info(f"Spotify playback: device_id={dev_id}, uri={uri}")
        if dev_id:
            if is_context:
                return self._transfer_and_play(dev_id, context_uri=uri)
            else:
                return self._transfer_and_play(dev_id, uri=uri)
        else:
            if is_context:
                return self.play(context_uri=uri)
            else:
                return self.play(uris=[uri])

    def _play_via_desktop_app(self, query, media_type="album", artist=""):
        """Play albums/playlists via Spotify desktop app UI automation."""
        import subprocess
        import time

        # Build search query with type context for better results
        parts = [query]
        q_lower = query.lower()

        if media_type == "album":
            if "album" not in q_lower:
                parts.append("album")
        elif media_type == "playlist":
            has_type_kw = any(w in q_lower for w in ["playlist", "mix", "daily mix", "discover", "liked"])
            if not has_type_kw:
                parts.append("playlist")

        if artist and "by" not in q_lower:
            parts.extend(["by", artist])

        search_query = " ".join(parts)
        logger.info(f"Desktop automation search: {search_query}")
        is_liked_songs = self._is_liked_songs_query(query)

        # 1. Launch/activate Spotify
        subprocess.Popen("spotify", shell=True)
        time.sleep(2)

        # 2. Focus Spotify window
        try:
            import pygetwindow as gw
            spotify_windows = [w for w in gw.getWindowsWithTitle('Spotify') if w.title == 'Spotify']
            if spotify_windows:
                win = spotify_windows[0]
                if win.isMinimized:
                    win.restore()
                win.activate()
                time.sleep(0.5)
        except Exception as e:
            logger.warning(f"Could not focus Spotify window: {e}")

        # 3. Open search (Ctrl+K)
        import pyautogui
        pyautogui.hotkey('ctrl', 'k')
        time.sleep(0.5)

        # 4. Type the search query
        pyautogui.write(search_query, interval=0.03)
        time.sleep(2)

        if is_liked_songs:
            # Liked Songs needs opening the collection before the play button is reachable.
            pyautogui.press('enter')
            time.sleep(1.5)
            pyautogui.press('tab', presses=2, interval=0.3)
            time.sleep(0.3)
            pyautogui.press('enter')
        else:
            pyautogui.hotkey('shift', 'enter')

        display = f"{query}" + (f" by {artist}" if artist else "")
        return {"success": True, "action": "play", "message": f"Playing {display} via Spotify."}

    def _handle_play(self, query, media_type="track", artist=""):
        """Smart play dispatcher — handles track, album, artist, and playlist types."""

        # NEW: albums and playlists -> desktop automation (catches algorithmic mixes, Liked Songs, etc.)
        if media_type in ("album", "playlist"):
            return self._play_via_desktop_app(query, media_type, artist)

        # 1. Split "Song by Artist" if the LLM failed to separate them
        if " by " in query.lower() and not artist:
            parts = re.split(r'\s+by\s+', query, flags=re.IGNORECASE)
            if len(parts) > 1:
                artist = parts[-1].strip()
                query = " by ".join(parts[:-1]).strip()

        # Override hallucinated media_types from the LLM
        if artist and media_type == "artist":
            media_type = "track"

        # 2. Build explicit search query syntax to prevent karaoke/lyrics mismatches
        fallback_query = f"{query} {artist}".strip() if artist else query
        if media_type == "track" and artist:
            search_query = f"track:{query} artist:{artist}"
        else:
            search_query = fallback_query

        if media_type == "artist":
            results = self.search(search_query, types=("artist",), limit=5)
            items = results.get("artists", {}).get("items", [])
            if not items:
                return {"success": False, "message": f"Could not find artist '{search_query}' on Spotify."}
            uri = items[0]["uri"]
            name = items[0].get("name", query)
            play_res = self._play_uri(uri, is_context=True)
            if "error" in play_res:
                if "404" in play_res["error"]:
                    return {"success": False, "needs_launch": True, "message": "Spotify is not active. I will open it for you, please try again in a moment."}
                return {"success": False, "message": f"Playback failed: {play_res['error']}"}
            return {"success": True, "action": "play", "message": f"Playing {name}.", "data": {"query": query, "type": "artist"}}

        # Default: track
        results = self.search(search_query, types=("track",), limit=5)
        items = results.get("tracks", {}).get("items", [])
        if not items and search_query != fallback_query:
            logger.info(f"Strict search failed for '{search_query}'. Falling back to '{fallback_query}'")
            results = self.search(fallback_query, types=("track",), limit=5)
            items = results.get("tracks", {}).get("items", [])
        if not items:
            return {"success": False, "message": f"Could not find '{fallback_query}' on Spotify."}
        uri = items[0]["uri"]
        name = items[0].get("name", query)
        track_artist = items[0].get("artists", [{}])[0].get("name", "")
        artist_str = f" by {track_artist}" if track_artist else ""
        play_res = self._play_uri(uri, is_context=False)
        if "error" in play_res:
            if "404" in play_res["error"]:
                return {"success": False, "needs_launch": True, "message": "Spotify is not active. I will open it for you, please try again in a moment."}
            return {"success": False, "message": f"Playback failed: {play_res['error']}"}
        return {"success": True, "action": "play", "message": f"Playing {name}{artist_str}.", "data": {"query": query, "type": "track"}}



    def _handle_resume(self):
        dev_id = self._get_fallback_device()
        result = self.play(device_id=dev_id) if dev_id else self.play()
        if "error" not in result:
            return {"success": True, "message": "Resuming playback."}
        if "404" in result["error"]:
            return {"success": False, "needs_launch": True, "message": "Spotify is not active. I will open it for you, please try again in a moment."}
        return {"success": False, "message": "Nothing to resume."}
