"""The main menu: the first thing `howl` shows."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual import events, on
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from .footer import WrapFooter
from .browser import BrowserScreen
from .jobqueue import DONE, FAILED, QUEUED, RUNNING
from .draw import ASH, BONE, INK, VOICE
from .logo import Masthead


@dataclass(frozen=True)
class MenuItem:
    key: str        # the letter that jumps straight to it
    label: str
    blurb: str      # one short line of explanation
    action: str     # a MenuScreen method name, `go_<action>`


# Order matters: this is the order on screen.
ITEMS = [
    MenuItem("t", "Transcribe a recording", "one file: choose where it goes", "transcribe"),
    MenuItem("q", "Transcribe many", "a batch, per-file folders and profiles", "queue"),
    MenuItem("p", "Past transcripts", "reopen, edit, name speakers, export", "history"),
    MenuItem("o", "Open a transcript…", "pick one from disk to edit or export", "open"),
    MenuItem("s", "Speaker library", "who Howl knows; rename, remove, move", "speakers"),
    MenuItem("e", "Export profiles", "edit, copy or delete the ones you have", "profiles"),
    MenuItem("n", "New export profile", "set up a new destination in your notes", "newprofile"),
    MenuItem("c", "Settings & health check", "model, GPU, what's installed", "settings"),
    MenuItem("u", "Guided setup", "re-run the setup wizard", "setup"),
    MenuItem("?", "Help", "keys, and where the documentation is", "help"),
    MenuItem("x", "Quit", "", "quit"),
]
def run_setup_wizard() -> int:
    """Run `howl setup` in the terminal we've just been suspended to (a function so tests can substitute it)."""
    from .setup_wizard import Wizard

    code = Wizard().run()
    input("\nPress Enter to go back to Howl...")
    return code


WIDTH = 76
BLURB_MAX = WIDTH - 34   # what fits after the key and label columns


class MenuScreen(Screen):
    CSS = """
    #logo { width: 100%; height: 13; margin: 1 2; }
    #menu { width: 100%; height: auto; max-height: 16; margin: 0 2; }
    #hint { width: 100%; color: $text-muted; margin: 1 2; }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="center"):
            yield Masthead(id="logo")
            yield OptionList(id="menu")
            yield Static("", id="hint")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.app.listeners.append(self)
        self.rebuild()
        self.query_one("#menu", OptionList).focus()

    def on_screen_resume(self) -> None:
        self.show_job()

    def on_unmount(self) -> None:
        if self in self.app.listeners:
            self.app.listeners.remove(self)

    def show_job(self) -> None:
        """The title art: the recording being transcribed now, else the last one of this session."""
        jobs = self.app.queue.jobs
        job = self.app.queue.current or next((j for j in reversed(jobs) if j.started), None)
        self.query_one(Masthead).show_queue(job, self.app.waves.get(job.id, []) if job else [],
                                            sum(j.status == QUEUED for j in jobs), sum(j.status == DONE for j in jobs))

    # ---- the list ------------------------------------------------------------------

    def queue_summary(self) -> str:
        jobs = self.app.queue.jobs
        parts = [f"{n} {s}" for s, n in ((s, sum(j.status == s for j in jobs)) for s in (RUNNING, QUEUED, DONE, FAILED)) if n]
        return ", ".join(parts)

    def line(self, item: MenuItem, chosen: bool = False) -> Text:
        blurb, live = item.blurb, False
        if item.action == "queue" and (summary := self.queue_summary()):
            blurb, live = summary, True
        t = Text()
        t.append(f" {item.key} ", style=f"bold {INK} on {BONE}")
        t.append(f"  {item.label:<26}", style="bold")
        t.append(blurb[:BLURB_MAX], style=INK if chosen else VOICE if live else ASH)
        return t

    def rebuild(self) -> None:
        menu = self.query_one("#menu", OptionList)
        keep = menu.highlighted
        chosen = keep if keep is not None else 0
        menu.clear_options()
        menu.add_options([Option(self.line(item, i == chosen), id=item.action) for i, item in enumerate(ITEMS)])
        menu.highlighted = self._chosen_line = chosen
        caps = f"bold {INK} on {BONE}"
        self.query_one("#hint", Static).update(Text.assemble(
            (" ↑↓ ", caps), " move   ", (" enter ", caps), " choose   ", (" letter ", caps), " jump"))

    @on(OptionList.OptionHighlighted, "#menu")
    def _moved(self, event: OptionList.OptionHighlighted) -> None:
        """Dark text on the violet bar, light text everywhere else."""
        for i in {self._chosen_line, event.option_index}:
            event.option_list.replace_option_prompt_at_index(i, self.line(ITEMS[i], i == event.option_index))
        self._chosen_line = event.option_index

    def job_changed(self, job) -> None:   # called by the app when a queued transcription changes
        self.rebuild()
        self.show_job()

    def job_wave(self, job) -> None:
        if self.is_current:
            self.show_job()

    def job_log(self, job, line) -> None:
        if self.is_current:
            self.show_job()

    # ---- choosing ------------------------------------------------------------------

    @on(OptionList.OptionSelected, "#menu")
    def _chosen(self, event: OptionList.OptionSelected) -> None:
        self.run(event.option.id)

    def on_key(self, event: events.Key) -> None:
        for item in ITEMS:
            if event.character is not None and event.character.lower() == item.key:
                event.stop()
                self.run(item.action)
                return

    def run(self, action: str) -> None:
        getattr(self, f"go_{action}")()

    def go_transcribe(self) -> None:
        from .transcribe_screen import TranscribeScreen
        self.app.push_screen(TranscribeScreen())

    def go_queue(self) -> None:
        from .queue_screen import QueueScreen
        self.app.push_screen(QueueScreen())

    def go_history(self) -> None:
        from .history_screen import HistoryScreen
        self.app.push_screen(HistoryScreen())

    def go_speakers(self) -> None:
        from .speakers_screen import SpeakersScreen
        self.app.push_screen(SpeakersScreen())

    def go_profiles(self) -> None:
        from .profiles_screen import ProfilesScreen
        self.app.push_screen(ProfilesScreen())

    def go_newprofile(self) -> None:
        from .profile_editor import ProfileEditor
        self.app.push_screen(ProfileEditor(None), lambda saved: saved and self.notify(f"Saved the profile '{saved}'."))

    def go_open(self) -> None:
        self.app.push_screen(BrowserScreen(Path.home(), "files", frozenset({".json"}), "Open a transcript (.json)"),
                             self._opened)

    def _opened(self, picked: list[Path] | None) -> None:
        if not picked:
            return
        if picked[0].is_dir():
            self.notify("Choose a transcript file (.json), not a folder.", severity="warning")
            return
        self.app.open_result(picked[0])

    def go_settings(self) -> None:
        from .settings_screen import SettingsScreen
        self.app.push_screen(SettingsScreen())

    def go_setup(self) -> None:
        """Leave the full-screen UI, run the (plain terminal) setup wizard, then come back."""
        from textual.app import SuspendNotSupported
        try:
            with self.app.suspend():
                code = run_setup_wizard()
        except SuspendNotSupported:
            self.notify("Guided setup needs a real terminal. Quit and run `howl setup` instead.", severity="warning")
            return
        self.notify("Setup finished." if code == 0 else "Setup stopped or reported problems: run `howl doctor` to see what's left.",
                    severity="information" if code == 0 else "warning", timeout=8)

    def go_help(self) -> None:
        from .help_screen import HelpScreen
        self.app.push_screen(HelpScreen())

    def go_quit(self) -> None:
        self.app.request_quit()
