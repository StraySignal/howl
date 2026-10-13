"""Transcription + diarization + merge. Pure functions, no CLI concerns, so a TUI can reuse them."""
from __future__ import annotations

import gc
import os
import sys
from pathlib import Path
from typing import Callable

import numpy as np

from .transcript import make_section, split_words

DIARIZATION_MODEL = "pyannote/speaker-diarization-3.1"

Progress = Callable[[str], None]


def resolve_device(requested: str) -> str:
    """"auto" -> "cuda" if this install's PyTorch can use a GPU, else "cpu". "cuda" is checked, not trusted."""
    if requested == "cpu":
        return "cpu"
    try:
        import torch
        available = torch.cuda.is_available()
    except ImportError:
        available = False
    if requested == "cuda" and not available:
        raise SystemExit("device is set to cuda, but this install of PyTorch can't see a GPU. Run `howl doctor` for details, "
                         "or use --device cpu.")
    if available:
        if sys.platform == "win32":  # CTranslate2 finds cuBLAS/cuDNN through the DLLs torch already loaded
            lib = Path(torch.__file__).parent / "lib"
            if lib.is_dir():
                os.add_dll_directory(str(lib))
    return "cuda" if available else "cpu"


def default_compute_type(device: str, requested: str = "auto") -> str:
    """"auto" -> float16 on a GPU, int8 on the CPU. The CPU can't do fp16, so those fall back to int8."""
    if requested == "auto":
        return "float16" if device == "cuda" else "int8"
    if device == "cpu" and requested in ("float16", "int8_float16"):
        return "int8"
    return requested


def _free_gpu() -> None:
    torch = sys.modules.get("torch")
    if torch is not None and torch.cuda.is_available():
        torch.cuda.empty_cache()


def _whisper_once(wav: Path, model_name: str, language: str | None, progress: Progress, device: str, compute_type: str):
    import soundfile
    from faster_whisper import WhisperModel

    progress(f"loading whisper model '{model_name}' on {device} ({compute_type})")
    model = WhisperModel(model_name, device=device, compute_type=compute_type, cpu_threads=os.cpu_count() or 4)
    # Pass the already-decoded 16 kHz mono samples; avoids faster-whisper's PyAV decode path,
    # which breaks against newer PyAV releases.
    audio, _ = soundfile.read(str(wav), dtype="float32")
    segments, info = model.transcribe(audio, language=language, word_timestamps=True, vad_filter=True, beam_size=5)
    progress(f"transcribing (language={info.language}, duration={info.duration:.0f}s)")
    words = []
    for seg in segments:  # generator: this is where the time is spent (and where a GPU problem would show up)
        for w in seg.words or []:
            words.append({"start": w.start, "end": w.end, "word": w.word})
        progress(f"  transcribed to {seg.end:.0f}s / {info.duration:.0f}s")
    del model
    gc.collect()  # free memory before loading the diarization models
    return words, info.language


def transcribe_words(wav: Path, model_name: str, language: str | None, progress: Progress,
                     device: str = "cpu", compute_type: str = "int8"):
    """Run faster-whisper. Returns (words, detected_language).

    Word-level timestamps let us split a segment where the speaker changes. If the GPU path fails for any
    reason (missing CUDA libraries, out of memory), it is reported and the whole transcription reruns on the CPU.
    """
    try:
        return _whisper_once(wav, model_name, language, progress, device, compute_type)
    except Exception as e:  # noqa: BLE001  (CUDA failures surface as RuntimeError, ValueError or OSError)
        if device != "cuda":
            raise
        progress(f"GPU transcription failed ({type(e).__name__}: {str(e)[:150]}); retrying on the CPU")
        gc.collect()
        _free_gpu()
        return _whisper_once(wav, model_name, language, progress, "cpu", "int8")
    finally:
        _free_gpu()


def diarize(wav: Path, min_speakers: int | None, max_speakers: int | None, progress: Progress, device: str = "cpu"):
    """Run pyannote. Returns (turns, embeddings) where embeddings is {label: vector}.

    Needs a Hugging Face login with the pyannote model terms accepted (see README).
    """
    import torch
    from pyannote.audio import Pipeline

    if device == "cpu":
        torch.set_num_threads(os.cpu_count() or 4)
    progress(f"loading diarization pipeline {DIARIZATION_MODEL}")
    pipeline = Pipeline.from_pretrained(DIARIZATION_MODEL)
    if pipeline is None:
        raise SystemExit(
            "Could not load the pyannote pipeline. Log in with `hf auth login` (or "
            "`huggingface-cli login`) and accept the terms on the model pages; see README."
        )
    if device == "cuda":
        pipeline.to(torch.device("cuda"))
    progress("diarizing" + (" (on the GPU)" if device == "cuda" else " (this is the slow part on CPU)"))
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
    _free_gpu()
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
