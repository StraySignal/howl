"""Result viewer screen: speakers on the left, sentence sections on the right (read-only for now)."""
from __future__ import annotations

from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import DataTable, Footer, Header, OptionList
from textual.widgets.option_list import Option

from .formats import _ts
from .session import Session

# Distinct, readable on dark and light terminals.
PALETTE = ["cyan", "magenta", "yellow", "green", "blue", "red", "bright_cyan", "bright_magenta"]


class ResultScreen(Screen):
    BINDINGS = [
        Binding("f", "toggle_filter", "Filter to speaker"),
        Binding("tab", "switch_pane", "Switch pane"),
        Binding("escape", "back", "Back"),
    ]
    CSS = """
    #speakers { width: 44; border: round $primary; }
    #sections { width: 1fr; border: round $primary; }
    """

    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self.filter_label: str | None = None  # None = show every speaker

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            yield DataTable(id="speakers", cursor_type="row", zebra_stripes=True)
            yield OptionList(id="sections")
        yield Footer()

    def on_mount(self) -> None:
        self.sub_title = self.session.result.get("source", self.session.path.name)
        table = self.query_one("#speakers", DataTable)
        table.add_columns("Speaker", "Name", "Match", "Talk", "Turns")
        self.refresh_speakers()
        self.refresh_sections()
        self.query_one("#sections", OptionList).focus()

    # ---- rendering -----------------------------------------------------------------

    def color(self, label: str) -> str:
        labels = self.session.labels()
        return PALETTE[labels.index(label) % len(PALETTE)] if label in labels else "white"

    def refresh_speakers(self) -> None:
        table = self.query_one("#speakers", DataTable)
        table.clear()
        for label in self.session.labels():
            s = self.session.stats(label)
            match = f"{s['score']:.2f}" if s["score"] else ("set" if s["manual"] and s["name"] else "")
            table.add_row(Text(label, style=self.color(label)), s["name"] or "-", match,
                          f"{s['talk'] / 60:.1f}m", str(s["turns"]), key=label)

    def refresh_sections(self) -> None:
        listing = self.query_one("#sections", OptionList)
        keep = None  # section to stay on across a refresh (e.g. toggling the filter)
        if listing.highlighted is not None and listing.option_count:
            keep = listing.get_option_at_index(listing.highlighted).id
        listing.clear_options()
        options = []
        for i, sec in enumerate(self.session.sections):
            if self.filter_label and sec["speaker"] != self.filter_label:
                continue
            line = Text()
            line.append(f"{_ts(sec['start'])} ", style="dim")
            line.append(f"{self.session.display_name(sec['speaker'])}: ", style=f"bold {self.color(sec['speaker'])}")
            line.append(sec["text"])
            options.append(Option(line, id=str(i)))
        listing.add_options(options)
        if options:
            listing.highlighted = next((i for i, o in enumerate(options) if o.id == keep), 0)
        self.query_one("#sections").border_title = (
            f"{len(options)} sections" + (f" - {self.session.display_name(self.filter_label)} only" if self.filter_label else ""))

    def highlighted_speaker(self) -> str | None:
        """Speaker under the cursor in the table, else the speaker of the highlighted section."""
        if self.focused is self.query_one("#speakers"):
            table = self.query_one("#speakers", DataTable)
            if table.row_count:
                return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        listing = self.query_one("#sections", OptionList)
        if listing.highlighted is not None:
            return self.session.sections[int(listing.get_option_at_index(listing.highlighted).id)]["speaker"]
        return None

    # ---- actions -------------------------------------------------------------------

    def action_toggle_filter(self) -> None:
        self.filter_label = None if self.filter_label else self.highlighted_speaker()
        self.refresh_sections()

    def action_switch_pane(self) -> None:
        other = "#sections" if self.focused is self.query_one("#speakers") else "#speakers"
        self.query_one(other).focus()

    def action_back(self) -> None:
        self.dismiss()


def open_result(path: str | Path, media: str | Path | None = None) -> ResultScreen:
    return ResultScreen(Session(Path(path), Path(media) if media else None))
