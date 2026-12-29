"""How far a transcription has got, read from its log lines."""
from howl.progress import COUNT, HEAR, LOAD, LOAD_VOICES, SPEECH, TURNS, VOICES, Progress


def fed(*lines):
    p = Progress()
    for line in lines:
        p.feed(line)
    return p


HEARD = ["loading whisper model 'small' on cpu (int8)", "transcribing (language=en, duration=1084s)", "  transcribed to 412s / 1084s"]


def test_a_new_job_is_loading_and_has_heard_nothing():
    p = fed(HEARD[0])
    assert p.step == LOAD and p.fraction == 0 and p.length == 0


def test_hearing_follows_the_transcribed_to_lines():
    p = fed(*HEARD)
    assert p.step == HEAR and (p.heard, p.length) == (412, 1084) and abs(p.fraction - 0.38) < 0.001


def test_a_line_past_the_end_never_goes_over_the_whole():
    assert fed("  transcribed to 1090s / 1084s").fraction == 1.0


def test_the_speaker_steps_in_order():
    p = fed(*HEARD, "loading diarization pipeline pyannote/speaker-diarization-3.1")
    assert p.step == LOAD_VOICES and p.fraction == 1.0
    p.feed("diarizing (this is the slow part on CPU)")
    assert (p.step, p.percent) == (SPEECH, None)
    p.feed("  diarizing: finding speech 40%")
    assert (p.step, p.percent) == (SPEECH, 40)
    p.feed("  diarizing: finding speech 100%")
    assert (p.step, p.percent) == (COUNT, None)
    p.feed("  diarizing: counting speakers done")
    p.feed("  diarizing: fingerprinting voices 60%")
    assert (p.step, p.percent) == (VOICES, 60)
    p.feed("  diarizing: finding speech done")                  # late news about a step already passed
    assert (p.step, p.percent) == (VOICES, 60)
    p.feed("  diarizing: assigning turns done")
    assert (p.step, p.percent) == (TURNS, None)


def test_falling_back_to_the_cpu_starts_again():
    p = fed(*HEARD, "GPU transcription failed (RuntimeError: CUDA out of memory); retrying on the CPU")
    assert (p.step, p.heard, p.fraction) == (LOAD, 0, 0.0)
    p = fed(*HEARD, "loading diarization pipeline x", "  diarizing: fingerprinting voices 60%", "GPU diarization failed (RuntimeError: x); retrying on the CPU")
    assert (p.step, p.percent) == (SPEECH, None)


def test_other_lines_change_nothing():
    p = fed(*HEARD, "Could not load something", "", "wrote /x/a.json (+md)")
    assert (p.step, p.heard) == (HEAR, 412)


def test_the_speech_only_route_reports_in_big_chunks():
    p = fed("loading 'parakeet' on the Apple GPU (MLX)", "found 14.2 min of speech in 18.1 min of audio (4 chunk(s))")
    assert p.step == HEAR and p.fraction == 0
    p.feed("  transcribed to 300s / 1084s (chunk 1 of 4)")
    assert (p.step, p.heard, p.length) == (HEAR, 300, 1084)


def test_the_lines_the_speaker_steps_really_print_are_understood():
    """Fed from the pipeline's own hook, so a reworded message can't leave the picture on the wrong step unnoticed."""
    from howl import pipeline
    p = fed(*HEARD, "loading diarization pipeline x", "diarizing (this is the slow part on CPU)")
    hook = next(v for v in vars(pipeline).values() if isinstance(v, type) and hasattr(v, "LABELS"))(p.feed)
    hook("segmentation", None, total=10, completed=5)
    assert (p.step, p.percent) == (SPEECH, 50)
    hook("segmentation", None, total=10, completed=10)
    hook("speaker_counting", object())
    assert p.step == VOICES
    hook("embeddings", None, total=10, completed=7)
    assert (p.step, p.percent) == (VOICES, 70)
    hook("embeddings", None, total=10, completed=10)
    hook("discrete_diarization", object())
    assert p.step == TURNS
