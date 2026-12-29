"""How Howl looks: the theme, one stylesheet for every screen, and the drawn widgets (title plate, waveform, big number).

Change a colour in draw.py and it changes everywhere. Rules of the style: one loud colour (violet: running, chosen),
pink only when something failed, everything else bone or grey; square corners; and anything that moves shows something
real. Screens keep their own CSS for layout only.
"""
from __future__ import annotations

from rich.text import Text
from textual.theme import Theme
from textual.widget import Widget
from textual.widgets import Static

from .draw import (AMBER, ASH, BONE, DIM, HOT, HOT_DIM, INK, LINE, PAPER, SMOKE, VOICE, VOICE_DARK, VOICE_DIM, Grid,
                   has_braille, huge_word, small_word, wave, word_width)
from .progress import STEPS
from .waveform import buckets

THEME = Theme(
    name="howl", dark=True, primary=VOICE, secondary=BONE, accent=VOICE, foreground=BONE, background=INK, surface=INK,
    panel=SMOKE, success=VOICE, warning=AMBER, error=HOT,
    variables={
        "border": VOICE, "border-blurred": LINE, "text-muted": ASH, "text-disabled": DIM,
        "block-cursor-foreground": INK, "block-cursor-background": VOICE, "block-cursor-text-style": "bold",
        "block-cursor-blurred-foreground": BONE, "block-cursor-blurred-background": VOICE_DARK,
        "block-cursor-blurred-text-style": "none", "block-hover-background": SMOKE,
        "input-cursor-background": VOICE, "input-cursor-foreground": INK, "input-selection-background": VOICE_DIM,
        "footer-key-foreground": INK, "footer-key-background": BONE, "footer-description-foreground": PAPER,
        "footer-background": SMOKE, "footer-item-background": SMOKE, "footer-description-background": SMOKE,
        "scrollbar": LINE, "scrollbar-hover": DIM, "scrollbar-active": VOICE, "scrollbar-background": INK,
        "scrollbar-background-hover": INK, "scrollbar-background-active": INK, "scrollbar-corner-color": INK,
    })

SHORT, TINY = 28, 20        # fewer rows than this: smaller title and pictures; then none

CSS = f"""
* {{ scrollbar-size: 1 1; }}
Screen {{ background: {INK}; color: {BONE}; }}
Plate {{ height: 5; }}
.short Plate {{ height: 1; }}
Plate.-quiet {{ height: 2; }}

Input, Select > SelectCurrent {{ border: none; height: 1; padding: 0 1; background: {SMOKE}; }}
Input {{ border-left: outer {DIM}; }}
Input:focus {{ border: none; border-left: outer {VOICE}; background: {VOICE_DARK}; background-tint: transparent; }}
Input > .input--placeholder, Input > .input--suggestion {{ color: {ASH}; }}
Input:disabled {{ opacity: 60%; }}
Select {{ height: 1; }}
Select > SelectCurrent {{ border-left: outer {DIM}; }}
Select:focus > SelectCurrent, Select.-expanded > SelectCurrent {{ border: none; border-left: outer {VOICE}; background: {VOICE_DARK}; background-tint: transparent; }}
Select > SelectOverlay, Select > SelectOverlay:focus {{ border: none; border-left: outer {VOICE}; background: {SMOKE}; background-tint: transparent; }}
Input.-titled, Input.-titled:focus, Select.-titled {{
    height: 2; border-top: wide {INK}; border-title-color: {ASH}; border-title-background: {INK}; border-title-style: none;
}}
Input.-titled:focus, Select.-titled:focus-within, Select.-titled:focus {{ border-title-color: {VOICE}; }}
/* the bar belongs to the outer box here, so that captions line up over text boxes and drop-downs alike */
Select.-titled {{ border-left: outer {DIM}; background: {SMOKE}; }}
Select.-titled:focus, Select.-titled.-expanded {{ border-left: outer {VOICE}; background: {VOICE_DARK}; }}
Select.-titled > SelectCurrent, Select.-titled:focus > SelectCurrent, Select.-titled.-expanded > SelectCurrent {{ border: none; }}

Button, Button.-primary, Button.-error, Button:hover, Button.-active {{
    height: 1; min-width: 5; border: none; padding: 0 1; line-pad: 1; background: {BONE}; color: {INK}; text-style: bold; tint: transparent;
}}
Button.-primary {{ background: {VOICE}; }}
Button:focus, Button:focus:hover {{ border: none; background: {VOICE}; color: {INK}; text-style: bold underline; background-tint: transparent; }}
Button.-primary:focus {{ background: #d2cbff; }}
Button:hover {{ background: #ffffff; }}
Button:disabled {{ background: {SMOKE}; color: {DIM}; opacity: 100%; text-opacity: 100%; }}

Checkbox, Checkbox:focus {{ border: none; height: 1; padding: 0; background: transparent; background-tint: transparent; }}
Checkbox > .toggle--button {{ color: {SMOKE}; background: {SMOKE}; }}
Checkbox.-on > .toggle--button {{ color: {INK}; background: {VOICE}; text-style: bold; }}
Checkbox:focus > .toggle--label {{ color: {INK}; background: {VOICE}; }}

DataTable {{ background: {INK}; }}
DataTable > .datatable--header {{ background: {INK}; color: {ASH}; text-style: none; }}
DataTable > .datatable--header-hover {{ background: {SMOKE}; color: {BONE}; }}
DataTable > .datatable--even-row {{ background: {INK}; }}
DataTable > .datatable--odd-row {{ background: #121211; }}
DataTable > .datatable--cursor, DataTable:focus > .datatable--cursor {{ background: {VOICE_DARK}; color: {BONE}; text-style: bold; }}
DataTable:focus > .datatable--cursor {{ background: {VOICE_DIM}; }}
DataTable:focus {{ background-tint: transparent; }}

OptionList, OptionList:focus {{ border: none; background: transparent; background-tint: transparent; padding: 0; }}
OptionList:focus > .option-list--option-highlighted {{ background: {VOICE}; color: {INK}; text-style: bold; }}
RichLog, RichLog:focus {{ background: {INK}; color: {ASH}; background-tint: transparent; }}
.boxed {{ border: none; border-top: solid {LINE}; border-title-color: {ASH}; border-title-background: {INK}; border-title-style: none; }}
.boxed:focus {{ border: none; border-top: solid {LINE}; border-title-color: {VOICE}; }}
WrapFooter {{ background: {SMOKE}; }}
FooterKey .footer-key--description {{ padding: 0 1; }}
MenuScreen WrapFooter {{ background: {INK}; }}

ProgressScreen.-failed #readout {{ height: 5; }}

/* short terminals (these are here because a screen's own CSS cannot see the classes on the app) */
.short QueueScreen #wave {{ height: 2; margin: 0 2; }}
.short QueueScreen #row1 {{ margin-bottom: 0; }}
.short QueueScreen #jobs {{ margin: 0 1; }}
.short MenuScreen #logo {{ height: 7; margin: 1 2 0 2; }}
.tiny MenuScreen #logo {{ height: 1; margin: 0 2; }}
.short MenuScreen #hint {{ margin: 0 2; }}
.short SettingsScreen #settings {{ margin: 0; }}
.short ProgressScreen Plate {{ height: 5; }}
.tiny ProgressScreen Plate {{ height: 1; }}
.short ProgressScreen #steps {{ margin-top: 0; }}
.short ProgressScreen #wave {{ height: 3; }}
.short ProgressScreen #readout {{ height: 5; }}
.tiny ProgressScreen #readout, .tiny ProgressScreen #wave {{ display: none; }}
.short ExportScreen #row1, .short ExportScreen #row2, .short ExportScreen #row3 {{ margin: 0 1; }}
.short TranscribeScreen .row {{ margin-bottom: 0; }}

InputModal, ChoiceModal {{ background: {INK} 70%; }}
.pop-up {{ border: none; border-top: outer {VOICE}; background: #161615; padding: 1 2; }}
.pop-up > .question {{ width: 100%; text-style: bold; }}
.pop-up #hint {{ color: {ASH}; margin-top: 1; }}
Toast {{ background: {SMOKE}; border-left: outer {VOICE}; }}
Toast.-warning {{ border-left: outer {AMBER}; }}
Toast.-error {{ border-left: outer {HOT}; }}
"""


def caption(widget: Widget, title: str) -> None:
    """Put a small caption on the row above a text box or a drop-down."""
    widget.add_class("-titled")
    widget.border_title = title


def tag(word: str, colour: str | None) -> Text:
    """A solid block with a word in it; no colour for something that is only waiting."""
    return Text(f" {word} ", style=f"bold {INK} on {colour}" if colour else f"{ASH} on #26261f")


class Plate(Static):
    """The title of a screen: one big word on bone, with the screen's subtitle on the right. One row on a short terminal."""

    def __init__(self, word: str, *, quiet: bool = False):
        super().__init__(classes="-quiet" if quiet else "")
        self.word, self.quiet, self.colour = word, quiet, BONE

    def on_mount(self) -> None:
        self.watch(self.screen, "sub_title", lambda _: self.refresh())

    def show(self, word: str, colour: str = BONE) -> None:
        if (word, colour) != (self.word, self.colour):
            self.word, self.colour = word, colour
            self.refresh()

    def render(self) -> Text:
        w, h, sub = self.size.width, self.size.height, self.screen.sub_title or ""
        if w < 1 or h < 1:
            return Text("")
        if self.quiet:                                  # for reading: a line of text and a thin rule
            g = Grid(w, h)
            g.put(1, 0, "HOWL", f"bold {VOICE}")
            g.put(7, 0, sub[:w - 8], f"bold {BONE}")
            g.put(1, 1, "─" * (w - 2), LINE)
            return g.text()
        on = f"on {self.colour}"
        g = Grid(w, h)
        if h < 4:
            g.put(0, 0, " " * w, on)
            x = g.put(2, 0, self.word, f"bold {INK} {on}")
            g.right(w - 2, 0, sub.upper()[:max(0, w - x - 4)], f"{INK} {on}")
            return g.text()
        g.put(0, 0, "▄" * w, self.colour)
        for y in (1, 2, 3):
            g.put(0, y, " " * w, on)
        x = 4 + small_word(g, 2, 1, self.word, f"{INK} {on}")
        room = w - x - 2
        if room > len(sub) + 18 and has_braille():
            for y in (1, 2, 3):
                g.put(w - 16, y, "⠡" * 14, f"{INK} {on}")
            g.right(w - 18, 2, sub.upper(), f"bold {INK} {on}")
        else:
            g.right(w - 2, 2, sub.upper()[:max(0, room)], f"bold {INK} {on}")
        return g.text()


class Moving(Static):
    """A drawing that moves in short bursts. The timer only runs during a burst, so an idle screen costs nothing."""

    FRAME = 0.1
    _timer = None

    def burst(self) -> None:
        if self._timer is None and self.is_mounted:
            self._timer = self.set_interval(self.FRAME, self._frame)

    def _frame(self) -> None:
        if not self.step():
            self._timer.stop()
            self._timer = None
        self.refresh()

    def step(self) -> bool:
        """Move one frame on. False when it has arrived."""
        return False

    @property
    def still(self) -> bool:
        return self.app.animation_level == "none" or not self.screen.is_current


class Wave(Moving):
    """The recording as a waveform. The marker sweeps forward each time the transcription reports that it has heard more."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.levels: list[int] = []
        self.at: float | None = None        # where the marker belongs; None: no marker
        self.shown = 0.0
        self.colours = (VOICE, VOICE_DIM)
        self._heights: tuple = (None, 0, [])

    def show(self, job, levels: list[int]) -> None:
        """Draw what `job` has got to (None: nothing is running, a plain ruler)."""
        old, status = self.at, job.status if job else ""
        self.levels = levels
        part = job.progress.fraction if job else 0.0
        voices = bool(job) and job.progress.step > 1
        if status == "failed":
            self.at, self.colours = None if voices else part, (HOT_DIM, "#3d0b1a")
        elif status == "done":
            self.at, self.colours = None, (VOICE, VOICE_DIM)
        elif status == "running" and not voices:
            self.at, self.colours = part, (VOICE, VOICE_DIM)
        else:                                                   # waiting, cancelled, or all heard and on to the voices
            self.at, self.colours = None, ("#44433f", "#44433f")
        if self.at is None or old is None or self.at < self.shown or self.still:
            self.shown = self.at or 0.0
        elif self.at > self.shown:
            self.burst()
        self.refresh()

    def step(self) -> bool:
        if self.at is None or self.still:
            self.shown = self.at or 0.0
            return False
        self.shown = min(self.at, self.shown + max(0.004, (self.at - self.shown) / 3))
        return self.shown < self.at

    def heights(self, width: int) -> list[float]:
        if self._heights[:2] != (id(self.levels), width):
            self._heights = (id(self.levels), width, buckets(self.levels, width))
        return self._heights[2]

    def draw(self, g: Grid, x: int, y: int, width: int, rows: int) -> None:
        wave(g, x, y, width, rows, self.heights(width), None if self.at is None else self.shown, *self.colours,
             braille=has_braille())

    def render(self) -> Text:
        w, h = self.size.width, self.size.height
        if w < 4 or h < 1:
            return Text("")
        g = Grid(w, h)
        self.draw(g, 0, 0, w, h)
        return g.text()


class Steps(Static):
    """The seven steps of a transcription: finished ones bone, the current one solid, the rest dark."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.now, self.colour = -1, VOICE

    def show(self, now: int, colour: str = VOICE) -> None:
        if (now, colour) != (self.now, self.colour):
            self.now, self.colour = now, colour
            self.refresh()

    def render(self) -> Text:
        w = self.size.width
        names = [f"{i + 1} {s.upper()}" for i, s in enumerate(STEPS)]
        spare = w - sum(map(len, names)) - len(names) + 1
        if spare < 0:
            names = [str(i + 1) for i in range(len(STEPS))]
            spare = max(0, w - sum(map(len, names)) - len(names) + 1)
        g, x = Grid(max(1, w), 1), 0
        for i, name in enumerate(names):
            size = len(name) + min(8, spare // len(names))
            style = f"{INK} on #a9a79f" if i < self.now else f"bold {INK} on {self.colour}" if i == self.now else f"{DIM} on {SMOKE}"
            x = g.put(x, 0, name.center(size), style) + 1
        return g.text()


class Readout(Moving):
    """One huge word or number, with a short list of facts beside it."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.word, self.colour, self.facts = "", VOICE, []
        self.shown = 1.0

    def show(self, word: str, colour: str, facts: list[tuple[str, str]], *, arrive: bool = False) -> None:
        """`arrive`: the word breaks in from the left instead of just being there."""
        self.word, self.colour, self.facts = word, colour, facts
        if arrive and not self.still:
            self.shown = 0.0
            self.burst()
        self.refresh()

    def step(self) -> bool:
        self.shown = 1.0 if self.still else min(1.0, self.shown + 0.15)
        return self.shown < 1

    def render(self) -> Text:
        w, h = self.size.width, self.size.height
        if w < 1 or h < 1:
            return Text("")
        g = Grid(w, h)
        size = next((s for s in (2, 1) if 5 * s <= h and word_width(self.word) * 2 * s + 26 <= w), 0)
        if size:
            x = huge_word(g, 0, 0, self.word, self.colour, size, self.shown) + 5
        else:
            x = small_word(g, 0, 0, self.word, self.colour) + 4 if h >= 3 else g.put(0, 0, self.word, f"bold {self.colour}") + 3
        x = max(x, w - 60)
        gap = 2 if h >= 2 * len(self.facts) - 1 else 1
        for i, (name, value) in enumerate(self.facts):
            if gap == 2 and i:
                g.put(x, i * 2 - 1, "─" * (w - x), LINE)
            g.put(x, i * gap, name.upper(), ASH)
            g.right(w, i * gap, value, f"bold {BONE}")
        return g.text()
