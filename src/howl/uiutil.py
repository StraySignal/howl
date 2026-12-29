"""Small things the Textual screens share."""
from __future__ import annotations

import sys
from pathlib import Path

from textual.suggester import Suggester

from .draw import ASH, BONE, HOT, VOICE
from .jobqueue import CANCELLED, DEFAULT_FORMATS, DONE, FAILED, QUEUED, RUNNING

MODELS = ["tiny", "base", "small", "medium", "distil-large-v3", "large-v3-turbo", "large-v3", "parakeet-tdt-0.6b-v3"]
STATUS_STYLE = {QUEUED: None, RUNNING: VOICE, DONE: BONE, FAILED: HOT, CANCELLED: None}      # the block behind the word
EXPORT_STYLE = {"": ASH, "running": f"bold {VOICE}", "done": BONE, "failed": f"bold {HOT}"}


def default_model() -> str:
    """The model from the user's settings (howl config), else small."""
    try:
        from .config import effective
        return effective()["model"]
    except Exception:  # noqa: BLE001  (a broken config must not stop the UI from opening)
        return "small"


def build_command(src: Path, out_dir: Path | None, model: str, language: str | None, *, formats: str = DEFAULT_FORMATS,
                  min_speakers: int | None = None, max_speakers: int | None = None) -> list[str]:
    """The argv that runs one transcription (kept separate so it can be tested). Defaults add no flags."""
    cmd = [sys.executable, "-u", "-m", "howl.cli", "transcribe", str(src), "--model", model]
    if out_dir:
        cmd += ["--out-dir", str(out_dir)]
    if language:
        cmd += ["--language", language]
    if formats != DEFAULT_FORMATS:
        cmd += [f"--formats={formats}"]       # "=" form: an empty value ("just the json") would otherwise swallow the next flag
    if min_speakers:
        cmd += ["--min-speakers", str(min_speakers)]
    if max_speakers:
        cmd += ["--max-speakers", str(max_speakers)]
    return cmd


def fmt_elapsed(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def fmt_clock(seconds: float) -> str:
    """A position in a recording: 06:52, or 1:02:33 for a long one."""
    m, s = divmod(int(seconds), 60)
    return f"{m // 60}:{m % 60:02d}:{s:02d}" if m >= 60 else f"{m:02d}:{s:02d}"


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
