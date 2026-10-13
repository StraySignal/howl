"""Profile editor screen: create, edit, copy or delete an export profile without touching the TOML by hand.

Edits go through profiles.save_profile, which only writes what changed and keeps the file's comments.
Dismisses with the saved profile's name, "" if one was deleted, or None if cancelled.
"""
from __future__ import annotations

from datetime import datetime

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Checkbox, Footer, Header, Input, Label, Select, Static

from .export import ExportError, note_path_for
from .modals import ChoiceModal
from .profiles import (AUDIO_FORMATS, AUDIO_POSITIONS, MODES, PLACEMENTS, ProfileError, build_profile, defaults,
                       delete_profile, profiles_path, raw_profile, save_profile)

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

HELP = ("Paths take {yyyy} {mm} {dd} {date} {time} {title} {source}. Mode: auto injects if the note exists, else creates. "
        "Placement: start / end of the heading's section, or before it. Transcript line takes {speaker} {time} {text}.")


class ProfileEditor(Screen):
    BINDINGS = [Binding("escape", "cancel", "Back"), Binding("ctrl+s", "save", "Save")]
    CSS = """
    #form { height: 1fr; padding: 0 1; }
    #grid { grid-size: 2; grid-gutter: 0 2; height: auto; }
    #grid > Vertical { height: auto; }
    #help { height: auto; margin-bottom: 1; }
    #name-row { height: auto; margin-bottom: 1; }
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
        self.start_name = name or ""
        self._quiet = True
        self.error = ""

    def compose(self) -> ComposeResult:
        yield Header()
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
                        if kind == "text":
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
        yield Footer()

    def on_mount(self) -> None:
        self.sub_title = f"edit profile: {self.original}" if self.original else "new profile"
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
                status.append(f"{template}  " + ("(found)" if found else "(NOT FOUND)"), style="green" if found else "yellow")
            if not profile.root.is_dir():
                status.append(f"\n! folder {profile.root} doesn't exist yet", style="yellow")
        except (ProfileError, ExportError, KeyError, ValueError) as e:
            self.error = str(e)
            status = Text(self.error, style="bold red")
        self.query_one("#status", Static).update(status)
        self.query_one("#save", Button).disabled = bool(self.error)

    @on(Input.Changed)
    @on(Select.Changed)
    @on(Checkbox.Changed)
    def _changed(self) -> None:
        if not self._quiet:
            self.validate()

    # ---- actions -------------------------------------------------------------------

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        self.dismiss(None)

    @on(Button.Pressed, "#save")
    def action_save(self) -> None:
        if self.error:
            return
        try:
            save_profile(self.profile_name(), self.values())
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
