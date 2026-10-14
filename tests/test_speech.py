"""Silence-aware chunking: which speech is kept, how chunks are cut, and that word times land back in the recording."""
import numpy as np
import pytest

from howl import speech
from howl.speech import SAMPLE_RATE, plan_chunks, transcribe_chunks


def audio(seconds):
    return np.zeros(int(seconds * SAMPLE_RATE), dtype="float32")


# ---- planning -----------------------------------------------------------------------

def test_short_gaps_stay_in_one_chunk_and_long_silences_are_dropped():
    regions = [(10.0, 12.0), (13.0, 15.0), (60.0, 62.0)]            # a 1 s gap, then 45 s of silence
    assert plan_chunks(regions, 100.0, gap=3.0, max_len=300.0, pad=0.4) == [(9.6, 15.4), (59.6, 62.4)]


def test_a_chunk_is_split_before_it_gets_too_long():
    regions = [(i * 10.0, i * 10.0 + 9.0) for i in range(10)]        # speech nearly all the way through, 1 s gaps
    chunks = plan_chunks(regions, 100.0, gap=3.0, max_len=30.0, pad=0.0)
    assert len(chunks) >= 3 and all(b - a <= 30.0 + 1e-9 for a, b in chunks)
    assert chunks[0][0] == 0.0 and chunks[-1][1] == 99.0


def test_padding_is_clamped_to_the_recording_and_never_overlaps():
    assert plan_chunks([(0.1, 1.0), (4.0, 5.0)], 5.2, gap=1.0, max_len=300.0, pad=0.5) == [(0.0, 1.5), (3.5, 5.2)]
    chunks = plan_chunks([(1.0, 2.0), (2.6, 3.0)], 10.0, gap=0.1, max_len=300.0, pad=0.5)
    assert all(a2 >= b1 for (_, b1), (a2, _) in zip(chunks, chunks[1:]))


def test_no_speech_means_no_chunks():
    assert plan_chunks([], 60.0) == []


# ---- running ------------------------------------------------------------------------

def test_words_are_shifted_back_to_their_place_in_the_recording():
    said, calls = [], []

    def transcribe(samples, language):
        calls.append((len(samples) / SAMPLE_RATE, language))
        return [{"start": 0.5, "end": 1.0, "word": " hi"}], "en"

    words, lang = transcribe_chunks(audio(100), transcribe, said.append, detect=lambda a: [(10.0, 20.0), (70.0, 80.0)])
    assert lang == "en"
    assert [(round(w["start"], 1), round(w["end"], 1)) for w in words] == [(10.1, 10.6), (70.1, 70.6)]
    assert calls[0][1] is None and calls[1][1] == "en"              # the first chunk's language is reused for the next
    assert any("found" in m and "2 chunk" in m for m in said)
    assert sum("transcribed to" in m for m in said) == 2            # progress after every chunk


def test_no_speech_returns_nothing_and_says_so():
    said = []
    words, lang = transcribe_chunks(audio(30), lambda *a: pytest.fail("should not run"), said.append, detect=lambda a: [])
    assert words == [] and any("no speech" in m for m in said)


def test_a_broken_speech_detector_falls_back_to_the_whole_recording():
    said, seen = [], []

    def boom(a):
        raise RuntimeError("onnxruntime is not installed")

    words, _ = transcribe_chunks(audio(20), lambda s, l: seen.append(len(s) / SAMPLE_RATE) or ([], "en"), said.append, detect=boom)
    assert seen == [20.0] and any("speech detection failed" in m and "onnxruntime" in m for m in said)


def test_a_forced_language_is_passed_through():
    seen = []
    transcribe_chunks(audio(30), lambda s, l: seen.append(l) or ([], "de"), lambda m: None, language="fr", detect=lambda a: [(1.0, 5.0)])
    assert seen == ["fr"]
