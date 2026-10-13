"""Session loading and the read-only viewer screen (headless)."""
import asyncio
import json
import sys

import pytest
from textual.widgets import DataTable, Input, Label, OptionList

from howl import tui
from howl.session import Session
from howl.tui import HowlApp
from howl.viewer import ResultScreen


def make_result(legacy: bool) -> dict:
    """Two speakers. Legacy = paragraph utterances without sentence parts (older howl versions)."""
    r = {
        "source": "meeting.mp4", "model": "small", "language": "en",
        "speakers": {"SPEAKER_00": {"name": "Alice", "score": 0.81, "manual": False},
                     "SPEAKER_01": {"name": None, "score": None, "manual": False}},
        "embeddings": {"SPEAKER_00": [1.0, 0.0]},
        "utterances": [
            {"start": 0.0, "end": 4.0, "speaker": "SPEAKER_00", "text": "Hello everyone. Let's begin."},
            {"start": 4.5, "end": 6.0, "speaker": "SPEAKER_01", "text": "Sounds good."},
        ],
    }
    if not legacy:
        from howl.transcript import split_all, upgrade_result
        upgrade_result(r)
        split_all(r)
    return r


@pytest.fixture
def result_file(tmp_path):
    p = tmp_path / "meeting.json"
    p.write_text(json.dumps(make_result(legacy=True)))
    return p


def run(coro):
    return asyncio.run(coro)


def test_legacy_result_is_split_into_sentences_in_memory_only(result_file):
    before = result_file.read_text()
    s = Session(result_file)
    assert s.upgraded and [x["text"] for x in s.sections] == ["Hello everyone.", "Let's begin.", "Sounds good."]
    assert result_file.read_text() == before  # viewing never rewrites the file


def test_session_stats_and_errors(result_file, tmp_path):
    s = Session(result_file)
    st = s.stats("SPEAKER_00")
    assert st["name"] == "Alice" and st["turns"] == 2 and st["has_voice"] and abs(st["talk"] - 4.0) < 0.01
    assert not s.stats("SPEAKER_01")["has_voice"]
    assert s.display_name("SPEAKER_01") == "SPEAKER_01"
    with pytest.raises(FileNotFoundError):
        Session(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text('{"nope": 1}')
    with pytest.raises(ValueError):
        Session(bad)


def test_media_path_falls_back_to_next_to_result(result_file):
    assert Session(result_file).media_path() is None
    (result_file.parent / "meeting.mp4").write_text("x")
    assert Session(result_file).media_path() == result_file.parent / "meeting.mp4"


def test_viewer_shows_speakers_and_sections_and_filters(result_file):
    async def go():
        app = HowlApp(str(result_file))
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
            table = app.screen.query_one("#speakers", DataTable)
            sections = app.screen.query_one("#sections", OptionList)
            assert table.row_count == 2 and sections.option_count == 3
            await pilot.press("f")  # filter to the speaker of the highlighted section
            await pilot.pause()
            assert sections.option_count == 2 and app.screen.filter_label == "SPEAKER_00"
            await pilot.press("f")
            await pilot.pause()
            assert sections.option_count == 3
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, ResultScreen)
    run(go())


def test_bad_json_arg_notifies_instead_of_crashing(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("not json")

    async def go():
        app = HowlApp(str(bad))
        async with app.run_test() as pilot:
            await pilot.pause()
            assert not isinstance(app.screen, ResultScreen)
    run(go())


def test_view_button_opens_result_after_run(result_file, monkeypatch):
    # stand-in for `howl transcribe`: reports the file it "wrote", as the real CLI does
    monkeypatch.setattr(tui, "build_command", lambda *a, **k: [
        sys.executable, "-c", f"print('wrote {result_file} (+md)')"])
    media = result_file.parent / "meeting.mp4"
    media.write_text("x")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 30)) as pilot:
            app.screen.query_one("#input", Input).value = str(media)
            await pilot.click("#add")
            await asyncio.wait_for(app.queue._task, 20)
            await pilot.pause()
            assert not app.screen.query_one("#view").disabled
            await pilot.click("#view")
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
    run(go())
