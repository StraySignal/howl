"""Watch one transcription: its status, a live log, and a button to open the transcript when it's done."""
from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Button, Header, RichLog, Static

from .footer import WrapFooter
from .jobqueue import CANCELLED, DONE, FAILED, QUEUED, RUNNING, Job
from .uiutil import fmt_elapsed


class ProgressScreen(Screen):
    BINDINGS = [Binding("escape", "back", "Menu")]
    CSS = """
    #body { padding: 0 2; }
    #headline { text-style: bold; height: auto; margin-top: 1; }
    #state { height: auto; margin-bottom: 1; }
    #log { height: 1fr; border: round $primary; }
    #buttons { height: auto; margin-top: 1; }
    #buttons Button { margin-right: 2; }
    """

    def __init__(self, job: Job):
        super().__init__()
        self.job = job

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="body"):
            yield Static(self.job.src.name, id="headline")
            yield Static("", id="state")
            yield RichLog(id="log", wrap=True, markup=False, highlight=False)
            with Horizontal(id="buttons"):
                yield Button("Cancel", variant="error", id="cancel")
                yield Button("Open transcript", variant="primary", id="open", disabled=True)
                yield Button("Back to menu", id="back")
        yield WrapFooter()

    def on_mount(self) -> None:
        self.query_one("#log").border_title = "Log"
        log = self.query_one("#log", RichLog)
        for line in self.job.log:               # anything already logged (we may have arrived late)
            log.write(line)
        self.app.listeners.append(self)
        self.set_interval(1.0, self.refresh_state)
        self.sub_title = "transcribing"
        self.refresh_state()

    def on_unmount(self) -> None:
        if self in self.app.listeners:
            self.app.listeners.remove(self)

    # ---- the queue tells us ----------------------------------------------------------

    def job_changed(self, job: Job) -> None:
        if job is self.job:
            self.refresh_state()

    def job_log(self, job: Job, line: str) -> None:
        if job is self.job:
            try:
                self.query_one("#log", RichLog).write(line)
            except NoMatches:
                pass

    def state_text(self) -> str:
        j, q = self.job, self.app.queue
        if j not in q.jobs and j.status == QUEUED:
            return "Cancelled before it started."
        if j.status == QUEUED:
            ahead = sum(1 for x in q.jobs if x is not j and x.status in (QUEUED, RUNNING) and x.id < j.id)
            return f"Waiting for {ahead} earlier transcription{'s' if ahead != 1 else ''} to finish..." if ahead else "Starting..."
        if j.status == RUNNING:
            return f"Transcribing...  {fmt_elapsed(j.elapsed)}"
        if j.status == DONE:
            tail = {"running": "  Exporting to your notes...", "done": "  Exported to your notes.", "failed": "  Export failed (see the log)."}.get(j.export, "")
            return f"Done in {fmt_elapsed(j.elapsed)}." + tail
        if j.status == FAILED:
            return "Failed. See the log for why."
        return "Cancelled." if j.status == CANCELLED else j.status

    def refresh_state(self) -> None:
        try:
            self.query_one("#state", Static).update(self.state_text())
            j = self.job
            self.query_one("#cancel", Button).disabled = j.status not in (QUEUED, RUNNING) or (j not in self.app.queue.jobs)
            self.query_one("#open", Button).disabled = not (j.status == DONE and j.result)
        except NoMatches:
            pass

    # ---- buttons ---------------------------------------------------------------------

    @on(Button.Pressed, "#cancel")
    def _cancel(self) -> None:
        q = self.app.queue
        if self.job.status == RUNNING:
            q.cancel_current()
        elif self.job.status == QUEUED:
            q.remove(self.job.id)
        self.refresh_state()

    @on(Button.Pressed, "#open")
    def _open(self) -> None:
        if self.job.result:
            self.app.open_result(self.job.result)

    @on(Button.Pressed, "#back")
    def action_back(self) -> None:
        self.app.pop_screen()
