import requests
from textual.message import Message
from textual.widget import Widget
from textual.app import ComposeResult
from textual.widgets import DataTable, Input
from soundcloud_cli.helper import clean, fmt_time

class TrackList(Widget):

    class TrackSelected(Message):
        def __init__(self, track):
            self.track = track
            super().__init__()

    def __init__(self):
        super().__init__()
        self.tracks = []
        self.playing_row = None

    def compose(self) -> ComposeResult:
        yield Input(placeholder="search soundcloud…", id="search-input")
        yield DataTable(id="track-table", cursor_type="row", zebra_stripes=True)

    def on_mount(self) -> None:
        self.border_title = "search"
        table = self.query_one("#track-table", DataTable)
        table.add_column("", width=2, key="num")
        table.add_column("title", key="title")
        table.add_column("artist", key="artist")
        table.add_column("time", key="time")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        query = event.value.strip()
        if query:
            self.search(query)

    def search(self, query: str) -> None:
        try:
            self.tracks = self.app.client.search(query, limit=25)
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 401:
                self.notify("soundcloud said no - check client_id in your config", severity="error")
            else:
                self.notify(str(e), severity="error")
            return
        except requests.RequestException:
            self.notify("couldn't reach soundcloud", severity="error")
            return

        table = self.query_one("#track-table", DataTable)
        table.clear()
        self.playing_row = None
        self.border_subtitle = f"{len(self.tracks)} results"

        if not self.tracks:
            self.notify(f"nothing found for '{query}'")
            return

        for i, track in enumerate(self.tracks):
            table.add_row(
                "",
                clean(track["title"], 48),
                clean(track["username"], 22),
                fmt_time(track["duration"] / 1000),
                key=str(i),
            )
        table.focus()

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        index = event.row_key.value
        if index is None:
            return
        self.mark_playing(index)
        self.post_message(TrackList.TrackSelected(self.tracks[int(index)]))

    def mark_playing(self, row_key):
        table = self.query_one("#track-table", DataTable)
        if self.playing_row is not None:
            table.update_cell(self.playing_row, "num", "")
        table.update_cell(row_key, "num", "▶")
        self.playing_row = row_key
