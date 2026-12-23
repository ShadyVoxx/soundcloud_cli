import os

import requests
from textual import work
from textual.containers import Center
from textual.widget import Widget
from textual.app import ComposeResult
from textual.widgets import Label
from textual_image.widget import Image
from textual.worker import get_current_worker
from soundcloud_cli.config import CACHE_DIR
from soundcloud_cli.helper import clean, fmt_count, fmt_time, get_artwork_url

ARTWORK_DIR = CACHE_DIR / "artwork"
KEEP_ARTWORK = 200

def prune_artwork():
    # keep the cache from growing forever, newest files win
    try:
        files = sorted(ARTWORK_DIR.iterdir(), key=lambda f: f.stat().st_mtime, reverse=True)
    except FileNotFoundError:
        return
    for old in files[KEEP_ARTWORK:]:
        old.unlink(missing_ok=True)

class TrackInfo(Widget):

    def compose(self) -> ComposeResult:
        with Center(id="artwork-wrap"):
            yield Image(id="artwork")
        yield Label("nothing playing", id="info-title")
        yield Label("", id="info-artist")
        yield Label("pick a track and hit enter", id="info-meta")
        yield Label("", id="info-stats")
        yield Label("", id="info-badge")

    def on_mount(self) -> None:
        self.border_title = "now playing"
        self.query_one("#artwork").display = False
        self.query_one("#info-badge").display = False
        ARTWORK_DIR.mkdir(parents=True, exist_ok=True)
        prune_artwork()

    def update_label(self, track) -> None:
        self.query_one("#info-title", Label).update(clean(track["title"], 34))
        self.query_one("#info-artist", Label).update(clean(track["username"], 34))

        meta = [m for m in (track["genre"], track["year"]) if m]
        meta.append(fmt_time(track["duration"] / 1000))
        self.query_one("#info-meta", Label).update(clean("  ·  ".join(meta), 40))

        stats = f"▶ {fmt_count(track['playback_count'])}   ♥ {fmt_count(track['likes_count'])}"
        self.query_one("#info-stats", Label).update(stats)

        badge = self.query_one("#info-badge", Label)
        badge.update("30s preview · go+ only")
        badge.display = track["preview"]

        self.load_artwork(track["id"], track["artwork_url"])

    def clear(self):
        self.query_one("#info-title", Label).update("nothing playing")
        self.query_one("#info-artist", Label).update("")
        self.query_one("#info-meta", Label).update("pick a track and hit enter")
        self.query_one("#info-stats", Label).update("")
        self.query_one("#info-badge").display = False
        self.query_one("#artwork").display = False

    @work(thread=True, exclusive=True, group="artwork")
    def load_artwork(self, track_id, url):
        path = ARTWORK_DIR / f"{track_id}.jpg"
        artwork_url = get_artwork_url(url)
        if not path.exists() and artwork_url is not None:
            try:
                response = requests.get(artwork_url, timeout=5)
                response.raise_for_status()
                # temp name + rename so a half-downloaded file never gets shown
                tmp = path.with_suffix(".part")
                tmp.write_bytes(response.content)
                os.replace(tmp, path)
            except (requests.RequestException, OSError) as e:
                # no artwork isn't worth a popup
                self.log.error(f"artwork failed: {e}")

        if get_current_worker().is_cancelled:
            return
        self.app.call_from_thread(self.show_artwork, path if path.exists() else None)

    def show_artwork(self, path):
        image = self.query_one("#artwork", Image)
        if path is None:
            image.display = False
            return
        image.image = str(path)
        image.display = True
