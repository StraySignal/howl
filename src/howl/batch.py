"""The batch screen: review the recordings you're about to queue and set, for each one, where its results go
and which export profile (if any) to apply automatically when it finishes.

    #  File              Output             Profile    Title
    1  standup.mp4       ~/transcripts      meetings   Standup
    2  client-call.mp4   ~/transcripts      meetings   Client call
    3  interview.mp4     next to recording  -          -

Set one row (o p t), set every row at once (O P), or copy the row above (d, and D to fill down).
Dismisses with a list of BatchItem, or None if cancelled.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import Button, DataTable, Static

from .draw import AMBER
from .footer import WrapFooter
from .look import Plate
from .browser import BrowserScreen
from .export import default_title
from .modals import ChoiceModal, InputModal

NO_EXPORT = "__none__"


@dataclass
class BatchItem:
    path: Path
    out_dir: Path | None
    profile: str | None
    title: str


def short(path: Path | None) -> str:
    if path is None:
        return "next to recording"
    try:
        return "~/" + str(path.relative_to(Path.home()))
    except ValueError:
        return str(path)


class BatchScreen(Screen):
    BINDINGS = [
        Binding("o", "output", "Output"),
        Binding("O", "output_all", "Output (all)"),
        Binding("p", "profile", "Profile"),
        Binding("P", "profile_all", "Profile (all)"),
        Binding("d", "same_as_previous", "Same as previous"),
        Binding("D", "fill_down", "Fill down"),
        Binding("t", "title", "Title"),
        Binding("r", "reset", "Reset"),
        Binding("x", "remove", "Remove"),
        Binding("ctrl+s", "confirm", "Add to queue"),
        Binding("escape", "cancel", "Back"),
    ]
    CSS = """
    #help { height: auto; padding: 0 2; color: $text-muted; }
    #rows { height: 1fr; margin: 0 1; }
    #status { height: auto; padding: 0 2; }
    #buttons { height: auto; margin: 0 1; }
    #buttons Button { margin-right: 2; }
    """

    def __init__(self, files: list[Path], default_out: Path | None, profiles: list[str]):
        super().__init__()
        self.default_out = default_out
        self.profiles = profiles
        self.items = [BatchItem(Path(f), default_out, None, default_title(Path(f))) for f in files]
        self.message = ""

    # ---- layout --------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Plate("BATCH")
        yield Static(Text("o/p/t: this file's output, profile, meeting name   O/P: set for all   d: same as the file above   "
                          "D: fill down   r: reset   x: remove   Ctrl+S: add to queue"), id="help")
        yield DataTable(id="rows", cursor_type="row", zebra_stripes=True)
        yield Static("", id="status")
        with Horizontal(id="buttons"):
            yield Button("Add to queue", variant="primary", id="add")
            yield Button("Cancel", id="cancel")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.sub_title = "choose output and profile for each recording"
        table = self.query_one("#rows", DataTable)
        for key, label in (("n", "#"), ("file", "File"), ("out", "Output"), ("profile", "Profile"), ("title", "Meeting name")):
            table.add_column(label, key=key)
        self.refresh_table()
        table.focus()

    # ---- rendering -----------------------------------------------------------------

    def refresh_table(self, keep_row: int | None = None) -> None:
        table = self.query_one("#rows", DataTable)
        row = table.cursor_row if keep_row is None else keep_row
        table.clear()
        for i, it in enumerate(self.items, 1):
            table.add_row(str(i), it.path.name, short(it.out_dir),
                          it.profile if it.profile else Text("-", style="dim"),
                          it.title if it.profile else Text("-", style="dim"), key=str(i))
        if table.row_count:
            table.move_cursor(row=min(row, table.row_count - 1))
        with_profile = sum(1 for it in self.items if it.profile)
        text = f"{len(self.items)} recording{'s' if len(self.items) != 1 else ''}"
        if with_profile:
            text += f"; {with_profile} will be exported to notes automatically when transcribed"
        self.query_one("#status", Static).update(Text(self.message or text, style=f"bold {AMBER}" if self.message else ""))
        self.query_one("#add", Button).disabled = not self.items

    def current(self) -> tuple[int, BatchItem] | None:
        table = self.query_one("#rows", DataTable)
        if not self.items or not table.row_count:
            return None
        i = table.cursor_row
        return i, self.items[i]

    def say(self, message: str = "") -> None:
        self.message = message
        self.refresh_table()

    # ---- editing one row or all rows -------------------------------------------------

    def action_output(self) -> None:
        cur = self.current()
        if cur is None:
            return
        i, it = cur
        start = it.out_dir or it.path.parent

        def done(picked: list[Path] | None) -> None:
            if picked:
                it.out_dir = picked[0]
                self.say()

        self.app.push_screen(BrowserScreen(start, "dir", None, f"Output folder for {it.path.name}"), done)

    def action_output_all(self) -> None:
        cur = self.current()
        if cur is None:
            return
        start = cur[1].out_dir or cur[1].path.parent

        def done(picked: list[Path] | None) -> None:
            if picked:
                for it in self.items:
                    it.out_dir = picked[0]
                self.say()

        self.app.push_screen(BrowserScreen(start, "dir", None, "Output folder for ALL recordings"), done)

    def _choose_profile(self, prompt: str, apply) -> None:
        if not self.profiles:
            self.say("No export profiles yet. Open any finished result, press E, and create one; then come back.")
            return
        options = [("(no export: just transcribe)", NO_EXPORT)] + [(name, name) for name in self.profiles]

        def done(choice: str | None) -> None:
            if choice is not None:
                apply(None if choice == NO_EXPORT else choice)
                self.say()

        self.app.push_screen(ChoiceModal(prompt, options), done)

    def action_profile(self) -> None:
        if (cur := self.current()):
            self._choose_profile(f"Export profile for {cur[1].path.name}:", lambda p: setattr(cur[1], "profile", p))

    def action_profile_all(self) -> None:
        def apply(p):
            for it in self.items:
                it.profile = p

        if self.items:
            self._choose_profile("Export profile for ALL recordings:", apply)

    def action_same_as_previous(self) -> None:
        cur = self.current()
        if cur is None:
            return
        i, it = cur
        if i == 0:
            self.say("This is the first file: there's nothing above it to copy.")
            return
        prev = self.items[i - 1]
        it.out_dir, it.profile = prev.out_dir, prev.profile
        self.say()

    def action_fill_down(self) -> None:
        cur = self.current()
        if cur is None:
            return
        i, it = cur
        for later in self.items[i + 1:]:
            later.out_dir, later.profile = it.out_dir, it.profile
        self.say()

    def action_title(self) -> None:
        cur = self.current()
        if cur is None:
            return
        _, it = cur

        def done(text: str | None) -> None:
            if text is not None:
                it.title = " ".join(text.split())
                self.say()

        self.app.push_screen(InputModal(f"Meeting name for {it.path.name}", it.title,
                                        hint="Used for the note and audio file names when this file is exported."), done)

    def action_reset(self) -> None:
        if (cur := self.current()):
            cur[1].out_dir, cur[1].profile, cur[1].title = self.default_out, None, default_title(cur[1].path)
            self.say()

    def action_remove(self) -> None:
        if (cur := self.current()):
            del self.items[cur[0]]
            self.say()

    # ---- finishing -------------------------------------------------------------------

    @on(Button.Pressed, "#add")
    @on(DataTable.RowSelected)
    def action_confirm(self) -> None:
        if not self.items:
            return
        for n, it in enumerate(self.items, 1):
            if it.profile and not it.title.strip():
                self.say(f"Row {n} ({it.path.name}) is set to export but has no meeting name: press t to name it.")
                self.query_one("#rows", DataTable).move_cursor(row=n - 1)
                return
            if it.profile and it.profile not in self.profiles:
                self.say(f"Row {n}: the profile '{it.profile}' no longer exists.")
                return
        self.dismiss(self.items)

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)
