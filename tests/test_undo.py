"""Undo / redo of every editing operation, including the speaker library, and the viewer keys."""
import asyncio
import copy
import json

import numpy as np
import pytest

from howl.library import SpeakerLibrary
from howl.session import HISTORY, NEW_SPEAKER, Session
from howl.transcript import make_section
from howl.tui import HowlApp
from howl.viewer import ResultScreen

A, B = np.array([1.0, 0.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0, 0.0])


def sec(start, end, speaker, text):
    return make_section(speaker, [{"start": start, "end": end, "text": text}])


def make_result() -> dict:
    return {
        "source": "meeting.mp4", "model": "small", "language": "en",
        "speakers": {l: {"name": None, "score": None, "manual": False} for l in ("SPEAKER_00", "SPEAKER_01")},
        "embeddings": {"SPEAKER_00": A.tolist(), "SPEAKER_01": B.tolist()},
        "utterances": [sec(0, 2, "SPEAKER_00", "Hello there."), sec(2, 4, "SPEAKER_00", "How are you?"),
                       sec(4, 5, "SPEAKER_01", "Fine."), sec(5, 7, "SPEAKER_00", "Right.")],
    }


@pytest.fixture
def result_file(tmp_path):
    p = tmp_path / "meeting.json"
    p.write_text(json.dumps(make_result()))
    return p


def state(s):
    return copy.deepcopy((s.result["utterances"], s.result["speakers"], s.result["embeddings"], s.lib.people))


# what each operation does, and any setup that must already be in place before it
SETUP = {"clear_name": lambda s: s.rename("SPEAKER_00", "Alice"), "split": lambda s: s.join(0)}
OPS = {
    "rename": lambda s: s.rename("SPEAKER_00", "Alice"),
    "clear_name": lambda s: s.clear_name("SPEAKER_00"),
    "merge": lambda s: s.merge("SPEAKER_01", "SPEAKER_00"),
    "edit_text": lambda s: s.edit_text(0, "Hi, all. And welcome."),
    "reassign": lambda s: s.reassign(2, "SPEAKER_00"),
    "reassign_new": lambda s: s.reassign(2, NEW_SPEAKER),
    "join": lambda s: s.join(0),
    "join_turn": lambda s: s.join_turn(0),
    "split": lambda s: s.split(0),
}


@pytest.mark.parametrize("name", OPS)
def test_every_operation_undoes_and_redoes_exactly(result_file, name):
    s = Session(result_file)
    s.rename("SPEAKER_01", "Bob")                    # something already in the library, to prove it survives
    SETUP.get(name, lambda s: None)(s)
    start, steps = state(s), len(s._undo)
    OPS[name](s)
    done = state(s)
    assert done != start and len(s._undo) == steps + 1          # exactly one step
    assert s.undo().startswith("undid: ")
    assert state(s) == start
    assert json.loads(result_file.read_text())["utterances"] == start[0]           # the file follows
    assert SpeakerLibrary().people == start[3]                                      # and so does the library file
    assert s.redo().startswith("redid: ") and state(s) == done and not s.can_redo


def test_library_changes_are_undone_too(result_file):
    s = Session(result_file)
    s.rename("SPEAKER_00", "Alice")
    s.rename("SPEAKER_01", "Alice B")
    s.merge("SPEAKER_01", "SPEAKER_00")              # removes "Alice B", refreshes Alice
    assert SpeakerLibrary().names() == ["Alice"]
    s.undo()
    assert SpeakerLibrary().names() == ["Alice", "Alice B"]
    assert s.labels() == ["SPEAKER_00", "SPEAKER_01"] and s.speakers["SPEAKER_01"]["name"] == "Alice B"
    s.undo(); s.undo()
    assert SpeakerLibrary().names() == [] and s.speakers["SPEAKER_00"]["name"] is None


def test_reassign_to_new_speaker_is_a_single_undo_step(result_file):
    s = Session(result_file)
    s.reassign(2, NEW_SPEAKER)
    assert "SPEAKER_02" in s.labels() and "SPEAKER_01" not in s.labels()
    s.undo()
    assert s.labels() == ["SPEAKER_00", "SPEAKER_01"] and s.sections[2]["speaker"] == "SPEAKER_01"
    assert not s.can_undo


def test_nested_calls_count_as_one_step(result_file):
    s = Session(result_file)
    s.rename("SPEAKER_00", "Alice")
    s.rename("SPEAKER_00", "  ")                      # blank name -> clear_name inside rename
    assert len(s._undo) == 2
    s.undo()
    assert s.speakers["SPEAKER_00"]["name"] == "Alice"


def test_no_change_and_failures_record_nothing_and_write_nothing(result_file):
    s = Session(result_file)
    assert s.edit_text(0, "Hello there.") == "no change"
    assert s.join(3) == "no section after this one"
    assert s.reassign(0, "SPEAKER_00") == "already that speaker"
    with pytest.raises(KeyError):
        s.merge("SPEAKER_99", "SPEAKER_00")
    assert not s.can_undo and not (result_file.parent / "meeting.json.orig").exists()
    assert s.undo() == "nothing to undo" and s.redo() == "nothing to redo"


def test_new_edit_clears_redo_and_history_is_capped(result_file):
    s = Session(result_file)
    s.edit_text(0, "One.")
    s.undo()
    assert s.can_redo
    s.edit_text(0, "Two.")
    assert not s.can_redo
    for i in range(HISTORY + 20):
        s.edit_text(0, f"Edit {i}.")
    assert len(s._undo) == HISTORY


def test_failure_midway_rolls_back(result_file, monkeypatch):
    s = Session(result_file)
    before = state(s)
    monkeypatch.setattr(s.lib, "enroll", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        s.rename("SPEAKER_00", "Alice")
    assert state(s) == before and not s.can_undo


def test_viewer_undo_and_redo_keys(result_file):
    async def go():
        app = HowlApp(str(result_file))
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, ResultScreen)
            await pilot.press("J")                   # join the whole SPEAKER_00 turn at the top
            await pilot.pause()
            assert len(screen.session.sections) == 3
            await pilot.press("ctrl+z")
            await pilot.pause()
            assert len(screen.session.sections) == 4 and screen.highlighted_section() == 0
            await pilot.press("ctrl+y")
            await pilot.pause()
            assert len(screen.session.sections) == 3
            await pilot.press("ctrl+z", "ctrl+z")    # second undo has nothing to do: just reports it
            await pilot.pause()
            assert len(screen.session.sections) == 4 and any("nothing to undo" in n.message for n in app._notifications)
    asyncio.run(go())
