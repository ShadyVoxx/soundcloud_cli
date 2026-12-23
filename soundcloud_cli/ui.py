import random
import threading

import requests
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.message import Message
from textual.theme import Theme
from textual.widgets import DataTable, Footer, HelpPanel, Input
from textual.worker import get_current_worker

from soundcloud_cli.widgets import NowPlayingBar
from soundcloud_cli.widgets.track_list import TrackList
from soundcloud_cli.widgets.track_info import TrackInfo
from soundcloud_cli.api import SoundCloudClient
from soundcloud_cli.config import load_state, save_state
from soundcloud_cli.player import Player, PlayerError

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

REPEAT_MODES = ["off", "all", "one"]
NARROW = 100

class PlayerEvent(Message):
    def __init__(self, name, value):
        self.name = name
        self.value = value
        super().__init__()

class SoundCloudApp(App):
    CSS_PATH = "app.tcss"
    TITLE = "soundcloud-cli"

    BINDINGS = [
        Binding("slash", "focus_search", "search"),
        Binding("escape", "focus_results", "results", show=False),
        Binding("space", "toggle_pause", "play/pause"),
        Binding("n", "next", "next"),
        Binding("p", "previous", "prev"),
        # priority so the table's own left/right don't eat them
        Binding("left", "seek(-5)", "seek -5s", show=False, priority=True),
        Binding("right", "seek(5)", "seek +5s", show=False, priority=True),
        Binding("shift+left", "seek(-30)", "seek -30s", show=False, priority=True),
        Binding("shift+right", "seek(30)", "seek +30s", show=False, priority=True),
        Binding("plus,equals_sign", "volume(5)", "volume up", show=False),
        Binding("minus", "volume(-5)", "volume down", show=False),
        Binding("m", "mute", "mute", show=False),
        Binding("s", "shuffle", "shuffle", show=False),
        Binding("r", "repeat", "repeat", show=False),
        Binding("question_mark", "help", "keys"),
        Binding("q", "quit", "quit"),
    ]

    def __init__(self, player_args=()):
        super().__init__()
        self.bar = None
        self.track_list = None
        self.client = SoundCloudClient()
        self.player = Player(on_event=self._forward_player_event, extra_args=player_args)
        self.saved = load_state()

        # queue = the results list the track was picked from (same object,
        # so loading more results grows it), index = what's playing in it
        self.queue = []
        self.index = None
        self.current = None
        self.back_stack = []
        self.played = set()

        self.loading = False
        self.paused = False
        self.buffering = False
        self.load_gen = 0
        self.issued_gen = 0
        self.play_lock = threading.Lock()
        self.quitting = False

    def compose(self) -> ComposeResult:
        with Horizontal(id="main"):
            yield TrackList(history=self.saved.get("history", []))
            yield TrackInfo()
        yield NowPlayingBar()
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(SOUNDCLOUD_THEME)
        self.theme = "soundcloud"

        # kept for on_unmount, the widgets can't be queried anymore by then
        self.bar = bar = self.query_one(NowPlayingBar)
        self.track_list = self.query_one(TrackList)
        bar.volume = self.saved.get("volume", 100)
        bar.shuffle = self.saved.get("shuffle", False)
        bar.repeat = self.saved.get("repeat", "off")

        self.query_one("#search-input").focus()
        self.set_class(self.size.width < NARROW, "-narrow")
        self.start_player()

    def start_player(self):
        # main thread on purpose, see Player.start
        if not Player.available():
            self.notify("mpv isn't installed - you can search but not play. install it with your package manager",
                        severity="error", timeout=15)
            return
        try:
            self.player.start(volume=self.query_one(NowPlayingBar).volume)
        except PlayerError as e:
            self.notify(f"couldn't start mpv: {e}", severity="error", timeout=10)

    def on_resize(self, event) -> None:
        # hide the info panel on small terminals instead of squashing both
        self.set_class(event.size.width < NARROW, "-narrow")

    def check_action(self, action, parameters):
        # arrows belong to the search box while typing in it
        if action == "seek" and isinstance(self.focused, Input):
            return False
        return True

    #PLAYER EVENTS
    def _forward_player_event(self, name, value):
        # called on the player's reader thread. post_message is thread safe and
        # doesn't wait, call_from_thread would deadlock if the handler talks to mpv
        if not self.quitting:
            self.post_message(PlayerEvent(name, value))

    def on_player_event(self, event: PlayerEvent) -> None:
        bar = self.query_one(NowPlayingBar)
        name, value = event.name, event.value

        if name == "time-pos" and value is not None and not self.loading:
            bar.position = value
        elif name == "duration" and value and not self.loading:
            # mpv's duration beats the api's (previews are 30s, not the full length)
            bar.duration = value
        elif name == "pause":
            self.paused = bool(value)
        elif name == "paused-for-cache":
            self.buffering = bool(value)
        elif name == "volume" and value is not None:
            bar.volume = round(value)
        elif name == "mute":
            bar.muted = bool(value)
        elif name == "file-loaded":
            # ignore a late file-loaded from a track the user already skipped
            if self.issued_gen == self.load_gen:
                self.loading = False
        elif name == "end-file":
            if self.loading:
                pass  # the old track got replaced, not finished
            elif value == "eof":
                self.advance(auto=True)
            elif value == "error":
                self.notify("mpv couldn't play that track", severity="error")
                self.stop_playback()
        elif name == "exit":
            self.notify("mpv stopped unexpectedly, restarting it", severity="warning")
            self.stop_playback(tell_player=False)
            self.start_player()
        self.refresh_state()

    def refresh_state(self):
        bar = self.query_one(NowPlayingBar)
        if self.current is None:
            bar.state = "stopped"
        elif self.loading:
            bar.state = "loading"
        elif self.buffering:
            bar.state = "buffering"
        elif self.paused:
            bar.state = "paused"
        else:
            bar.state = "playing"

    #QUEUE
    def play_index(self, index, remember=True):
        track = self.queue[index]
        if remember and self.index is not None and self.index != index:
            self.back_stack.append(self.index)
        self.index = index
        self.current = track
        self.played.add(track["id"])

        # show it right away, the actual playback catches up in the worker
        self.loading = True
        self.load_gen += 1
        bar = self.query_one(NowPlayingBar)
        bar.title = track["title"]
        bar.artist = track["username"]
        bar.duration = track["duration"] / 1000
        bar.position = 0.0
        self.refresh_state()
        self.query_one(TrackInfo).update_label(track)
        self.query_one(TrackList).mark_playing(track["id"])

        self.start_track(track, self.load_gen)

    @work(thread=True, exclusive=True, group="player")
    def start_track(self, track, gen):
        with self.play_lock:
            # user already picked something else while we waited
            if get_current_worker().is_cancelled:
                return
            try:
                url = self.client.get_stream_url(track)
                if get_current_worker().is_cancelled:
                    return
                self.issued_gen = gen
                self.player.load(url, title=f"{track['title']} — {track['username']}")
            except (PlayerError, ValueError, requests.RequestException) as e:
                if not get_current_worker().is_cancelled:
                    self.call_from_thread(self.track_failed, gen, str(e))

    def track_failed(self, gen, error):
        if gen != self.load_gen:
            return
        self.notify(error, severity="error")
        self.stop_playback()

    def next_index(self, auto):
        if not self.queue or self.index is None:
            return None
        if auto and self.repeat == "one":
            return self.index

        others = [i for i in range(len(self.queue)) if i != self.index]
        # don't autoplay into 30s previews unless that's all there is
        full = [i for i in others if not self.queue[i]["preview"]]
        candidates = full or others
        if not candidates:
            return self.index if self.repeat == "all" else None

        if self.shuffle:
            fresh = [i for i in candidates if self.queue[i]["id"] not in self.played]
            if not fresh:
                if self.repeat != "all" and auto:
                    return None
                self.played = {self.current["id"]}
                fresh = candidates
            return random.choice(fresh)

        after = [i for i in candidates if i > self.index]
        if after:
            return after[0]
        if self.repeat == "all" or not auto:
            # wrap around (manual "next" at the end wraps too, like most players)
            return candidates[0]
        return None

    def advance(self, auto):
        nxt = self.next_index(auto)
        if nxt is None:
            if auto:
                self.stop_playback()
            return
        self.play_index(nxt, remember=not (auto and nxt == self.index))

    def stop_playback(self, tell_player=True):
        self.current = None
        self.index = None
        self.loading = False
        self.load_gen += 1
        if tell_player:
            try:
                self.player.stop()
            except PlayerError:
                pass
        self.query_one(NowPlayingBar).reset()
        self.query_one(TrackInfo).clear()
        self.query_one(TrackList).mark_playing(None)
        self.refresh_state()

    @property
    def shuffle(self):
        return self.query_one(NowPlayingBar).shuffle

    @property
    def repeat(self):
        return self.query_one(NowPlayingBar).repeat

    def control(self, fn, *args):
        # player calls from key handlers: report problems instead of crashing
        try:
            fn(*args)
            return True
        except PlayerError as e:
            self.notify(str(e), severity="error")
            return False

    #ACTIONS
    def action_focus_search(self) -> None:
        self.query_one("#search-input").focus()

    def action_focus_results(self) -> None:
        table = self.query_one("#track-table", DataTable)
        if table.display:
            table.focus()

    def action_toggle_pause(self) -> None:
        if self.current is None:
            # nothing playing yet: space plays the highlighted row
            table = self.query_one("#track-table", DataTable)
            if table.display and table.row_count:
                table.action_select_cursor()
            return
        if not self.loading:
            self.control(self.player.toggle_pause)

    def action_next(self) -> None:
        if self.current is not None:
            self.advance(auto=False)

    def action_previous(self) -> None:
        if self.current is None:
            return
        # like every player: restart the track unless we're right at the start
        if self.query_one(NowPlayingBar).position > 3 or not self.back_stack:
            if not self.loading:
                self.control(self.player.seek, 0)
            return
        self.play_index(self.back_stack.pop(), remember=False)

    def action_seek(self, step: int) -> None:
        if self.current is None or self.loading:
            return
        bar = self.query_one(NowPlayingBar)
        target = max(0.0, min(bar.duration - 1, bar.position + step))
        if self.control(self.player.seek, target):
            bar.position = target

    def action_volume(self, step: int) -> None:
        bar = self.query_one(NowPlayingBar)
        bar.volume = max(0, min(100, bar.volume + step))
        if self.player.alive():
            self.control(self.player.set_volume, bar.volume)

    def action_mute(self) -> None:
        if self.player.alive():
            self.control(self.player.toggle_mute)

    def action_shuffle(self) -> None:
        bar = self.query_one(NowPlayingBar)
        bar.shuffle = not bar.shuffle
        if self.current is not None:
            self.played = {self.current["id"]}
        self.notify(f"shuffle {'on' if bar.shuffle else 'off'}", timeout=2)

    def action_repeat(self) -> None:
        bar = self.query_one(NowPlayingBar)
        bar.repeat = REPEAT_MODES[(REPEAT_MODES.index(bar.repeat) + 1) % len(REPEAT_MODES)]
        label = {"off": "repeat off", "all": "repeat all", "one": "repeat this track"}[bar.repeat]
        self.notify(label, timeout=2)

    def action_help(self) -> None:
        if self.screen.query(HelpPanel):
            self.action_hide_help_panel()
        else:
            self.action_show_help_panel()

    #MESSAGES
    def on_track_list_track_selected(self, message: TrackList.TrackSelected):
        if message.tracks is not self.queue:
            # picked from a new search: that list becomes the queue
            self.queue = message.tracks
            self.back_stack.clear()
            self.played.clear()
            self.index = None
        if not self.player.alive():
            self.notify("mpv isn't running, can't play", severity="error")
            return
        self.play_index(message.index)

    def on_now_playing_bar_seeked(self, message: NowPlayingBar.Seeked):
        if self.current is None or self.loading:
            return
        if self.control(self.player.seek, message.position):
            self.query_one(NowPlayingBar).position = message.position

    def on_now_playing_bar_pause_clicked(self, message: NowPlayingBar.PauseClicked):
        self.action_toggle_pause()

    def on_unmount(self) -> None:
        self.quitting = True
        bar = self.bar
        if bar is None:
            self.player.quit()
            return
        try:
            save_state({
                "volume": bar.volume,
                "shuffle": bar.shuffle,
                "repeat": bar.repeat,
                "history": self.track_list.history,
            })
        except OSError:
            pass
        self.player.quit()

def main():
    SoundCloudApp().run()

if __name__ == "__main__":
    main()
