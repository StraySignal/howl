"""The remembered list of transcripts: recording, exports, forgetting, importing, and surviving a damaged file."""
import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from howl import history
from howl.cli import main
from howl.export import execute, plan_export
from howl.history import Entry
from howl.profiles import Profile
from howl.session import Session
from howl.transcript import make_section


def result(source="m.mp4"):
    return {"source": source, "model": "small", "language": "en",
            "speakers": {"SPEAKER_00": {"name": "Alice", "score": None, "manual": True}}, "embeddings": {},
            "utterances": [make_section("SPEAKER_00", [{"start": 0, "end": 2, "text": "Hello."}])]}


def make(tmp_path, name="m", source="m.mp4"):
    p = tmp_path / f"{name}.json"
    p.write_text(json.dumps(result(source)))
    return p


def test_record_lists_newest_first_and_refreshes_instead_of_duplicating(tmp_path):
    a, b = make(tmp_path, "a"), make(tmp_path, "b")
    history.record(a, "a.mp4", "small", datetime(2026, 1, 1, 9, 0))
    history.record(b, "b.mp4", "medium", datetime(2026, 2, 1, 9, 0))
    assert [Path(e.path).name for e in history.load()] == ["b.json", "a.json"]
    history.record(a, "a.mp4", "large-v3", datetime(2026, 3, 1, 9, 0))              # transcribed again
    entries = history.load()
    assert [Path(e.path).name for e in entries] == ["a.json", "b.json"] and entries[0].model == "large-v3"
    assert entries[0].when == "2026-03-01T09:00:00" and all(e.exists for e in entries)


def test_exports_are_remembered_once_each_and_survive_a_retranscribe(tmp_path):
    a = make(tmp_path)
    history.record(a, "m.mp4", "small")
    history.record_export(a, "/vault/Meetings/one.md")
    history.record_export(a, "/vault/Meetings/one.md")                               # the same note again: not listed twice
    history.record_export(a, "/vault/Meetings/two.md")
    history.record(a, "m.mp4", "small")
    assert history.load()[0].exports == ["/vault/Meetings/one.md", "/vault/Meetings/two.md"]
    history.record_export(tmp_path / "never-recorded.json", "/vault/x.md")           # an export of an unlisted result lists it too
    assert len(history.load()) == 2


def test_forget_removes_only_the_entry_never_the_file(tmp_path):
    a = make(tmp_path)
    history.record(a, "m.mp4")
    assert history.forget(a) is True and history.load() == [] and a.exists()
    assert history.forget(a) is False


def test_a_missing_result_stays_listed_but_flagged(tmp_path):
    a = make(tmp_path)
    history.record(a, "m.mp4")
    a.unlink()
    (entry,) = history.load()
    assert entry.exists is False


def test_ensure_adds_an_unlisted_result_dated_by_its_file_and_only_once(tmp_path):
    a = make(tmp_path, source="talk.mp4")
    os.utime(a, (1_700_000_000, 1_700_000_000))
    assert history.ensure(a) is True and history.ensure(a) is False
    (e,) = history.load()
    assert e.source == "talk.mp4" and e.when.startswith("2023-11-1")
    assert history.ensure(tmp_path / "nope.json") is False
    junk = tmp_path / "junk.json"
    junk.write_text("not json")
    assert history.ensure(junk) is False and len(history.load()) == 1


def test_import_folder_finds_howl_results_only_and_is_repeatable(tmp_path):
    (tmp_path / "deep" / "er").mkdir(parents=True)
    make(tmp_path, "top")
    (tmp_path / "deep" / "er" / "x.json").write_text(json.dumps(result()))
    (tmp_path / "deep" / "other.json").write_text(json.dumps({"hello": "world"}))        # somebody else's JSON
    (tmp_path / "deep" / "bad.json").write_text("{nope")
    (tmp_path / "top.json.orig").write_text(json.dumps(result()))                         # backups aren't results
    assert history.import_folder(tmp_path) == 2
    assert history.import_folder(tmp_path) == 0
    assert history.import_folder(tmp_path / "deep", recursive=False) == 0                 # already listed, and not recursive anyway
    assert sorted(Path(e.path).name for e in history.load()) == ["top.json", "x.json"]


def test_a_damaged_history_file_is_set_aside_not_fatal(tmp_path):
    history.history_path().parent.mkdir(parents=True, exist_ok=True)
    history.history_path().write_text("{this is not json")
    assert history.load() == []
    assert list(history.history_path().parent.glob("history.json.damaged-*"))
    history.record(make(tmp_path), "m.mp4")                                               # and recording works again straight away
    assert len(history.load()) == 1


def test_unknown_fields_from_a_newer_version_are_ignored(tmp_path):
    history.history_path().parent.mkdir(parents=True, exist_ok=True)
    history.history_path().write_text(json.dumps({"version": 9, "entries": [
        {"path": "/x/y.json", "source": "y.mp4", "when": "2026-01-01T00:00:00", "model": "small", "exports": [], "future": 1}]}))
    assert [e.source for e in history.load()] == ["y.mp4"]


# ---- the places that record ----------------------------------------------------------------------------------------

def test_transcribe_records_the_result(tmp_path, monkeypatch):
    import contextlib
    from howl import pipeline
    rec = tmp_path / "rec"
    rec.mkdir()
    (rec / "talk.wav").write_text("x")

    @contextlib.contextmanager
    def wav(src):
        yield Path(src)

    monkeypatch.setattr("howl.audio.decoded_wav", wav)
    monkeypatch.setattr(pipeline, "transcribe_words", lambda *a, **k: ([{"start": 0, "end": 1, "word": " Hi."}], "en"))
    monkeypatch.setattr(pipeline, "diarize", lambda *a, **k: ([{"start": 0, "end": 1, "speaker": "SPEAKER_00"}], {}))
    monkeypatch.setattr(pipeline, "resolve_device", lambda requested: "cpu")
    assert main(["transcribe", str(rec / "talk.wav"), "--model", "tiny"]) == 0
    (e,) = history.load()
    assert Path(e.path) == (rec / "talk.json").resolve() and e.source == "talk.wav" and e.model == "tiny"


def test_exporting_records_the_note(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    js = make(tmp_path)
    plan = plan_export(Session(js), Profile(name="p", root=vault, note_path="N/{date} - {title}.md", audio=False), "Standup")
    execute(plan)
    (e,) = history.load()
    assert Path(e.path) == js.resolve() and e.exports == [str(plan.note)]
