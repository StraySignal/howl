"""The main menu's title: HOWL in big letters, standing in the waveform of the recording being transcribed."""
from __future__ import annotations

from importlib import metadata

from rich.text import Text

from .draw import ASH, BONE, HOT, INK, PAPER, VOICE, Grid, huge_word, small_word
from .look import Wave
from .uiutil import fmt_clock, fmt_elapsed

WORD = "HOWL"
TAGLINE = ["TRANSCRIBE", "TELL VOICES APART", "REMEMBER THEM"]


def version() -> str:
    try:
        return metadata.version("howl")
    except metadata.PackageNotFoundError:
        return "dev"


class Masthead(Wave):
    """Big letters with the wave behind them; on a short terminal, small letters with the wave beside them."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.job, self.waiting, self.finished = None, 0, 0

    def show_queue(self, job, levels: list[int], waiting: int, finished: int) -> None:
        self.job, self.waiting, self.finished = job, waiting, finished
        self.show(job, levels)

    def status(self) -> tuple[str, str]:
        """The word in the block, and its colour."""
        from .jobqueue import DONE, FAILED, RUNNING
        if self.job is None:
            return "READY", BONE
        if self.job.status == RUNNING:
            return ("LISTENING" if self.job.progress.step < 2 else "TELLING VOICES APART"), VOICE
        return {DONE: ("FINISHED", BONE), FAILED: ("FAILED", HOT)}.get(self.job.status, ("STOPPED", ASH))

    def position(self) -> str:
        p = self.job.progress
        if self.job.status == "done":
            return f"done in {fmt_elapsed(self.job.elapsed)}"
        if p.step > 1:
            return "all heard" + (f", {p.percent}%" if p.percent is not None else "")
        return f"{fmt_clock(p.heard)} of {fmt_clock(p.length)}" if p.length else "getting ready"

    def render(self) -> Text:
        w, h = self.size.width, self.size.height
        if w < 20 or h < 1:
            return Text("")
        g, (word, colour) = Grid(w, h), self.status()
        block = f"bold {INK} on {colour}"
        if h < 5:
            x = g.put(0, 0, WORD, f"bold {BONE}") + 2
            g.put(x, 0, f" {word} ", block)
            return g.text()
        if h >= 12 and w >= 92:
            self.draw(g, 0, 8, w, 4)
            x = huge_word(g, 0, 0, WORD, BONE, 2) + 4
            g.put(x, 0, f" {word} "[:w - x], block)
            if self.job is None:
                for i, line in enumerate(TAGLINE):
                    g.put(x, 2 + i, line, PAPER)
                g.put(x, 6, f"v{version()}", ASH)
                return g.text()
            name, room = self.job.src.name, w - x
            g.put(x, 2, name if len(name) <= room else name[:room - 1] + "…", f"bold {BONE}")
            g.put(x, 3, self.position(), ASH)
            if self.waiting:
                g.put(x, 5, f"{self.waiting} WAITING", PAPER)
            if self.finished:
                g.put(x, 6, f"{self.finished} DONE", PAPER)
            return g.text()
        big = w >= 72 and h >= 6
        x = (huge_word(g, 0, 0, WORD, BONE, 1) if big else small_word(g, 0, 0, WORD, BONE)) + 4
        after = g.put(x, 0, f" {word} ", block) + 1
        self.draw(g, x, 1, w - x, 4)
        if self.job is None:
            g.put(x, 5, f"v{version()}", ASH)
        else:
            name, room = self.job.src.name, w - after
            if room > 8:
                g.put(after, 0, name if len(name) <= room else name[:room - 1] + "…", BONE)
            g.put(x, 5, self.position() + (f" / {self.waiting} waiting" if self.waiting else ""), ASH)
        return g.text()
