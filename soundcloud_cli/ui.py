import threading

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.theme import Theme
from textual.widgets import Footer, Input
from textual.worker import get_current_worker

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
        Binding("escape", "focus_results", "results", show=False),
        Binding("space", "toggle_pause", "play/pause"),
        # priority so the table's own left/right don't eat them
        Binding("left", "seek(-5)", "-5s", priority=True),
        Binding("right", "seek(5)", "+5s", priority=True),
        Binding("plus,equals_sign", "volume(5)", "vol +"),
        Binding("minus", "volume(-5)", "vol -"),
        Binding("q", "quit", "quit"),
    ]

    def __init__(self):
        super().__init__()
        self.client = SoundCloudClient()
        self.player = Player()
        # only one thread gets to start/stop mpv at a time
        self.play_lock = threading.Lock()
        self.starting = False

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
        self.set_interval(0.5, self.update_progress)

    def check_action(self, action, parameters):
        # arrows belong to the search box while typing in it
        if action == "seek" and isinstance(self.focused, Input):
            return False
        return True

    def update_progress(self) -> None:
        if self.starting:
            return
        bar = self.query_one(NowPlayingBar)
        if self.player.is_playing():
            try:
                bar.position = self.player.get_position() or 0.0
            except Exception:
                pass
        elif bar.title:
            # mpv exited on its own -> track finished
            bar.reset()
            self.query_one(TrackList).mark_playing(None)

    #ACTIONS
    def action_focus_search(self) -> None:
        self.query_one("#search-input").focus()

    def action_focus_results(self) -> None:
        self.query_one("#track-table").focus()

    def action_toggle_pause(self) -> None:
        if self.starting or not self.player.is_playing():
            return
        bar = self.query_one(NowPlayingBar)
        try:
            if bar.paused:
                self.player.resume()
            else:
                self.player.pause()
        except OSError:
            return
        bar.paused = not bar.paused

    def action_seek(self, step: int) -> None:
        if self.starting or not self.player.is_playing():
            return
        bar = self.query_one(NowPlayingBar)
        target = max(0.0, min(bar.duration - 1, bar.position + step))
        self.player.seek(target)
        bar.position = target

    def action_volume(self, step: int) -> None:
        bar = self.query_one(NowPlayingBar)
        bar.volume = max(0, min(100, bar.volume + step))
        if not self.starting and self.player.is_playing():
            try:
                self.player.set_volume(bar.volume)
            except OSError:
                pass

    #MESSAGES
    def on_track_list_track_selected(self, message: TrackList.TrackSelected):
        track = message.track
        bar = self.query_one(NowPlayingBar)

        # show it right away, the actual playback catches up in the worker
        self.starting = True
        bar.paused = False
        bar.artist = track["username"]
        bar.title = track["title"]
        bar.duration = track["duration"] / 1000
        bar.position = 0.0
        self.query_one(TrackInfo).update_label(track)

        self.start_track(track, bar.volume)

    @work(thread=True, exclusive=True, group="player")
    def start_track(self, track, volume):
        with self.play_lock:
            # user already picked something else while we waited
            if get_current_worker().is_cancelled:
                return
            try:
                url = self.client.get_stream_url(track["transcodings"])
                self.player.play(url)
                # fresh mpv starts at 100, keep whatever the user had
                self.player.set_volume(volume)
            except Exception as e:
                self.call_from_thread(self.track_failed, str(e))
                return

        if not get_current_worker().is_cancelled:
            self.call_from_thread(self.track_started)

    def track_started(self):
        self.starting = False

    def track_failed(self, error):
        self.starting = False
        self.notify(error, severity="error")
        self.query_one(NowPlayingBar).reset()
        self.query_one(TrackList).mark_playing(None)

    def on_now_playing_bar_seeked(self, message: NowPlayingBar.Seeked):
        if self.starting or not self.player.is_playing():
            return
        self.player.seek(message.position)
        self.query_one(NowPlayingBar).position = message.position

    def on_unmount(self) -> None:
        self.player.stop()

if __name__ == "__main__":
    app = SoundCloudApp()
    app.run()
