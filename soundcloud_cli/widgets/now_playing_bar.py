from textual.containers import Horizontal
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.app import ComposeResult
from textual.widgets import Label, ProgressBar
from textual.events import Click
from soundcloud_cli.helper import clean, fmt_time

class NowPlayingBar(Widget):
    title = reactive("")
    artist = reactive("")
    duration = reactive(0.0)
    position = reactive(0.0)
    volume = reactive(100)
    paused = reactive(False)

    class Seeked(Message):
        def __init__(self, position: float) -> None:
            self.position = position
            super().__init__()

    class SeekableProgressBar(ProgressBar):
        def on_click(self, event: Click) -> None:
            if self.size.width == 0:
                return
            percentage = event.x / self.size.width
            seek_pos = self.app.query_one(NowPlayingBar).duration * percentage
            self.post_message(NowPlayingBar.Seeked(seek_pos))

    def compose(self) -> ComposeResult:
        with Horizontal():
            yield Label("■", id="np-state")
            yield Label("", id="np-track")
            yield self.SeekableProgressBar(id="np-progress", show_eta=False, show_percentage=False)
            yield Label("", id="np-time")
            yield Label("", id="np-volume")

    def reset(self):
        self.title = ""
        self.artist = ""
        self.duration = 0.0
        self.position = 0.0
        self.paused = False

    #WATCHERS
    def watch_title(self, value: str) -> None:
        self._update_track()

    def watch_artist(self, value: str) -> None:
        self._update_track()

    def watch_paused(self, value: bool) -> None:
        self._update_state()

    def watch_duration(self, value: float) -> None:
        # total=None makes the bar pulse, so park it at 1 when nothing's loaded
        self.query_one("#np-progress", ProgressBar).update(total=value or 1)
        self._update_time()

    def watch_position(self, value: float) -> None:
        self.query_one("#np-progress", ProgressBar).progress = value
        self._update_time()

    def watch_volume(self, value: int) -> None:
        self.query_one("#np-volume", Label).update(f"vol {value}%")

    #UPDATE
    def _update_track(self):
        label = self.query_one("#np-track", Label)
        if not self.title:
            label.update("[dim]nothing playing[/]")
        else:
            label.update(f"[b]{clean(self.title, 40)}[/]  [dim]{clean(self.artist, 24)}[/]")
        self._update_state()

    def _update_state(self):
        if not self.title:
            icon = "■"
        elif self.paused:
            icon = "⏸"
        else:
            icon = "▶"
        self.query_one("#np-state", Label).update(icon)

    def _update_time(self):
        text = f"{fmt_time(self.position)} / {fmt_time(self.duration)}"
        self.query_one("#np-time", Label).update(text)
