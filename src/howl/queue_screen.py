"""The transcription queue screen: add recordings (typed, browsed, or a whole folder), watch jobs, open results.

Jobs live on the app (`app.queue`), not on this screen, so they keep running while you're in other screens and
this screen just shows whatever is there when you come back. It registers itself with the app to be told when a
job changes.
"""
from __future__ import annotations

from pathlib import Path

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Button, DataTable, Input, Label, RichLog, Select

from .footer import WrapFooter
from .look import Plate, Wave, caption, tag
from .batch import BatchItem, BatchScreen
from .browser import BrowserScreen
from .jobqueue import DONE, FAILED, MEDIA_EXTENSIONS, QUEUED, RUNNING, Job, media_files
from .uiutil import EXPORT_STYLE, MODELS, STATUS_STYLE, PathSuggester, default_model, fmt_elapsed


class QueueScreen(Screen):
    BINDINGS = [Binding("escape", "back", "Menu")]
    CSS = """
    #top { height: auto; padding: 0 1; }
    #wave { height: 3; margin: 0 2 1 2; }
    #row1, #row2, #buttons { height: auto; }
    #row1 { margin-bottom: 1; }
    #row1 > Input { width: 1fr; }
    #row1 > Button { width: 5; min-width: 5; margin: 1 2 0 1; }
    #row2 > * { width: 1fr; }
    #row2 > * { margin-right: 2; }
    #row2 > Button { width: auto; min-width: 20; margin-top: 1; }
    #error { color: $warning; height: auto; padding: 0 2; }
    #jobs { height: 7; margin: 1 1 0 1; }
    #log { height: 1fr; margin: 0 1; }
    #buttons { margin: 0 1; }
    #buttons Button { margin-right: 2; }
    """

    def __init__(self, prefill: str | None = None):
        super().__init__()
        self._prefill = prefill or ""
        self.selected: int | None = None   # id of the job whose log is shown

    @property
    def queue(self):
        return self.app.queue

    # ---- layout --------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Plate("QUEUE")
        yield Wave(id="wave")
        with Vertical(id="top"):
            with Horizontal(id="row1"):
                yield Input(value=self._prefill, placeholder="~/recordings/meeting.mp4 (or a folder of recordings)",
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
        yield DataTable(id="jobs", cursor_foreground_priority="renderable", cursor_type="row", zebra_stripes=True)
        yield RichLog(id="log", classes="boxed", wrap=True, markup=False, highlight=False)
        with Horizontal(id="buttons"):
            yield Button("Cancel current", variant="error", id="cancel", disabled=True)
            yield Button("View result", variant="primary", id="view", disabled=True)
            yield Button("Remove", id="remove", disabled=True)
            yield Button("Open result…", id="open-result", tooltip="Open a finished transcript (.json)")
        yield WrapFooter()

    def on_mount(self) -> None:
        for wid, title in (("input", "File or folder"), ("output", "Output folder"), ("model", "Whisper model"),
                           ("language", "Language")):
            caption(self.query_one(f"#{wid}"), title)
        self.query_one("#log").border_title = "Log"
        table = self.query_one("#jobs", DataTable)
        for key, label in (("status", "Status"), ("n", "#"), ("file", "File"), ("model", "Model"), ("export", "Export"),
                           ("time", "Time")):
            table.add_column(label, key=key)
        for job in self.queue.jobs:              # whatever is already queued or finished while we were elsewhere
            self._add_row(job)
        self.app.listeners.append(self)
        self.query_one("#input", Input).focus()
        self.set_interval(1.0, self._tick)
        self.sub_title = "transcription queue"
        self._update_controls()

    def on_unmount(self) -> None:
        if self in self.app.listeners:
            self.app.listeners.remove(self)

    def action_back(self) -> None:
        self.app.pop_screen()

    # ---- adding jobs ---------------------------------------------------------------

    @on(Button.Pressed, "#add")
    @on(Input.Submitted, "#input, #output, #language")
    def _add(self) -> None:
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
    def _browse_in(self) -> None:
        self.app.push_screen(BrowserScreen(self._browse_start("#input"), "files", MEDIA_EXTENSIONS, "Choose recordings"),
                             self._picked_inputs)

    @on(Button.Pressed, "#browse-out")
    def _browse_out(self) -> None:
        self.app.push_screen(BrowserScreen(self._browse_start("#output"), "dir", None, "Choose an output folder"),
                             self._picked_output)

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
        self.app.push_screen(BatchScreen(files, out_dir, self.app.profile_names()), self._batch_done)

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

    # ---- the queue tells us about changes --------------------------------------------

    @staticmethod
    def _status_cell(job: Job) -> Text:
        return tag(job.status.upper(), STATUS_STYLE[job.status])

    @staticmethod
    def _export_cell(job: Job) -> Text:
        if not job.profile:
            return Text("")
        label = {"": f"→ {job.profile}", "running": "exporting…", "done": "exported", "failed": "export failed"}[job.export]
        return Text(label, style=EXPORT_STYLE[job.export])

    def _add_row(self, job: Job) -> None:
        table = self.query_one("#jobs", DataTable)
        table.add_row(self._status_cell(job), str(job.id), job.src.name, job.model, self._export_cell(job),
                      fmt_elapsed(job.elapsed) if job.started else "", key=str(job.id))
        if self.selected is None:
            self.selected = job.id

    def job_changed(self, job: Job) -> None:
        try:
            table = self.query_one("#jobs", DataTable)
        except NoMatches:  # the app is shutting down and the queue is cleaning up behind it
            return
        key = str(job.id)
        if key not in table.rows:
            self._add_row(job)
        else:
            table.update_cell(key, "status", self._status_cell(job))
            table.update_cell(key, "export", self._export_cell(job))
            table.update_cell(key, "time", fmt_elapsed(job.elapsed) if job.started else "")
        self._update_controls()

    def job_log(self, job: Job, line: str) -> None:
        if job is self.queue.current:
            self._show_wave()
        if job.id == self.selected:
            try:
                self.query_one("#log", RichLog).write(line)
            except NoMatches:
                pass

    def job_wave(self, job: Job) -> None:
        if job is self.queue.current and self.is_mounted:
            self._show_wave()

    def _tick(self) -> None:
        job = self.queue.current
        if job and job.started:
            try:
                self.query_one("#jobs", DataTable).update_cell(str(job.id), "time", fmt_elapsed(job.elapsed))
            except NoMatches:
                pass

    def _show_wave(self) -> None:
        job = self.queue.current
        self.query_one(Wave).show(job, self.app.waves.get(job.id, []) if job else [])

    def on_screen_resume(self) -> None:
        self._update_controls()

    def _update_controls(self) -> None:
        jobs = self.queue.jobs
        counts = {s: sum(j.status == s for j in jobs) for s in (RUNNING, QUEUED, DONE, FAILED)}
        parts = [f"{n} {s}" for s, n in counts.items() if n]
        self.sub_title = "queue: " + ", ".join(parts) if parts else "transcription queue"
        left = counts[RUNNING] + counts[QUEUED]
        self.query_one(Plate).show(f"QUEUE {left:02d} LEFT" if left else "QUEUE")
        self._show_wave()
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
    def _view(self) -> None:
        job = self._selected_job()
        if job and job.status == DONE and job.result:
            self.app.open_result(job.result)

    @on(Button.Pressed, "#open-result")
    def _open_result_button(self) -> None:
        """Browse for a transcript made earlier and open it in the viewer."""
        done = [j for j in self.queue.jobs if j.result]
        start = done[-1].result.parent if done else self._browse_start("#output")
        self.app.push_screen(BrowserScreen(start, "files", frozenset({".json"}), "Open a transcript (.json)"),
                             self._picked_result)

    def _picked_result(self, picked: list[Path] | None) -> None:
        if not picked:
            return
        if picked[0].is_dir():
            self.notify("Choose a transcript file (.json), not a folder.", severity="warning")
            return
        self.app.open_result(picked[0])

    @on(Button.Pressed, "#cancel")
    def _cancel(self) -> None:
        self.queue.cancel_current()

    @on(Button.Pressed, "#remove")
    def _remove(self) -> None:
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
