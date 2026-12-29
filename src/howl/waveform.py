"""The loudness of a recording over time, for drawing it. No UI code.

ffmpeg does the work in one pass of its own at the lowest priority, so it does not compete with the transcription: it
rectifies the sound and averages it down to 20 readings a second. An hour of audio is about 8 s of processor time and 144 KB.
Nothing is written to disk, and a recording that can't be read just has no picture.
"""
from __future__ import annotations

import array
import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path

RATE = 20       # readings a second


def command(src: Path) -> list[str]:
    cmd = ["ffmpeg", "-nostdin", "-v", "quiet", "-threads", "1", "-i", str(src), "-vn", "-ac", "1",
           "-af", f"aresample=8000,aeval=abs(val(0)),aresample={RATE}", "-c:a", "pcm_s16le", "-f", "s16le", "-"]
    return ["nice", "-n", "19", *cmd] if os.name == "posix" and shutil.which("nice") else cmd


def decode(raw: bytes) -> list[int]:
    levels = array.array("h")
    levels.frombytes(raw[:len(raw) // 2 * 2])
    if sys.byteorder == "big":
        levels.byteswap()
    return [max(0, v) for v in levels]


def buckets(levels: list[int], n: int) -> list[float]:
    """`n` heights from 0 to 1. Relative to the loud parts of this recording, so a quiet one is still readable."""
    if not levels or n < 1:
        return []
    peaks = []
    for i in range(n):
        a = i * len(levels) // n
        part = levels[a:max(a + 1, (i + 1) * len(levels) // n)]
        peaks.append(sum(part) / len(part) * 0.5 + max(part) * 0.5)
    loud = sorted(peaks)[int(len(peaks) * 0.95)] or max(peaks)
    return [min(1.0, p / loud) ** 0.7 if loud else 0.0 for p in peaks]


class Reader:
    """Reads one recording at a time, and can be stopped."""

    def __init__(self) -> None:
        self._proc: asyncio.subprocess.Process | None = None

    async def read(self, src: Path) -> list[int]:
        flags = {"creationflags": subprocess.IDLE_PRIORITY_CLASS} if sys.platform == "win32" else {}
        try:
            proc = self._proc = await asyncio.create_subprocess_exec(
                *command(src), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, **flags)
        except OSError:                                          # no ffmpeg
            return []
        try:
            out, _ = await proc.communicate()
        finally:
            if proc.returncode is None:
                proc.kill()
        return decode(out) if proc.returncode == 0 else []

    def stop(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.kill()
