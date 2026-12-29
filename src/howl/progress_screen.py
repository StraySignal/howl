"""Watch one transcription: its status, a live log, and a button to open the transcript when it's done."""
from __future__ import annotations

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Button, RichLog, Static

from .draw import ASH, BONE, HOT, VOICE
from .footer import WrapFooter
from .jobqueue import CANCELLED, DONE, FAILED, QUEUED, RUNNING, Job
from .look import Plate, Readout, Steps, Wave
from .progress import COUNT, DOING, HEAR, SPEECH, STEPS
from .uiutil import fmt_clock, fmt_elapsed


class ProgressScreen(Screen):
    BINDINGS = [Binding("escape", "back", "Menu")]
    CSS = """
    #body { padding: 0 2; }
    #line { height: 1; }
    #headline { text-style: bold; width: auto; max-width: 50%; margin-right: 3; text-wrap: nowrap; text-overflow: ellipsis; }
    #state { width: 1fr; color: $text-muted; }
    #steps { height: 1; margin-top: 1; }
    #wave { height: 6; }
    #readout { height: 10; }
    #log { height: 1fr; min-height: 3; }
    #buttons { height: auto; }
    #buttons Button { margin-right: 2; }
    """

    def __init__(self, job: Job):
        super().__init__()
        self.job = job
        self._was = job.status           # to notice the moment it finishes
        self._voices: tuple[int, int] | None = None

    def compose(self) -> ComposeResult:
        yield Plate("LISTENING")
        with Vertical(id="body"):
            with Horizontal(id="line"):
                yield Static(Text(self.job.src.name), id="headline")
                yield Static("", id="state")
            yield Steps(id="steps")
            yield Wave(id="wave")
            yield Readout(id="readout")
            yield RichLog(id="log", classes="boxed", wrap=True, markup=False, highlight=False)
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
                return
            if self.is_current:
                self.draw()

    def job_wave(self, job: Job) -> None:
        if job is self.job and self.is_current:
            self.draw()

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

    # ---- the picture -----------------------------------------------------------------

    def on_screen_resume(self) -> None:
        self.refresh_state()

    def voices(self) -> tuple[int, int] | None:
        """(named, all) speakers in the finished transcript, read once."""
        if self._voices is None and self.job.result:
            from .history_screen import summarise
            s = summarise(str(self.job.result))
            self._voices = (s.named, s.speakers) if s.readable else (0, 0)
        return self._voices if self._voices and self._voices[1] else None

    def draw(self) -> None:
        """Title, steps, waveform and the big number, from what the job has reported."""
        j, p = self.job, self.job.progress
        step, heard = f"{p.step + 1} of {len(STEPS)}", fmt_clock(p.heard) if p.step <= HEAR else fmt_clock(p.length)
        gone = j not in self.app.queue.jobs and j.status == QUEUED
        if j.status == RUNNING:
            voices = p.step >= SPEECH
            title, at = "VOICES" if voices else "LISTENING", p.step
            if p.step == HEAR:
                big, facts = fmt_clock(p.heard), [("of", fmt_clock(p.length) if p.length else "--:--"), ("heard", f"{p.fraction:.0%}")]
            else:
                big = f"{p.percent}%" if p.percent is not None else "COUNT" if p.step == COUNT else "TURNS" if p.step > COUNT + 1 else \
                    "0%" if voices else "LOAD"
                facts = [("now", DOING[p.step]), ("heard", heard)]
            facts += [("elapsed", fmt_elapsed(j.elapsed)), ("step", step), ("model", j.model)]
            ink, title_colour = VOICE, BONE
        elif j.status == DONE:
            title, title_colour, ink, big, at = "FINISHED", BONE, BONE, "DONE", len(STEPS)
            facts = [("took", fmt_elapsed(j.elapsed)), ("length", fmt_clock(p.length) if p.length else "-")]
            if (v := self.voices()):
                facts.append(("speakers named", f"{v[0]} of {v[1]}"))
            if j.profile:
                facts.append(("notes", {"done": "exported", "failed": "export failed"}.get(j.export, "exporting")))
            facts.append(("model", j.model))
        elif j.status == FAILED:
            title, title_colour, ink, big, at = "FAILED", HOT, HOT, "STOP", p.step
            facts = [("while", DOING[p.step]), ("heard", heard), ("after", fmt_elapsed(j.elapsed)), ("step", step), ("model", j.model)]
        elif j.status == QUEUED and not gone:
            title, title_colour, ink, big, at = "WAITING", BONE, ASH, "WAIT", -1
            facts = [("model", j.model)]
        else:
            title, title_colour, ink, big, at = "CANCELLED", ASH, ASH, "OFF", -1
            facts = [("after", fmt_elapsed(j.elapsed)), ("model", j.model)] if j.started else [("model", j.model)]
        jobs = self.app.queue.jobs
        self.sub_title = f"recording {jobs.index(j) + 1} of {len(jobs)}" if j in jobs else ""
        self.query_one(Plate).show(title, title_colour)
        self.query_one(Steps).show(at, HOT if j.status == FAILED else VOICE)
        self.query_one(Wave).show(j, self.app.waves.get(j.id, []))
        self.query_one(Readout).show(big, ink, facts, arrive=j.status != self._was and j.status in (DONE, FAILED))
        self._was = j.status
        self.set_class(j.status == FAILED, "-failed")       # leaves more room for the log, which says why

    def refresh_state(self) -> None:
        try:
            self.query_one("#state", Static).update(self.state_text())
            self.draw()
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
