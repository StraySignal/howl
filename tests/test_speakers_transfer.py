"""Moving a speaker library between machines: export, import, and repeat imports."""
import json

import pytest

from howl.cli import main
from howl.library import SpeakerLibrary

A, B = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]


def populated():
    lib = SpeakerLibrary()
    lib.enroll("Alice", A, source="/old/a.json#SPEAKER_00")
    lib.enroll("Alice", [0.9, 0.1, 0.0], source="/old/b.json#SPEAKER_01")
    lib.enroll("Bob", B)                                           # an early-format sample with no source
    return lib


def test_export_writes_a_labelled_file_and_warns(tmp_path, capsys):
    populated()
    out = tmp_path / "voices.json"
    assert main(["speakers", "export", str(out)]) == 0
    data = json.loads(out.read_text())
    assert data["format"] == "howl-speakers" and sorted(data["people"]) == ["Alice", "Bob"]
    said = capsys.readouterr().out
    assert "2 people (3 voice samples)" in said and "sensitive" in said


def test_export_needs_a_filename_and_a_non_empty_library(tmp_path):
    with pytest.raises(SystemExit, match="empty"):
        main(["speakers", "export", str(tmp_path / "x.json")])
    populated()
    with pytest.raises(SystemExit, match="usage"):
        main(["speakers", "export"])


def test_import_into_a_fresh_machine_and_repeat_is_a_no_op(tmp_path, monkeypatch, capsys):
    populated()
    out = tmp_path / "voices.json"
    main(["speakers", "export", str(out)])
    capsys.readouterr()
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "other-machine"))          # a different, empty library
    assert SpeakerLibrary().names() == []
    assert main(["speakers", "import", str(out)]) == 0
    assert "2 new people, 3 new voice samples" in capsys.readouterr().out
    lib = SpeakerLibrary()
    assert lib.names() == ["Alice", "Bob"] and lib.sample_count("Alice") == 2
    assert main(["speakers", "import", str(out)]) == 0                             # again: nothing added
    assert "nothing new" in capsys.readouterr().out
    assert SpeakerLibrary().sample_count("Alice") == 2 and SpeakerLibrary().sample_count("Bob") == 1


def test_import_merges_with_what_is_already_there_and_still_recognises(tmp_path, monkeypatch):
    out = tmp_path / "voices.json"
    populated()
    main(["speakers", "export", str(out)])
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "m2"))
    lib = SpeakerLibrary()
    lib.enroll("Alice", [0.8, 0.2, 0.0], source="/new/c.json#SPEAKER_00")         # this machine already knows Alice
    lib.enroll("Carol", [0.0, 0.0, 1.0])
    assert main(["speakers", "import", str(out)]) == 0
    lib = SpeakerLibrary()
    assert lib.names() == ["Alice", "Bob", "Carol"] and lib.sample_count("Alice") == 3
    assert lib.match({"SPEAKER_00": [0.97, 0.05, 0.0]}) == {"SPEAKER_00": ("Alice", pytest.approx(lib.match({"SPEAKER_00": [0.97, 0.05, 0.0]})["SPEAKER_00"][1]))}


def test_bad_import_files_are_refused_clearly(tmp_path):
    for body, msg in (("not json", "can't import"), ('{"format": "something-else", "people": {}}', "not a Howl speaker library"),
                      ('{"format": "howl-speakers", "people": []}', "not a Howl speaker library")):
        f = tmp_path / "x.json"
        f.write_text(body)
        with pytest.raises(SystemExit, match=msg):
            main(["speakers", "import", str(f)])
    with pytest.raises(SystemExit, match="can't import"):
        main(["speakers", "import", str(tmp_path / "missing.json")])
    with pytest.raises(SystemExit, match="usage"):
        main(["speakers", "import"])
