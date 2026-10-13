"""Decode any audio/video file to 16 kHz mono WAV via ffmpeg."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def decoded_wav(src: Path):
    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg not found. Install it: sudo apt install ffmpeg")
    with tempfile.TemporaryDirectory(prefix="howl-") as tmp:
        wav = Path(tmp) / "audio.wav"
        proc = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", str(src),
             "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise SystemExit(f"ffmpeg failed on {src}:\n{proc.stderr.strip()}")
        yield wav
