"""The batch screen: per-file output and profile, 'same for all', 'same as previous', titles, validation."""
import asyncio
from pathlib import Path

import pytest
from textual.app import App
from textual.widgets import Button, DataTable, Static

from howl.batch import BatchScreen, short
from howl.browser import BrowserScreen
from howl.export import default_title
from howl.modals import ChoiceModal, InputModal


class Host(App):
    def __init__(self, files, default_out=None, profiles=("meetings", "clients")):
        super().__init__()
        self.args, self.result = (files, default_out, list(profiles)), "unset"

    def on_mount(self):
        self.push_screen(BatchScreen(*self.args), lambda r: setattr(self, "result", r))


@pytest.fixture
def files(tmp_path):
    rec = tmp_path / "rec"
    rec.mkdir()
    (tmp_path / "out1").mkdir()
    (tmp_path / "out2").mkdir()
    out = []
    for n in ("2026-09-23 10-00-34.mp4", "2026-09-24 Weekly T3.mp4", "interview.wav"):
        (rec / n).write_text("x")
        out.append(rec / n)
    return out


def drive(files, steps, size=(120, 36), **kw):
    async def go():
        app = Host(files, **kw)
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            await steps(app, app.screen, pilot)
        return app.result
    return asyncio.run(go())


def cells(screen, col):
    t = screen.query_one("#rows", DataTable)
    return [str(t.get_cell(str(i), col)) for i in range(1, t.row_count + 1)]


def status(screen):
    return str(screen.query_one("#status", Static).render())


async def settle(pilot):
    await pilot.pause()
    await pilot.pause()


def test_rows_start_with_the_forms_output_no_profile_and_a_title_from_the_file_name(files, tmp_path):
    async def steps(app, s, pilot):
        assert cells(s, "file") == [f.name for f in files]
        assert cells(s, "out") == ["next to recording"] * 3 and cells(s, "profile") == ["-"] * 3
        assert [i.title for i in s.items] == ["Recording", "Weekly T3", "interview"]
        assert "3 recordings" in status(s)
    drive(files, steps)

    async def steps2(app, s, pilot):
        assert cells(s, "out") == [short(tmp_path / "out1")] * 3
    drive(files, steps2, default_out=tmp_path / "out1")


def test_set_one_files_output_with_the_browser(files, tmp_path):
    async def steps(app, s, pilot):
        await pilot.press("down", "o")                                # second row
        await settle(pilot)
        assert isinstance(app.screen, BrowserScreen) and app.screen.mode == "dir"
        assert app.screen.cwd == files[1].parent.resolve()            # opens where the recording is
        await pilot.press("escape")                                   # cancel changes nothing
        await settle(pilot)
        assert cells(s, "out") == ["next to recording"] * 3
        await pilot.press("o")
        await settle(pilot)
        await pilot.press("left", "up", "enter")                      # up to tmp_path (cursor on rec/), one up = out2
        await settle(pilot)
        assert s.items[1].out_dir == (tmp_path / "out2").resolve()
        assert s.items[0].out_dir is None and s.items[2].out_dir is None     # only the highlighted row changed
    drive(files, steps)


def test_set_output_for_all(files, tmp_path):
    async def steps(app, s, pilot):
        await pilot.press("O")
        await settle(pilot)
        await pilot.press("left", "up", "up", "enter")                # up to tmp_path (cursor on rec/), two up = out1
        await settle(pilot)
        assert [i.out_dir for i in s.items] == [(tmp_path / "out1").resolve()] * 3
        assert cells(s, "out") == [short((tmp_path / "out1").resolve())] * 3
    drive(files, steps)


def test_choose_a_profile_for_one_row_and_for_all(files):
    async def steps(app, s, pilot):
        await pilot.press("p")
        await settle(pilot)
        assert isinstance(app.screen, ChoiceModal)
        assert [o.id for o in app.screen.query_one("OptionList").options] == ["__none__", "meetings", "clients"]
        await pilot.press("down", "enter")                            # "meetings"
        await settle(pilot)
        assert cells(s, "profile") == ["meetings", "-", "-"] and cells(s, "title")[0] == "Recording"
        assert "1 will be exported" in status(s)
        await pilot.press("P")
        await settle(pilot)
        await pilot.press("down", "down", "enter")                    # "clients"
        await settle(pilot)
        assert cells(s, "profile") == ["clients"] * 3
        await pilot.press("p")
        await settle(pilot)
        await pilot.press("enter")                                    # "(no export)" clears just this row
        await settle(pilot)
        assert cells(s, "profile") == ["-", "clients", "clients"]
    drive(files, steps)


def test_same_as_previous_and_fill_down(files, tmp_path):
    async def steps(app, s, pilot):
        s.items[0].out_dir, s.items[0].profile = tmp_path / "out1", "meetings"
        s.say()
        await pilot.press("d")                                        # first row: nothing above it
        assert "nothing above" in status(s)
        await pilot.press("down", "d")                                # copy row 1 onto row 2 (not its title)
        assert (s.items[1].out_dir, s.items[1].profile) == (tmp_path / "out1", "meetings")
        assert s.items[1].title == "Weekly T3" and s.items[2].profile is None
        s.items[1].profile = "clients"
        await pilot.press("up", "D")                                  # fill down from row 1
        assert [(i.out_dir, i.profile) for i in s.items] == [(tmp_path / "out1", "meetings")] * 3
        assert [i.title for i in s.items] == ["Recording", "Weekly T3", "interview"]        # titles stay per file
    drive(files, steps)


def test_edit_title_reset_and_remove(files, tmp_path):
    async def steps(app, s, pilot):
        await pilot.press("t")
        await settle(pilot)
        assert isinstance(app.screen, InputModal) and app.screen.value == "Recording"
        await pilot.press("end", "ctrl+u", *"Team  sync", "enter")    # extra spaces are collapsed
        await settle(pilot)
        assert s.items[0].title == "Team sync"
        s.items[0].profile, s.items[0].out_dir = "meetings", tmp_path / "out1"
        await pilot.press("r")                                        # back to the form's defaults
        assert (s.items[0].out_dir, s.items[0].profile, s.items[0].title) == (None, None, "Recording")
        await pilot.press("down", "x")
        assert cells(s, "file") == [files[0].name, files[2].name] and "2 recordings" in status(s)
        await pilot.press("x", "x")
        assert s.items == [] and s.query_one("#add", Button).disabled
        await pilot.press("x", "p", "t", "d", "D", "o")               # every key on an empty list is a harmless no-op
    drive(files, steps)


def test_confirm_returns_the_items_and_cancel_returns_none(files, tmp_path):
    async def steps(app, s, pilot):
        s.items[0].profile = "meetings"
        s.items[0].out_dir = tmp_path / "out2"
        await pilot.press("enter")
    items = drive(files, steps)
    assert [(i.path.name, i.out_dir, i.profile, i.title) for i in items] == [
        (files[0].name, tmp_path / "out2", "meetings", "Recording"),
        (files[1].name, None, None, "Weekly T3"), (files[2].name, None, None, "interview")]

    async def cancel(app, s, pilot):
        await pilot.press("escape")
    assert drive(files, cancel) is None

    async def button(app, s, pilot):
        await pilot.click("#add")
    assert len(drive(files, button)) == 3


def test_a_row_that_exports_must_have_a_meeting_name(files):
    async def steps(app, s, pilot):
        s.items[1].profile = "meetings"
        await pilot.press("down", "t")
        await settle(pilot)
        await pilot.press("end", "ctrl+u", "enter")                   # blank name
        await settle(pilot)
        await pilot.press("ctrl+s")
        await settle(pilot)
        assert isinstance(app.screen, BatchScreen) and "has no meeting name" in status(s)
        assert app.result == "unset"
        await pilot.press("t")
        await settle(pilot)
        await pilot.press(*"Weekly", "enter")
        await settle(pilot)
        s.profiles = []                                               # the profile disappeared meanwhile
        await pilot.press("ctrl+s")
        await settle(pilot)
        assert "no longer exists" in status(s) and app.result == "unset"
        s.profiles = ["meetings"]
        await pilot.press("ctrl+s")
    assert len(drive(files, steps)) == 3


def test_no_profiles_explains_how_to_make_one(files):
    async def steps(app, s, pilot):
        await pilot.press("p")
        await settle(pilot)
        assert isinstance(app.screen, BatchScreen) and "No export profiles yet" in status(s)
        await pilot.press("P")
        await settle(pilot)
        assert "No export profiles yet" in status(s)
    drive(files, steps, profiles=[])


def test_default_titles_from_file_names():
    cases = {"2026-09-23 10-00-34.mp4": "Recording", "2026-09-23 Weekly T3.mp4": "Weekly T3", "standup.mp4": "standup",
             "2026-09-23_14.30 - Client call.wav": "Client call", "Quarterly_review.m4a": "Quarterly review"}
    assert {n: default_title(Path(n)) for n in cases} == cases
    assert default_title(Path("2026-01-01.mp4"), fallback="Meeting") == "Meeting"


def test_the_batch_screen_fits_an_80x24_terminal(files):
    async def steps(app, s, pilot):
        for wid in ("#rows", "#status", "#add", "#cancel"):
            r = s.query_one(wid).region
            assert r.height > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
    drive(files, steps, size=(80, 24))
