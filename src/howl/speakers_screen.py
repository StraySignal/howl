"""The speaker library: who Howl knows by voice. Rename, remove, and move the library to another computer."""
from __future__ import annotations

import json
from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Static

from .footer import WrapFooter
from .look import Plate
from .browser import BrowserScreen
from .library import SpeakerLibrary
from .modals import ChoiceModal, InputModal

PRIVACY = ("The library holds voice fingerprints of real people (numbers, not audio). "
           "Keep exported files private and don't share them widely.")


class SpeakersScreen(Screen):
    BINDINGS = [
        Binding("escape", "back", "Menu"),
        Binding("r", "rename", "Rename"),
        Binding("d", "remove", "Remove"),
        Binding("x", "export", "Export"),
        Binding("i", "import_file", "Import"),
    ]
    CSS = """
    #people { height: 1fr; margin: 0 1; }
    #hint { height: auto; padding: 0 2; color: $text-muted; }
    """

    def compose(self) -> ComposeResult:
        yield Plate("SPEAKERS")
        yield DataTable(id="people", cursor_type="row", zebra_stripes=True)
        yield Static("", id="hint")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.sub_title = "speaker library"
        table = self.query_one("#people", DataTable)
        for key, label in (("name", "Person"), ("samples", "Voice samples"), ("from", "From recordings")):
            table.add_column(label, key=key)
        table.focus()
        self.reload()

    def action_back(self) -> None:
        self.app.pop_screen()

    # ---- the list --------------------------------------------------------------------

    def reload(self, select: str | None = None) -> None:
        lib = SpeakerLibrary()
        table = self.query_one("#people", DataTable)
        keep = select or self.current()
        table.clear()
        for name in lib.names():
            table.add_row(name, str(lib.sample_count(name)), str(len(lib.sources(name))) if lib.sources(name) else "-", key=name)
        if keep and keep in table.rows:
            table.move_cursor(row=table.get_row_index(keep))
        total = sum(lib.sample_count(n) for n in lib.names())
        self.sub_title = f"speaker library: {len(lib.names())} people, {total} voice samples"
        self.query_one("#hint", Static).update(
            f"Where: {lib.path}\n{PRIVACY}" if lib.names() else
            "Nobody yet. Name a speaker in any transcript (press n in the viewer) and they appear here. "
            "Or press i to import a library from another computer.\n" + PRIVACY)

    def current(self) -> str | None:
        table = self.query_one("#people", DataTable)
        if not table.row_count:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        except Exception:  # noqa: BLE001
            return None

    # ---- rename / remove -------------------------------------------------------------

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Enter: which recordings this person's voice was learned from."""
        name = self.current()
        if not name:
            return
        srcs = SpeakerLibrary().sources(name)
        self.notify(f"{name}: " + (", ".join(srcs[:6]) + (f" and {len(srcs) - 6} more" if len(srcs) > 6 else "") if srcs
                                    else "samples with no recorded source (from an early version or an import)"), timeout=10)

    def action_rename(self) -> None:
        old = self.current()
        if not old:
            return

        def done(new: str | None) -> None:
            if new is None or not new.strip() or new.strip() == old:
                return
            new = new.strip()
            if new in SpeakerLibrary().names():
                self.app.push_screen(ChoiceModal(
                    f"'{new}' is already in the library. Combine {old}'s voice samples into {new}?",
                    [(f"Combine into {new}", "yes"), ("Cancel", "no")]), lambda c: c == "yes" and self._rename(old, new))
            else:
                self._rename(old, new)

        self.app.push_screen(InputModal(f"Rename {old}", old, hint="Changes the library only: transcripts you already named keep the old name."), done)

    def _rename(self, old: str, new: str) -> None:
        n = SpeakerLibrary().rename(old, new)
        self.notify(f"{old} is now {new} ({n} voice samples).")
        self.reload(select=new)

    def action_remove(self) -> None:
        name = self.current()
        if not name:
            return

        def decided(choice: str | None) -> None:
            if choice == "yes" and SpeakerLibrary().remove(name):
                self.notify(f"Removed {name}. Transcripts keep their names; Howl just won't recognise this voice automatically.")
                self.reload()

        self.app.push_screen(ChoiceModal(f"Remove {name} and their {SpeakerLibrary().sample_count(name)} voice samples from the library?",
                                         [("Remove them", "yes"), ("Keep them", "no")]), decided)

    # ---- moving the library ----------------------------------------------------------

    def action_export(self) -> None:
        if not SpeakerLibrary().names():
            self.notify("The library is empty: nothing to export.", severity="warning")
            return
        self.app.push_screen(BrowserScreen(Path.home(), "dir", None, "Folder to save the exported library in"), self._export_folder)

    def _export_folder(self, picked: list[Path] | None) -> None:
        if not picked:
            return
        folder = picked[0]
        self.app.push_screen(InputModal("File name for the export", "howl-voices.json", hint=PRIVACY),
                             lambda name: name and self._write_export(folder / name.strip()))

    def _write_export(self, target: Path) -> None:
        if target.exists():
            self.app.push_screen(ChoiceModal(f"{target.name} already exists there. Replace it?", [("Replace it", "yes"), ("Cancel", "no")]),
                                 lambda c: c == "yes" and self._write_export_now(target))
        else:
            self._write_export_now(target)

    def _write_export_now(self, target: Path) -> None:
        lib = SpeakerLibrary()
        try:
            target.write_text(json.dumps(lib.export_data()))
        except OSError as e:
            self.notify(f"Couldn't write {target}: {e}", severity="error")
            return
        n = sum(lib.sample_count(x) for x in lib.names())
        self.notify(f"Exported {len(lib.names())} people ({n} voice samples) to {target}. {PRIVACY}", timeout=12)

    def action_import_file(self) -> None:
        self.app.push_screen(BrowserScreen(Path.home(), "files", frozenset({".json"}), "Choose a library exported from another computer"),
                             self._import_file)

    def _import_file(self, picked: list[Path] | None) -> None:
        if not picked:
            return
        if picked[0].is_dir():
            self.notify("Choose a file, not a folder.", severity="warning")
            return
        try:
            people, samples = SpeakerLibrary().merge_from(json.loads(picked[0].read_text()))
        except (OSError, ValueError) as e:
            self.notify(f"Can't import {picked[0].name}: {e}", severity="error")
            return
        self.notify(f"Imported {people} new people, {samples} new voice samples." if samples else "Nothing new in that file.")
        self.reload()
