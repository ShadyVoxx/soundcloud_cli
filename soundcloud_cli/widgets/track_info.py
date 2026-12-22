from textual import work
from textual.containers import Center
from textual.widget import Widget
from textual.app import ComposeResult
from textual.widgets import Label
from textual_image.widget import Image
from textual.worker import get_current_worker
from soundcloud_cli.helper import clean, fmt_time, get_artwork_url
import requests
import os

CACHE_DIR = os.path.join(
    os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")),
    "soundcloud_cli"
)
os.makedirs(CACHE_DIR, exist_ok=True)

ARTWORK_PATH = os.path.join(CACHE_DIR, "artwork.jpg")

class TrackInfo(Widget):

    def compose(self) -> ComposeResult:
        with Center(id="artwork-wrap"):
            yield Image(id="artwork")
        yield Label("nothing playing", id="info-title")
        yield Label("", id="info-artist")
        yield Label("pick a track and hit enter", id="info-meta")

    def on_mount(self) -> None:
        self.border_title = "now playing"
        self.query_one("#artwork").display = False

    def update_label(self, track) -> None:
        self.query_one("#info-title", Label).update(clean(track["title"], 34))
        self.query_one("#info-artist", Label).update(clean(track["username"], 34))

        plays = f"▶ {track['playback_count']:,}"
        length = fmt_time(track["duration"] / 1000)
        self.query_one("#info-meta", Label).update(f"{plays}  ·  {length}")

        self.load_artwork(track["artwork_url"])

    @work(thread=True, exclusive=True, group="artwork")
    def load_artwork(self, url):
        artwork_url = get_artwork_url(url)
        path = None
        if artwork_url is not None:
            try:
                response = requests.get(artwork_url, timeout=5)
                response.raise_for_status()
                with open(ARTWORK_PATH, "wb") as f:
                    f.write(response.content)
                path = ARTWORK_PATH
            except Exception as e:
                # no artwork isn't worth a popup
                self.log.error(f"artwork failed: {e}")

        if get_current_worker().is_cancelled:
            return
        self.app.call_from_thread(self.show_artwork, path)

    def show_artwork(self, path):
        image = self.query_one("#artwork", Image)
        if path is None:
            image.display = False
            return
        # same filename every time, so clear it first or it won't redraw
        image.image = None
        image.image = path
        image.display = True
