"""Textual front-end: the main menu and the screens it leads to.

`howl` opens the main menu (menu_screen.py). Transcriptions run as `howl transcribe` subprocesses on a queue owned
by the app (jobqueue.py), so they keep running while you move between screens, and the TUI never imports the heavy
ML stack.
"""
from __future__ import annotations

from pathlib import Path

from textual.app import App
from textual.binding import Binding

from . import history, look
from .jobqueue import DEFAULT_FORMATS, DONE, QUEUED, RUNNING, Job, JobQueue
from .menu_screen import MenuScreen
from .modals import ChoiceModal
from .queue_screen import QueueScreen
from .uiutil import (EXPORT_STYLE, MODELS, STATUS_STYLE, PathSuggester, build_command, default_model,  # noqa: F401  (re-exported)
                     fmt_elapsed)
from .viewer import open_result
from .waveform import Reader


class HowlApp(App):
    TITLE = "howl"
    CSS = look.CSS
    BINDINGS = [Binding("ctrl+q", "quit", "Quit", show=False)]   # still works, but the footer doesn't advertise it
    ENABLE_COMMAND_PALETTE = False                                # Textual's Ctrl+P palette: no use here, and it clashes with the UI

    def __init__(self, input_path: str | None = None, media: str | None = None, start: str | None = None):
        """input_path: a result .json opens in the viewer; any other path pre-fills the queue screen.
        start: "queue" opens that screen first (the menu is always underneath, so Esc goes back to it)."""
        super().__init__()
        self._initial = input_path
        self._media = media  # original recording for playback, if it isn't where the result says
        self._start = start
        self.waves: dict[int, list[int]] = {}      # job id -> how loud its recording is, for drawing it
        self._reader = Reader()
        self.listeners: list = []   # screens that want to hear about queue changes (they register themselves)
        # the command is looked up at call time so tests can swap build_command
        self.queue = JobQueue(self._command, on_change=self._job_changed, on_log=self._job_log, after=self._after_job)

    def on_mount(self) -> None:
        self.register_theme(look.THEME)
        self.theme = "howl"
        self.push_screen(MenuScreen())
        initial = self._initial
        if initial and initial.lower().endswith(".json"):
            self.open_result(Path(initial).expanduser())            # `howl tui result.json`
        elif self._start == "queue" or initial:
            self.push_screen(QueueScreen(prefill=initial))          # `howl tui ~/recordings`

    def on_resize(self, event) -> None:
        self.set_class(event.size.height < look.SHORT, "short")
        self.set_class(event.size.height < look.TINY, "tiny")

    def on_unmount(self) -> None:
        self._reader.stop()
        self.queue.stop()  # quitting mid-run must not leave a transcription running in the background

    def _command(self, job: Job) -> list[str]:
        """The command for a job. Options are only passed when they differ from the defaults, so a plain
        four-argument `build_command` (as tests substitute) keeps working."""
        extra: dict = {}
        if job.formats != DEFAULT_FORMATS:
            extra["formats"] = job.formats
        if job.min_speakers:
            extra["min_speakers"] = job.min_speakers
        if job.max_speakers:
            extra["max_speakers"] = job.max_speakers
        return build_command(job.src, job.out_dir, job.model, job.language, **extra)   # looked up at call time: tests swap it

    # ---- shared actions ------------------------------------------------------------

    def open_result(self, path: Path) -> None:
        """Open a transcript in the viewer (any screen can ask for this)."""
        try:
            screen = open_result(path, self._media)
        except (OSError, ValueError) as e:  # missing file, bad JSON, or not a howl result
            self.notify(f"Can't open {path.name}: {e}", severity="error")
            return
        history.ensure(path)                       # a transcript opened from disk joins the Past transcripts list
        self.push_screen(screen)

    def profile_names(self) -> list[str]:
        try:
            from .profiles import load_profiles
            return list(load_profiles())
        except Exception:  # noqa: BLE001  (a broken profiles file must not stop recordings being queued)
            return []

    def busy(self) -> bool:
        return any(j.status in (RUNNING, QUEUED) for j in self.queue.jobs)

    def request_quit(self) -> None:
        """Quit, asking first if a transcription is running or waiting (quitting stops it)."""
        if not self.busy():
            self.exit()
            return

        def decided(choice: str | None) -> None:
            if choice == "quit":
                self.exit()

        self.push_screen(ChoiceModal("A transcription is still running or waiting. Quit and stop it?",
                                     [("Quit and stop it", "quit"), ("Keep going", "stay")]), decided)

    async def action_quit(self) -> None:
        self.request_quit()

    # ---- the queue talks to whichever screens are listening ---------------------------

    def _read_wave(self, job: Job) -> None:
        """Fetch the shape of the recording that just started, for the screens to draw."""
        async def work() -> None:
            self.waves[job.id] = await self._reader.read(job.src)
            for screen in list(self.listeners) if self.waves[job.id] else []:
                screen.job_wave(job)        # only the picture: the job itself may have finished, or been removed, by now

        self.waves[job.id] = []
        self.run_worker(work(), group="wave", exclusive=True, exit_on_error=False)

    def _job_changed(self, job: Job) -> None:
        if job.status == RUNNING and job.id not in self.waves:
            self._read_wave(job)
        for screen in list(self.listeners):
            screen.job_changed(job)

    def _job_log(self, job: Job, line: str) -> None:
        for screen in list(self.listeners):
            screen.job_log(job, line)

    async def _after_job(self, job: Job) -> None:
        """When a job with a profile finishes transcribing, export it into the notes (in a thread: audio extraction)."""
        if not job.profile or not job.result:
            return
        import asyncio

        from .export import ExportError, export_result
        from .profiles import ProfileError
        job.export = "running"
        self._job_changed(job)
        try:
            lines = await asyncio.to_thread(export_result, job.result, job.profile, job.title or "Recording", job.src)
        except (ExportError, ProfileError, OSError, ValueError) as e:
            job.export = "failed"
            lines = [f"export failed: {e}"]
        else:
            job.export = "done"
        for line in lines:
            job.log.append(line)
            self._job_log(job, line)
        self._job_changed(job)


def main(input_path: str | None = None, media: str | None = None) -> int:
    HowlApp(input_path, media).run()
    return 0
