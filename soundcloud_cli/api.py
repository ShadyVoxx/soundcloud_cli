import re
import threading

import requests
from soundcloud_cli.config import get_config_value, set_config_value

BASE_URL = "https://api-v2.soundcloud.com"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
TIMEOUT = 10

class ClientIdError(Exception):
    pass

def fetch_client_id(session):
    # the web player's client_id is baked into one of soundcloud.com's js bundles.
    # it's usually one of the last ones, so walk them backwards
    html = session.get("https://soundcloud.com/", timeout=TIMEOUT).text
    scripts = re.findall(r'<script crossorigin src="(https://[^"]+\.js)"', html)
    for src in reversed(scripts):
        js = session.get(src, timeout=TIMEOUT).text
        match = re.search(r'client_id\s*:\s*"([0-9a-zA-Z]{32})"', js)
        if match:
            return match.group(1)
    raise ClientIdError("couldn't find a client_id on soundcloud.com")

def parse_track(track):
    transcodings = track.get("media", {}).get("transcodings", [])
    full = [t for t in transcodings if not t.get("snipped")]
    return {
        "id": track["id"],
        "title": track["title"],
        "username": track["user"]["username"],
        "duration": track["duration"],
        "permalink_url": track["permalink_url"],
        "artwork_url": track.get("artwork_url") or track["user"].get("avatar_url"),
        "playback_count": track.get("playback_count") or 0,
        "likes_count": track.get("likes_count") or 0,
        "genre": track.get("genre") or "",
        "year": (track.get("created_at") or "")[:4],
        "track_authorization": track.get("track_authorization"),
        # go+ tracks only hand out a 30 second clip
        "preview": track.get("policy") == "SNIP" or not full,
        "transcodings": full or transcodings,
    }

class SoundCloudClient:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self.client_id = get_config_value("client_id")
        self.id_lock = threading.Lock()

    def refresh_client_id(self, stale=None):
        with self.id_lock:
            # another thread may have refreshed while we waited for the lock
            if self.client_id and self.client_id != stale:
                return
            self.client_id = fetch_client_id(self.session)
            set_config_value("client_id", self.client_id)

    def get(self, url, **params):
        if not self.client_id:
            self.refresh_client_id()
        for attempt in range(2):
            used = self.client_id
            response = self.session.get(url, params={**params, "client_id": used}, timeout=TIMEOUT)
            # soundcloud rotates the web client_id now and then, grab the new one once
            if response.status_code in (401, 403) and attempt == 0:
                self.refresh_client_id(stale=used)
                continue
            response.raise_for_status()
            return response

    def search(self, query, limit=25, offset=0):
        if not query:
            raise ValueError("Query not given")
        data = self.get(BASE_URL + "/search/tracks", q=query, limit=limit, offset=offset).json()
        tracks = [parse_track(t) for t in data["collection"] if t.get("kind", "track") == "track"]
        has_more = bool(data.get("next_href")) and offset + limit < data.get("total_results", 0)
        return tracks, has_more

    def get_stream_url(self, track):
        transcodings = track["transcodings"]
        if not transcodings:
            raise ValueError("No transcodings provided")

        # progressive (one mp3 file) seeks instantly, then hls mp3, then hls aac
        def rank(t):
            fmt = t["format"]
            if fmt["protocol"] == "progressive":
                return 0
            return 1 if "mpeg" in fmt["mime_type"] and "mpegurl" not in fmt["mime_type"] else 2

        params = {}
        if track.get("track_authorization"):
            params["track_authorization"] = track["track_authorization"]
        for t in sorted(transcodings, key=rank):
            try:
                return self.get(t["url"], **params).json()["url"]
            except (requests.RequestException, KeyError, ValueError):
                continue
        raise ValueError("No playable stream available for the track!")
