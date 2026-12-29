"""Export profiles: the list, with edit / new / copy / delete. (The form itself is profile_editor.py.)"""
from __future__ import annotations

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import DataTable, Static

from .draw import AMBER, HOT
from .footer import WrapFooter
from .look import Plate
from .modals import ChoiceModal
from .paths import tilde
from .profile_editor import ProfileEditor
from .profiles import ProfileError, delete_profile, load_profiles_lenient, profiles_path


class ProfilesScreen(Screen):
    BINDINGS = [
        Binding("escape", "back", "Menu"),
        Binding("e", "edit", "Edit"),
        Binding("n", "new", "New"),
        Binding("c", "copy", "Copy"),
        Binding("d", "delete", "Delete"),
    ]
    CSS = """
    #profiles { height: 1fr; margin: 0 1; }
    #hint { height: auto; padding: 0 2; color: $text-muted; }
    #error { height: auto; padding: 0 2; color: $error; }
    """

    def compose(self) -> ComposeResult:
        yield Plate("PROFILES")
        yield DataTable(id="profiles", cursor_foreground_priority="renderable", cursor_type="row", zebra_stripes=True)
        yield Static("", id="error")
        yield Static("", id="hint")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.sub_title = "export profiles"
        table = self.query_one("#profiles", DataTable)
        for key, label in (("name", "Profile"), ("folder", "Notes folder"), ("path", "Note path"), ("mode", "Mode"),
                           ("template", "Template"), ("audio", "Audio")):
            table.add_column(label, key=key)
        table.focus()
        self.reload()

    def action_back(self) -> None:
        self.app.pop_screen()

    # ---- the list --------------------------------------------------------------------

    def reload(self, select: str | None = None) -> None:
        table = self.query_one("#profiles", DataTable)
        keep = select or self.current()
        table.clear()
        self.query_one("#error", Static).update("")
        try:
            good, bad = load_profiles_lenient()
        except ProfileError as e:      # not even valid TOML: nothing to list, but say exactly what's wrong
            self.query_one("#error", Static).update(Text(str(e), style=f"bold {HOT}"))
            self.query_one("#hint", Static).update(f"Fix the file by hand ({profiles_path()}) and come back.")
            return
        for name, p in good.items():
            table.add_row(name, tilde(p.root), p.note_path, p.mode, p.template or "-",
                          f"{p.audio_format} {p.audio_bitrate}" if p.audio else "off", key=name)
        for name, problem in bad.items():     # a broken profile stays listed, so it can be opened and fixed or deleted
            table.add_row(Text(name, style=f"bold {AMBER}"), Text("(invalid)", style=AMBER), Text(problem[:70], style=AMBER),
                          "", "", "", key=name)
        if keep and keep in table.rows:
            table.move_cursor(row=table.get_row_index(keep))
        n = len(good) + len(bad)
        self.sub_title = f"export profiles: {n}"
        self.query_one("#hint", Static).update(
            "" if n else "No export profiles yet. Press n to make one: it says where transcripts go in your notes, "
                         "which template and heading to use, and how the transcript looks.")

    def current(self) -> str | None:
        table = self.query_one("#profiles", DataTable)
        if not table.row_count:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        except Exception:  # noqa: BLE001
            return None

    # ---- acting ------------------------------------------------------------------------

    def _saved(self, name: str | None) -> None:
        """The editor closed: None = cancelled, "" = deleted, otherwise the saved profile's name."""
        if name is not None:
            self.reload(select=name or None)

    @on(DataTable.RowSelected, "#profiles")
    def action_edit(self) -> None:
        if (name := self.current()):
            self.app.push_screen(ProfileEditor(name), self._saved)

    def action_new(self) -> None:
        self.app.push_screen(ProfileEditor(None), self._saved)

    def action_copy(self) -> None:
        if (name := self.current()):
            self.app.push_screen(ProfileEditor(None, base=name), self._saved)

    def action_delete(self) -> None:
        name = self.current()
        if not name:
            return

        def decided(choice: str | None) -> None:
            if choice == "yes" and delete_profile(name):
                self.notify(f"Deleted '{name}' (a copy of the file is kept as profiles.toml.bak). Notes already exported aren't affected.")
                self.reload()

        self.app.push_screen(ChoiceModal(f"Delete the profile '{name}'?", [("Delete it", "yes"), ("Keep it", "no")]), decided)
