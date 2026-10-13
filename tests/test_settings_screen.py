"""Settings & health check, and the Guided setup menu item."""
import asyncio
import contextlib
import sys

import pytest
from textual.widgets import Button, RichLog, Select, Static

from howl import menu_screen, settings_screen
from howl.config import effective, load_config, config_path
from howl.hardware import Gpu, Hardware
from howl.menu_screen import MenuScreen
from howl.settings_screen import SettingsScreen
from howl.tui import HowlApp

RTX = Hardware("windows", "amd64", "Ryzen 7", 16, 32.0, [Gpu("NVIDIA GeForce RTX 3080", "nvidia", 10.0, "551.86", 8.6)])
LAPTOP = Hardware("linux", "x86_64", "Ryzen 5", 12, 14.0, [])


@pytest.fixture(autouse=True)
def fake_doctor(monkeypatch):
    calls = []
    monkeypatch.setattr(settings_screen, "doctor_command", lambda online: calls.append(online) or [
        sys.executable, "-c", f"print('This install'); print('  [ok] everything fine (online={online})')"])
    monkeypatch.setattr(settings_screen, "detect", lambda: RTX)
    return calls


def drive(steps, key="c", size=(110, 36)):
    async def go():
        app = HowlApp()
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            await pilot.press(key)
            await pilot.pause()
            await steps(app, app.screen, pilot)
    asyncio.run(go())


async def settle(app, pilot):
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()


def checks_text(screen):
    return "\n".join(l.text for l in screen.query_one("#checks", RichLog).lines)


def saved(screen):
    return str(screen.query_one("#saved", Static).render())


def test_shows_current_settings_the_recommendation_and_runs_the_health_check(fake_doctor):
    async def steps(app, s, pilot):
        assert isinstance(s, SettingsScreen)
        await settle(app, pilot)
        assert [s.query_one(f"#{w}", Select).value for w in ("model", "device", "compute")] == ["small", "auto", "auto"]
        assert "Recommended for this computer: large-v3 on the GPU (float16)" in str(s.query_one("#machine", Static).render())
        assert "[ok] everything fine (online=False)" in checks_text(s) and fake_doctor == [False]     # offline by default
    drive(steps)


def test_use_recommended_fills_the_form_and_only_save_keeps_it():
    async def steps(app, s, pilot):
        await settle(app, pilot)
        await pilot.click("#recommend")
        await pilot.pause()
        assert [s.query_one(f"#{w}", Select).value for w in ("model", "device", "compute")] == ["large-v3", "auto", "float16"]
        assert "Press Save to keep it" in saved(s) and load_config() == {}                           # nothing written yet
        await pilot.pause(0.3)
        await pilot.click("#save")
        await pilot.pause()
        assert load_config() == {"model": "large-v3", "device": "auto", "compute_type": "float16"}
        assert "Saved: large-v3, auto, float16" in saved(s)
    drive(steps)


def test_choices_made_by_hand_are_saved_and_used(monkeypatch):
    async def steps(app, s, pilot):
        await settle(app, pilot)
        s.query_one("#model", Select).value = "medium"
        s.query_one("#device", Select).value = "cpu"
        s.query_one("#compute", Select).value = "int8"
        await pilot.pause()
        await pilot.press("ctrl+s")
        await pilot.pause()
        assert effective() == {"model": "medium", "device": "cpu", "compute_type": "int8"}
        await pilot.press("escape")                                    # the queue and transcribe screens now default to it
        await pilot.pause()
        await pilot.press("t")
        await pilot.pause()
        assert app.screen.query_one("#model", Select).value == "medium"
    drive(steps)


def test_a_custom_model_name_already_in_the_config_is_kept_selectable():
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text('model = "large-v2"\n')

    async def steps(app, s, pilot):
        assert s.query_one("#model", Select).value == "large-v2"
    drive(steps)


def test_a_broken_config_file_is_explained_and_does_not_crash_the_screen():
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text("model = [oops")

    async def steps(app, s, pilot):
        await settle(app, pilot)
        assert [s.query_one(f"#{w}", Select).value for w in ("model", "device", "compute")] == ["small", "auto", "auto"]   # defaults shown
        await pilot.press("ctrl+s")                                    # saving would write into the same broken file
        await pilot.pause()
        assert isinstance(app.screen, SettingsScreen)
        assert "isn't valid TOML" in saved(s) and config_path().read_text() == "model = [oops"      # explained, and the file untouched
    drive(steps)


def test_rerun_and_online_checks(fake_doctor):
    async def steps(app, s, pilot):
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
        await pilot.press("o")
        await settle(app, pilot)
        assert fake_doctor == [False, False, True] and "online=True" in checks_text(s)
        await pilot.click("#recheck")
        await settle(app, pilot)
        assert "online=False" in checks_text(s)
    drive(steps)


def test_a_check_that_cannot_start_is_reported(monkeypatch):
    monkeypatch.setattr(settings_screen, "doctor_command", lambda online: ["/definitely/not/a/program"])

    async def steps(app, s, pilot):
        await settle(app, pilot)
        assert "Couldn't run the health check" in checks_text(s)
    drive(steps)


def test_all_the_controls_fit_an_80x24_terminal():
    async def steps(app, s, pilot):
        await settle(app, pilot)
        for wid in ("#machine", "#model", "#device", "#compute", "#save", "#recommend", "#recheck", "#online", "#checks"):
            r = s.query_one(wid).region
            assert r.height > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
    drive(steps, size=(80, 24))


# ---- guided setup -------------------------------------------------------------------------------------------------

def test_guided_setup_suspends_the_ui_runs_the_wizard_and_reports(monkeypatch):
    ran = []
    monkeypatch.setattr(menu_screen, "run_setup_wizard", lambda: ran.append(1) or 0)

    async def go():
        app = HowlApp()
        entered = []

        @contextlib.contextmanager
        def fake_suspend():                          # a headless test terminal can't really suspend
            entered.append(True)
            yield

        app.suspend = fake_suspend
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            await pilot.press("u")
            await pilot.pause()
            assert ran == [1] and entered == [True] and isinstance(app.screen, MenuScreen)
            assert any("Setup finished" in n.message for n in app._notifications)
            monkeypatch.setattr(menu_screen, "run_setup_wizard", lambda: 1)
            await pilot.press("u")
            await pilot.pause()
            assert any("reported problems" in n.message for n in app._notifications)
    asyncio.run(go())


def test_guided_setup_says_what_to_do_when_the_terminal_cannot_be_suspended():
    async def go():
        app = HowlApp()
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            await pilot.press("u")
            await pilot.pause()
            assert any("needs a real terminal" in n.message and "howl setup" in n.message for n in app._notifications)
            assert isinstance(app.screen, MenuScreen)
    asyncio.run(go())
