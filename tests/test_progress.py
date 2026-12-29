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
    p = fed(*HEARD, "GPU transcription failed (out of memory); trying the CPU")
    assert (p.step, p.heard, p.fraction) == (LOAD, 0, 0.0)
    p = fed(*HEARD, "loading diarization pipeline x", "  diarizing: fingerprinting voices 60%", "GPU diarization failed (x); trying the CPU")
    assert (p.step, p.percent) == (SPEECH, None)


def test_other_lines_change_nothing():
    p = fed(*HEARD, "Could not load something", "", "wrote /x/a.json (+md)")
    assert (p.step, p.heard) == (HEAR, 412)
