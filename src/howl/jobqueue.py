"""A sequential job queue that runs `howl transcribe` as subprocesses. No UI code.

Transcription is CPU-bound and uses every core, so jobs run one at a time. Each job is a subprocess,
which keeps the heavy ML libraries out of the UI process and makes Cancel a simple terminate.
"""
from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

from .progress import Progress

MEDIA_EXTENSIONS = frozenset({".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".m4a", ".mp3", ".wav", ".flac", ".ogg", ".opus", ".aac"})
DEFAULT_FORMATS = "md,srt"
_WROTE = re.compile(r"wrote (.+\.json) ")  # the CLI's final line names the result file

QUEUED, RUNNING, DONE, FAILED, CANCELLED = "queued", "running", "done", "failed", "cancelled"


@dataclass
class Job:
    id: int
    src: Path
    out_dir: Path | None
    model: str
    language: str | None
    status: str = QUEUED
    result: Path | None = None
    code: int | None = None
    log: list[str] = field(default_factory=list)
    started: float | None = None
    finished: float | None = None
    profile: str | None = None        # export profile to apply automatically when the transcription finishes
    title: str | None = None          # meeting name for that export
    export: str = ""                  # "" (none requested) | running | done | failed
    formats: str = DEFAULT_FORMATS    # which readable files to write besides the .json, e.g. "md,srt" ("" = just the json)
    min_speakers: int | None = None
    max_speakers: int | None = None
    progress: Progress = field(default_factory=Progress)      # how far it has got, from its log lines

    @property
    def elapsed(self) -> float:
        if self.started is None:
            return 0.0
        return (self.finished or time.monotonic()) - self.started


def media_files(folder: Path) -> list[Path]:
    """Audio/video files directly inside `folder`, sorted by name."""
    return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXTENSIONS),
                  key=lambda p: p.name.lower())


class JobQueue:
    def __init__(self, command: Callable[[Job], list[str]],
                 on_change: Callable[[Job], None] | None = None, on_log: Callable[[Job, str], None] | None = None,
                 after: Callable[[Job], Awaitable[None]] | None = None):
        self.command = command
        self.after = after   # awaited after each job that finished successfully (e.g. to export it)
        self.on_change = on_change or (lambda job: None)
        self.on_log = on_log or (lambda job, line: None)
        self.jobs: list[Job] = []
        self._next_id = 1
        self._task: asyncio.Task | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self.current: Job | None = None

    # ---- the list ------------------------------------------------------------------

    def add(self, src: Path, out_dir: Path | None, model: str, language: str | None,
            profile: str | None = None, title: str | None = None, formats: str = DEFAULT_FORMATS,
            min_speakers: int | None = None, max_speakers: int | None = None) -> Job:
        job = Job(self._next_id, Path(src), out_dir, model, language, profile=profile, title=title, formats=formats,
                  min_speakers=min_speakers, max_speakers=max_speakers)
        self._next_id += 1
        self.jobs.append(job)
        self.on_change(job)
        return job

    def get(self, job_id: int) -> Job | None:
        return next((j for j in self.jobs if j.id == job_id), None)

    def remove(self, job_id: int) -> bool:
        """Drop a job from the list. The running job can't be removed (cancel it first)."""
        job = self.get(job_id)
        if job is None or job.status == RUNNING:
            return False
        self.jobs.remove(job)
        return True

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    # ---- running -------------------------------------------------------------------

    def start(self) -> None:
        """Make sure the queue is being worked through (safe to call any time, from the event loop)."""
        if not self.running:
            self._task = asyncio.create_task(self._run())

    def cancel_current(self) -> bool:
        if self.current and self._proc and self._proc.returncode is None:
            self.current.status = CANCELLED      # set first: the exit code that follows must not read as a failure
            self._proc.terminate()
            return True
        return False

    def stop(self) -> None:
        """Quit time: stop the child process and the loop, leaving queued jobs as they are."""
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
        if self._task and not self._task.done():
            self._task.cancel()

    async def _run(self) -> None:
        while (job := next((j for j in self.jobs if j.status == QUEUED), None)) is not None:
            await self._run_job(job)

    async def _run_job(self, job: Job) -> None:
        self.current, job.status, job.started = job, RUNNING, time.monotonic()
        self.on_change(job)
        env = {**os.environ, "PYTHONWARNINGS": "ignore"}  # library deprecation noise
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *self.command(job), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env)
            assert self._proc.stdout
            async for raw in self._proc.stdout:
                line = raw.decode(errors="replace").rstrip()
                if line:
                    job.log.append(line)
                    job.progress.feed(line)
                    self.on_log(job, line)
                    if m := _WROTE.match(line):
                        job.result = Path(m.group(1))
            job.code = await self._proc.wait()
            if job.status != CANCELLED:
                job.status = DONE if job.code == 0 else FAILED
        except OSError as e:                       # couldn't even start the process
            job.log.append(f"could not start: {e}")
            job.status = FAILED
        finally:
            job.finished, self.current, self._proc = time.monotonic(), None, None
            self.on_change(job)
        if job.status == DONE and self.after is not None:
            try:
                await self.after(job)
            except Exception as e:  # noqa: BLE001  (a failing follow-up must never stop the queue)
                job.log.append(f"follow-up failed: {type(e).__name__}: {e}")
