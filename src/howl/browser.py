"""A three-column file browser for the terminal (Miller columns, like ranger or the macOS Finder).

    left: the folder one level up        middle: where you are          right: what the highlighted entry holds
    (you are highlighted in it)          (Up/Down move here)            (a folder's contents, or a file's details)

Up/Down move within the middle column, Right goes into the highlighted folder, Left goes up a level.
Enter selects. In "files" mode Space marks several entries first; in "dir" mode only folders are shown.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from .draw import AMBER, VOICE
from .footer import WrapFooter


@dataclass(frozen=True)
class Entry:
    path: Path
    is_dir: bool


def list_entries(directory: Path, *, dirs_only: bool = False, extensions: frozenset[str] | None = None,
                 show_hidden: bool = False) -> list[Entry] | None:
    """Folders first, then files, each alphabetical (ignoring case). None if the folder can't be read."""
    try:
        children = list(directory.iterdir())
    except OSError:
        return None
    out = []
    for p in children:
        if p.name.startswith(".") and not show_hidden:
            continue
        try:
            is_dir = p.is_dir()
        except OSError:
            continue
        if is_dir:
            out.append(Entry(p, True))
        elif not dirs_only and (extensions is None or p.suffix.lower() in extensions):
            out.append(Entry(p, False))
    return sorted(out, key=lambda e: (not e.is_dir, e.path.name.casefold()))


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


class Column(OptionList, can_focus=False):
    """A column you look at but don't move in (the left and right ones)."""


class Pane(OptionList):
    """The middle column. Unlike a plain OptionList it still reports Enter when there is nothing to highlight
    (an empty folder), so the folder you're standing in can be chosen."""

    class NothingToSelect(Message):
        pass

    def action_select(self) -> None:
        if self.highlighted is None:
            self.post_message(self.NothingToSelect())
        else:
            super().action_select()


class BrowserScreen(ModalScreen):
    """Pick files or a folder. Dismisses with a list of paths, or None if cancelled.

    mode "files": Enter returns the marked entries, else the highlighted one (a folder stands for the recordings in it).
    mode "dir":   only folders are shown; Enter returns the highlighted folder, or `c` the folder you're in.
    """
    BINDINGS = [
        Binding("right", "enter_dir", "Open folder", show=False),
        Binding("left", "up_dir", "Up a level", show=False),
        Binding("space", "mark", "Mark"),
        Binding("a", "mark_all", "Mark all"),
        Binding("c", "choose_here", "Choose this folder"),
        Binding("full_stop", "hidden", "Hidden files"),
        Binding("tilde", "home", "Home"),
        Binding("escape", "cancel", "Cancel"),
    ]
    CSS = """
    BrowserScreen { align: center middle; }
    #browser { width: 96%; height: 92%; border: none; border-top: outer $primary; background: $background; }
    #where { height: 1; padding: 0 1; text-style: bold; }
    #cols { height: 1fr; }
    #left, #mid, #right { border: none; border-top: solid $border-blurred; border-title-color: $text-muted; }
    #left { width: 1fr; height: 100%; }
    #mid { width: 2fr; height: 100%; margin: 0 2; border-top: solid $primary; border-title-color: $primary; }
    #right { width: 2fr; height: 100%; }
    #hint { height: 1; padding: 0 1; color: $text-muted; }
    """

    def __init__(self, start: Path | str | None = None, mode: str = "files", extensions: frozenset[str] | None = None,
                 title: str = ""):
        super().__init__()
        self.mode = mode
        self.extensions = extensions
        self.heading = title
        start = Path(start).expanduser() if start else Path.home()
        while not start.is_dir() and start != start.parent:   # a file, or a path that no longer exists: use what's above it
            start = start.parent
        self.cwd = start.resolve()
        self.marks: set[Path] = set()
        self.show_hidden = False
        self.entries: list[Entry] = []

    # ---- layout --------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        with Vertical(id="browser"):
            yield Static("", id="where")
            with Horizontal(id="cols"):
                yield Column(id="left")
                yield Pane(id="mid")
                yield Column(id="right")
            yield Static("", id="hint")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.query_one("#mid", OptionList).focus()
        self.render_columns()

    # ---- rendering -----------------------------------------------------------------

    def _list(self, directory: Path) -> list[Entry] | None:
        return list_entries(directory, dirs_only=self.mode == "dir", extensions=self.extensions, show_hidden=self.show_hidden)

    def _label(self, entry: Entry, marked: bool = False) -> Text:
        t = Text()
        t.append("● " if marked else "  ", style=f"bold {VOICE}")
        t.append(entry.path.name + ("/" if entry.is_dir else ""), style="bold" if entry.is_dir else "")
        return t

    def _fill(self, widget: OptionList, entries: list[Entry] | None, *, marks: bool = False, highlight: Path | None = None) -> None:
        widget.clear_options()
        if entries is None:
            widget.add_option(Option(Text("  (can't read this folder)", style=AMBER), disabled=True))
            return
        if not entries:
            widget.add_option(Option(Text("  (empty)", style="dim"), disabled=True))
            return
        widget.add_options([Option(self._label(e, marked=marks and e.path in self.marks)) for e in entries])
        if highlight is not None:
            for i, e in enumerate(entries):
                if e.path == highlight:
                    widget.highlighted = i
                    break

    def render_columns(self, select: Path | None = None) -> None:
        """Rebuild all three columns for the current folder, with the cursor on `select` (or the first entry)."""
        mid = self.query_one("#mid", OptionList)
        listing = self._list(self.cwd)
        self.entries = listing or []
        self._fill(mid, listing, marks=True)
        if self.entries:
            mid.highlighted = next((i for i, e in enumerate(self.entries) if e.path == select), 0) if select else 0
        parent = self.cwd.parent
        left = self.query_one("#left", Column)
        if parent == self.cwd:
            left.clear_options()
            left.border_title = "/"
        else:
            self._fill(left, self._list(parent), highlight=self.cwd)
            left.border_title = parent.name or "/"
        mid.border_title = self.cwd.name or "/"
        marked = f"   {len(self.marks)} marked" if self.marks else ""
        self.query_one("#where", Static).update(f"{self.heading + ': ' if self.heading else ''}{self.cwd}{marked}")
        self.query_one("#hint", Static).update(
            "↑↓ move   → open folder   ← up   Enter select" + ("   Space mark   a mark all" if self.mode == "files" else "   c choose this folder")
            + "   . hidden   ~ home   Esc cancel")
        self.update_preview()

    def highlighted_entry(self) -> Entry | None:
        mid = self.query_one("#mid", OptionList)
        if mid.highlighted is None or not self.entries or mid.highlighted >= len(self.entries):
            return None
        return self.entries[mid.highlighted]

    def update_preview(self) -> None:
        right = self.query_one("#right", Column)
        entry = self.highlighted_entry()
        if entry is None:
            right.clear_options()
            right.border_title = ""
        elif entry.is_dir:
            self._fill(right, self._list(entry.path))
            right.border_title = entry.path.name + "/"
        else:
            right.clear_options()
            right.border_title = entry.path.name
            try:
                st = entry.path.stat()
                lines = [f"  {human_size(st.st_size)}", f"  modified {_dt.datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M}"]
            except OSError:
                lines = ["  (can't read this file)"]
            right.add_options([Option(Text(l, style="dim"), disabled=True) for l in lines])

    @on(OptionList.OptionHighlighted, "#mid")
    def _highlight_moved(self) -> None:
        self.update_preview()

    # ---- navigation ----------------------------------------------------------------

    def action_enter_dir(self) -> None:
        entry = self.highlighted_entry()
        if entry and entry.is_dir and self._list(entry.path) is not None:
            self.cwd = entry.path
            self.render_columns()

    def action_up_dir(self) -> None:
        if self.cwd.parent != self.cwd:
            came_from, self.cwd = self.cwd, self.cwd.parent
            self.render_columns(select=came_from)

    def action_home(self) -> None:
        self.cwd = Path.home().resolve()
        self.render_columns()

    def action_hidden(self) -> None:
        keep = self.highlighted_entry()
        self.show_hidden = not self.show_hidden
        self.render_columns(select=keep.path if keep else None)

    # ---- marking and choosing ------------------------------------------------------

    def action_mark(self) -> None:
        if self.mode != "files":
            return
        entry = self.highlighted_entry()
        if entry is None:
            return
        self.marks ^= {entry.path}
        mid = self.query_one("#mid", OptionList)
        index = mid.highlighted
        self.render_columns(select=entry.path)
        if index is not None and index + 1 < len(self.entries):   # like ranger: move on to the next entry
            mid.highlighted = index + 1

    def action_mark_all(self) -> None:
        if self.mode != "files":
            return
        files = {e.path for e in self.entries if not e.is_dir}
        entry = self.highlighted_entry()
        self.marks = self.marks - files if files <= self.marks else self.marks | files    # again to unmark them
        self.render_columns(select=entry.path if entry else None)

    @on(OptionList.OptionSelected, "#mid")
    @on(Pane.NothingToSelect)
    def _selected(self) -> None:
        self.action_choose()

    def action_choose(self) -> None:
        entry = self.highlighted_entry()
        if self.mode == "files" and self.marks:
            # display order: by folder, folders before files, names ignoring case
            self.dismiss(sorted(self.marks, key=lambda p: (str(p.parent), not p.is_dir(), p.name.casefold())))
        elif entry is not None:
            self.dismiss([entry.path])
        else:
            self.dismiss([self.cwd])    # an empty folder: choose the folder itself

    def action_choose_here(self) -> None:
        if self.mode == "dir":
            self.dismiss([self.cwd])

    def action_cancel(self) -> None:
        self.dismiss(None)
