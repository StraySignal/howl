"""Textual front-end: a transcription queue, plus the result viewer.

Add files (or a whole folder) and they are transcribed one after another. Pick any job to watch its
log; open a finished one in the viewer while the rest keep running. The TUI never imports the heavy ML
stack: each job is a `howl transcribe` subprocess (see jobqueue.py), so the UI stays responsive.
"""
from __future__ import annotations

import sys
from pathlib import Path

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.suggester import Suggester
from textual.widgets import Button, DataTable, Footer, Header, Input, Label, RichLog, Select

from .batch import BatchItem, BatchScreen
from .browser import BrowserScreen
from .jobqueue import CANCELLED, DONE, FAILED, MEDIA_EXTENSIONS, QUEUED, RUNNING, Job, JobQueue, media_files
from .viewer import open_result

MODELS = ["tiny", "base", "small", "medium", "distil-large-v3", "large-v3"]


def default_model() -> str:
    """The model from the user's settings (howl config), else small."""
    try:
        from .config import effective
        return effective()["model"]
    except Exception:  # noqa: BLE001  (a broken config must not stop the UI from opening)
        return "small"
STATUS_STYLE = {QUEUED: "", RUNNING: "bold yellow", DONE: "green", FAILED: "bold red", CANCELLED: "dim"}
EXPORT_STYLE = {"": "dim", "running": "bold yellow", "done": "green", "failed": "bold red"}


def build_command(src: Path, out_dir: Path | None, model: str, language: str | None) -> list[str]:
    """The argv that runs one transcription (kept separate so it can be tested)."""
    cmd = [sys.executable, "-u", "-m", "howl.cli", "transcribe", str(src), "--model", model]
    if out_dir:
        cmd += ["--out-dir", str(out_dir)]
    if language:
        cmd += ["--language", language]
    return cmd


class PathSuggester(Suggester):
    """Suggest filesystem paths as you type in an Input (the right arrow accepts the suggestion)."""

    def __init__(self, dirs_only: bool = False):
        super().__init__(use_cache=False, case_sensitive=True)
        self.dirs_only = dirs_only

    async def get_suggestion(self, value: str) -> str | None:
        if not value:
            return None
        p = Path(value).expanduser()
        parent, prefix = (p, "") if value.endswith("/") else (p.parent, p.name)
        try:
            entries = sorted(parent.iterdir(), key=lambda e: e.name.lower())
        except OSError:
            return None
        for e in entries:
            if e.name.startswith(prefix) and not (prefix == "" and e.name.startswith(".")):
                if self.dirs_only and not e.is_dir():
                    continue
                base = value[: len(value) - len(prefix)]
                return base + e.name + ("/" if e.is_dir() else "")
        return None


def fmt_elapsed(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


class HowlApp(App):
    TITLE = "howl"
    SUB_TITLE = "transcription queue"
    CSS = """
    #top { height: auto; padding: 0 1; }
    #row1, #row2, #buttons { height: auto; }
    #row1 > Input { width: 1fr; }
    #row1 > Button { width: 5; min-width: 5; margin-right: 1; }
    #row2 > * { width: 1fr; }
    #row2 > Button { width: auto; min-width: 20; }
    #error { color: $error; height: auto; padding: 0 2; }
    #jobs { height: 8; margin: 0 1; }
    #log { height: 1fr; border: round $primary; margin: 0 1; }
    #buttons { margin: 0 1; }
    #buttons Button { margin-right: 2; }
    """
    BINDINGS = [("ctrl+q", "quit", "Quit")]

    def __init__(self, input_path: str | None = None, media: str | None = None):
        super().__init__()
        self._initial = input_path
        self._media = media  # original recording for playback, if it isn't where the result says
        # the command is looked up at call time so tests can swap build_command
        self.queue = JobQueue(lambda j: build_command(j.src, j.out_dir, j.model, j.language),
                              on_change=self._job_changed, on_log=self._job_log, after=self._after_job)
        self.selected: int | None = None   # id of the job whose log is shown

    # ---- layout --------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Header()
        prefill = self._initial if self._initial and not self._initial.lower().endswith(".json") else ""
        with Vertical(id="top"):
            with Horizontal(id="row1"):
                yield Input(value=prefill, placeholder="~/recordings/meeting.mp4 (or a folder of recordings)",
                            id="input", suggester=PathSuggester())
                yield Button("…", id="browse-in", tooltip="Browse for recordings")
                yield Input(placeholder="blank = next to each recording", id="output",
                            suggester=PathSuggester(dirs_only=True))
                yield Button("…", id="browse-out", tooltip="Browse for an output folder")
            with Horizontal(id="row2"):
                model = default_model()
                yield Select([(m, m) for m in dict.fromkeys([*MODELS, model])], value=model, allow_blank=False, id="model")
                yield Input(placeholder="auto-detect", id="language")
                yield Button("Add to queue", variant="primary", id="add")
        yield Label("", id="error")
        yield DataTable(id="jobs", cursor_type="row", zebra_stripes=True)
        yield RichLog(id="log", wrap=True, markup=False, highlight=False)
        with Horizontal(id="buttons"):
            yield Button("Cancel current", variant="error", id="cancel", disabled=True)
            yield Button("View result", variant="primary", id="view", disabled=True)
            yield Button("Remove", id="remove", disabled=True)
            yield Button("Open result…", id="open-result", tooltip="Open a finished transcript (.json)")
        yield Footer()

    def on_mount(self) -> None:
        for wid, title in (("input", "File or folder"), ("output", "Output folder"), ("model", "Whisper model"),
                           ("language", "Language")):
            self.query_one(f"#{wid}").border_title = title
        self.query_one("#log").border_title = "Log"
        table = self.query_one("#jobs", DataTable)
        for key, label in (("n", "#"), ("file", "File"), ("model", "Model"), ("status", "Status"), ("export", "Export"),
                           ("time", "Time")):
            table.add_column(label, key=key)
        self.query_one("#input", Input).focus()
        self.set_interval(1.0, self._tick)
        if self._initial and self._initial.lower().endswith(".json"):
            self._open_result(Path(self._initial).expanduser())  # `howl tui result.json`

    def on_unmount(self) -> None:
        self.queue.stop()  # quitting mid-run must not leave a transcription running in the background

    def _from_main(self, event) -> bool:
        """Did this event come from a widget on the queue screen itself?

        Messages from dialogs and other screens (a Cancel button, Enter in a text box) bubble up to the app too, and some of
        their widgets share ids with ours. So check the source widget, not which screen is showing: a button that closes its
        own screen has already left the stack by the time its message arrives here."""
        widget = getattr(event, "control", None)
        if widget is None or widget.id is None:
            return False
        try:
            return self.screen_stack[0].query_one(f"#{widget.id}") is widget
        except NoMatches:
            return False

    # ---- adding jobs ---------------------------------------------------------------

    @on(Button.Pressed, "#add")
    @on(Input.Submitted, "#input, #output, #language")
    def _add(self, event) -> None:
        if not self._from_main(event):
            return
        raw = self.query_one("#input", Input).value.strip()
        out_raw = self.query_one("#output", Input).value.strip()
        err = self.query_one("#error", Label)
        src = Path(raw).expanduser()
        out_dir = Path(out_raw).expanduser() if out_raw else None
        if not raw or not src.exists():
            err.update(f"Not found: {raw or '(nothing entered)'}")
            return
        if out_dir and out_dir.exists() and not out_dir.is_dir():
            err.update(f"Output path is not a folder: {out_dir}")
            return
        files, skipped = ([src], 0) if src.is_file() else self._folder_files(src, out_dir)
        if not files:
            err.update(f"No new audio or video files in {src}" + (f" ({skipped} already transcribed)" if skipped else ""))
            return
        err.update("")
        model = str(self.query_one("#model", Select).value)
        language = self.query_one("#language", Input).value.strip() or None
        for f in files:
            self.queue.add(f, out_dir, model, language)
        if skipped:
            self.notify(f"Skipped {skipped} already transcribed")
        self.query_one("#input", Input).value = ""
        self.queue.start()

    # ---- browsing ------------------------------------------------------------------

    def _browse_start(self, field: str) -> Path:
        raw = self.query_one(field, Input).value.strip()
        return Path(raw).expanduser() if raw else Path.home()

    @on(Button.Pressed, "#browse-in")
    def _browse_in(self, event) -> None:
        if not self._from_main(event):
            return
        self.push_screen(BrowserScreen(self._browse_start("#input"), "files", MEDIA_EXTENSIONS, "Choose recordings"), self._picked_inputs)

    @on(Button.Pressed, "#browse-out")
    def _browse_out(self, event) -> None:
        if not self._from_main(event):
            return
        self.push_screen(BrowserScreen(self._browse_start("#output"), "dir", None, "Choose an output folder"), self._picked_output)

    def _picked_output(self, picked: list[Path] | None) -> None:
        if picked:
            self.query_one("#output", Input).value = str(picked[0])

    def _picked_inputs(self, picked: list[Path] | None) -> None:
        """Expand what was chosen (folders become the recordings inside them), then review it on the batch screen."""
        if not picked:
            return
        out_raw = self.query_one("#output", Input).value.strip()
        out_dir = Path(out_raw).expanduser() if out_raw else None
        files, skipped = [], 0
        for p in picked:
            if p.is_dir():
                more, skip = self._folder_files(p, out_dir)
                files += more
                skipped += skip
            else:
                files.append(p)
        if skipped:
            self.notify(f"Skipped {skipped} already transcribed")
        if not files:
            self.query_one("#error", Label).update("Nothing new to add from that selection")
            return
        self.query_one("#error", Label).update("")
        self.push_screen(BatchScreen(files, out_dir, self._profile_names()), self._batch_done)

    def _profile_names(self) -> list[str]:
        try:
            from .profiles import load_profiles
            return list(load_profiles())
        except Exception:  # noqa: BLE001  (a broken profiles file must not stop recordings being queued)
            return []

    def _batch_done(self, items: list[BatchItem] | None) -> None:
        if not items:
            return
        model = str(self.query_one("#model", Select).value)
        language = self.query_one("#language", Input).value.strip() or None
        for it in items:
            self.queue.add(it.path, it.out_dir, model, language, it.profile, it.title if it.profile else None)
        exporting = sum(1 for it in items if it.profile)
        if exporting:
            self.notify(f"{len(items)} queued; {exporting} will be exported to notes when transcribed")
        self.queue.start()

    @staticmethod
    def _folder_files(folder: Path, out_dir: Path | None) -> tuple[list[Path], int]:
        """Media files in a folder that don't already have a result next to them (or in the output folder)."""
        todo, skipped = [], 0
        for f in media_files(folder):
            if ((out_dir or f.parent) / f"{f.stem}.json").exists():
                skipped += 1
            else:
                todo.append(f)
        return todo, skipped

    # ---- queue callbacks -> table / log ----------------------------------------------

    def _status_cell(self, job: Job) -> Text:
        return Text(job.status, style=STATUS_STYLE[job.status])

    @staticmethod
    def _export_cell(job: Job) -> Text:
        if not job.profile:
            return Text("")
        label = {"": f"→ {job.profile}", "running": "exporting…", "done": "exported", "failed": "export failed"}[job.export]
        return Text(label, style=EXPORT_STYLE[job.export])

    async def _after_job(self, job: Job) -> None:
        """When a job with a profile finishes transcribing, export it into the notes (in a thread: audio extraction)."""
        if not job.profile or not job.result:
            return
        from .export import ExportError, export_result
        from .profiles import ProfileError
        import asyncio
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

    def _job_changed(self, job: Job) -> None:
        try:
            table = self.query_one("#jobs", DataTable)
        except NoMatches:  # the app is shutting down and the queue is cleaning up behind it
            return
        key = str(job.id)
        if key not in table.rows:
            table.add_row(str(job.id), job.src.name, job.model, self._status_cell(job), self._export_cell(job), "", key=key)
            if self.selected is None:
                self.selected = job.id
        else:
            table.update_cell(key, "status", self._status_cell(job))
            table.update_cell(key, "export", self._export_cell(job))
            table.update_cell(key, "time", fmt_elapsed(job.elapsed) if job.started else "")
        self._update_controls()

    def _job_log(self, job: Job, line: str) -> None:
        if job.id == self.selected:
            try:
                self.query_one("#log", RichLog).write(line)
            except NoMatches:
                pass

    def _tick(self) -> None:
        job = self.queue.current
        if job and job.started:
            try:
                self.query_one("#jobs", DataTable).update_cell(str(job.id), "time", fmt_elapsed(job.elapsed))
            except NoMatches:
                pass

    def _update_controls(self) -> None:
        jobs = self.queue.jobs
        counts = {s: sum(j.status == s for j in jobs) for s in (RUNNING, QUEUED, DONE, FAILED)}
        parts = [f"{n} {s}" for s, n in counts.items() if n]
        self.sub_title = "queue: " + ", ".join(parts) if parts else "transcription queue"
        job = self._selected_job()
        self.query_one("#cancel", Button).disabled = self.queue.current is None
        self.query_one("#view", Button).disabled = not (job and job.status == DONE and job.result)
        self.query_one("#remove", Button).disabled = job is None or job.status == RUNNING

    def _selected_job(self) -> Job | None:
        return self.queue.get(self.selected) if self.selected is not None else None

    # ---- selecting, viewing, removing ----------------------------------------------

    @on(DataTable.RowHighlighted, "#jobs")
    def _highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.row_key is None or event.row_key.value is None:
            return
        self.selected = int(event.row_key.value)
        job = self._selected_job()
        log = self.query_one("#log", RichLog)
        log.clear()
        if job:
            for line in job.log:
                log.write(line)
            log.border_title = f"Log: {job.src.name}"
        self._update_controls()

    @on(DataTable.RowSelected, "#jobs")
    @on(Button.Pressed, "#view")
    def _view(self, event) -> None:
        if not self._from_main(event):
            return
        job = self._selected_job()
        if job and job.status == DONE and job.result:
            self._open_result(job.result)

    def _open_result(self, path: Path) -> None:
        try:
            screen = open_result(path, self._media)
        except (OSError, ValueError) as e:  # missing file, bad JSON, or not a howl result
            self.notify(f"Can't open {path.name}: {e}", severity="error")
            return
        self.push_screen(screen)

    @on(Button.Pressed, "#open-result")
    def _open_result_button(self, event) -> None:
        """Browse for a transcript made earlier and open it in the viewer."""
        if not self._from_main(event):
            return
        done = [j for j in self.queue.jobs if j.result]
        start = done[-1].result.parent if done else self._browse_start("#output")
        self.push_screen(BrowserScreen(start, "files", frozenset({".json"}), "Open a transcript (.json)"), self._picked_result)

    def _picked_result(self, picked: list[Path] | None) -> None:
        if not picked:
            return
        if picked[0].is_dir():
            self.notify("Choose a transcript file (.json), not a folder.", severity="warning")
            return
        self._open_result(picked[0])

    @on(Button.Pressed, "#cancel")
    def _cancel(self, event) -> None:
        if not self._from_main(event):
            return
        self.queue.cancel_current()

    @on(Button.Pressed, "#remove")
    def _remove(self, event) -> None:
        if not self._from_main(event):
            return
        job = self._selected_job()
        if job is None or not self.queue.remove(job.id):
            return
        table = self.query_one("#jobs", DataTable)
        table.remove_row(str(job.id))
        self.selected = None
        self.query_one("#log", RichLog).clear()
        if table.row_count:  # the highlight event picks the neighbouring row
            table.move_cursor(row=min(table.cursor_row, table.row_count - 1))
        self._update_controls()


def main(input_path: str | None = None, media: str | None = None) -> int:
    HowlApp(input_path, media).run()
    return 0
