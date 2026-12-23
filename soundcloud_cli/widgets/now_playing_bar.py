from textual.containers import Horizontal
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.app import ComposeResult
from textual.widgets import Label, ProgressBar
from textual.events import Click
from soundcloud_cli.helper import clean, fmt_time

ICONS = {
    "stopped": "■",
    "loading": "◌",
    "buffering": "◌",
    "playing": "▶",
    "paused": "⏸",
}

class NowPlayingBar(Widget):
    title = reactive("")
    artist = reactive("")
    duration = reactive(0.0)
    position = reactive(0.0)
    volume = reactive(100)
    muted = reactive(False)
    # stopped / loading / buffering / playing / paused
    state = reactive("stopped")
    shuffle = reactive(False)
    repeat = reactive("off")

    class Seeked(Message):
        def __init__(self, position: float) -> None:
            self.position = position
            super().__init__()

    class PauseClicked(Message):
        pass

    class SeekableProgressBar(ProgressBar):
        def on_click(self, event: Click) -> None:
            bar = self.app.query_one(NowPlayingBar)
            if self.size.width == 0 or not bar.duration:
                return
            percentage = min(max(event.x / self.size.width, 0.0), 1.0)
            self.post_message(NowPlayingBar.Seeked(bar.duration * percentage))

    class StateIcon(Label):
        def on_click(self) -> None:
            self.post_message(NowPlayingBar.PauseClicked())

    def compose(self) -> ComposeResult:
        with Horizontal():
            yield self.StateIcon("■", id="np-state")
            yield Label("", id="np-track")
            yield self.SeekableProgressBar(id="np-progress", show_eta=False, show_percentage=False)
            yield Label("", id="np-time")
            yield Label("", id="np-modes")
            yield Label("", id="np-volume")

    def reset(self):
        self.title = ""
        self.artist = ""
        self.duration = 0.0
        self.position = 0.0
        self.state = "stopped"

    #WATCHERS
    def watch_title(self, value: str) -> None:
        self._update_track()

    def watch_artist(self, value: str) -> None:
        self._update_track()

    def watch_state(self, value: str) -> None:
        icon = self.query_one("#np-state", Label)
        icon.update(ICONS.get(value, "■"))
        icon.set_class(value in ("loading", "buffering"), "-busy")
        self._update_track()

    def watch_duration(self, value: float) -> None:
        # total=None makes the bar pulse, so park it at 1 when nothing's loaded
        self.query_one("#np-progress", ProgressBar).update(total=value or 1)
        self._update_time()

    def watch_position(self, value: float) -> None:
        self.query_one("#np-progress", ProgressBar).progress = min(value, self.duration or value)
        self._update_time()

    def watch_volume(self, value: int) -> None:
        self._update_volume()

    def watch_muted(self, value: bool) -> None:
        self._update_volume()

    def watch_shuffle(self, value: bool) -> None:
        self._update_modes()

    def watch_repeat(self, value: str) -> None:
        self._update_modes()

    #UPDATE
    def _update_track(self):
        label = self.query_one("#np-track", Label)
        if not self.title:
            label.update("[dim]nothing playing[/]")
            return
        text = f"[b]{clean(self.title, 40)}[/]  [dim]{clean(self.artist, 24)}[/]"
        if self.state == "loading":
            text += "  [dim italic]loading…[/]"
        elif self.state == "buffering":
            text += "  [dim italic]buffering…[/]"
        label.update(text)

    def _update_time(self):
        text = f"{fmt_time(self.position)} / {fmt_time(self.duration)}"
        self.query_one("#np-time", Label).update(text)

    def _update_volume(self):
        text = "muted" if self.muted else f"vol {round(self.volume)}%"
        label = self.query_one("#np-volume", Label)
        label.update(text)
        label.set_class(self.muted, "-muted")

    def _update_modes(self):
        # dim when off so the slot doesn't jump around
        shuffle = "[b]⇄[/]" if self.shuffle else "[dim]⇄[/]"
        repeat = {"off": "[dim]↻[/]", "all": "[b]↻[/]", "one": "[b]↻1[/]"}[self.repeat]
        self.query_one("#np-modes", Label).update(f"{shuffle} {repeat}")
