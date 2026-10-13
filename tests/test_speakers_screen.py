"""The Speaker library screen, plus the library's rename and the CLI command that matches it."""
import asyncio
import json
from pathlib import Path

import pytest
from textual.widgets import DataTable, Input, Static

from howl.browser import BrowserScreen
from howl.cli import main
from howl.library import SpeakerLibrary
from howl.menu_screen import MenuScreen
from howl.modals import ChoiceModal, InputModal
from howl.speakers_screen import SpeakersScreen
from howl.tui import HowlApp

A, B = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]


@pytest.fixture
def lib():
    library = SpeakerLibrary()
    library.enroll("Alice", A, source="/r/mon.json#SPEAKER_00")
    library.enroll("Alice", [0.9, 0.1, 0.0], source="/r/tue.json#SPEAKER_01")
    library.enroll("Bob", B)                                           # an early-format sample with no source
    return library


def drive(steps, size=(120, 36)):
    async def go():
        app = HowlApp()
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            await pilot.press("s")
            await pilot.pause()
            assert isinstance(app.screen, SpeakersScreen)
            await steps(app, app.screen, pilot)
    asyncio.run(go())


async def settle(pilot):
    await pilot.pause()
    await pilot.pause()


def rows(screen):
    t = screen.query_one("#people", DataTable)
    return [[str(t.get_cell_at((r, c))) for c in range(len(t.columns))] for r in range(t.row_count)]


def hint(screen):
    return str(screen.query_one("#hint", Static).render())


# ---- the library operations ------------------------------------------------------------------------------------

def test_rename_moves_the_samples_and_combines_when_the_name_exists(lib):
    assert lib.rename("Bob", "Robert") == 1
    assert SpeakerLibrary().names() == ["Alice", "Robert"]
    assert lib.rename("Robert", "Alice") == 3                                # combined with the existing Alice
    assert SpeakerLibrary().names() == ["Alice"] and SpeakerLibrary().sample_count("Alice") == 3
    assert lib.rename("Alice", "Alice") == 3                                 # same name: nothing to do
    with pytest.raises(KeyError):
        lib.rename("Nobody", "X")
    with pytest.raises(ValueError):
        lib.rename("Alice", "  ")


def test_sources_lists_the_recordings_a_voice_came_from(lib):
    assert lib.sources("Alice") == ["mon.json", "tue.json"] and lib.sources("Bob") == [] and lib.sources("Nobody") == []


def test_cli_rename(lib, capsys):
    assert main(["speakers", "rename", "Bob", "Robert"]) == 0
    assert "Bob is now Robert" in capsys.readouterr().out and "Robert" in SpeakerLibrary().names()
    with pytest.raises(SystemExit, match="no such speaker: Zed"):
        main(["speakers", "rename", "Zed", "Q"])
    with pytest.raises(SystemExit, match="usage"):
        main(["speakers", "rename", "Alice"])


# ---- the screen ------------------------------------------------------------------------------------------------

def test_lists_each_person_with_samples_and_where_they_came_from(lib):
    async def steps(app, s, pilot):
        assert rows(s) == [["Alice", "2", "2"], ["Bob", "1", "-"]]
        assert s.sub_title == "speaker library: 2 people, 3 voice samples"
        assert "voice fingerprints" in hint(s) and str(lib.path) in hint(s)
    drive(steps)


def test_empty_library_explains_how_people_get_here():
    async def steps(app, s, pilot):
        assert rows(s) == [] and "Nobody yet" in hint(s) and "press n in the viewer" in hint(s)
        await pilot.press("r", "d", "x")                                   # nothing to act on: harmless / explained
        await pilot.pause()
        assert isinstance(app.screen, SpeakersScreen) and any("empty" in n.message for n in app._notifications)
    drive(steps)


def test_enter_shows_which_recordings_a_voice_came_from(lib):
    async def steps(app, s, pilot):
        await pilot.press("enter")
        await pilot.pause()
        assert any("mon.json, tue.json" in n.message for n in app._notifications)
        await pilot.press("down", "enter")
        await pilot.pause()
        assert any("Bob: samples with no recorded source" in n.message for n in app._notifications)
    drive(steps)


def test_rename_through_the_dialog(lib):
    async def steps(app, s, pilot):
        await pilot.press("down", "r")                                     # Bob
        await settle(pilot)
        assert isinstance(app.screen, InputModal) and app.screen.value == "Bob"
        await pilot.press("end", "ctrl+u", *"Robert", "enter")
        await settle(pilot)
        assert [r[0] for r in rows(app.screen)] == ["Alice", "Robert"] and app.screen.current() == "Robert"
        assert SpeakerLibrary().names() == ["Alice", "Robert"]
    drive(steps)


def test_renaming_to_an_existing_name_asks_before_combining(lib):
    async def steps(app, s, pilot):
        await pilot.press("down", "r")
        await settle(pilot)
        await pilot.press("end", "ctrl+u", *"Alice", "enter")
        await settle(pilot)
        assert isinstance(app.screen, ChoiceModal) and "already in the library" in app.screen.prompt
        await pilot.press("down", "enter")                                 # Cancel
        await settle(pilot)
        assert SpeakerLibrary().names() == ["Alice", "Bob"]
        await pilot.press("r")
        await settle(pilot)
        await pilot.press("end", "ctrl+u", *"Alice", "enter")
        await settle(pilot)
        await pilot.press("enter")                                         # Combine
        await settle(pilot)
        assert rows(app.screen) == [["Alice", "3", "2"]] and SpeakerLibrary().sample_count("Alice") == 3
    drive(steps)


def test_blank_or_unchanged_names_do_nothing(lib):
    async def steps(app, s, pilot):
        await pilot.press("r")
        await settle(pilot)
        await pilot.press("enter")                                         # unchanged
        await settle(pilot)
        await pilot.press("r")
        await settle(pilot)
        await pilot.press("end", "ctrl+u", "enter")                        # blank
        await settle(pilot)
        assert SpeakerLibrary().names() == ["Alice", "Bob"] and isinstance(app.screen, SpeakersScreen)
    drive(steps)


def test_remove_asks_first(lib):
    async def steps(app, s, pilot):
        await pilot.press("d")
        await settle(pilot)
        assert isinstance(app.screen, ChoiceModal) and "2 voice samples" in app.screen.prompt
        await pilot.press("down", "enter")                                 # Keep them
        await settle(pilot)
        assert SpeakerLibrary().names() == ["Alice", "Bob"]
        await pilot.press("d")
        await settle(pilot)
        await pilot.press("enter")
        await settle(pilot)
        assert SpeakerLibrary().names() == ["Bob"] and [r[0] for r in rows(app.screen)] == ["Bob"]
    drive(steps)


def test_export_picks_a_folder_and_a_file_name_and_warns_about_privacy(lib, tmp_path):
    out = tmp_path / "usb"
    out.mkdir()

    async def steps(app, s, pilot):
        await pilot.press("x")
        await settle(pilot)
        assert isinstance(app.screen, BrowserScreen) and app.screen.mode == "dir"
        app.screen.cwd = tmp_path
        app.screen.render_columns()
        await pilot.pause()
        names = [e.path.name for e in app.screen.entries]
        await pilot.press(*(["down"] * names.index("usb")), "enter")
        await settle(pilot)
        assert isinstance(app.screen, InputModal) and app.screen.value == "howl-voices.json"
        await pilot.press("enter")
        await settle(pilot)
        data = json.loads((out / "howl-voices.json").read_text())
        assert data["format"] == "howl-speakers" and sorted(data["people"]) == ["Alice", "Bob"]
        msg = " ".join(n.message for n in app._notifications)
        assert "Exported 2 people (3 voice samples)" in msg and "voice fingerprints" in msg
        await pilot.pause(0.3)
        await pilot.press("x")                                             # again: the file exists now, so it asks
        await settle(pilot)
        app.screen.cwd = tmp_path
        app.screen.render_columns()
        await pilot.press(*(["down"] * names.index("usb")), "enter")
        await settle(pilot)
        await pilot.press("enter")
        await settle(pilot)
        assert isinstance(app.screen, ChoiceModal) and "already exists" in app.screen.prompt
    drive(steps)


def test_import_merges_a_library_exported_elsewhere(lib, tmp_path, monkeypatch):
    other = SpeakerLibrary(tmp_path / "other.json")
    other.enroll("Carol", [0.0, 0.0, 1.0], source="/x/y.json#SPEAKER_00")
    export = tmp_path / "carol.json"
    export.write_text(json.dumps(other.export_data()))
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"hello": "world"}))

    async def steps(app, s, pilot):
        await pilot.press("i")
        await settle(pilot)
        app.screen.cwd = tmp_path
        app.screen.render_columns()
        await pilot.pause()
        names = [e.path.name for e in app.screen.entries]
        await pilot.press(*(["down"] * names.index("carol.json")), "enter")
        await settle(pilot)
        assert [r[0] for r in rows(app.screen)] == ["Alice", "Bob", "Carol"]
        assert any("Imported 1 new people, 1 new voice samples" in n.message for n in app._notifications)
        await pilot.pause(0.3)
        await pilot.press("i")                                             # a file that isn't a library
        await settle(pilot)
        app.screen.cwd = tmp_path
        app.screen.render_columns()
        await pilot.pause()
        names = [e.path.name for e in app.screen.entries]
        await pilot.press(*(["down"] * names.index("bad.json")), "enter")
        await settle(pilot)
        assert any("Can't import bad.json" in n.message for n in app._notifications) and len(rows(app.screen)) == 3
    drive(steps)


def test_the_screen_fits_an_80x24_terminal(lib):
    async def steps(app, s, pilot):
        r = s.query_one("#people").region
        assert r.height > 0 and r.bottom <= 24 and r.right <= 80
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
    drive(steps, size=(80, 24))
