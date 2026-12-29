"""Result viewer screen: speakers on the left, sentence sections on the right.

Speaker actions apply to the speaker under the cursor in the table, or (with the sections list
focused) to the speaker of the highlighted section, so you can name someone right where you hear them.
"""
from __future__ import annotations

from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import DataTable, OptionList
from textual.widgets.option_list import Option

from .draw import ASH, SPEAKERS
from .footer import WrapFooter
from .look import Plate
from .browser import BrowserScreen
from .formats import _ts
from .jobqueue import MEDIA_EXTENSIONS
from .modals import ChoiceModal, InputModal, NameModal
from .player import Player
from .session import CROWD, NEW_SPEAKER, Session

PALETTE = SPEAKERS      # one colour per speaker: the only colours on this screen besides the cursor


class ResultScreen(Screen):
    BINDINGS = [
        Binding("p", "play", "Play"),
        Binding("s", "stop", "Stop"),
        Binding("n", "name", "Name speaker"),
        Binding("a", "accept", "Accept match"),
        Binding("x", "clear", "Clear name"),
        Binding("m", "merge", "Merge speaker"),
        Binding("e", "edit", "Edit text"),
        Binding("g", "reassign", "Reassign"),
        Binding("j", "join", "Join next"),
        Binding("J", "join_turn", "Join turn"),
        Binding("u", "split", "Split"),
        Binding("d", "delete", "Delete section"),
        Binding("D", "delete_turn", "Delete turn"),
        Binding("T", "tidy", "Tidy"),
        Binding("A", "join_all_turns", "Join all turns"),
        Binding("r", "rematch", "Re-match"),
        Binding("ctrl+z", "undo", "Undo"),
        Binding("ctrl+y", "redo", "Redo"),
        Binding("E", "export", "Export"),
        Binding("L", "locate", "Locate recording"),
        Binding("f", "toggle_filter", "Filter"),
        Binding("tab", "switch_pane", "Switch pane"),
        Binding("escape", "back", "Back"),
    ]
    CSS = """
    #speakers { width: 44; margin-left: 1; border-top: solid $border-blurred; border-title-color: $text-muted; }
    #sections { width: 1fr; border: none; border-top: solid $border-blurred; border-title-color: $text-muted; margin: 0 1; }
    #sections:focus > .option-list--option-highlighted { background: $block-cursor-blurred-background; color: $foreground; text-style: none; }
    ResultScreen WrapFooter, ResultScreen FooterKey { background: #121211; }
    ResultScreen FooterKey .footer-key--key { background: #33332f; color: $foreground; }
    ResultScreen FooterKey .footer-key--description { background: #121211; color: $text-muted; }
    """

    def __init__(self, session: Session, player: Player | None = None):
        super().__init__()
        self.session = session
        self.player = player or Player(on_change=self._player_changed)
        self.filter_label: str | None = None  # None = show every speaker
        self.playing = False

    def compose(self) -> ComposeResult:
        yield Plate("VIEWER", quiet=True)
        with Horizontal():
            yield DataTable(id="speakers", cursor_foreground_priority="renderable", cursor_type="row", zebra_stripes=True)
            yield OptionList(id="sections")
        yield WrapFooter()

    def on_mount(self) -> None:
        table = self.query_one("#speakers", DataTable)
        table.border_title = "Speakers"
        table.add_columns("Speaker", "Name", "Match", "Talk", "Turns")
        self.refresh_speakers()
        self.refresh_sections()
        self.update_subtitle()
        self.query_one("#sections", OptionList).focus()

    def on_unmount(self) -> None:
        self.player.stop()

    # ---- rendering -----------------------------------------------------------------

    def update_subtitle(self) -> None:
        self.sub_title = self.session.result.get("source", self.session.path.name) + ("   [playing]" if self.playing else "")

    def color(self, label: str) -> str:
        labels = self.session.labels()
        return PALETTE[labels.index(label) % len(PALETTE)] if label in labels else "white"

    def refresh_speakers(self) -> None:
        table = self.query_one("#speakers", DataTable)
        row = table.cursor_row
        table.clear()
        for label in self.session.labels():
            s = self.session.stats(label)
            match = f"{s['score']:.2f}" if s["score"] else ("set" if s["manual"] and s["name"] else "")
            table.add_row(Text(label, style=self.color(label)), s["name"] or "-", match,
                          f"{s['talk'] / 60:.1f}m", str(s["turns"]), key=label)
        if table.row_count:
            table.move_cursor(row=min(row, table.row_count - 1))

    def refresh_sections(self, select: int | None = None) -> None:
        """Rebuild the section list, staying on `select` (a section index) or else the current one."""
        listing = self.query_one("#sections", OptionList)
        keep = str(select) if select is not None else None
        if keep is None and listing.highlighted is not None and listing.option_count:
            keep = listing.get_option_at_index(listing.highlighted).id
        row = self._cursor_row(listing)                     # where the cursor sits in the viewport, to put it back there
        listing.clear_options()
        options = []
        for i, sec in enumerate(self.session.sections):
            if self.filter_label and sec["speaker"] != self.filter_label:
                continue
            line = Text()
            line.append(f"{_ts(sec['start'])} ", style=ASH)
            line.append(f"{self.session.display_name(sec['speaker'])}: ", style=f"bold {self.color(sec['speaker'])}")
            line.append(sec["text"])
            options.append(Option(line, id=str(i)))
        listing.add_options(options)
        if options:
            listing.highlighted = next((i for i, o in enumerate(options) if o.id == keep), 0)
            self.call_after_refresh(self._place_cursor, listing, row)
        listing.border_title = f"{len(options)} sections" + (
            f" - {self.session.display_name(self.filter_label)} only" if self.filter_label else "")

    CONTEXT_LINES = 3      # keep at least this many lines visible below the cursor after an edit

    @staticmethod
    def _cursor_row(listing: OptionList) -> int | None:
        """The cursor's row within the visible list (0 = top), or None if it can't be worked out."""
        try:
            return listing._index_to_line[listing.highlighted] - int(listing.scroll_y)
        except (KeyError, TypeError, AttributeError):
            return None

    def _place_cursor(self, listing: OptionList, row: int | None) -> None:
        """After the list is rebuilt, put the cursor back where it was in the viewport, but never so low that the
        next lines are cut off. A rebuilt list otherwise scrolls the minimum, which leaves the cursor on the last row."""
        try:
            height = listing.scrollable_content_region.height
            line = listing._index_to_line[listing.highlighted]
            size = listing._heights[listing.highlighted]
        except (KeyError, TypeError, AttributeError):
            return
        if height <= 0:
            return
        lowest = max(0, height - size - self.CONTEXT_LINES)       # the lowest row the cursor may sit on
        row = height // 4 if row is None or row < 0 else row
        listing.scroll_to(y=max(0, line - min(row, lowest)), animate=False)

    def refresh_all(self, select: int | None = None) -> None:
        self.refresh_speakers()
        self.refresh_sections(select)

    # ---- what the cursor is on -----------------------------------------------------

    def highlighted_section(self) -> int | None:
        listing = self.query_one("#sections", OptionList)
        if listing.highlighted is None or not listing.option_count:
            return None
        return int(listing.get_option_at_index(listing.highlighted).id)

    def highlighted_speaker(self) -> str | None:
        """Speaker under the cursor in the table, else the speaker of the highlighted section."""
        if self.focused is self.query_one("#speakers"):
            table = self.query_one("#speakers", DataTable)
            if table.row_count:
                return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        idx = self.highlighted_section()
        return self.session.sections[idx]["speaker"] if idx is not None else None

    # ---- playback ------------------------------------------------------------------

    def _player_changed(self, playing: bool) -> None:
        """Called from the player's thread."""
        self.app.call_from_thread(self._set_playing, playing)

    def _set_playing(self, playing: bool) -> None:
        self.playing = playing
        self.update_subtitle()

    def action_play(self) -> None:
        """Hear the highlighted section, or a short sample of the speaker if the table has focus."""
        media = self.session.media_path()
        if media is None:
            self.notify("The original recording wasn't found. Choose it and it will be remembered.", severity="warning")
            self.action_locate(then_play=True)
            return
        if not self.player.available:
            self.notify(f"'{self.player.binary}' not found (it comes with ffmpeg)", severity="error")
            return
        if self.focused is self.query_one("#speakers"):
            label = self.highlighted_speaker()
            clips = self.session.sample_segments(label) if label else []
        else:
            idx = self.highlighted_section()
            clips = [self.session.section_segment(idx)] if idx is not None else []
        if clips:
            self.player.play(media, clips)

    def action_locate(self, then_play: bool = False) -> None:
        """Browse for the original recording (it moved, or this isn't the right file) and remember the choice."""
        name = self.session.result.get("source", "the recording")

        def done(picked: list[Path] | None) -> None:
            if not picked:
                return
            if picked[0].is_dir():
                self.notify("Choose a recording file, not a folder.", severity="warning")
                return
            self.notify(self.session.locate_media(picked[0]))
            if then_play:
                self.action_play()

        start = self.session.media_path()
        self.app.push_screen(BrowserScreen(start.parent if start else self.session.path.parent, "files", MEDIA_EXTENSIONS,
                                           f"Find the original recording of {name}"), done)

    def action_stop(self) -> None:
        self.player.stop()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.action_play()  # Enter on a section plays it

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        self.action_play()  # Enter on a speaker plays a sample of them

    # ---- speaker naming ------------------------------------------------------------

    def _need_speaker(self) -> str | None:
        label = self.highlighted_speaker()
        if label is None:
            self.notify("No speaker selected", severity="warning")
        return label

    def action_name(self) -> None:
        label = self._need_speaker()
        if label is None:
            return
        s = self.session.stats(label)
        hint = "" if s["has_voice"] else "Too little speech to learn this voice; the name won't be enrolled."

        def done(name: str | None) -> None:
            if name is None:
                return
            self.notify(self.session.rename(label, name))
            self.refresh_all()

        self.app.push_screen(NameModal(f"Name for {label}", s["name"] or "", self.session.lib.names(), hint), done)

    def action_accept(self) -> None:
        if (label := self._need_speaker()):
            self.notify(self.session.accept(label))
            self.refresh_all()

    def action_clear(self) -> None:
        if (label := self._need_speaker()):
            self.notify(self.session.clear_name(label))
            self.refresh_all()

    def action_merge(self) -> None:
        src = self._need_speaker()
        if src is None:
            return
        others = [l for l in self.session.labels() if l != src]
        if CROWD not in self.session.speakers and src != CROWD:
            others.append(CROWD)                                    # fold a whole speaker into the crowd
        if not others:
            self.notify("Only one speaker, nothing to merge into", severity="warning")
            return
        options = []
        for l in others:
            if l not in self.session.speakers:                      # the crowd, not created yet
                options.append(("(crowd: unimportant chatter)", l))
                continue
            s = self.session.stats(l)
            options.append((f"{l}  {s['name'] or '-'}  ({s['talk'] / 60:.1f} min, {s['turns']} sections)", l))

        def done(dst: str | None) -> None:
            if dst is None:
                return
            if self.filter_label == src:
                self.filter_label = dst
            self.notify(self.session.merge(src, dst))
            self.refresh_all()

        self.app.push_screen(
            ChoiceModal(f"Merge {src} ({self.session.display_name(src)}) into:", options), done)

    # ---- section editing -----------------------------------------------------------

    def _need_section(self) -> int | None:
        idx = self.highlighted_section()
        if idx is None:
            self.notify("No section selected", severity="warning")
        return idx

    def action_edit(self) -> None:
        idx = self._need_section()
        if idx is None:
            return

        def done(text: str | None) -> None:
            if text is not None:
                self.notify(self.session.edit_text(idx, text))
                self.refresh_all(idx)

        self.app.push_screen(InputModal("Edit text", self.session.sections[idx]["text"]), done)

    def action_reassign(self) -> None:
        idx = self._need_section()
        if idx is None:
            return
        current = self.session.sections[idx]["speaker"]
        options = [(f"{l}  {self.session.stats(l)['name'] or '-'}", l) for l in self.session.labels() if l != current]
        if CROWD not in self.session.speakers and current != CROWD:
            options.append(("(crowd: unimportant chatter)", CROWD))
        options.append(("(new speaker)", NEW_SPEAKER))

        def done(choice: str | None) -> None:
            if choice is None:
                return
            self.notify(self.session.reassign(idx, choice))   # choice is a label, or NEW_SPEAKER
            self.refresh_all(idx)

        self.app.push_screen(ChoiceModal("Give this section to:", options), done)

    def _join(self, method) -> None:
        idx = self._need_section()
        if idx is not None:
            self.notify(method(idx))
            self.refresh_all(idx)

    def action_join(self) -> None:
        self._join(self.session.join)

    def action_join_turn(self) -> None:
        self._join(self.session.join_turn)

    def action_split(self) -> None:
        self._join(self.session.split)

    def _delete(self, method) -> None:
        idx = self._need_section()
        if idx is not None:
            self.notify(method(idx) + " (Ctrl+Z undoes it)")
            self.refresh_all(max(0, min(idx, len(self.session.sections) - 1)))

    def action_delete(self) -> None:
        self._delete(self.session.delete)

    def action_delete_turn(self) -> None:
        self._delete(self.session.delete_turn)

    def action_tidy(self) -> None:
        """Join every speaker's consecutive sections into blocks of up to N words (asks for N)."""
        def done(raw: str | None) -> None:
            if raw is None:
                return
            if raw.strip().lower() in ("all", "0"):                 # no limits: the same as A
                self.action_join_all_turns()
                return
            if not raw.strip().isdigit() or int(raw) < 1:
                self.notify("Enter a whole number of words, e.g. 80 (or 'all' for whole turns)", severity="error")
                return
            idx = self.highlighted_section()
            self.notify(self.session.tidy(max_words=int(raw)))
            self.refresh_all(min(idx or 0, len(self.session.sections) - 1))

        self.app.push_screen(InputModal("Join same-speaker sentences into blocks of up to how many words?", "80",
                                        hint="Pauses over 2 seconds still start a new block. Type 'all' to join every "
                                             "whole turn instead (same as A). Ctrl+Z undoes it."), done)

    def action_join_all_turns(self) -> None:
        """Join every speaker's whole run of consecutive sections, no word or pause limit."""
        idx = self.highlighted_section()
        self.notify(self.session.join_all_turns() + " (Ctrl+Z undoes it)")
        self.refresh_all(min(idx or 0, len(self.session.sections) - 1))

    def _history(self, method) -> None:
        idx = self.highlighted_section()
        self.notify(method())
        self.refresh_all(min(idx, len(self.session.sections) - 1) if idx is not None else None)

    def action_undo(self) -> None:
        self._history(self.session.undo)

    def action_redo(self) -> None:
        self._history(self.session.redo)

    def action_export(self) -> None:
        from .export_screen import ExportScreen  # lazy: only loaded when you export

        self.app.push_screen(ExportScreen(self.session))

    def action_rematch(self) -> None:
        self.notify(self.session.rematch())
        self.refresh_all()

    # ---- view ----------------------------------------------------------------------

    def action_toggle_filter(self) -> None:
        self.filter_label = None if self.filter_label else self.highlighted_speaker()
        self.refresh_sections()

    def action_switch_pane(self) -> None:
        other = "#sections" if self.focused is self.query_one("#speakers") else "#speakers"
        self.query_one(other).focus()

    def action_back(self) -> None:
        self.dismiss()


def open_result(path: str | Path, media: str | Path | None = None, player: Player | None = None) -> ResultScreen:
    return ResultScreen(Session(Path(path), Path(media) if media else None), player)
