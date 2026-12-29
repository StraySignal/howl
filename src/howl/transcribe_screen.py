"""Transcribe one recording: choose where the files go, which formats, and optionally an export profile."""
from __future__ import annotations

from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Checkbox, Input, Label, Select

from .footer import WrapFooter
from .look import Plate, caption
from .browser import BrowserScreen
from .export import default_title
from .jobqueue import MEDIA_EXTENSIONS
from .modals import ChoiceModal
from .progress_screen import ProgressScreen
from .uiutil import MODELS, PathSuggester, default_model

NO_PROFILE = ""


class TranscribeScreen(Screen):
    BINDINGS = [Binding("escape", "back", "Menu"), Binding("ctrl+s", "start", "Start")]
    CSS = """
    #form { padding: 0 1; }
    #r1, #r2, #r3, #r4, #r5, #buttons { height: auto; }
    #r1 > Input, #r2 > Input { width: 1fr; }
    #r1 > Button, #r2 > Button { width: 5; min-width: 5; margin: 1 2 0 1; }
    .row { margin-bottom: 1; }
    #r3 > Checkbox { width: auto; margin-right: 2; }
    #r4 > *, #r5 > * { width: 1fr; margin-right: 2; }
    #error { color: $warning; height: auto; padding: 0 2; }
    #buttons { margin: 0 1; }
    #buttons Button { margin-right: 2; }
    """

    def __init__(self, prefill: str | None = None):
        super().__init__()
        self._prefill = prefill or ""
        self._quiet = False
        self._title_edited = False

    def compose(self) -> ComposeResult:
        yield Plate("TRANSCRIBE")
        with VerticalScroll(id="form"):
            with Horizontal(id="r1", classes="row"):
                yield Input(value=self._prefill, placeholder="~/recordings/meeting.mp4", id="recording", suggester=PathSuggester())
                yield Button("…", id="browse-rec", tooltip="Browse for the recording")
            with Horizontal(id="r2", classes="row"):
                yield Input(placeholder="blank = next to the recording", id="outdir", suggester=PathSuggester(dirs_only=True))
                yield Button("…", id="browse-out", tooltip="Browse for a folder")
            with Horizontal(id="r3", classes="row"):
                yield Checkbox("Markdown (.md)", value=True, id="fmt-md")
                yield Checkbox("Subtitles (.srt)", value=True, id="fmt-srt")
                yield Checkbox("Plain text (.txt)", value=False, id="fmt-txt")
            with Horizontal(id="r4", classes="row"):
                names = self.app.profile_names()
                yield Select([("(don't export)", NO_PROFILE)] + [(n, n) for n in names], value=NO_PROFILE, allow_blank=False, id="profile")
                yield Input(placeholder="meeting name", id="title", disabled=True)
            with Horizontal(id="r5", classes="row"):
                model = default_model()
                yield Select([(m, m) for m in dict.fromkeys([*MODELS, model])], value=model, allow_blank=False, id="model")
                yield Input(placeholder="auto-detect", id="language")
                yield Input(placeholder="any", id="minspk", type="integer")
                yield Input(placeholder="any", id="maxspk", type="integer")
        yield Label("", id="error")
        with Horizontal(id="buttons"):
            yield Button("Start", variant="primary", id="start")
            yield Button("Back", id="cancel")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.sub_title = "transcribe a recording"
        for wid, title in (("recording", "Recording"), ("outdir", "Save the transcript files in"),
                           ("profile", "Also export into your notes with"), ("title", "Meeting name"), ("model", "Whisper model"),
                           ("language", "Language"), ("minspk", "Min speakers"), ("maxspk", "Max speakers")):
            caption(self.query_one(f"#{wid}"), title)
        if not self.app.profile_names():
            self.query_one("#profile").tooltip = "No export profiles yet: create one from the main menu"
        self._derive_title()
        self.query_one("#recording", Input).focus()

    def action_back(self) -> None:
        self.app.pop_screen()

    @on(Button.Pressed, "#cancel")
    def _cancel(self) -> None:
        self.action_back()

    # ---- the form --------------------------------------------------------------------

    def _derive_title(self) -> None:
        """Start the meeting name from the recording's file name, until the user types their own."""
        if self._title_edited:
            return
        raw = self.query_one("#recording", Input).value.strip()
        self._quiet = True
        self.query_one("#title", Input).value = default_title(Path(raw)) if raw else ""
        self._quiet = False

    @on(Input.Changed, "#recording")
    def _recording_changed(self) -> None:
        self._derive_title()

    @on(Input.Changed, "#title")
    def _title_changed(self) -> None:
        if not self._quiet:
            self._title_edited = True

    @on(Select.Changed, "#profile")
    def _profile_changed(self) -> None:
        self.query_one("#title", Input).disabled = self.query_one("#profile", Select).value == NO_PROFILE

    @on(Button.Pressed, "#browse-rec")
    def _browse_rec(self) -> None:
        raw = self.query_one("#recording", Input).value.strip()
        self.app.push_screen(BrowserScreen(Path(raw).expanduser() if raw else Path.home(), "files", MEDIA_EXTENSIONS,
                                           "Choose the recording"), self._picked_recording)

    def _picked_recording(self, picked: list[Path] | None) -> None:
        if not picked:
            return
        if picked[0].is_dir():
            self.notify("That's a folder. To transcribe a whole folder use 'Transcribe many' on the menu.", severity="warning")
            return
        self.query_one("#recording", Input).value = str(picked[0])

    @on(Button.Pressed, "#browse-out")
    def _browse_out(self) -> None:
        raw = self.query_one("#outdir", Input).value.strip()
        self.app.push_screen(BrowserScreen(Path(raw).expanduser() if raw else Path.home(), "dir", None, "Folder for the transcript files"),
                             self._picked_outdir)

    def _picked_outdir(self, picked: list[Path] | None) -> None:
        if picked:
            self.query_one("#outdir", Input).value = str(picked[0])

    # ---- starting --------------------------------------------------------------------

    def _problem(self) -> str | None:
        raw = self.query_one("#recording", Input).value.strip()
        if not raw:
            return "Choose a recording first."
        src = Path(raw).expanduser()
        if src.is_dir():
            return "That's a folder. To transcribe a whole folder use 'Transcribe many' on the menu."
        if not src.is_file():
            return f"Not found: {raw}"
        out = self.query_one("#outdir", Input).value.strip()
        if out and Path(out).expanduser().exists() and not Path(out).expanduser().is_dir():
            return f"That output path is not a folder: {out}"
        lo, hi = self.query_one("#minspk", Input).value.strip(), self.query_one("#maxspk", Input).value.strip()
        if (lo and int(lo) < 1) or (hi and int(hi) < 1):
            return "Speaker counts must be 1 or more."
        if lo and hi and int(lo) > int(hi):
            return "Min speakers can't be more than max speakers."
        if self.query_one("#profile", Select).value != NO_PROFILE and not self.query_one("#title", Input).value.strip():
            return "Give the meeting a name: it names the note and the audio file."
        return None

    @on(Button.Pressed, "#start")
    @on(Input.Submitted)
    def action_start(self) -> None:
        problem = self._problem()
        self.query_one("#error", Label).update(problem or "")
        if problem:
            return
        src = Path(self.query_one("#recording", Input).value.strip()).expanduser()
        out = self.query_one("#outdir", Input).value.strip()
        where = Path(out).expanduser() if out else src.parent
        if (where / f"{src.stem}.json").exists():
            self.app.push_screen(ChoiceModal(
                f"A transcript of this recording already exists in {where}. Transcribe again and replace it? "
                "(The old one is kept as .json.previous.)",
                [("Replace it", "go"), ("Cancel", "no")]), lambda choice: choice == "go" and self._launch())
            return
        self._launch()

    def _launch(self) -> None:
        src = Path(self.query_one("#recording", Input).value.strip()).expanduser()
        out = self.query_one("#outdir", Input).value.strip()
        formats = ",".join(f for f, wid in (("md", "fmt-md"), ("txt", "fmt-txt"), ("srt", "fmt-srt"))
                           if self.query_one(f"#{wid}", Checkbox).value)
        profile = self.query_one("#profile", Select).value
        lo, hi = self.query_one("#minspk", Input).value.strip(), self.query_one("#maxspk", Input).value.strip()
        job = self.app.queue.add(
            src, Path(out).expanduser() if out else None, str(self.query_one("#model", Select).value),
            self.query_one("#language", Input).value.strip() or None,
            profile if profile != NO_PROFILE else None,
            self.query_one("#title", Input).value.strip() if profile != NO_PROFILE else None,
            formats=formats, min_speakers=int(lo) if lo else None, max_speakers=int(hi) if hi else None)
        self.app.queue.start()
        self.app.switch_screen(ProgressScreen(job))      # replaces this form, so Esc from there goes back to the menu
