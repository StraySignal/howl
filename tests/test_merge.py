"""Merging one diarization speaker into another: Session, CLI, and the viewer dialog."""
import asyncio
import json

import numpy as np
import pytest
from textual.widgets import DataTable, OptionList

from howl.cli import main
from howl.library import SpeakerLibrary
from howl.modals import ChoiceModal
from howl.session import Session
from howl.tui import HowlApp
from howl.viewer import ResultScreen

A = np.array([1.0, 0.0, 0.0, 0.0])
B = np.array([0.0, 1.0, 0.0, 0.0])


def make_result() -> dict:
    """SPEAKER_00 talks 3s, SPEAKER_01 talks 1s (the same person, split), SPEAKER_02 is someone else."""
    return {
        "source": "meeting.mp4", "model": "small", "language": "en",
        "speakers": {l: {"name": None, "score": None, "manual": False}
                     for l in ("SPEAKER_00", "SPEAKER_01", "SPEAKER_02")},
        "embeddings": {"SPEAKER_00": B.tolist(), "SPEAKER_01": A.tolist()},
        "utterances": [
            {"start": 0.0, "end": 3.0, "speaker": "SPEAKER_00", "text": "Hello there."},
            {"start": 3.5, "end": 4.5, "speaker": "SPEAKER_01", "text": "Sounds good."},
            {"start": 5.0, "end": 6.0, "speaker": "SPEAKER_02", "text": "Okay."},
        ],
    }


@pytest.fixture
def result_file(tmp_path):
    p = tmp_path / "meeting.json"
    p.write_text(json.dumps(make_result()))
    return p


def test_merge_moves_sections_removes_speaker_and_persists(result_file):
    s = Session(result_file)
    assert s.merge("SPEAKER_01", "SPEAKER_00") == "merged SPEAKER_01 into SPEAKER_00"
    assert [x["speaker"] for x in s.sections] == ["SPEAKER_00", "SPEAKER_00", "SPEAKER_02"]
    assert s.labels() == ["SPEAKER_00", "SPEAKER_02"]
    saved = json.loads(result_file.read_text())
    assert "SPEAKER_01" not in saved["speakers"] and "SPEAKER_01" not in saved["embeddings"]
    assert Session(result_file).stats("SPEAKER_00")["turns"] == 2


def test_merged_voice_is_talk_time_weighted_average(result_file):
    s = Session(result_file)           # SPEAKER_00 (B) talks 3s, SPEAKER_01 (A) 1s
    s.merge("SPEAKER_01", "SPEAKER_00")
    assert np.allclose(s.result["embeddings"]["SPEAKER_00"], [0.25, 0.75, 0.0, 0.0])


def test_name_inheritance_and_conflict(result_file):
    s = Session(result_file)
    s.rename("SPEAKER_01", "Alice")
    s.merge("SPEAKER_01", "SPEAKER_00")                       # dst unnamed: takes Alice
    assert s.speakers["SPEAKER_00"]["name"] == "Alice" and s.speakers["SPEAKER_00"]["manual"]
    s.rename("SPEAKER_02", "Bob")
    msg = s.merge("SPEAKER_02", "SPEAKER_00")                 # both named: dst wins, and we say so
    assert s.speakers["SPEAKER_00"]["name"] == "Alice" and "kept the name Alice, dropped Bob" in msg


def test_library_follows_the_merge(result_file):
    s = Session(result_file)
    s.rename("SPEAKER_00", "Alice")
    s.rename("SPEAKER_01", "Alice B")                         # the split half was enrolled as its own person
    assert SpeakerLibrary().names() == ["Alice", "Alice B"]
    s.merge("SPEAKER_01", "SPEAKER_00")
    lib = SpeakerLibrary()
    assert lib.names() == ["Alice"] and lib.sample_count("Alice") == 1   # "Alice B" gone, Alice refreshed
    assert np.allclose(lib.people["Alice"][0]["emb"], np.array([0.25, 0.75, 0, 0]) / np.linalg.norm([0.25, 0.75]))


def test_auto_matched_destination_is_not_enrolled_by_merging(result_file):
    SpeakerLibrary().enroll("Alice", B, source="elsewhere.json#S0")
    s = Session(result_file)
    s.rematch()
    assert s.speakers["SPEAKER_00"]["name"] == "Alice"
    s.merge("SPEAKER_01", "SPEAKER_00")
    assert SpeakerLibrary().sample_count("Alice") == 1        # only the user confirming (accept) enrolls


def test_merge_into_speaker_without_voice_data(result_file):
    s = Session(result_file)
    s.merge("SPEAKER_01", "SPEAKER_02")                       # 02 has no embedding: takes 01's voice
    assert s.result["embeddings"]["SPEAKER_02"] == A.tolist()


def test_merge_guards(result_file):
    s = Session(result_file)
    assert s.merge("SPEAKER_00", "SPEAKER_00") == "pick a different speaker"
    with pytest.raises(KeyError):
        s.merge("SPEAKER_99", "SPEAKER_00")
    assert len(s.sections) == 3 and not (result_file.parent / "meeting.json.orig").exists()


def test_cli_merge(result_file):
    assert main(["merge", str(result_file), "SPEAKER_01", "SPEAKER_00"]) == 0
    assert "SPEAKER_01" not in json.loads(result_file.read_text())["speakers"]
    with pytest.raises(SystemExit):
        main(["merge", str(result_file), "SPEAKER_99", "SPEAKER_00"])


def drive(js, steps):
    async def go():
        app = HowlApp(str(js))
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause()
            await steps(app, app.screen, pilot)
    asyncio.run(go())


def test_viewer_merge_dialog(result_file):
    async def steps(app, screen, pilot):
        assert isinstance(screen, ResultScreen)
        await pilot.press("down")                    # first section is pre-highlighted; this selects SPEAKER_01's
        await pilot.press("f")                       # filter to them, to check the filter follows the merge
        await pilot.press("m")
        await pilot.pause()
        assert isinstance(app.screen, ChoiceModal)
        opts = app.screen.query_one(OptionList)
        assert opts.option_count == 3 and "SPEAKER_00" in str(opts.get_option_at_index(0).prompt)
        assert opts.get_option_at_index(2).id == "CROWD"      # the last choice folds the speaker into the crowd
        await pilot.press("enter")                   # first option = SPEAKER_00
        await pilot.pause()
        assert isinstance(app.screen, ResultScreen)
        assert screen.session.labels() == ["SPEAKER_00", "SPEAKER_02"]
        assert screen.query_one("#speakers", DataTable).row_count == 2
        assert screen.filter_label == "SPEAKER_00"
    drive(result_file, steps)


def test_viewer_merge_cancel_changes_nothing(result_file):
    async def steps(app, screen, pilot):
        await pilot.press("m")
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, ResultScreen) and len(screen.session.labels()) == 3
    drive(result_file, steps)
    assert not (result_file.parent / "meeting.json.orig").exists()
