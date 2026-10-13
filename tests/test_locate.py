"""Choosing files with the browser outside the queue: finding a moved recording, and opening an old transcript."""
import asyncio
import json
from pathlib import Path

import pytest
from textual.widgets import Button, Input

from howl.browser import BrowserScreen
from howl.session import Session
from howl.transcript import make_section
from howl.tui import HowlApp
from howl.viewer import ResultScreen


class FakePlayer:
    binary, available = "fake", True

    def __init__(self):
        self.calls = []

    def play(self, media, clips):
        self.calls.append(media)

    def stop(self):
        pass


def result():
    return {"source": "meeting.mp4", "model": "small", "language": "en",
            "speakers": {"SPEAKER_00": {"name": "Alice", "score": None, "manual": True}}, "embeddings": {},
            "utterances": [make_section("SPEAKER_00", [{"start": 1.0, "end": 3.0, "text": "Hello."}])]}


@pytest.fixture
def places(tmp_path):
    rec, other = tmp_path / "rec", tmp_path / "other"
    rec.mkdir(); other.mkdir()
    js = rec / "meeting.json"
    js.write_text(json.dumps(result()))                      # its recording (meeting.mp4) isn't next to it
    (other / "found.mp4").write_text("x")
    (other / "notes.txt").write_text("x")
    return tmp_path, js, other / "found.mp4"


def drive_viewer(js, steps):
    async def go():
        app = HowlApp(str(js))
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, ResultScreen)
            fake = screen.player = FakePlayer()
            await steps(app, screen, pilot, fake)
    asyncio.run(go())


def test_a_missing_recording_is_found_with_the_browser_played_and_remembered(places):
    tmp, js, found = places

    async def steps(app, screen, pilot, fake):
        await pilot.press("p")
        await pilot.pause()
        b = app.screen
        assert isinstance(b, BrowserScreen) and b.cwd == js.parent.resolve()          # opens where the transcript is
        await pilot.press("left", "up", "right", "enter")                             # rec/ -> tmp; other/ is above rec/; into it; found.mp4
        await pilot.pause()
        assert isinstance(app.screen, ResultScreen) and fake.calls == [found.resolve()]   # chosen, and played straight away
        assert json.loads(js.read_text())["source_path"] == str(found.resolve())      # remembered in the result file
        await pilot.press("p")
        await pilot.pause()
        assert isinstance(app.screen, ResultScreen) and len(fake.calls) == 2          # no browser the second time
    drive_viewer(js, steps)
    assert Session(js).media_path() == found.resolve()                                # a later session finds it too
    assert (js.parent / "meeting.json.orig").exists()


def test_a_folder_is_refused_and_notes_are_not_offered(places):
    tmp, js, found = places

    async def steps(app, screen, pilot, fake):
        await pilot.press("p")
        await pilot.pause()
        await pilot.press("left")                                                     # up to tmp: other/ and rec/ (rec highlighted)
        assert [e.path.name for e in app.screen.entries] == ["other", "rec"]
        await pilot.press("enter")                                                    # Enter on a folder
        await pilot.pause()
        assert fake.calls == [] and any("not a folder" in n.message for n in app._notifications)
        await pilot.press("p")                                                        # try again; look inside other/
        await pilot.pause()
        await pilot.press("left", "up", "right")
        assert [e.path.name for e in app.screen.entries] == ["found.mp4"]            # notes.txt isn't offered: recordings only
        await pilot.press("escape")
    drive_viewer(js, steps)


def test_L_repoints_the_recording_even_when_one_was_found(places):
    tmp, js, found = places
    (js.parent / "meeting.mp4").write_text("old")                                     # a recording IS found next to the result

    async def steps(app, screen, pilot, fake):
        await pilot.press("L")
        await pilot.pause()
        assert isinstance(app.screen, BrowserScreen) and app.screen.cwd == js.parent.resolve()   # starts beside the current one
        await pilot.press("left", "up", "right", "enter")
        await pilot.pause()
        assert fake.calls == []                                                       # L only locates; it doesn't play
        await pilot.press("p")
        await pilot.pause()
        assert fake.calls == [found.resolve()]                                        # now playback uses the chosen file
    drive_viewer(js, steps)


def test_locate_media_on_the_session(places):
    tmp, js, found = places
    s = Session(js)
    assert s.media_path() is None
    assert "isn't a file" in s.locate_media(tmp / "nope.mp4")
    assert s.media_path() is None and "source_path" not in json.loads(js.read_text())       # nothing saved on failure
    assert "found.mp4" in s.locate_media(found)
    assert s.media_path() == found.resolve() and json.loads(js.read_text())["source_path"] == str(found.resolve())
    assert not s.can_undo                                                                  # not an undoable edit


# ---- the queue screen's "Open result…" -------------------------------------------------------------------------

def test_open_result_button_browses_for_a_transcript(places):
    tmp, js, found = places
    (js.parent / "bad.json").write_text("not json")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            app.screen.query_one("#output", Input).value = str(js.parent)                    # with no jobs, it opens at the output folder
            await pilot.click("#open-result")
            await pilot.pause()
            b = app.screen
            assert isinstance(b, BrowserScreen) and b.cwd == js.parent.resolve()
            assert [e.path.name for e in b.entries] == ["bad.json", "meeting.json"]    # only .json files are offered
            await pilot.press("down", "enter")                                         # meeting.json
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
            await pilot.press("escape")
            await pilot.pause()
            await pilot.pause(0.3)
            await pilot.click("#open-result")                                          # a file that isn't a transcript
            await pilot.pause()
            await pilot.press("enter")                                                 # bad.json
            await pilot.pause()
            assert not isinstance(app.screen, ResultScreen) and any("Can't open bad.json" in n.message for n in app._notifications)
            await pilot.pause(0.3)
            await pilot.click("#open-result")                                          # a folder
            await pilot.pause()
            await pilot.press("left", "enter")
            await pilot.pause()
            assert any("not a folder" in n.message for n in app._notifications)
    asyncio.run(go())


def test_the_new_button_fits_an_80x24_terminal():
    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            for wid in ("#cancel", "#view", "#remove", "#open-result"):
                r = app.screen.query_one(wid).region
                assert r.height > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
    asyncio.run(go())
