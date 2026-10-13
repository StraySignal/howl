"""Textual front-end (harness): pick a file and an output folder, run howl, watch progress.

The TUI never imports the heavy ML stack. It launches `howl transcribe` as a subprocess and
streams its output, so the UI stays responsive and Cancel is just a process kill.
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
from pathlib import Path

from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.suggester import Suggester
from textual.widgets import Button, Footer, Header, Input, Label, RichLog, Select

from .viewer import open_result

MODELS = ["tiny", "base", "small", "medium", "distil-large-v3", "large-v3"]
DEFAULT_MODEL = "small"


def build_command(src: Path, out_dir: Path | None, model: str, language: str | None) -> list[str]:
    """The argv that runs one transcription (kept separate so it can be tested)."""
    cmd = [sys.executable, "-u", "-m", "howl.cli", "transcribe", str(src), "--model", model]
    if out_dir:
        cmd += ["--out-dir", str(out_dir)]
    if language:
        cmd += ["--language", language]
    return cmd


class PathSuggester(Suggester):
    """Tab-complete filesystem paths in an Input (right arrow accepts the suggestion)."""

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


class HowlApp(App):
    TITLE = "howl"
    SUB_TITLE = "transcribe with speaker recognition"
    CSS = """
    #form, #run { padding: 0 2; }
    #run { display: none; }
    #opts { height: auto; }
    #opts Vertical { width: 1fr; height: auto; margin-right: 2; }
    #buttons { height: auto; }
    #buttons Button { margin-right: 2; }
    #error { color: $error; height: auto; }
    #log { height: 1fr; border: round $primary; margin-top: 1; }
    #status { margin-top: 1; }
    """
    BINDINGS = [("ctrl+q", "quit", "Quit")]

    def __init__(self, input_path: str | None = None, media: str | None = None):
        super().__init__()
        self._initial = input_path
        self._media = media  # original recording for playback, if it isn't where the result says
        self._proc: asyncio.subprocess.Process | None = None
        self._result_path: Path | None = None  # set when a run reports the .json it wrote

    def compose(self) -> ComposeResult:
        yield Header()
        with VerticalScroll(id="form"):
            yield Label("Input file (audio or video)")
            yield Input(value=self._initial or "", placeholder="~/recordings/meeting.mp4",
                        id="input", suggester=PathSuggester())
            yield Label("Output folder (blank = next to the input file)")
            yield Input(placeholder="~/transcripts", id="output", suggester=PathSuggester(dirs_only=True))
            with Horizontal(id="opts"):
                with Vertical():
                    yield Label("Whisper model (bigger = slower)")
                    yield Select([(m, m) for m in MODELS], value=DEFAULT_MODEL, allow_blank=False, id="model")
                with Vertical():
                    yield Label("Language (blank = auto)")
                    yield Input(placeholder="en", id="language")
            yield Label("", id="error")
            with Horizontal(id="buttons"):
                yield Button("Start", variant="primary", id="start")
                yield Button("Quit", id="quit")
        with Vertical(id="run"):
            yield Label("", id="status")
            yield RichLog(id="log", wrap=True, markup=False, highlight=False)
            with Horizontal(id="buttons2"):
                yield Button("Cancel", variant="error", id="cancel")
                yield Button("View result", variant="primary", id="view", disabled=True)
                yield Button("Transcribe another", id="again", disabled=True)

    def on_mount(self) -> None:
        self.query_one("#input", Input).focus()
        if self._initial and self._initial.lower().endswith(".json"):
            self._open_result(Path(self._initial).expanduser())  # `howl tui result.json`

    def _open_result(self, path: Path) -> None:
        try:
            screen = open_result(path, self._media)
        except (OSError, ValueError) as e:  # missing file, bad JSON, or not a howl result
            self.notify(f"Can't open {path.name}: {e}", severity="error")
            return
        self.push_screen(screen)

    # ---- form ----------------------------------------------------------------------

    @on(Button.Pressed, "#quit")
    def _quit(self) -> None:
        self.exit()

    @on(Button.Pressed, "#start")
    @on(Input.Submitted)
    def _start(self) -> None:
        src = Path(self.query_one("#input", Input).value.strip()).expanduser()
        out_raw = self.query_one("#output", Input).value.strip()
        out_dir = Path(out_raw).expanduser() if out_raw else None
        err = self.query_one("#error", Label)
        if not src.is_file():
            err.update(f"File not found: {src}")
            return
        if out_dir and out_dir.exists() and not out_dir.is_dir():
            err.update(f"Output path is not a folder: {out_dir}")
            return
        err.update("")
        model = str(self.query_one("#model", Select).value)
        language = self.query_one("#language", Input).value.strip() or None
        self.query_one("#form").display = False
        self.query_one("#run").display = True
        self.run_transcription(src, out_dir, model, language)

    # ---- run -----------------------------------------------------------------------

    @on(Button.Pressed, "#cancel")
    def _cancel(self) -> None:
        self._stop_child()

    def _stop_child(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()

    def on_unmount(self) -> None:
        self._stop_child()  # quitting mid-run must not leave a transcription running in the background

    @on(Button.Pressed, "#view")
    def _view(self) -> None:
        if self._result_path:
            self._open_result(self._result_path)

    @on(Button.Pressed, "#again")
    def _again(self) -> None:
        self.query_one("#run").display = False
        self.query_one("#form").display = True
        self.query_one("#log", RichLog).clear()
        self.query_one("#input", Input).value = ""
        self.query_one("#input", Input).focus()

    def run_transcription(self, src: Path, out_dir: Path | None, model: str, language: str | None) -> None:
        self.run_worker(self._run(src, out_dir, model, language), exclusive=True)

    async def _run(self, src: Path, out_dir: Path | None, model: str, language: str | None) -> None:
        log = self.query_one("#log", RichLog)
        status = self.query_one("#status", Label)
        again = self.query_one("#again", Button)
        cancel = self.query_one("#cancel", Button)
        again.disabled, cancel.disabled = True, False
        view = self.query_one("#view", Button)
        view.disabled = True
        self._result_path = None
        status.update(f"Transcribing {src.name} with '{model}'...")
        env = {**os.environ, "PYTHONWARNINGS": "ignore"}  # library deprecation noise
        self._proc = await asyncio.create_subprocess_exec(
            *build_command(src, out_dir, model, language),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env,
        )
        assert self._proc.stdout
        async for raw in self._proc.stdout:
            line = raw.decode(errors="replace").rstrip()
            if line:
                log.write(line)
                m = re.match(r"wrote (.+\.json) ", line)  # the CLI's final line names the result file
                if m:
                    self._result_path = Path(m.group(1))
        code = await self._proc.wait()
        cancel.disabled, again.disabled = True, False
        if code == 0:
            status.update("Done.")
            view.disabled = self._result_path is None
        elif code < 0:
            status.update("Cancelled.")
        else:
            status.update(f"Failed (exit code {code}); see the log above.")
        (again if view.disabled else view).focus()


def main(input_path: str | None = None, media: str | None = None) -> int:
    HowlApp(input_path, media).run()
    return 0
