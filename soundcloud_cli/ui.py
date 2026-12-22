from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.theme import Theme
from textual.widgets import Footer

from soundcloud_cli.widgets import NowPlayingBar
from soundcloud_cli.widgets.track_list import TrackList
from soundcloud_cli.widgets.track_info import TrackInfo
from soundcloud_cli.api import SoundCloudClient
from soundcloud_cli.player import Player

SOUNDCLOUD_THEME = Theme(
    name="soundcloud",
    primary="#ff5500",
    secondary="#ff7733",
    accent="#ff5500",
    foreground="#e4e4e4",
    background="#121212",
    surface="#191919",
    panel="#222222",
    dark=True,
)

class SoundCloudApp(App):
    CSS_PATH = "../app.tcss"
    TITLE = "soundcloud-cli"

    BINDINGS = [
        Binding("slash", "focus_search", "search"),
        Binding("space", "toggle_pause", "play/pause"),
        Binding("plus,equals_sign", "volume(5)", "vol +"),
        Binding("minus", "volume(-5)", "vol -"),
        Binding("q", "quit", "quit"),
    ]

    def __init__(self):
        super().__init__()
        self.client = SoundCloudClient()
        self.player = Player()

    def compose(self) -> ComposeResult:
        with Horizontal(id="main"):
            yield TrackList()
            yield TrackInfo()
        yield NowPlayingBar()
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(SOUNDCLOUD_THEME)
        self.theme = "soundcloud"
        self.query_one("#search-input").focus()
        self.set_interval(1, self.update_progress)

    def update_progress(self) -> None:
        bar = self.query_one(NowPlayingBar)
        if self.player.is_playing():
            try:
                bar.position = self.player.get_position() or 0.0
            except Exception:
                pass
        elif bar.title:
            # mpv exited on its own -> track finished
            bar.reset()

    #ACTIONS
    def action_focus_search(self) -> None:
        self.query_one("#search-input").focus()

    def action_toggle_pause(self) -> None:
        if not self.player.is_playing():
            return
        bar = self.query_one(NowPlayingBar)
        if bar.paused:
            self.player.resume()
        else:
            self.player.pause()
        bar.paused = not bar.paused

    def action_volume(self, step: int) -> None:
        bar = self.query_one(NowPlayingBar)
        bar.volume = max(0, min(100, bar.volume + step))
        if self.player.is_playing():
            self.player.set_volume(bar.volume)

    #MESSAGES
    def on_track_list_track_selected(self, message: TrackList.TrackSelected):
        track = message.track
        try:
            url = self.client.get_stream_url(track["transcodings"])
            self.player.play(url)
        except (ValueError, TimeoutError) as e:
            self.notify(str(e), severity="error")
            return

        bar = self.query_one(NowPlayingBar)
        # fresh mpv starts at 100, keep whatever the user had
        self.player.set_volume(bar.volume)
        bar.paused = False
        bar.artist = track["username"]
        bar.title = track["title"]
        bar.duration = track["duration"] / 1000
        bar.position = 0.0

        self.query_one(TrackInfo).update_label(track)

    def on_now_playing_bar_seeked(self, message: NowPlayingBar.Seeked):
        if not self.player.is_playing():
            return
        self.player.seek(message.position)
        self.query_one(NowPlayingBar).position = message.position

    def on_unmount(self) -> None:
        self.player.stop()

if __name__ == "__main__":
    app = SoundCloudApp()
    app.run()
