"""Viewer speaker actions (name / accept / clear / re-match / play), headless with a fake player."""
import asyncio
import json

import numpy as np
import pytest
from textual.widgets import DataTable, Input

from howl.library import SpeakerLibrary
from howl.modals import NameModal
from howl.tui import HowlApp
from howl.viewer import ResultScreen

A = np.array([1.0, 0.0, 0.0, 0.0])
B = np.array([0.0, 1.0, 0.0, 0.0])


class FakePlayer:
    binary, available = "fake", True

    def __init__(self):
        self.calls, self.stopped = [], 0

    def play(self, media, clips):
        self.calls.append((media.name, clips))

    def stop(self):
        self.stopped += 1


@pytest.fixture
def files(tmp_path):
    r = {
        "source": "meeting.mp4", "model": "small", "language": "en",
        "speakers": {"SPEAKER_00": {"name": None, "score": None, "manual": False},
                     "SPEAKER_01": {"name": None, "score": None, "manual": False}},
        "embeddings": {"SPEAKER_00": A.tolist(), "SPEAKER_01": B.tolist()},
        "utterances": [
            {"start": 0.0, "end": 4.0, "speaker": "SPEAKER_00", "text": "Hello everyone. Let's begin."},
            {"start": 4.5, "end": 6.0, "speaker": "SPEAKER_01", "text": "Sounds good."},
        ],
    }
    js = tmp_path / "meeting.json"
    js.write_text(json.dumps(r))
    (tmp_path / "meeting.mp4").write_text("x")
    return js


def cell(screen, label, col):
    t = screen.query_one("#speakers", DataTable)
    return str(t.get_cell(label, t.ordered_columns[col].key))


def drive(js, steps):
    """Open the viewer on `js` with a fake player, run `steps(app, screen, pilot, fake)`."""
    async def go():
        app = HowlApp(str(js))
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, ResultScreen)
            fake = screen.player = FakePlayer()
            await steps(app, screen, pilot, fake)
    asyncio.run(go())


def test_name_speaker_via_dialog_enrolls_and_persists(files):
    async def steps(app, screen, pilot, fake):
        await pilot.press("n")                       # sections list focused: names that section's speaker
        await pilot.pause()
        assert isinstance(app.screen, NameModal)
        await pilot.press(*"Alice", "enter")
        await pilot.pause()
        assert isinstance(app.screen, ResultScreen)
        assert cell(screen, "SPEAKER_00", 1) == "Alice" and cell(screen, "SPEAKER_00", 2) == "set"
    drive(files, steps)
    assert json.loads(files.read_text())["speakers"]["SPEAKER_00"]["name"] == "Alice"
    assert SpeakerLibrary().names() == ["Alice"]


def test_cancelled_dialog_changes_nothing(files):
    async def steps(app, screen, pilot, fake):
        await pilot.press("n")
        await pilot.pause()
        await pilot.press(*"Bob", "escape")
        await pilot.pause()
        assert isinstance(app.screen, ResultScreen) and cell(screen, "SPEAKER_00", 1) == "-"
    drive(files, steps)
    assert SpeakerLibrary().names() == [] and not (files.parent / "meeting.json.orig").exists()


def test_dialog_offers_existing_library_names(files):
    SpeakerLibrary().enroll("Alice", A)
    SpeakerLibrary().enroll("Bobby", B)

    async def steps(app, screen, pilot, fake):
        await pilot.press("n")
        await pilot.pause()
        assert app.screen.known_names == ["Alice", "Bobby"]
        await pilot.press("escape")
    drive(files, steps)


def test_rematch_accept_and_clear(files):
    SpeakerLibrary().enroll("Alice", A, source="elsewhere.json#S0")

    async def steps(app, screen, pilot, fake):
        await pilot.press("r")                       # picks Alice up from the library
        await pilot.pause()
        assert cell(screen, "SPEAKER_00", 1) == "Alice" and cell(screen, "SPEAKER_00", 2).startswith("1.0")
        await pilot.press("a")                       # accept: now enrolled from this result too
        await pilot.pause()
        assert cell(screen, "SPEAKER_00", 2) == "set"
        assert SpeakerLibrary().sample_count("Alice") == 2
        await pilot.press("x")                       # "that's not Alice"
        await pilot.pause()
        assert cell(screen, "SPEAKER_00", 1) == "-" and SpeakerLibrary().sample_count("Alice") == 1
    drive(files, steps)


def test_play_section_and_speaker_sample(files):
    async def steps(app, screen, pilot, fake):
        await pilot.press("p")                       # first section highlighted
        assert len(fake.calls) == 1 and fake.calls[0][0] == "meeting.mp4"
        (start, dur), = fake.calls[0][1]
        assert start == 0.0 and dur > 0
        await pilot.press("tab", "p")                # speakers table focused: a sample of the speaker
        assert len(fake.calls) == 2 and len(fake.calls[1][1]) == 2   # SPEAKER_00 has two sentences
        await pilot.press("s")
        assert fake.stopped >= 1
        await pilot.press("tab", "enter")            # Enter on a section plays it too
        await pilot.pause()
        assert len(fake.calls) == 3
    drive(files, steps)


def test_play_without_recording_offers_to_find_it_and_cancelling_plays_nothing(files):
    (files.parent / "meeting.mp4").unlink()

    async def steps(app, screen, pilot, fake):
        await pilot.press("p")
        await pilot.pause()
        from howl.browser import BrowserScreen
        assert isinstance(app.screen, BrowserScreen) and app.screen.mode == "files"
        assert any("wasn't found" in n.message for n in app._notifications)
        await pilot.press("escape")
        await pilot.pause()
        assert fake.calls == [] and isinstance(app.screen, ResultScreen)
    drive(files, steps)
