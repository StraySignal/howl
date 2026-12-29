"""Profile editor screen: create, edit, copy or delete an export profile without touching the TOML by hand.

Edits go through profiles.save_profile, which only writes what changed and keeps the file's comments.
Dismisses with the saved profile's name, "" if one was deleted, or None if cancelled.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Checkbox, Input, Label, Select, Static

from .draw import AMBER, HOT, VOICE
from .footer import WrapFooter
from .look import Plate
from .export import ExportError, note_path_for
from .browser import BrowserScreen
from .modals import ChoiceModal
from .paths import literal_folder, relative_to_root, swap_folder, tilde
from .profiles import (AUDIO_FORMATS, AUDIO_POSITIONS, MODES, PLACEMENTS, ProfileError, build_profile, defaults,
                       delete_profile, profiles_path, raw_profile, save_profile, unknown_settings)

# (setting, label, kind, options)
FIELDS = [
    ("root", "Vault / notes folder", "text", None),
    ("note_path", "Note path pattern", "text", None),
    ("mode", "Mode", "select", MODES),
    ("template", "Template (blank = none)", "text", None),
    ("heading", "Heading (blank = end of note)", "text", None),
    ("placement", "Placement", "select", PLACEMENTS),
    ("audio", "Extract + embed audio", "check", None),
    ("audio_dir", "Audio folder", "text", None),
    ("audio_name", "Audio file name", "text", None),
    ("audio_format", "Audio format", "select", AUDIO_FORMATS),
    ("audio_bitrate", "Audio bitrate (e.g. 48k)", "text", None),
    ("audio_position", "Audio embed position", "select", AUDIO_POSITIONS),
    ("line_format", "Transcript line format", "text", None),
    ("callout", "Wrap transcript in a callout", "check", None),
    ("callout_title", "Callout title", "text", None),
    ("callout_collapsed", "Callout collapsed", "check", None),
    ("markers", "Hidden markers (re-export replaces)", "check", None),
    ("people_property", "People property (blank = off)", "text", None),
    ("people_link", "People entry format", "text", None),
]

# Settings that hold a path get a "…" button that opens the file browser: "dir" picks the vault folder, "template" a file,
# "subfolder" a folder inside the vault, and "notefolder" the folder part of the note path pattern.
BROWSE = {"root": "dir", "template": "template", "audio_dir": "subfolder", "note_path": "notefolder"}
TEMPLATE_EXTENSIONS = frozenset({".md", ".markdown", ".txt"})

HELP = ("Paths take {yyyy} {mm} {dd} {date} {time} {title} {source}. Mode: auto injects if the note exists, else creates. "
        "Placement: start / end of the heading's section, or before it. Transcript line takes {speaker} {time} {text}.")


class ProfileEditor(Screen):
    BINDINGS = [Binding("escape", "cancel", "Back"), Binding("ctrl+s", "save", "Save")]
    CSS = """
    #form { height: 1fr; padding: 0 1; }
    #grid { grid-size: 2; grid-gutter: 1 2; height: auto; }
    #grid > Vertical { height: auto; }
    #help { height: auto; margin-bottom: 1; }
    #name-row { height: auto; margin-bottom: 1; }
    .pathrow { height: auto; }
    .pathrow Input { width: 1fr; }
    .pathrow Button { width: 5; min-width: 5; }
    #status { height: auto; min-height: 3; margin: 0 2; }
    #buttons { height: auto; margin: 0 1; }
    #buttons Button { margin-right: 2; }
    """

    def __init__(self, name: str | None = None, base: str | None = None):
        """Edit `name`; or with name=None start a new profile, pre-filled from `base` if given."""
        super().__init__()
        self.original = name
        self.initial = {**defaults(), **raw_profile(name or base or "")}
        self.initial.setdefault("root", "")
        # A profile can hold values the form can't show (a dropdown setting with a typo, a setting from a newer version).
        # Reset the dropdowns to their defaults, and say so, rather than refusing to open the profile.
        self.repaired = []
        for key, _, kind, options in FIELDS:
            if kind == "select" and self.initial.get(key) not in options:
                self.repaired.append(f"{key} was {self.initial.get(key)!r}, now {defaults()[key]!r}")
                self.initial[key] = defaults()[key]
        self.unknown = unknown_settings(name or base or "") if (name or base) else []
        self.start_name = name or ""
        self._quiet = True
        self.error = ""

    def compose(self) -> ComposeResult:
        yield Plate("PROFILE")
        with VerticalScroll(id="form"):
            yield Static(Text(HELP, style="dim"), id="help")
            with Vertical(id="name-row"):
                yield Label("Profile name" + ("  (change it to save a copy)" if self.original else ""))
                yield Input(value=self.start_name, placeholder="e.g. meetings", id="name")
            with Grid(id="grid"):
                for key, label, kind, options in FIELDS:
                    with Vertical():
                        if kind != "check":
                            yield Label(label)
                        value = self.initial.get(key)
                        if kind == "text" and key in BROWSE:
                            with Horizontal(classes="pathrow"):
                                yield Input(value="" if value is None else str(value), id=f"f-{key}")
                                yield Button("…", id=f"b-{key}", classes="browse", tooltip="Browse")
                        elif kind == "text":
                            yield Input(value="" if value is None else str(value), id=f"f-{key}")
                        elif kind == "select":
                            yield Select([(o, o) for o in options], value=value, allow_blank=False, id=f"f-{key}")
                        else:
                            yield Checkbox(label, value=bool(value), id=f"f-{key}")
        yield Static("", id="status")
        with Horizontal(id="buttons"):
            yield Button("Save", variant="primary", id="save", disabled=True)
            if self.original:
                yield Button("Delete", variant="error", id="delete")
            yield Button("Cancel", id="cancel")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.sub_title = f"edit profile: {self.original}" if self.original else "new profile"
        if self.repaired:
            self.notify("Reset invalid setting(s): " + "; ".join(self.repaired) + ". Saving keeps the fix.", severity="warning", timeout=12)
        if self.unknown:
            self.notify("Settings Howl doesn't recognise (removed when you save): " + ", ".join(self.unknown), severity="warning", timeout=12)
        self.call_after_refresh(self._ready)

    def _ready(self) -> None:
        self._quiet = False
        self.validate()
        self.query_one("#name" if not self.original else "#f-root", Input).focus()

    # ---- values + validation -------------------------------------------------------

    def profile_name(self) -> str:
        return self.query_one("#name", Input).value.strip()

    def values(self) -> dict:
        out: dict = {}
        for key, _, kind, _ in FIELDS:
            w = self.query_one(f"#f-{key}")
            out[key] = w.value.strip() if kind == "text" else (bool(w.value) if kind == "check" else str(w.value))
        return out

    def validate(self) -> None:
        self.error = ""
        status = Text()
        try:
            if not self.profile_name():
                raise ProfileError("Enter a profile name.")
            profile = build_profile(self.profile_name(), self.values())
            example = note_path_for(profile, "Example Meeting", datetime.now(), "recording")
            status.append("Example note: ", style="bold")
            status.append(f"{example}\n")
            template = profile.template_file()
            if template is not None:
                found = template.is_file()
                status.append("Template: ", style="bold")
                status.append(f"{template}  " + ("(found)" if found else "(NOT FOUND)"), style=VOICE if found else AMBER)
            if not profile.root.is_dir():
                status.append(f"\n! folder {profile.root} doesn't exist yet", style=AMBER)
        except (ProfileError, ExportError, KeyError, ValueError) as e:
            self.error = str(e)
            status = Text(self.error, style=f"bold {HOT}")
        self.query_one("#status", Static).update(status)
        self.query_one("#save", Button).disabled = bool(self.error)

    @on(Input.Changed)
    @on(Select.Changed)
    @on(Checkbox.Changed)
    def _changed(self) -> None:
        if not self._quiet:
            self.validate()

    # ---- browsing for paths --------------------------------------------------------

    def _field(self, key: str) -> Input:
        return self.query_one(f"#f-{key}", Input)

    def _root(self) -> Path | None:
        raw = self._field("root").value.strip()
        path = Path(raw).expanduser() if raw else None
        return path if path is not None and path.is_dir() else None

    @on(Button.Pressed, "Button.browse")
    def _browse(self, event: Button.Pressed) -> None:
        key = (event.button.id or "")[2:]
        kind = BROWSE.get(key)
        if kind == "dir":
            start = self._root() or Path.home()
            self.app.push_screen(BrowserScreen(start, "dir", None, "Vault / notes folder"),
                                 lambda picked: picked and self._set("root", tilde(picked[0])))
            return
        root = self._root()
        if root is None:
            self.notify("Choose the vault / notes folder first (the first box): other paths are relative to it.", severity="warning")
            return
        current = self._field(key).value.strip()
        if kind == "template":
            existing = (Path(current).expanduser() if Path(current).is_absolute() else root / current) if current else root
            start = existing.parent if existing.is_file() else (existing if existing.is_dir() else root)
            self.app.push_screen(BrowserScreen(start, "files", TEMPLATE_EXTENSIONS, "Template file"),
                                 lambda picked: picked and self._picked_template(root, picked[0]))
        else:
            folder = literal_folder(current)
            start = root / folder if folder and (root / folder).is_dir() else root
            title = "Folder for notes (the placeholders after it are kept)" if kind == "notefolder" else "Folder for the audio files"
            self.app.push_screen(BrowserScreen(start, "dir", None, title),
                                 lambda picked: picked and self._picked_folder(key, root, picked[0]))

    def _set(self, key: str, value: str) -> None:
        self._field(key).value = value

    def _picked_template(self, root: Path, picked: Path) -> None:
        if picked.is_dir():
            self.notify("Choose a file, not a folder.", severity="warning")
            return
        rel = relative_to_root(root, picked)
        self._set("template", rel if rel is not None else str(picked))     # outside the vault: keep the full path

    def _picked_folder(self, key: str, root: Path, picked: Path) -> None:
        rel = relative_to_root(root, picked)
        if rel is None:
            self.notify("That folder is outside the vault / notes folder; choose one inside it.", severity="warning")
            return
        if key == "note_path":
            self._set("note_path", swap_folder(self._field("note_path").value.strip() or "{date} - {title}.md", rel))
        else:
            self._set(key, rel)

    # ---- actions -------------------------------------------------------------------

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)

    @on(Button.Pressed, "#save")
    def action_save(self) -> None:
        if self.error:
            return
        try:
            save_profile(self.profile_name(), self.values(), prune_unknown=True)
        except (ProfileError, OSError) as e:
            self.notify(str(e), severity="error")
            return
        self.notify(f"Saved profile '{self.profile_name()}' to {profiles_path()}")
        self.dismiss(self.profile_name())

    @on(Button.Pressed, "#delete")
    def _delete(self) -> None:
        def done(choice: str | None) -> None:
            if choice == "yes" and delete_profile(self.original):
                self.notify(f"Deleted profile '{self.original}' (a copy is in profiles.toml.bak)")
                self.dismiss("")

        self.app.push_screen(ChoiceModal(f"Delete profile '{self.original}'? Notes already exported aren't affected.",
                                         [("Delete it", "yes"), ("Keep it", "no")]), done)
