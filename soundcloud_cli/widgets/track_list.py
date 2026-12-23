import requests
from textual import work
from textual.message import Message
from textual.widget import Widget
from textual.app import ComposeResult
from textual.suggester import SuggestFromList
from textual.widgets import DataTable, Input, Label
from textual.worker import get_current_worker
from soundcloud_cli.api import ClientIdError
from soundcloud_cli.helper import clean, fmt_count, fmt_time

PAGE_SIZE = 25

class TrackList(Widget):

    class TrackSelected(Message):
        def __init__(self, tracks, index):
            # tracks is the live results list, so "load more" grows the queue too
            self.tracks = tracks
            self.index = index
            super().__init__()

    def __init__(self, history=()):
        super().__init__()
        self.tracks = []
        self.current_query = ""
        self.has_more = False
        self.loading_more = False
        self.playing_id = None
        self.history = list(history)

    def compose(self) -> ComposeResult:
        yield Input(
            placeholder="search soundcloud…",
            id="search-input",
            suggester=SuggestFromList(self.history, case_sensitive=False),
        )
        yield Label("type something and hit [b]enter[/]\n[dim]previews (30s go+ clips) are marked[/]", id="empty-hint")
        yield DataTable(id="track-table", cursor_type="row", zebra_stripes=True)

    def on_mount(self) -> None:
        self.border_title = "search"
        table = self.query_one("#track-table", DataTable)
        table.add_column("", width=2, key="num")
        table.add_column("title", key="title")
        table.add_column("artist", key="artist")
        table.add_column("plays", key="plays")
        table.add_column("time", key="time")
        table.display = False

    def on_input_submitted(self, event: Input.Submitted) -> None:
        query = event.value.strip()
        if not query:
            return
        self.remember(query)
        self.query_one("#track-table", DataTable).loading = True
        self.search(query)

    def remember(self, query):
        if query in self.history:
            self.history.remove(query)
        self.history.insert(0, query)
        del self.history[50:]
        self.query_one("#search-input", Input).suggester = SuggestFromList(self.history, case_sensitive=False)

    #runs off the main thread, so no touching widgets in here
    @work(thread=True, exclusive=True, group="search")
    def search(self, query: str, offset: int = 0) -> None:
        result = None
        try:
            result = self.app.client.search(query, limit=PAGE_SIZE, offset=offset)
        except ClientIdError:
            self.notify("couldn't get a client_id from soundcloud.com - set one in your config", severity="error", timeout=8)
        except requests.HTTPError as e:
            self.notify(f"soundcloud error: {e.response.status_code if e.response is not None else e}", severity="error")
        except requests.RequestException:
            self.notify("couldn't reach soundcloud", severity="error")

        # a newer search already took over, drop these results
        if get_current_worker().is_cancelled:
            return
        if offset:
            self.app.call_from_thread(self.add_more, query, result)
        else:
            self.app.call_from_thread(self.show_results, query, result)

    def show_results(self, query, result):
        table = self.query_one("#track-table", DataTable)
        table.loading = False
        # a new search cancels any "load more" still in flight
        self.loading_more = False
        if result is None:
            return

        tracks, self.has_more = result
        # new list object on purpose: the player's queue keeps the old one
        self.tracks = list(tracks)
        self.current_query = query
        table.clear()
        self.add_rows(tracks)
        self.update_count()

        found = bool(tracks)
        table.display = found
        self.query_one("#empty-hint").display = not found
        if not found:
            self.query_one("#empty-hint", Label).update(f"nothing found for [b]{clean(query, 40)}[/]")
            return
        table.move_cursor(row=0)
        table.focus()

    def add_more(self, query, result):
        self.loading_more = False
        if result is None or query != self.current_query:
            return
        tracks, self.has_more = result
        known = {t["id"] for t in self.tracks}
        tracks = [t for t in tracks if t["id"] not in known]
        start = len(self.tracks)
        self.tracks.extend(tracks)
        self.add_rows(tracks, start)
        self.update_count()

    def add_rows(self, tracks, start=0):
        table = self.query_one("#track-table", DataTable)
        for i, track in enumerate(tracks, start=start):
            title = clean(track["title"], 52)
            if track["preview"]:
                title = f"[dim]{title}  [italic]preview[/][/]"
            table.add_row(
                "▶" if track["id"] == self.playing_id else "",
                title,
                clean(track["username"], 22),
                fmt_count(track["playback_count"]),
                fmt_time(track["duration"] / 1000),
                key=str(i),
            )

    def update_count(self):
        more = "+" if self.has_more else ""
        self.border_subtitle = f"{len(self.tracks)}{more} results" if self.tracks else ""

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted):
        # infinite scroll: fetch the next page when the cursor nears the bottom
        table = self.query_one("#track-table", DataTable)
        near_end = event.cursor_row >= table.row_count - 3
        if near_end and self.has_more and not self.loading_more:
            self.loading_more = True
            self.border_subtitle = f"{len(self.tracks)} results · loading more…"
            self.search(self.current_query, offset=len(self.tracks))

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        index = event.row_key.value
        if index is None:
            return
        self.post_message(TrackList.TrackSelected(self.tracks, int(index)))

    def mark_playing(self, track_id):
        table = self.query_one("#track-table", DataTable)
        for i, track in enumerate(self.tracks):
            want = "▶" if track["id"] == track_id else ""
            was = "▶" if track["id"] == self.playing_id else ""
            if want != was:
                table.update_cell(str(i), "num", want)
        self.playing_id = track_id
