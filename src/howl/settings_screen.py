"""Settings & health check: the default model / device / precision, and what `howl doctor` finds.

The health check runs `howl doctor` as a subprocess and shows its output, so the TUI never imports PyTorch.
"""
from __future__ import annotations

import asyncio
import os
import sys

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, RichLog, Select, Static

from .draw import HOT
from .footer import WrapFooter
from .look import Plate, caption
from .config import COMPUTE_TYPES, DEVICES, ConfigError, effective, save_config
from .hardware import GPU_DEVICES, detect, recommend
from .uiutil import MODELS


def doctor_command(online: bool) -> list[str]:
    """The command that runs the health check (a function so tests can substitute it)."""
    return [sys.executable, "-u", "-m", "howl.cli", "doctor"] + ([] if online else ["--offline"])


class SettingsScreen(Screen):
    BINDINGS = [
        Binding("escape", "back", "Menu"),
        Binding("ctrl+s", "save", "Save settings"),
        Binding("r", "check", "Re-run checks"),
        Binding("o", "check_online", "Include online checks"),
    ]
    CSS = """
    #body { padding: 0 2; }
    #machine { height: auto; margin-top: 1; }
    #settings, #buttons { height: auto; }
    #settings > * { width: 1fr; margin-right: 2; }
    #settings { margin: 1 0; }
    #buttons Button { margin-right: 2; }
    #checks { height: 1fr; margin-top: 1; }
    #saved { height: auto; color: $success; }
    """

    def __init__(self):
        super().__init__()
        self.rec = None
        self._running: asyncio.Task | None = None

    def compose(self) -> ComposeResult:
        yield Plate("SETTINGS")
        with Vertical(id="body"):
            yield Static("", id="machine")
            try:
                cfg = effective()
            except ConfigError:
                cfg = {"model": "small", "device": "auto", "compute_type": "auto"}
            with Horizontal(id="settings"):
                yield Select([(m, m) for m in dict.fromkeys([*MODELS, cfg["model"]])], value=cfg["model"], allow_blank=False, id="model")
                yield Select([(d, d) for d in DEVICES], value=cfg["device"], allow_blank=False, id="device")
                yield Select([(c, c) for c in COMPUTE_TYPES], value=cfg["compute_type"], allow_blank=False, id="compute")
            with Horizontal(id="buttons"):
                yield Button("Save", variant="primary", id="save")
                yield Button("Use recommended", id="recommend")
                yield Button("Re-check", id="recheck")
                yield Button("Check online", id="online")
            yield Static("", id="saved")
            yield RichLog(id="checks", classes="boxed", wrap=True, markup=False, highlight=False)
        yield WrapFooter()

    def on_mount(self) -> None:
        self.sub_title = "settings & health check"
        for wid, title in (("model", "Default Whisper model"), ("device", "Run on"), ("compute", "Precision")):
            caption(self.query_one(f"#{wid}"), title)
        self.query_one("#checks").border_title = "Health check (howl doctor)"
        self.rec = recommend(detect())
        self.query_one("#machine", Static).update(Text(
            f"Recommended for this computer: {self.rec.model} on the {'GPU' if self.rec.device in GPU_DEVICES else 'CPU'} "
            f"({self.rec.compute_type}). {self.rec.expect}"))
        self.action_check()

    def action_back(self) -> None:
        self.app.pop_screen()

    # ---- settings --------------------------------------------------------------------

    @on(Button.Pressed, "#recommend")
    def _use_recommendation(self) -> None:
        if self.rec is None:
            return
        self.query_one("#model", Select).value = self.rec.model
        self.query_one("#device", Select).value = "auto"        # "auto" uses the GPU when this install can, else the CPU
        self.query_one("#compute", Select).value = self.rec.compute_type
        self.query_one("#saved", Static).update("Filled in the recommendation. Press Save to keep it.")

    @on(Button.Pressed, "#save")
    def action_save(self) -> None:
        values = {"model": str(self.query_one("#model", Select).value), "device": str(self.query_one("#device", Select).value),
                  "compute_type": str(self.query_one("#compute", Select).value)}
        try:
            save_config(values)
        except (ConfigError, OSError) as e:
            self.query_one("#saved", Static).update(Text(f"Couldn't save: {e}", style=f"bold {HOT}"))
            return
        self.query_one("#saved", Static).update(f"Saved: {values['model']}, {values['device']}, {values['compute_type']}. New transcriptions use these.")

    # ---- the health check ----------------------------------------------------------------

    def _start_check(self, online: bool) -> None:
        self.run_worker(self._run_check(online), exclusive=True, group="check")

    def action_check(self) -> None:
        self._start_check(False)

    def action_check_online(self) -> None:
        self._start_check(True)

    @on(Button.Pressed, "#recheck")
    def _recheck_pressed(self) -> None:
        self._start_check(False)

    @on(Button.Pressed, "#online")
    def _online_pressed(self) -> None:
        self._start_check(True)

    async def _run_check(self, online: bool) -> None:
        log = self.query_one("#checks", RichLog)
        log.clear()
        log.write("Checking..." + (" (including Hugging Face)" if online else ""))
        try:
            proc = await asyncio.create_subprocess_exec(
                *doctor_command(online), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                env={**os.environ, "PYTHONWARNINGS": "ignore"})
        except OSError as e:
            log.clear()
            log.write(f"Couldn't run the health check: {e}")
            return
        assert proc.stdout
        out = (await proc.stdout.read()).decode(errors="replace")
        code = await proc.wait()
        log.clear()
        for line in out.splitlines():
            log.write(line)
        if not out.strip():
            log.write(f"The health check printed nothing (exit code {code}).")
