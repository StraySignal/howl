"""Past transcripts: every transcript Howl has made (or been shown), to reopen, edit, name speakers in, or export."""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Input, Static

from .draw import AMBER, VOICE
from .footer import WrapFooter
from .look import Plate
from . import history
from .browser import BrowserScreen
from .export_screen import ExportScreen
from .paths import tilde
from .session import Session
from .uiutil import fmt_elapsed


@dataclass
class Summary:
    named: int = 0
    speakers: int = 0
    seconds: float = 0.0
    readable: bool = False


def summarise(path: str) -> Summary:
    """Speaker and length figures read from the result file (blank if it's gone or unreadable)."""
    try:
        data = json.loads(Path(path).read_text())
        speakers = data["speakers"]
        ends = [u["end"] for u in data["utterances"]]
    except (OSError, ValueError, KeyError, TypeError):
        return Summary()
    people = [s for s in speakers.values() if not s.get("crowd")]          # the crowd isn't a person to name
    return Summary(sum(1 for s in people if s.get("name")), len(people), max(ends, default=0.0), True)


class HistoryScreen(Screen):
    BINDINGS = [
        Binding("escape", "back", "Menu"),
        Binding("x", "export", "Export"),
        Binding("d", "forget", "Remove from list"),
        Binding("i", "import_folder", "Add a folder"),
        Binding("o", "open_file", "Open a file"),
        Binding("slash", "filter", "Filter"),
    ]
    CSS = """
    #filter { margin: 0 1 1 1; }
    #entries { height: 1fr; margin: 0 1; }
    #hint { height: auto; padding: 0 2; color: $text-muted; }
    """

    def __init__(self):
        super().__init__()
        self._entries: list[history.Entry] = []
        self._summaries: dict[str, Summary] = {}

    def compose(self) -> ComposeResult:
        yield Plate("PAST")
        yield Input(placeholder="filter: type part of a name, folder or note (press / to jump here)", id="filter")
        yield DataTable(id="entries", cursor_foreground_priority="renderable", cursor_type="row", zebra_stripes=True)
        yield Static("", id="hint")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.sub_title = "past transcripts"
        table = self.query_one("#entries", DataTable)
        for key, label in (("when", "When"), ("source", "Recording"), ("speakers", "Speakers"), ("length", "Length"),
                           ("notes", "Notes"), ("where", "Folder")):
            table.add_column(label, key=key)
        table.focus()
        self.reload()

    def on_screen_resume(self) -> None:
        self.reload()      # coming back from the viewer or an export: names and notes may have changed

    def action_back(self) -> None:
        self.app.pop_screen()

    # ---- loading and showing -------------------------------------------------------------

    def reload(self) -> None:
        self.run_worker(self._reload(), exclusive=True, group="reload")

    async def _reload(self) -> None:
        entries = history.load()
        summaries = await asyncio.to_thread(lambda: {e.path: summarise(e.path) for e in entries})   # reads many files: off the UI thread
        self._entries, self._summaries = entries, summaries
        self.fill()

    def fill(self) -> None:
        table = self.query_one("#entries", DataTable)
        needle = self.query_one("#filter", Input).value.strip().casefold()
        keep = self.current_path()
        table.clear()
        shown = 0
        for e in self._entries:
            hay = " ".join([e.source, e.path, *e.exports]).casefold()
            if needle and needle not in hay:
                continue
            s = self._summaries.get(e.path, Summary())
            name = Text(e.source or Path(e.path).stem)
            if not e.exists:
                name.append("  (missing)", style=f"bold {AMBER}")
            notes = Text("" if not e.exports else (Path(e.exports[0]).name if len(e.exports) == 1 else f"{len(e.exports)} notes"),
                         style=VOICE)
            table.add_row(e.when.replace("T", " ")[:16], name, f"{s.named}/{s.speakers} named" if s.readable else "-",
                          fmt_elapsed(s.seconds) if s.readable else "-",
                          notes, tilde(Path(e.path).parent), key=e.path)
            shown += 1
        if keep and keep in table.rows:
            table.move_cursor(row=table.get_row_index(keep))
        total = len(self._entries)
        self.sub_title = f"past transcripts: {shown}" + (f" of {total}" if shown != total else "")
        self.query_one("#hint", Static).update(
            "" if shown else ("Nothing matches that filter." if total else
                              "Nothing here yet. Transcribe something, or press i to add a folder of existing transcripts, "
                              "or o to open one from disk."))

    def current_path(self) -> str | None:
        table = self.query_one("#entries", DataTable)
        if not table.row_count:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        except Exception:  # noqa: BLE001  (cursor not placed yet)
            return None

    def current(self) -> history.Entry | None:
        path = self.current_path()
        return next((e for e in self._entries if e.path == path), None)

    # ---- filtering ---------------------------------------------------------------------------

    def action_filter(self) -> None:
        self.query_one("#filter", Input).focus()

    @on(Input.Changed, "#filter")
    def _filter_changed(self) -> None:
        self.fill()

    @on(Input.Submitted, "#filter")
    def _filter_done(self) -> None:
        self.query_one("#entries", DataTable).focus()      # Enter hands the keyboard back to the list

    # ---- acting on an entry ----------------------------------------------------------------------

    def _usable(self) -> history.Entry | None:
        entry = self.current()
        if entry is None:
            return None
        if not entry.exists:
            self.notify("That transcript file isn't there any more. Press d to remove it from the list.", severity="warning")
            return None
        return entry

    @on(DataTable.RowSelected, "#entries")
    def _open(self) -> None:
        if (entry := self._usable()):
            self.app.open_result(Path(entry.path))

    def action_export(self) -> None:
        if not (entry := self._usable()):
            return
        try:
            session = Session(Path(entry.path))
        except (OSError, ValueError) as e:
            self.notify(f"Can't open {Path(entry.path).name}: {e}", severity="error")
            return
        self.app.push_screen(ExportScreen(session))

    def action_forget(self) -> None:
        if (entry := self.current()):
            history.forget(entry.path)
            self.notify("Removed from the list. The transcript files themselves are untouched.")
            self.reload()

    def action_import_folder(self) -> None:
        self.app.push_screen(BrowserScreen(Path.home(), "dir", None, "Add every Howl transcript found in this folder (and below)"),
                             self._imported)

    def _imported(self, picked: list[Path] | None) -> None:
        if not picked:
            return

        async def work() -> None:
            added = await asyncio.to_thread(history.import_folder, picked[0], True)
            self.notify(f"Added {added} transcript{'s' if added != 1 else ''}." if added else "No new transcripts found there.")
            self.reload()

        self.run_worker(work(), group="import")

    def action_open_file(self) -> None:
        self.app.push_screen(BrowserScreen(Path.home(), "files", frozenset({".json"}), "Open a transcript (.json)"), self._opened)

    def _opened(self, picked: list[Path] | None) -> None:
        if not picked:
            return
        if picked[0].is_dir():
            self.notify("Choose a transcript file (.json), not a folder.", severity="warning")
            return
        self.app.open_result(picked[0])
