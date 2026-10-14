"""Parakeet on the Apple GPU: model names, how tokens become words, routing, and the CPU fallback."""
import sys
import types

import pytest

from howl import models, pipeline


def fake_torch(monkeypatch, mps_ok=False):
    mod = types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: False, empty_cache=lambda: None),
                                backends=types.SimpleNamespace(mps=types.SimpleNamespace(is_available=lambda: mps_ok)),
                                mps=types.SimpleNamespace(empty_cache=lambda: None))
    monkeypatch.setitem(sys.modules, "torch", mod)


def tok(text, start, end):
    return types.SimpleNamespace(text=text, start=start, end=end)


def test_model_names_and_repos():
    assert models.is_parakeet("parakeet-tdt-0.6b-v3") and models.is_parakeet("parakeet") and not models.is_parakeet("large-v3")
    assert models.parakeet_repo("parakeet") == "mlx-community/parakeet-tdt-0.6b-v3"
    assert models.parakeet_repo("someone/their-parakeet") == "someone/their-parakeet"
    assert models.model_repo("large-v3-turbo", "mps") == "mlx-community/whisper-large-v3-turbo"
    assert models.model_repo("large-v3-turbo", "cpu") == "Systran/faster-whisper-large-v3-turbo"
    assert models.model_repo("distil-large-v3", "cuda") == "Systran/faster-distil-whisper-large-v3"
    assert models.model_repo("parakeet", "cpu") == "mlx-community/parakeet-tdt-0.6b-v3"
    assert models.model_repo("tiny.en", "mps") == "Systran/faster-whisper-tiny.en"      # no MLX version: the CPU repo


def test_tokens_become_words():
    tokens = [tok(" L", 1.0, 1.1), tok("et", 1.1, 1.2), tok("'", 1.2, 1.25), tok("s", 1.25, 1.3), tok(" go", 1.4, 1.6), tok(".", 1.6, 1.62)]
    assert [(w["word"], w["start"], w["end"]) for w in pipeline.words_from_tokens(tokens)] == [(" Let's", 1.0, 1.3), (" go.", 1.4, 1.62)]
    assert [w["word"] for w in pipeline.words_from_tokens([tok("Hi", 0.0, 0.2)])] == [" Hi"]    # no leading space on the very first token
    assert pipeline.words_from_tokens([]) == []


def test_a_token_that_ends_before_it_starts_is_clamped():
    (w,) = pipeline.words_from_tokens([tok(" ok", 3.0, 2.9)])
    assert w["end"] >= w["start"]


def test_parakeet_needs_the_apple_gpu(monkeypatch, tmp_path):
    fake_torch(monkeypatch)
    for device in ("cpu", "cuda"):
        with pytest.raises(SystemExit, match="Apple GPU only"):
            pipeline.transcribe_words(tmp_path / "a.wav", "parakeet-tdt-0.6b-v3", None, lambda m: None, device, "int8")


def test_parakeet_is_used_on_the_apple_gpu_and_falls_back_to_whisper_on_the_cpu(monkeypatch, tmp_path):
    fake_torch(monkeypatch, mps_ok=True)
    seen, said = [], []
    monkeypatch.setattr(pipeline, "_parakeet_once", lambda *a: seen.append("parakeet") or (["p"], "en"))
    monkeypatch.setattr(pipeline, "_mlx_once", lambda *a: pytest.fail("Whisper-on-MLX must not run for Parakeet"))
    monkeypatch.setattr(pipeline, "_whisper_once", lambda wav, model, *a: seen.append(("cpu", model)) or (["w"], "en"))
    assert pipeline.transcribe_words(tmp_path / "a.wav", "parakeet-tdt-0.6b-v3", None, said.append, "mps", "float16") == (["p"], "en")
    monkeypatch.setattr(pipeline, "_parakeet_once", lambda *a: (_ for _ in ()).throw(RuntimeError("out of memory")))
    assert pipeline.transcribe_words(tmp_path / "a.wav", "parakeet", None, said.append, "mps", "float16") == (["w"], "en")
    assert seen[-1] == ("cpu", "small")
    assert any("out of memory" in m and "Whisper 'small'" in m for m in said)


# ---- diarization progress -------------------------------------------------------------

def test_diarization_progress_reports_every_ten_percent_and_each_step():
    said = []
    hook = pipeline.DiarizationProgress(said.append)
    for done in range(0, 101):                                   # a slow step that reports a count on every batch
        hook("segmentation", None, None, 100, done)
    hook("speaker_counting", None)                               # a step that reports once, with no counts
    for done in (1, 40, 41, 100):
        hook("embeddings", None, None, 100, done)
    assert said[0] == "  diarizing: finding speech 0%" and "  diarizing: finding speech 50%" in said
    assert said.count("  diarizing: finding speech 100%") == 1 and sum("finding speech" in m for m in said) == 11
    assert "  diarizing: counting speakers done" in said
    assert [m for m in said if "fingerprinting" in m] == ["  diarizing: fingerprinting voices 1%", "  diarizing: fingerprinting voices 40%",
                                                           "  diarizing: fingerprinting voices 100%"]


def test_diarize_passes_the_progress_hook_to_pyannote(monkeypatch, tmp_path):
    import numpy as np
    seen = {}

    class Turn:
        start, end = 0.0, 1.0

    class Diar:
        def itertracks(self, yield_label=True):
            return [(Turn(), None, "SPEAKER_00")]

        def labels(self):
            return ["SPEAKER_00"]

    class FakePipeline:
        def to(self, device):
            return self

        def __call__(self, wav, **kw):
            seen.update(kw)
            kw["hook"]("segmentation", None, None, 10, 10)
            return Diar(), np.ones((1, 4))

    fake_torch(monkeypatch)
    sys.modules["torch"].set_num_threads = lambda n: None
    sys.modules["torch"].device = lambda name: name
    monkeypatch.setitem(sys.modules, "pyannote", types.SimpleNamespace())
    monkeypatch.setitem(sys.modules, "pyannote.audio", types.SimpleNamespace(
        Pipeline=types.SimpleNamespace(from_pretrained=lambda name: FakePipeline())))
    said = []
    turns, emb = pipeline.diarize(tmp_path / "a.wav", None, None, said.append, "cpu")
    assert callable(seen["hook"]) and turns == [{"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"}] and "SPEAKER_00" in emb
    assert "  diarizing: finding speech 100%" in said
