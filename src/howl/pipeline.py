"""Transcription + diarization + merge. Pure functions, no CLI concerns, so a TUI can reuse them."""
from __future__ import annotations

import gc
import os
from pathlib import Path
from typing import Callable

import numpy as np

from .transcript import make_section, split_words

DIARIZATION_MODEL = "pyannote/speaker-diarization-3.1"

Progress = Callable[[str], None]


def transcribe_words(wav: Path, model_name: str, language: str | None, progress: Progress):
    """Run faster-whisper (CPU, int8). Returns (words, detected_language).

    Word-level timestamps let us split a segment where the speaker changes.
    """
    import soundfile
    from faster_whisper import WhisperModel

    progress(f"loading whisper model '{model_name}'")
    model = WhisperModel(model_name, device="cpu", compute_type="int8",
                         cpu_threads=os.cpu_count() or 4)
    # Pass the already-decoded 16 kHz mono samples; avoids faster-whisper's PyAV decode path,
    # which breaks against newer PyAV releases.
    audio, _ = soundfile.read(str(wav), dtype="float32")
    segments, info = model.transcribe(
        audio, language=language, word_timestamps=True,
        vad_filter=True, beam_size=5,
    )
    progress(f"transcribing (language={info.language}, duration={info.duration:.0f}s)")
    words = []
    for seg in segments:  # generator: this is where the time is spent
        for w in seg.words or []:
            words.append({"start": w.start, "end": w.end, "word": w.word})
        progress(f"  transcribed to {seg.end:.0f}s / {info.duration:.0f}s")
    del model
    gc.collect()  # free RAM before loading the diarization models
    return words, info.language


def diarize(wav: Path, min_speakers: int | None, max_speakers: int | None, progress: Progress):
    """Run pyannote. Returns (turns, embeddings) where embeddings is {label: vector}.

    Needs a Hugging Face login with the pyannote model terms accepted (see README).
    """
    import torch
    from pyannote.audio import Pipeline

    torch.set_num_threads(os.cpu_count() or 4)
    progress(f"loading diarization pipeline {DIARIZATION_MODEL}")
    pipeline = Pipeline.from_pretrained(DIARIZATION_MODEL)
    if pipeline is None:
        raise SystemExit(
            "Could not load the pyannote pipeline. Log in with `hf auth login` (or "
            "`huggingface-cli login`) and accept the terms on the model pages; see README."
        )
    progress("diarizing (this is the slow part on CPU)")
    result = pipeline(str(wav), return_embeddings=True,
                      min_speakers=min_speakers, max_speakers=max_speakers)
    diarization, emb = result
    turns = [{"start": t.start, "end": t.end, "speaker": label}
             for t, _, label in diarization.itertracks(yield_label=True)]
    embeddings = {}
    for label, vec in zip(diarization.labels(), np.asarray(emb)):
        if np.isfinite(vec).all():  # speakers with too little speech come back as NaN
            embeddings[label] = vec.tolist()
    del pipeline
    gc.collect()
    return turns, embeddings


def _speaker_at(turns, start: float, end: float) -> str | None:
    """Speaker whose turns overlap [start, end] the most; nearest turn if none overlap."""
    best, best_overlap = None, 0.0
    for t in turns:
        overlap = min(end, t["end"]) - max(start, t["start"])
        if overlap > best_overlap:
            best, best_overlap = t["speaker"], overlap
    if best is not None or not turns:
        return best
    mid = (start + end) / 2
    return min(turns, key=lambda t: min(abs(mid - t["start"]), abs(mid - t["end"])))["speaker"]


def merge(words, turns, max_gap: float = 1.5):
    """Assign words to speakers, then cut into sections: one per sentence.

    A run of words ends on a speaker change or a long pause; each run is split into
    sentences. Sections keep their sentence in `parts` so the editor can merge them later.
    """
    runs: list[tuple[str, list[dict]]] = []
    for w in words:
        spk = _speaker_at(turns, w["start"], w["end"]) or "SPEAKER_00"
        if runs and runs[-1][0] == spk and w["start"] - runs[-1][1][-1]["end"] <= max_gap:
            runs[-1][1].append(w)
        else:
            runs.append((spk, [w]))
    sections = []
    for spk, run in runs:
        for sentence in split_words(run):
            text = "".join(w["word"] for w in sentence).strip()
            part = {"start": sentence[0]["start"], "end": sentence[-1]["end"], "text": text}
            sections.append(make_section(spk, [part]))
    return sections
