"""The Export profiles list: edit, new, copy, delete, and broken profiles that must stay fixable."""
import asyncio
from pathlib import Path

import pytest
from textual.widgets import Button, DataTable, Input, Select, Static

from howl.menu_screen import MenuScreen
from howl.modals import ChoiceModal
from howl.profile_editor import ProfileEditor
from howl.profiles import load_profiles, load_profiles_lenient, profiles_path
from howl.profiles_screen import ProfilesScreen
from howl.tui import HowlApp


@pytest.fixture
def cfg(tmp_path):
    (tmp_path / "vault").mkdir()
    p = profiles_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f'''# my profiles
[profiles.meetings]
root = "{tmp_path}/vault"
note_path = "Meetings/{{date}} - {{title}}.md"
template = "templates/Meeting.md"

[profiles.clients]
root = "{tmp_path}/vault"
mode = "new"
audio = false
''')
    return p


def drive(steps, key="e", size=(120, 36)):
    async def go():
        app = HowlApp()
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            await pilot.press(key)
            await pilot.pause()
            await steps(app, app.screen, pilot)
    asyncio.run(go())


async def settle(pilot):
    await pilot.pause()
    await pilot.pause()


def rows(screen):
    t = screen.query_one("#profiles", DataTable)
    return [[str(t.get_cell_at((r, c))) for c in range(len(t.columns))] for r in range(t.row_count)]


def text(screen, wid):
    return str(screen.query_one(wid, Static).render())


def test_lists_each_profile_with_where_it_goes_and_how(cfg, tmp_path):
    async def steps(app, s, pilot):
        assert isinstance(s, ProfilesScreen)
        r = rows(s)
        assert [x[0] for x in r] == ["meetings", "clients"]
        assert r[0][1:] == [str(tmp_path / "vault"), "Meetings/{date} - {title}.md", "auto", "templates/Meeting.md", "m4a 48k"]
        assert r[1][3:] == ["new", "-", "off"] and s.sub_title == "export profiles: 2"
    drive(steps)


def test_enter_edits_and_the_list_shows_the_change(cfg):
    async def steps(app, s, pilot):
        await pilot.press("enter")
        await settle(pilot)
        ed = app.screen
        assert isinstance(ed, ProfileEditor) and ed.query_one("#name", Input).value == "meetings"
        ed.query_one("#f-note_path", Input).value = "Inbox/{date} - {title}.md"
        await pilot.pause()
        await pilot.press("ctrl+s")
        await settle(pilot)
        assert isinstance(app.screen, ProfilesScreen) and rows(app.screen)[0][2] == "Inbox/{date} - {title}.md"
    drive(steps)


def test_n_creates_a_new_profile_which_is_then_selected(cfg, tmp_path):
    async def steps(app, s, pilot):
        await pilot.press("n")
        await settle(pilot)
        ed = app.screen
        assert isinstance(ed, ProfileEditor) and ed.query_one("#name", Input).value == "" and ed.query_one("#save", Button).disabled
        ed.query_one("#name", Input).value = "interviews"
        ed.query_one("#f-root", Input).value = str(tmp_path / "vault")
        await pilot.pause()
        await pilot.press("ctrl+s")
        await settle(pilot)
        assert [x[0] for x in rows(app.screen)] == ["meetings", "clients", "interviews"]
        assert app.screen.current() == "interviews"
        assert "interviews" in load_profiles()
    drive(steps)


def test_c_copies_the_highlighted_profile_under_a_new_name(cfg):
    async def steps(app, s, pilot):
        await pilot.press("c")
        await settle(pilot)
        ed = app.screen
        assert ed.query_one("#name", Input).value == "" and ed.query_one("#f-template", Input).value == "templates/Meeting.md"
        ed.query_one("#name", Input).value = "meetings-copy"
        await pilot.pause()
        await pilot.press("ctrl+s")
        await settle(pilot)
        assert [x[0] for x in rows(app.screen)] == ["meetings", "clients", "meetings-copy"]
        assert load_profiles()["meetings-copy"].template == "templates/Meeting.md"
    drive(steps)


def test_d_asks_before_deleting_and_keeps_a_backup(cfg):
    async def steps(app, s, pilot):
        await pilot.press("down", "d")                                # clients
        await settle(pilot)
        assert isinstance(app.screen, ChoiceModal)
        await pilot.press("down", "enter")                            # "Keep it"
        await settle(pilot)
        assert [x[0] for x in rows(app.screen)] == ["meetings", "clients"]
        await pilot.press("d")
        await settle(pilot)
        await pilot.press("enter")                                    # "Delete it"
        await settle(pilot)
        assert [x[0] for x in rows(app.screen)] == ["meetings"] and list(load_profiles()) == ["meetings"]
        assert cfg.with_name("profiles.toml.bak").exists() and "# my profiles" in cfg.read_text()
        await pilot.press("d")
        await settle(pilot)
        await pilot.press("enter")
        await settle(pilot)
        assert rows(app.screen) == [] and "No export profiles yet" in text(app.screen, "#hint")
    drive(steps)


def test_empty_state_explains_what_a_profile_is(tmp_path):
    async def steps(app, s, pilot):
        assert rows(s) == [] and "Press n to make one" in text(s, "#hint")
        await pilot.press("e", "c", "d")                              # nothing highlighted: harmless
        await pilot.pause()
        assert isinstance(app.screen, ProfilesScreen)
    drive(steps)


def test_a_broken_profile_is_listed_with_its_problem_and_can_be_repaired(cfg, tmp_path):
    cfg.write_text(cfg.read_text() + f'''
[profiles.broken]
root = "{tmp_path}/vault"
mode = "sideways"
colour = "red"
''')

    async def steps(app, s, pilot):
        r = rows(s)
        assert [x[0] for x in r] == ["meetings", "clients", "broken"] and r[2][1] == "(invalid)" and "unknown setting(s): colour" in r[2][2]
        assert "broken" not in load_profiles_lenient()[0] and "broken" in load_profiles_lenient()[1]
        await pilot.press("down", "down", "enter")                    # open the broken one: this used to crash the editor
        await settle(pilot)
        ed = app.screen
        assert isinstance(ed, ProfileEditor) and ed.query_one("#f-mode", Select).value == "auto"       # reset to the default
        msgs = " ".join(n.message for n in app._notifications)
        assert "Reset invalid setting(s)" in msgs and "'sideways'" in msgs and "colour" in msgs
        await pilot.press("ctrl+s")
        await settle(pilot)
        assert isinstance(app.screen, ProfilesScreen) and rows(app.screen)[2][1] == str(tmp_path / "vault")   # valid now
        text_now = cfg.read_text()
        assert "colour" not in text_now and "sideways" not in text_now and "# my profiles" in text_now
        assert load_profiles_lenient()[1] == {}
    drive(steps)


def test_a_broken_profile_can_be_deleted(cfg, tmp_path):
    cfg.write_text(cfg.read_text() + '\n[profiles.junk]\nnote_path = "x.md"\n')            # no root at all

    async def steps(app, s, pilot):
        assert rows(s)[2][0] == "junk" and "'root' is required" in rows(s)[2][2]
        await pilot.press("down", "down", "d")
        await settle(pilot)
        await pilot.press("enter")
        await settle(pilot)
        assert [x[0] for x in rows(app.screen)] == ["meetings", "clients"]
    drive(steps)


def test_a_file_that_is_not_toml_says_so_and_points_at_it(tmp_path):
    profiles_path().parent.mkdir(parents=True, exist_ok=True)
    profiles_path().write_text("[profiles.x\n")

    async def steps(app, s, pilot):
        assert rows(s) == [] and "not valid TOML" in text(s, "#error") and str(profiles_path()) in text(s, "#hint")
    drive(steps)


def test_new_export_profile_from_the_menu_opens_the_form_and_returns_to_the_menu(tmp_path):
    (tmp_path / "vault").mkdir()

    async def steps(app, s, pilot):
        assert isinstance(s, ProfileEditor)
        s.query_one("#name", Input).value = "notes"
        s.query_one("#f-root", Input).value = str(tmp_path / "vault")
        await pilot.pause()
        await pilot.press("ctrl+s")
        await settle(pilot)
        assert isinstance(app.screen, MenuScreen) and any("Saved the profile 'notes'" in n.message for n in app._notifications)
        assert "notes" in load_profiles()
        await pilot.press("n")
        await settle(pilot)
        await pilot.press("escape")                                   # cancelling saves nothing and returns to the menu
        await settle(pilot)
        assert isinstance(app.screen, MenuScreen)
    drive(steps, key="n")


def test_the_list_fits_an_80x24_terminal(cfg):
    async def steps(app, s, pilot):
        r = s.query_one("#profiles").region
        assert r.height > 0 and r.bottom <= 24 and r.right <= 80
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
    drive(steps, size=(80, 24))
