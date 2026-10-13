"""Play clips of the original recording through ffplay (ships with ffmpeg).

A Player plays a list of (start, duration) clips back to back on a background thread.
Each clip is first cut to a small temp WAV with ffmpeg (~0.1 s); ffplay opening a long video
directly costs several seconds per clip. If extraction fails, it falls back to seeking in place.
Starting a new play stops the previous one. `on_change(bool)` is called from the worker
thread when playback starts (True) or ends/stops (False); UI code must hop threads itself.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable


class Player:
    def __init__(self, binary: str = "ffplay", on_change: Callable[[bool], None] | None = None,
                 extractor: str = "ffmpeg"):
        self.binary = binary
        self.extractor = extractor
        self.on_change = on_change or (lambda playing: None)
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._gen = 0  # bumped on every play/stop so a stale thread can't report as current

    @property
    def available(self) -> bool:
        return shutil.which(self.binary) is not None

    @property
    def playing(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def play(self, media: Path, clips: list[tuple[float, float]]) -> None:
        self.stop()
        with self._lock:
            self._gen += 1
            gen = self._gen
        self._thread = threading.Thread(target=self._run, args=(gen, Path(media), list(clips)), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._gen += 1  # invalidates the running thread
            proc = self._proc
        if proc and proc.poll() is None:
            proc.terminate()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)

    def _current(self, gen: int) -> bool:
        with self._lock:
            return gen == self._gen

    def _extract(self, media: Path, start: float, dur: float, tmp: str) -> str | None:
        """Cut one clip to a WAV in `tmp`. Returns its path, or None if that didn't work."""
        out = str(Path(tmp) / "clip.wav")
        try:
            done = subprocess.run(
                [self.extractor, "-nostdin", "-v", "error", "-y", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}",
                 "-i", str(media), "-vn", out],
                stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return out if done.returncode == 0 and Path(out).is_file() else None

    def _run(self, gen: int, media: Path, clips: list[tuple[float, float]]) -> None:
        self.on_change(True)
        try:
            for start, dur in clips:
                if not self._current(gen):
                    break
                with tempfile.TemporaryDirectory(prefix="howl-play-") as tmp:
                    clip = self._extract(media, start, dur, tmp)
                    if clip:
                        cmd = [self.binary, "-nodisp", "-autoexit", "-loglevel", "quiet", clip]
                    else:  # slower, but works without ffmpeg
                        cmd = [self.binary, "-nodisp", "-autoexit", "-loglevel", "quiet", "-vn",
                               "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", str(media)]
                    try:
                        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    except OSError:
                        break  # binary vanished or not executable: just end playback
                    with self._lock:
                        if gen != self._gen:  # stopped between the check and the spawn
                            proc.terminate()
                            break
                        self._proc = proc
                    proc.wait()
        finally:
            if self._current(gen):
                self.on_change(False)
