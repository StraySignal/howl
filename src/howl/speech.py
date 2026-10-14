"""Find the speech in a recording and transcribe it chunk by chunk.

Long recordings are mostly not speech: waiting for people to join, pauses, a muted room. Feeding that to Whisper
makes it invent text ("Thank you."), and the Apple GPU backends report nothing until they are done. So the audio is cut
into chunks of speech with the long silences dropped, each chunk is transcribed on its own, and the word times are
shifted back to where they were in the original recording. Core logic only: no UI, no models; the speech detector and
the transcriber are passed in so both are testable.
"""
from __future__ import annotations

from typing import Callable

import numpy as np

SAMPLE_RATE = 16000
GAP_S = 3.0           # a silence longer than this is dropped; shorter ones stay inside the chunk
MAX_CHUNK_S = 300.0   # a chunk never runs longer than this, so progress is reported at least every few minutes
PAD_S = 0.4           # a little air around each chunk so a word is not clipped

Progress = Callable[[str], None]
Region = tuple[float, float]


def detect_speech(audio: np.ndarray) -> list[Region]:
    """Speech regions in seconds, from the Silero detector that ships with faster-whisper (no extra install)."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    # Blips shorter than 250 ms (a cough, a click) are dropped: they are not transcribable, and Parakeet refuses clips
    # that short outright.
    stamps = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=500, min_speech_duration_ms=250, speech_pad_ms=100), sampling_rate=SAMPLE_RATE)
    return [(s["start"] / SAMPLE_RATE, s["end"] / SAMPLE_RATE) for s in stamps]


def plan_chunks(regions: list[Region], duration: float, gap: float = GAP_S, max_len: float = MAX_CHUNK_S,
                pad: float = PAD_S) -> list[Region]:
    """Group speech regions into chunks: split at silences longer than `gap` and before a chunk would pass `max_len`."""
    chunks: list[list[float]] = []
    for start, end in regions:
        if chunks and start - chunks[-1][1] <= gap and end - chunks[-1][0] <= max_len:
            chunks[-1][1] = end
        else:
            chunks.append([start, end])
    out: list[Region] = []
    for start, end in chunks:
        a, b = max(0.0, start - pad), min(duration, end + pad)
        if out and a < out[-1][1]:       # padding must not make neighbours overlap
            a = out[-1][1]
        if b > a:
            out.append((a, b))
    return out


def transcribe_chunks(audio: np.ndarray, transcribe: Callable[[np.ndarray, "str | None"], "tuple[list[dict], str | None]"],
                      progress: Progress, language: str | None = None, detect=detect_speech) -> tuple[list[dict], str | None]:
    """Run `transcribe(samples, language)` over the speech chunks of `audio`. Returns (words, language).

    `transcribe` returns (words, detected_language) with times relative to its own samples; they are shifted here.
    The language found in the first chunk is reused for the rest, so one odd chunk cannot flip it. If the speech
    detector fails, the whole recording is one chunk (slower to report, but never wrong).
    """
    duration = len(audio) / SAMPLE_RATE
    try:
        chunks = plan_chunks(detect(audio), duration)
    except Exception as e:  # noqa: BLE001  (a missing onnxruntime or a broken VAD model must not stop a transcription)
        progress(f"speech detection failed ({type(e).__name__}: {str(e)[:100]}); transcribing the whole recording")
        chunks = [(0.0, duration)]
    if not chunks:
        progress("no speech found")
        return [], language
    spoken = sum(b - a for a, b in chunks)
    progress(f"found {spoken / 60:.1f} min of speech in {duration / 60:.1f} min of audio ({len(chunks)} chunk(s))")
    words: list[dict] = []
    for i, (a, b) in enumerate(chunks, 1):
        got, lang = transcribe(audio[int(a * SAMPLE_RATE):int(b * SAMPLE_RATE)], language)
        language = language or lang
        words += [{**w, "start": w["start"] + a, "end": w["end"] + a} for w in got]
        progress(f"  transcribed to {b:.0f}s / {duration:.0f}s (chunk {i} of {len(chunks)})")
    return words, language
