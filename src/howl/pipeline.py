"""Transcription + diarization + merge. Pure functions, no CLI concerns, so a TUI can reuse them."""
from __future__ import annotations

import gc
import os
import sys
from pathlib import Path
from typing import Callable

import numpy as np

from . import speech
from .models import WHISPER_FALLBACK, is_parakeet, mlx_repo, parakeet_repo
from .transcript import make_section, split_words

# Metal (mps) lacks a few operators pyannote's models use; let PyTorch run those on the CPU instead of erroring.
# Read when PyTorch is first used, so it is set here, before anything imports torch.
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

DIARIZATION_MODEL = "pyannote/speaker-diarization-3.1"

Progress = Callable[[str], None]


def _mps_available() -> bool:
    """True on Apple Silicon when this install's PyTorch can use the Metal (mps) backend."""
    try:
        import torch
        return bool(torch.backends.mps.is_available())
    except (ImportError, AttributeError):
        return False


def resolve_device(requested: str) -> str:
    """"auto" -> "cuda" or "mps" if this install can use that GPU, else "cpu". A named GPU is checked, not trusted."""
    if requested == "cpu":
        return "cpu"
    try:
        import torch
        cuda = torch.cuda.is_available()
    except ImportError:
        cuda = False
    if requested == "cuda" and not cuda:
        raise SystemExit("device is set to cuda, but this install of PyTorch can't see a GPU. Run `howl doctor` for details, "
                         "or use --device cpu.")
    if requested == "mps" and not _mps_available():
        raise SystemExit("device is set to mps, but this install of PyTorch can't use the Apple GPU (it needs an Apple Silicon "
                         "Mac). Run `howl doctor` for details, or use --device cpu.")
    if cuda and requested in ("auto", "cuda"):
        if sys.platform == "win32":  # CTranslate2 finds cuBLAS/cuDNN through the DLLs torch already loaded
            lib = Path(torch.__file__).parent / "lib"
            if lib.is_dir():
                os.add_dll_directory(str(lib))
        return "cuda"
    if requested in ("auto", "mps") and _mps_available():
        return "mps"
    return "cpu"


def default_compute_type(device: str, requested: str = "auto") -> str:
    """"auto" -> float16 on a GPU, int8 on the CPU. The CPU can't do fp16, so those fall back to int8.
    (On "mps" the precision is MLX's own float16; the value only matters if Whisper falls back to the CPU.)"""
    if requested == "auto":
        return "float16" if device in ("cuda", "mps") else "int8"
    if device == "cpu" and requested in ("float16", "int8_float16"):
        return "int8"
    return requested


def _free_gpu() -> None:
    torch = sys.modules.get("torch")
    if torch is None:
        return
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    elif _mps_available():
        torch.mps.empty_cache()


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


def _mlx_once(wav: Path, model_name: str, language: str | None, progress: Progress):
    """Whisper on the Apple GPU through MLX (Apple's array framework for Apple Silicon), chunk by chunk."""
    import mlx_whisper
    import soundfile

    repo = mlx_repo(model_name)
    if repo is None:
        raise ValueError(f"no MLX version of the '{model_name}' model")
    progress(f"loading whisper model '{model_name}' on the Apple GPU (MLX)")
    audio, _ = soundfile.read(str(wav), dtype="float32")

    def run(samples: np.ndarray, lang: str | None):
        result = mlx_whisper.transcribe(samples, path_or_hf_repo=repo, language=lang, word_timestamps=True, verbose=None)
        words = [{"start": float(w["start"]), "end": float(w["end"]), "word": w["word"]}
                 for seg in result["segments"] for w in seg.get("words") or []]
        return words, result["language"]

    words, lang = speech.transcribe_chunks(audio, run, progress, language)
    gc.collect()
    return words, lang


def words_from_tokens(tokens) -> list[dict]:
    """Word list from Parakeet's sub-word tokens: a token that starts with a space begins a new word."""
    words: list[dict] = []
    for t in tokens:
        if words and not t.text.startswith(" "):
            words[-1]["word"] += t.text
            words[-1]["end"] = max(words[-1]["end"], float(t.end))
        else:
            words.append({"start": float(t.start), "end": max(float(t.start), float(t.end)),
                          "word": t.text if t.text.startswith(" ") else " " + t.text})
    return words


def _parakeet_once(wav: Path, model_name: str, language: str | None, progress: Progress):
    """NVIDIA Parakeet on the Apple GPU through MLX, chunk by chunk (it reads files, so each chunk goes to a temp wav)."""
    import tempfile

    import soundfile
    from parakeet_mlx import from_pretrained

    progress(f"loading '{model_name}' on the Apple GPU (MLX)")
    model = from_pretrained(parakeet_repo(model_name))
    audio, _ = soundfile.read(str(wav), dtype="float32")
    with tempfile.TemporaryDirectory(prefix="howl-parakeet-") as tmp:
        chunk_path = Path(tmp) / "chunk.wav"

        def run(samples: np.ndarray, lang: str | None):
            soundfile.write(str(chunk_path), samples, speech.SAMPLE_RATE)
            return words_from_tokens(model.transcribe(chunk_path).tokens), lang or language or "en"

        words, lang = speech.transcribe_chunks(audio, run, progress, language)
    del model
    gc.collect()
    return words, lang or "en"


def transcribe_words(wav: Path, model_name: str, language: str | None, progress: Progress,
                     device: str = "cpu", compute_type: str = "int8"):
    """Run Whisper. Returns (words, detected_language).

    Word-level timestamps let us split a segment where the speaker changes. On an NVIDIA GPU this is faster-whisper
    (CTranslate2); on an Apple GPU it is MLX. If the GPU path fails for any reason (missing libraries, out of memory,
    mlx-whisper not installed), it is reported and the whole transcription reruns on the CPU.
    """
    parakeet = is_parakeet(model_name)
    if parakeet and device != "mps":
        raise SystemExit(f"'{model_name}' runs on the Apple GPU only, for now. Pick a Whisper model "
                         f"(howl config set model large-v3-turbo) or run on a Mac with Apple Silicon.")
    try:
        if parakeet:
            return _parakeet_once(wav, model_name, language, progress)
        if device == "mps":
            return _mlx_once(wav, model_name, language, progress)
        return _whisper_once(wav, model_name, language, progress, device, compute_type)
    except Exception as e:  # noqa: BLE001  (GPU failures surface as RuntimeError, ValueError, OSError or ImportError)
        if device not in ("cuda", "mps"):
            raise
        fallback = WHISPER_FALLBACK if parakeet else model_name
        progress(f"GPU transcription failed ({type(e).__name__}: {str(e)[:150]}); retrying on the CPU"
                 + (f" with Whisper '{fallback}'" if parakeet else ""))
        gc.collect()
        _free_gpu()
        return _whisper_once(wav, fallback, language, progress, "cpu", "int8")
    finally:
        _free_gpu()


class DiarizationProgress:
    """pyannote's `hook`: turns its per-step (completed, total) calls into a progress line every 10 per cent.

    Its steps run in order (segmentation, speaker counting, embeddings, the final clustering); the two slow ones report
    counts, the others call once when they are done.
    """
    LABELS = {"segmentation": "finding speech", "embeddings": "fingerprinting voices",
              "speaker_counting": "counting speakers", "discrete_diarization": "assigning turns"}

    def __init__(self, progress: Progress):
        self.progress = progress
        self._step: str | None = None
        self._last = -1

    def __call__(self, step_name, step_artifact=None, file=None, total=None, completed=None):
        label = self.LABELS.get(step_name, step_name)
        if step_name != self._step:
            self._step, self._last = step_name, -1
        if not total or completed is None:        # a step that reports once, when it finishes
            self.progress(f"  diarizing: {label} done")
            return
        pct = int(100 * completed / total)
        if pct // 10 > self._last // 10 or (completed >= total and self._last < 100):
            self._last = 100 if completed >= total else pct
            self.progress(f"  diarizing: {label} {self._last}%")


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

    def run_on(where: str):
        pipeline.to(torch.device(where))   # also moves it back to the CPU after a failed GPU run
        progress("diarizing" + (f" (on the {'Apple ' if where == 'mps' else ''}GPU)" if where != "cpu"
                                else " (this is the slow part on CPU)"))
        return pipeline(str(wav), return_embeddings=True, min_speakers=min_speakers, max_speakers=max_speakers,
                        hook=DiarizationProgress(progress))

    try:
        result = run_on(device)
    except Exception as e:  # noqa: BLE001  (an unsupported Metal operator or out-of-memory)
        if device != "mps":
            raise
        progress(f"GPU diarization failed ({type(e).__name__}: {str(e)[:150]}); retrying on the CPU")
        torch.set_num_threads(os.cpu_count() or 4)
        result = run_on("cpu")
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
