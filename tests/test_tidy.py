"""Auto-tidy: join consecutive same-speaker sentences into blocks."""
import asyncio
import json

import pytest
from textual.widgets import Input

from howl.cli import main
from howl.modals import InputModal
from howl.session import Session
from howl.transcript import make_section
from howl.tui import HowlApp
from howl.viewer import ResultScreen


def sec(start, end, speaker, text):
    return make_section(speaker, [{"start": start, "end": end, "text": text}])


def words(n):
    return " ".join(["word"] * n)


def make(utterances):
    return {"source": "m.mp4", "model": "small", "language": "en",
            "speakers": {l: {"name": None, "score": None, "manual": False} for l in ("A", "B")},
            "embeddings": {}, "utterances": utterances}


@pytest.fixture
def session_for(tmp_path):
    def build(utterances):
        p = tmp_path / "m.json"
        p.write_text(json.dumps(make(utterances)))
        return Session(p)
    return build


def test_joins_runs_of_the_same_speaker_and_keeps_interjections_apart(session_for):
    s = session_for([sec(0, 1, "A", "Hello."), sec(1.2, 2, "A", "Welcome."), sec(2.5, 3, "B", "Yeah."),
                     sec(3.5, 4, "A", "So."), sec(4.2, 5, "A", "Anyway.")])
    assert s.tidy() == "tidied: 5 -> 3 sections"
    assert [(x["speaker"], x["text"]) for x in s.sections] == [("A", "Hello. Welcome."), ("B", "Yeah."), ("A", "So. Anyway.")]
    assert [len(x["parts"]) for x in s.sections] == [2, 1, 2]           # sentences stay separable
    assert (s.sections[0]["start"], s.sections[0]["end"]) == (0, 2)


def test_a_long_pause_starts_a_new_block(session_for):
    s = session_for([sec(0, 1, "A", "One."), sec(2.9, 4, "A", "Two."), sec(5.0, 6, "A", "Three.")])
    s.tidy(max_gap=2.0)                                                  # gaps are 1.9 s and 1.0 s: both within the limit
    assert [x["text"] for x in s.sections] == ["One. Two. Three."]
    s2 = session_for([sec(0, 1, "A", "One."), sec(4, 5, "A", "Two.")])
    assert s2.tidy() == "nothing to tidy" and len(s2.sections) == 2


def test_word_cap_splits_long_monologues_into_several_blocks(session_for):
    utts = [sec(i * 2, i * 2 + 1.5, "A", words(30)) for i in range(5)]    # 150 words, no pauses
    s = session_for(utts)
    s.tidy(max_words=80)
    assert [len(x["text"].split()) for x in s.sections] == [60, 60, 30]
    s.undo()
    s.tidy(max_words=1000)
    assert len(s.sections) == 1


def test_tidy_is_one_undo_step_and_idempotent(session_for):
    s = session_for([sec(0, 1, "A", "Hello."), sec(1.2, 2, "A", "Welcome.")])
    s.tidy()
    assert s.tidy() == "nothing to tidy" and len(s._undo) == 1
    s.undo()
    assert [x["text"] for x in s.sections] == ["Hello.", "Welcome."]


def test_export_shows_one_timecode_per_block(session_for):
    from howl import formats
    s = session_for([sec(0, 1, "A", "Hello."), sec(1.2, 2, "A", "Welcome."), sec(2.5, 3, "B", "Hi.")])
    s.tidy()
    assert formats.to_txt(s.result).splitlines() == ["[00:00:00] A: Hello. Welcome.", "[00:00:02] B: Hi."]


def test_cli_tidy(session_for, capsys):
    s = session_for([sec(0, 1, "A", "Hello."), sec(1.2, 2, "A", "Welcome.")])
    assert main(["tidy", str(s.path), "--max-words", "1"]) == 0 and len(Session(s.path).sections) == 2
    assert main(["tidy", str(s.path)]) == 0 and len(Session(s.path).sections) == 1


def test_viewer_tidy_dialog_and_validation(session_for):
    s = session_for([sec(0, 1, "A", "Hello."), sec(1.2, 2, "A", "Welcome."), sec(2.5, 3, "B", "Yeah.")])

    async def go():
        app = HowlApp(str(s.path))
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, ResultScreen)
            await pilot.press("T")
            await pilot.pause()
            assert isinstance(app.screen, InputModal) and app.screen.value == "80"
            await pilot.press("end", "ctrl+u", *"lots", "enter")        # not a number: refused, nothing changes
            await pilot.pause()
            assert len(screen.session.sections) == 3 and any("whole number" in n.message for n in app._notifications)
            await pilot.press("T")
            await pilot.pause()
            await pilot.press("enter")                                    # default 80
            await pilot.pause()
            assert [x["text"] for x in screen.session.sections] == ["Hello. Welcome.", "Yeah."]
            await pilot.press("ctrl+z")
            await pilot.pause()
            assert len(screen.session.sections) == 3
    asyncio.run(go())
