"""howl transcribe --export-profile: export each file right after it is transcribed (models faked, so it's fast)."""
import contextlib
from pathlib import Path

import pytest

from howl import pipeline
from howl.cli import main
from howl.profiles import profiles_path


@pytest.fixture
def env(tmp_path, monkeypatch):
    vault, rec = tmp_path / "vault", tmp_path / "rec"
    vault.mkdir(); rec.mkdir()
    cfg = profiles_path()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(f'''[profiles.meetings]
root = "{vault}"
note_path = "Meetings/{{date}} - {{title}}.md"
audio = false

[profiles.broken]
root = "{vault}"
note_path = "Broken/{{date}} - {{title}}.md"
template = "missing-template.md"
audio = false
''')
    calls = []

    @contextlib.contextmanager
    def fake_wav(src):
        yield Path(src)

    def fake_transcribe(wav, model, language, progress, device="cpu", compute_type="int8"):
        calls.append(Path(wav).name)
        return [{"start": 0.0, "end": 1.0, "word": " Hello"}, {"start": 1.0, "end": 2.0, "word": " there."}], "en"

    monkeypatch.setattr("howl.audio.decoded_wav", fake_wav)
    monkeypatch.setattr(pipeline, "transcribe_words", fake_transcribe)
    monkeypatch.setattr(pipeline, "diarize", lambda wav, lo, hi, progress, device="cpu": (
        [{"start": 0.0, "end": 2.0, "speaker": "SPEAKER_00"}], {}))
    monkeypatch.setattr(pipeline, "resolve_device", lambda requested: "cpu")
    for n in ("2026-09-23 Weekly T3.wav", "2026-09-24 10-00-00.wav", "plain.wav"):
        (rec / n).write_text("x")
    return vault, rec, calls


def notes(vault):
    folder = vault / "Meetings"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def test_one_file_is_transcribed_then_exported_with_the_given_title(env, capsys):
    vault, rec, calls = env
    assert main(["transcribe", str(rec / "plain.wav"), "--export-profile", "meetings", "--title", "Team sync"]) == 0
    err = capsys.readouterr().err
    assert (rec / "plain.json").exists() and calls == ["plain.wav"]                  # the transcript is written as usual
    assert any(l.startswith("created ") for l in err.splitlines()) and "wrote " in err
    (note,) = (vault / "Meetings").iterdir()
    assert note.name.endswith(" - Team sync.md") and "SPEAKER_00 **00:00:00** Hello there." in note.read_text()


def test_several_files_get_a_title_each_from_their_file_names(env):
    vault, rec, calls = env
    files = [str(rec / "2026-09-23 Weekly T3.wav"), str(rec / "2026-09-24 10-00-00.wav")]
    assert main(["transcribe", *files, "--export-profile", "meetings"]) == 0
    assert notes(vault) == ["2026-09-23 - Weekly T3.md", "2026-09-24 - Recording.md"]  # a timestamp-only name becomes "Recording"
    assert calls == ["2026-09-23 Weekly T3.wav", "2026-09-24 10-00-00.wav"]


def test_the_shorthand_form_works_too(env):
    vault, rec, calls = env
    assert main([str(rec / "2026-09-23 Weekly T3.wav"), "--export-profile", "meetings"]) == 0
    assert notes(vault) == ["2026-09-23 - Weekly T3.md"]


def test_a_bad_request_fails_before_any_transcription(env):
    vault, rec, calls = env
    with pytest.raises(SystemExit, match="no profile 'nope'"):
        main(["transcribe", str(rec / "plain.wav"), "--export-profile", "nope"])
    with pytest.raises(SystemExit, match="one note, but several files"):
        main(["transcribe", str(rec / "plain.wav"), str(rec / "2026-09-23 Weekly T3.wav"),
              "--export-profile", "meetings", "--title", "Same"])
    with pytest.raises(SystemExit, match="only used with --export-profile"):
        main(["transcribe", str(rec / "plain.wav"), "--title", "Orphan"])
    assert calls == [] and not (rec / "plain.json").exists()                           # nothing slow ran


def test_a_failed_export_keeps_the_transcript_continues_and_exits_nonzero(env, capsys):
    vault, rec, calls = env
    code = main(["transcribe", str(rec / "plain.wav"), str(rec / "2026-09-23 Weekly T3.wav"), "--export-profile", "broken"])
    err = capsys.readouterr().err
    assert code == 1 and calls == ["plain.wav", "2026-09-23 Weekly T3.wav"]            # the second file was still processed
    assert (rec / "plain.json").exists() and (rec / "2026-09-23 Weekly T3.json").exists()
    assert err.count("export failed:") == 2 and "template not found" in err and "howl export" in err
    assert not (vault / "Broken").exists()


def test_without_the_flag_nothing_is_exported(env):
    vault, rec, calls = env
    assert main(["transcribe", str(rec / "plain.wav")]) == 0
    assert not (vault / "Meetings").exists() and (rec / "plain.json").exists()


def test_running_again_replaces_the_block_instead_of_duplicating_it(env, capsys):
    vault, rec, calls = env
    args = ["transcribe", str(rec / "2026-09-23 Weekly T3.wav"), "--export-profile", "meetings"]
    assert main(args) == 0
    capsys.readouterr()
    assert main(args) == 0
    assert "replaced the earlier transcript" in capsys.readouterr().err
    (note,) = (vault / "Meetings").iterdir()
    assert note.read_text().count("howl:begin") == 1


def test_retranscribing_keeps_the_earlier_result_instead_of_destroying_it(env, capsys):
    vault, rec, calls = env
    target = str(rec / "plain.wav")
    assert main(["transcribe", target]) == 0
    first = (rec / "plain.json").read_text()
    assert not (rec / "plain.json.previous").exists()                  # nothing to keep the first time
    (rec / "plain.json").write_text(first.replace('"SPEAKER_00"', '"SPEAKER_00"') + " ")   # stand-in for the user's edits
    edited = (rec / "plain.json").read_text()
    capsys.readouterr()
    assert main(["transcribe", target]) == 0
    assert (rec / "plain.json.previous").read_text() == edited          # the edited version survived
    assert "kept the earlier result as plain.json.previous" in capsys.readouterr().err
