import base64
import hashlib
import os
import random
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
            return r.json() if r.content else {}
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
        return self._api("PUT", "/me/tracks", data={"ids": track_ids})

    def unlike(self, track_ids):
        if isinstance(track_ids, str):
            track_ids = [track_ids]
        return self._api("DELETE", "/me/tracks", data={"ids": track_ids})

    def get_liked(self, limit=20):
        return self._api("GET", "/me/tracks", params={"limit": limit})

    def save_album(self, album_id):
        return self._api("PUT", "/me/albums", data={"ids": [album_id]})

    def remove_album(self, album_id):
        return self._api("DELETE", "/me/albums", data={"ids": [album_id]})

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

        intent = parse_desktop_app_intent(text)
        if intent is None:
            intent = DesktopAppIntent("spotify", "play", {"query": text}, text)

        action = intent.action
        data = data_override or intent.data

        if action in ("like",):
            return self._handle_like()

        if action in ("unlike",):
            return self._handle_unlike()

        if action in ("save_album",):
            return self._handle_save_album(data.get("query", ""))

        if action in ("play", "play_album", "resume"):
            query = data.get("query", "")
            if query:
                return self._handle_play(query, action == "play_album")
            return self._handle_resume()

        if action == "pause":
            self.pause()
            return {"success": True, "message": "Paused."}

        if action in ("next",):
            self.next_track()
            return {"success": True, "message": "Skipped to next."}

        if action in ("previous",):
            self.previous_track()
            return {"success": True, "message": "Went back."}

        if action == "shuffle_on":
            self.shuffle(True)
            return {"success": True, "message": "Shuffle on."}

        if action == "shuffle_off":
            self.shuffle(False)
            return {"success": True, "message": "Shuffle off."}

        return {"success": False, "message": "Unknown Spotify action."}

    def _handle_like(self):
        current = self.currently_playing()
        if "item" in current:
            track_id = current["item"].get("id")
            if track_id:
                self.like(track_id)
                track_name = current["item"].get("name", "this track")
                return {"success": True, "action": "like", "message": f"Liked {track_name}."}
        return {"success": False, "message": "Nothing is currently playing to like."}

    def _handle_unlike(self):
        current = self.currently_playing()
        if "item" in current:
            track_id = current["item"].get("id")
            if track_id:
                self.unlike(track_id)
                track_name = current["item"].get("name", "this track")
                return {"success": True, "action": "unlike", "message": f"Removed {track_name} from likes."}
        return {"success": False, "message": "Nothing is currently playing."}

    def _handle_save_album(self, query=""):
        if not query:
            current = self.currently_playing()
            if "item" in current:
                album = current["item"].get("album", {})
                album_id = album.get("id")
                if album_id:
                    self.save_album(album_id)
                    return {"success": True, "message": f"Saved album '{album.get('name', '')}'."}
            return {"success": False, "message": "No album to save."}
        search = self.search(query, types=("album",), limit=1)
        albums = search.get("albums", {}).get("items", [])
        if albums:
            self.save_album(albums[0]["id"])
            return {"success": True, "message": f"Saved album '{albums[0]['name']}'."}
        return {"success": False, "message": f"Album '{query}' not found."}

    def _handle_play(self, query, is_album=False):
        types = ("album",) if is_album else ("track",)
        search = self.search(query, types=types, limit=1)
        if is_album:
            items = search.get("albums", {}).get("items", [])
        else:
            items = search.get("tracks", {}).get("items", [])
        if items:
            if is_album:
                self.play(context_uri=items[0]["uri"])
            else:
                self.play(uris=[items[0]["uri"]])
            name = items[0].get("name", query)
            artist = items[0].get("artists", [{}])[0].get("name", "")
            artist_str = f" by {artist}" if artist else ""
            return {"success": True, "action": "play", "message": f"Playing {name}{artist_str}.", "data": {"query": query, "type": "album" if is_album else "track"}}
        return {"success": False, "message": f"Could not find '{query}' on Spotify."}

    def _handle_resume(self):
        result = self.play()
        if "error" not in result:
            return {"success": True, "message": "Resuming playback."}
        return {"success": False, "message": "Nothing to resume."}
