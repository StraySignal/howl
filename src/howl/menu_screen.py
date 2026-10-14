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
from .logo import render_logo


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


WIDTH = 72
BLURB_MAX = WIDTH - 34   # what fits after the key and label columns


class MenuScreen(Screen):
    CSS = """
    MenuScreen { align: center top; }
    #center { width: 100%; height: 100%; align: center top; }
    #logo { width: 100%; height: auto; text-align: center; margin-top: 1; }
    #menu { width: 74; height: auto; max-height: 16; margin-top: 1; background: transparent; border: none; }
    #hint { width: 100%; text-align: center; color: $text-muted; margin-top: 1; }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="center"):
            yield Static(render_logo(), id="logo")
            yield OptionList(id="menu")
            yield Static("", id="hint")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.app.listeners.append(self)
        self.fit_to_height()
        self.rebuild()
        self.query_one("#menu", OptionList).focus()

    def on_unmount(self) -> None:
        if self in self.app.listeners:
            self.app.listeners.remove(self)

    def on_resize(self, event: events.Resize) -> None:
        self.fit_to_height()

    def fit_to_height(self) -> None:
        """Short terminals get the logo without the stars and tagline, so the whole menu still fits."""
        compact = self.size.height and self.size.height < 12 + len(ITEMS) + 6
        self.query_one("#logo", Static).update(render_logo(compact=bool(compact)))

    # ---- the list ------------------------------------------------------------------

    def queue_summary(self) -> str:
        jobs = self.app.queue.jobs
        parts = [f"{n} {s}" for s, n in ((s, sum(j.status == s for j in jobs)) for s in (RUNNING, QUEUED, DONE, FAILED)) if n]
        return ", ".join(parts)

    def line(self, item: MenuItem) -> Text:
        blurb = item.blurb
        if item.action == "queue" and (summary := self.queue_summary()):
            blurb = f"{summary}"
        t = Text()
        t.append(f" {item.key} ", style="bold black on #7f86ff")
        t.append(f"  {item.label:<26}", style="bold")
        t.append(blurb[:BLURB_MAX], style="dim")
        return t

    def rebuild(self) -> None:
        menu = self.query_one("#menu", OptionList)
        keep = menu.highlighted
        menu.clear_options()
        menu.add_options([Option(self.line(i), id=i.action) for i in ITEMS])
        menu.highlighted = keep if keep is not None else 0
        self.query_one("#hint", Static).update("↑↓ move   Enter choose   or press the letter")

    def job_changed(self, job) -> None:   # called by the app when a queued transcription changes
        self.rebuild()

    def job_log(self, job, line) -> None:
        pass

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
