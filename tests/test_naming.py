"""Speaker naming: Session operations, library provenance, and the CLI built on them."""
import json

import numpy as np
import pytest

from howl.cli import main
from howl.library import SpeakerLibrary
from howl.session import Session

A = np.array([1.0, 0.0, 0.0, 0.0])
B = np.array([0.0, 1.0, 0.0, 0.0])


def make_result() -> dict:
    return {
        "source": "meeting.mp4", "model": "small", "language": "en",
        "speakers": {"SPEAKER_00": {"name": None, "score": None, "manual": False},
                     "SPEAKER_01": {"name": None, "score": None, "manual": False},
                     "SPEAKER_02": {"name": None, "score": None, "manual": False}},
        "embeddings": {"SPEAKER_00": A.tolist(), "SPEAKER_01": B.tolist()},  # 02 has no voice data
        "utterances": [
            {"start": 0.0, "end": 4.0, "speaker": "SPEAKER_00", "text": "Hello everyone. Let's begin."},
            {"start": 4.5, "end": 6.0, "speaker": "SPEAKER_01", "text": "Sounds good."},
            {"start": 7.0, "end": 9.0, "speaker": "SPEAKER_02", "text": "Hi."},
        ],
    }


@pytest.fixture
def result_file(tmp_path):
    p = tmp_path / "meeting.json"
    p.write_text(json.dumps(make_result()))
    return p


def test_rename_sets_name_enrolls_and_saves(result_file):
    s = Session(result_file)
    msg = s.rename("SPEAKER_00", "Alice")
    assert "enrolled, 1 sample" in msg
    saved = json.loads(result_file.read_text())
    assert saved["speakers"]["SPEAKER_00"] == {"name": "Alice", "score": None, "manual": True}
    assert SpeakerLibrary().names() == ["Alice"]
    assert (result_file.parent / "meeting.json.orig").exists()  # untouched original kept
    assert (result_file.parent / "meeting.md").exists()  # rendered outputs are refreshed too


def test_orig_backup_is_the_pre_edit_file_and_not_overwritten(result_file):
    before = result_file.read_text()
    s = Session(result_file)
    s.rename("SPEAKER_00", "Alice")
    s.rename("SPEAKER_00", "Alicia")
    assert (result_file.parent / "meeting.json.orig").read_text() == before


def test_rename_is_idempotent_and_replaces_wrong_name(result_file):
    s = Session(result_file)
    s.rename("SPEAKER_00", "Alice")
    s.rename("SPEAKER_00", "Alice")           # same again: still one sample
    assert SpeakerLibrary().sample_count("Alice") == 1
    s.rename("SPEAKER_00", "Alicia")           # corrected: sample moves, Alice disappears
    assert SpeakerLibrary().names() == ["Alicia"] and SpeakerLibrary().sample_count("Alicia") == 1


def test_rename_without_voice_data_does_not_enroll(result_file):
    msg = Session(result_file).rename("SPEAKER_02", "Bob")
    assert "not enrolled" in msg and SpeakerLibrary().names() == []


def test_blank_name_clears(result_file):
    s = Session(result_file)
    s.rename("SPEAKER_00", "Alice")
    s.rename("SPEAKER_00", "  ")
    assert s.speakers["SPEAKER_00"]["name"] is None and s.speakers["SPEAKER_00"]["manual"]
    assert SpeakerLibrary().names() == []


def test_clear_name_stops_auto_matching(result_file):
    SpeakerLibrary().enroll("Alice", A)
    s = Session(result_file)
    assert "1 speaker changed" in s.rematch()
    assert s.speakers["SPEAKER_00"]["name"] == "Alice" and s.speakers["SPEAKER_00"]["score"] > 0.99
    s.clear_name("SPEAKER_00")
    s.rematch()
    assert s.speakers["SPEAKER_00"]["name"] is None   # user said "not Alice": stays unknown


def test_accept_confirms_match_and_adds_sample(result_file):
    SpeakerLibrary().enroll("Alice", A)               # a sample from some other recording
    s = Session(result_file)
    s.rematch()
    assert s.accept("SPEAKER_00").startswith("SPEAKER_00 is now Alice")
    assert SpeakerLibrary().sample_count("Alice") == 2 and s.speakers["SPEAKER_00"]["manual"]
    assert "no name to accept" in s.accept("SPEAKER_01")


def test_recognised_in_a_second_recording(result_file, tmp_path):
    Session(result_file).rename("SPEAKER_00", "Alice")
    other = make_result()
    other["embeddings"] = {"SPEAKER_00": [0.1, 1.0, 0.0, 0.0], "SPEAKER_01": (A * 0.9 + 0.05).tolist()}
    p2 = tmp_path / "later.json"
    p2.write_text(json.dumps(other))
    s2 = Session(p2)
    s2.rematch()
    assert s2.speakers["SPEAKER_01"]["name"] == "Alice" and s2.speakers["SPEAKER_00"]["name"] is None


def test_twin_name_warning(result_file):
    s = Session(result_file)
    s.rename("SPEAKER_00", "Alice")
    assert "SPEAKER_00 has the same name" in s.rename("SPEAKER_01", "Alice")


def test_sample_and_section_segments(result_file):
    s = Session(result_file)
    # SPEAKER_00 has two sentence sections (after upgrade): clips come back in time order
    segs = s.sample_segments("SPEAKER_00", n=3)
    assert segs == sorted(segs) and len(segs) == 2
    start, dur = s.section_segment(0)
    assert start == 0.0 and dur > s.sections[0]["end"] - s.sections[0]["start"]


def test_library_reads_early_format_and_tracks_source(tmp_path):
    path = tmp_path / "speakers.json"
    path.write_text(json.dumps({"Old": [[1.0, 0.0]]}))  # first version stored bare lists
    lib = SpeakerLibrary(path)
    assert lib.sample_count("Old") == 1
    lib.enroll("New", [0.0, 1.0], source="x.json#S0")
    lib.enroll("Newer", [0.0, 1.0], source="x.json#S0")  # same source: replaced, not duplicated
    assert lib.names() == ["Newer", "Old"]
    assert lib.unenroll_source("x.json#S0") and lib.names() == ["Old"]


def test_cli_name_and_relabel(result_file, capsys):
    assert main(["name", str(result_file), "SPEAKER_00", "Alice"]) == 0
    assert SpeakerLibrary().names() == ["Alice"]
    assert main(["name", str(result_file), "SPEAKER_00", "Bobby", "--no-enroll"]) == 0
    assert SpeakerLibrary().names() == ["Alice"]
    with pytest.raises(SystemExit):
        main(["name", str(result_file), "SPEAKER_99", "X"])
    assert main(["relabel", str(result_file)]) == 0
    assert main(["show", str(result_file)]) == 0
    assert "SPEAKER_00: Bobby" in capsys.readouterr().out
