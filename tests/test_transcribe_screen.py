"""The Transcribe a recording screen and the progress screen that follows it."""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from textual.widgets import Button, Checkbox, Input, Label, RichLog, Select, Static

from howl import tui
from howl.browser import BrowserScreen
from howl.menu_screen import MenuScreen
from howl.modals import ChoiceModal
from howl.profiles import profiles_path
from howl.progress_screen import ProgressScreen
from howl.transcribe_screen import TranscribeScreen
from howl.transcript import make_section
from howl.tui import HowlApp
from howl.uiutil import build_command
from howl.viewer import ResultScreen


def run(coro):
    return asyncio.run(coro)


RESULT = {"source": "x.wav", "model": "small", "language": "en",
          "speakers": {"SPEAKER_00": {"name": "Alice", "score": None, "manual": True}}, "embeddings": {},
          "utterances": [make_section("SPEAKER_00", [{"start": 0, "end": 2, "text": "Hello there."}])]}


@pytest.fixture
def env(tmp_path, monkeypatch):
    rec, vault = tmp_path / "rec", tmp_path / "vault"
    rec.mkdir(); vault.mkdir()
    (rec / "2026-09-23 Weekly T3.wav").write_text("x")
    (rec / "plain.wav").write_text("x")
    (rec / "slow.wav").write_text("x")
    calls = []

    def fake(src, out, model, lang, **kw):
        calls.append({"src": src.name, "out": out, "model": model, "lang": lang, **kw})
        target = (out or src.parent) / f"{src.stem}.json"
        result = json.dumps({**RESULT, "source": src.name})              # the real pipeline records the recording's own name
        nap = 3 if "slow" in src.name else (0 if "plain" in src.name else 0.3)
        code = (f"import json, pathlib, time; pathlib.Path({str(target)!r}).write_text({json.dumps(result)});"
                f"print('hello from the log'); print('wrote {target} (+md)'); time.sleep({nap})")
        return [sys.executable, "-u", "-c", code]

    monkeypatch.setattr(tui, "build_command", fake)
    cfg = profiles_path()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(f'[profiles.meetings]\nroot = "{vault}"\nnote_path = "Meetings/{{date}} - {{title}}.md"\naudio = false\n')
    return rec, vault, calls


def drive(steps, size=(110, 36)):
    async def go():
        app = HowlApp()
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            await pilot.press("t")
            await pilot.pause()
            assert isinstance(app.screen, TranscribeScreen)
            await steps(app, app.screen, pilot)
    run(go())


async def settle(pilot):
    await pilot.pause()
    await pilot.pause()


async def done(app, pilot):
    if app.queue._task:
        await asyncio.wait_for(app.queue._task, 30)
    await pilot.pause()


def error(screen):
    return str(screen.query_one("#error", Label).render())


# ---- the form --------------------------------------------------------------------------------------------------

def test_defaults_and_the_menu_entry(env):
    async def steps(app, s, pilot):
        assert s.query_one("#fmt-md", Checkbox).value and s.query_one("#fmt-srt", Checkbox).value
        assert not s.query_one("#fmt-txt", Checkbox).value
        assert s.query_one("#profile", Select).value == "" and s.query_one("#title", Input).disabled
        assert [v for _, v in s.query_one("#profile", Select)._options] == ["", "meetings"]
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
    drive(steps)


def test_picking_a_recording_derives_the_meeting_name_until_you_type_your_own(env):
    rec, vault, calls = env

    async def steps(app, s, pilot):
        await pilot.click("#browse-rec")
        await pilot.pause()
        assert isinstance(app.screen, BrowserScreen) and app.screen.mode == "files"
        app.screen.cwd = rec
        app.screen.render_columns()
        await pilot.press("enter")                                    # first recording: "2026-09-23 Weekly T3.wav"
        await pilot.pause()
        assert s.query_one("#recording", Input).value == str(rec / "2026-09-23 Weekly T3.wav")
        assert s.query_one("#title", Input).value == "Weekly T3"       # minus the date stamp
        s.query_one("#title", Input).value = "My own name"
        await pilot.pause()
        s.query_one("#recording", Input).value = str(rec / "plain.wav")
        await pilot.pause()
        assert s.query_one("#title", Input).value == "My own name"     # a typed name is never overwritten
    drive(steps)


def test_a_folder_is_refused_with_a_pointer_to_transcribe_many(env):
    rec, vault, calls = env

    async def steps(app, s, pilot):
        await pilot.click("#browse-rec")
        await pilot.pause()
        await pilot.press("left", "enter")                            # Enter on a folder
        await pilot.pause()
        assert s.query_one("#recording", Input).value == "" and any("Transcribe many" in n.message for n in app._notifications)
        s.query_one("#recording", Input).value = str(rec)
        await pilot.click("#start")
        await settle(pilot)
        assert "Transcribe many" in error(s) and not app.queue.jobs
    drive(steps)


def test_selecting_a_profile_enables_the_meeting_name(env):
    async def steps(app, s, pilot):
        s.query_one("#profile", Select).value = "meetings"
        await settle(pilot)
        assert not s.query_one("#title", Input).disabled
        s.query_one("#profile", Select).value = ""
        await settle(pilot)
        assert s.query_one("#title", Input).disabled
    drive(steps)


# ---- validation ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("setup, message", [
    (lambda s, rec: None, "Choose a recording first."),
    (lambda s, rec: s.query_one("#recording", Input).__setattr__("value", str(rec / "gone.wav")), "Not found"),
    (lambda s, rec: (s.query_one("#recording", Input).__setattr__("value", str(rec / "plain.wav")),
                     s.query_one("#outdir", Input).__setattr__("value", str(rec / "plain.wav"))), "not a folder"),
    (lambda s, rec: (s.query_one("#recording", Input).__setattr__("value", str(rec / "plain.wav")),
                     s.query_one("#minspk", Input).__setattr__("value", "5"),
                     s.query_one("#maxspk", Input).__setattr__("value", "2")), "can't be more than"),
    (lambda s, rec: (s.query_one("#recording", Input).__setattr__("value", str(rec / "plain.wav")),
                     s.query_one("#minspk", Input).__setattr__("value", "0")), "1 or more"),
])
def test_problems_are_explained_and_nothing_starts(env, setup, message):
    rec, vault, calls = env

    async def steps(app, s, pilot):
        setup(s, rec)
        await pilot.pause()
        await pilot.click("#start")
        await settle(pilot)
        assert message in error(s) and not app.queue.jobs and isinstance(app.screen, TranscribeScreen)
    drive(steps)


def test_exporting_needs_a_meeting_name(env):
    rec, vault, calls = env

    async def steps(app, s, pilot):
        s.query_one("#recording", Input).value = str(rec / "plain.wav")
        s.query_one("#profile", Select).value = "meetings"
        await settle(pilot)
        s.query_one("#title", Input).value = ""
        await pilot.click("#start")
        await settle(pilot)
        assert "Give the meeting a name" in error(s) and not app.queue.jobs
    drive(steps)


# ---- starting a transcription ---------------------------------------------------------------------------------------

def test_start_runs_the_job_and_shows_progress_then_opens_the_transcript(env):
    rec, vault, calls = env

    async def steps(app, s, pilot):
        s.query_one("#recording", Input).value = str(rec / "plain.wav")
        await pilot.click("#start")
        await pilot.pause()
        p = app.screen
        assert isinstance(p, ProgressScreen)                          # the form was replaced, not stacked
        await done(app, pilot)
        await pilot.pause(0.3)
        assert "Done in" in str(p.query_one("#state", Static).render())
        assert any("hello from the log" in l.text for l in p.query_one("#log", RichLog).lines)
        assert not p.query_one("#open", Button).disabled and p.query_one("#cancel", Button).disabled
        await pilot.click("#open")
        await pilot.pause()
        assert isinstance(app.screen, ResultScreen)
        await pilot.press("escape")
        await pilot.pause()
        await pilot.press("escape")                                   # progress -> the menu (the form is not underneath)
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
        assert calls == [{"src": "plain.wav", "out": None, "model": "small", "lang": None}]      # defaults add no options
    drive(steps)


def test_every_option_reaches_the_command(env, tmp_path):
    rec, vault, calls = env
    out = tmp_path / "elsewhere"
    out.mkdir()

    async def steps(app, s, pilot):
        s.query_one("#recording", Input).value = str(rec / "plain.wav")
        s.query_one("#outdir", Input).value = str(out)
        s.query_one("#fmt-srt", Checkbox).value = False
        s.query_one("#fmt-txt", Checkbox).value = True
        s.query_one("#language", Input).value = "fr"
        s.query_one("#model", Select).value = "medium"
        s.query_one("#minspk", Input).value = "2"
        s.query_one("#maxspk", Input).value = "4"
        await pilot.pause()
        await pilot.press("ctrl+s")
        await pilot.pause()
        await done(app, pilot)
        assert calls == [{"src": "plain.wav", "out": out, "model": "medium", "lang": "fr", "formats": "md,txt",
                          "min_speakers": 2, "max_speakers": 4}]
        assert (out / "plain.json").exists()
    drive(steps)


def test_unticking_every_format_means_just_the_json():
    assert build_command(Path("a.wav"), None, "small", None, formats="")[-1] == "--formats="
    assert "--formats=md,txt" in build_command(Path("a.wav"), None, "small", None, formats="md,txt")
    assert "--formats" not in " ".join(build_command(Path("a.wav"), None, "small", None))


def test_a_profile_exports_the_transcript_into_the_notes_when_it_finishes(env):
    rec, vault, calls = env

    async def steps(app, s, pilot):
        s.query_one("#recording", Input).value = str(rec / "2026-09-23 Weekly T3.wav")
        s.query_one("#profile", Select).value = "meetings"
        await settle(pilot)
        await pilot.press("ctrl+s")
        await pilot.pause()
        p = app.screen
        await done(app, pilot)
        await pilot.pause(0.3)
        note = vault / "Meetings" / "2026-09-23 - Weekly T3.md"
        assert note.is_file() and "Alice **00:00:00** Hello there." in note.read_text()
        assert "Exported to your notes" in str(p.query_one("#state", Static).render())
    drive(steps)


def test_an_existing_transcript_asks_before_being_replaced(env):
    rec, vault, calls = env
    (rec / "plain.json").write_text(json.dumps(RESULT))

    async def steps(app, s, pilot):
        s.query_one("#recording", Input).value = str(rec / "plain.wav")
        await pilot.click("#start")
        await settle(pilot)
        assert isinstance(app.screen, ChoiceModal) and not app.queue.jobs
        await pilot.press("down", "enter")                            # Cancel
        await settle(pilot)
        assert isinstance(app.screen, TranscribeScreen) and not app.queue.jobs
        await pilot.press("ctrl+s")
        await settle(pilot)
        await pilot.press("enter")                                    # Replace it
        await pilot.pause()
        assert isinstance(app.screen, ProgressScreen) and len(app.queue.jobs) == 1
        await done(app, pilot)
    drive(steps)


# ---- the progress screen ------------------------------------------------------------------------------------------------

def test_cancel_stops_a_running_job_and_a_waiting_one_is_dropped(env):
    rec, vault, calls = env

    async def steps(app, s, pilot):
        first = app.queue.add(rec / "slow.wav", None, "small", None)                       # takes 3 s
        app.queue.start()
        second = app.queue.add(rec / "plain.wav", None, "small", None)
        app.screen.app.push_screen(ProgressScreen(second))
        await settle(pilot)
        p = app.screen
        assert "Waiting for 1 earlier transcription" in str(p.query_one("#state", Static).render())
        await pilot.click("#cancel")                                  # it hasn't started: it's simply removed
        await settle(pilot)
        assert second not in app.queue.jobs and "Cancelled before it started" in str(p.query_one("#state", Static).render())
        assert p.query_one("#cancel", Button).disabled
        assert first.status == "running"
        app.queue.cancel_current()                                    # don't wait the full 3 s
        await done(app, pilot)
        assert first.status == "cancelled"
    drive(steps)


def test_progress_unregisters_when_you_leave_and_a_running_job_continues(env):
    rec, vault, calls = env

    async def steps(app, s, pilot):
        s.query_one("#recording", Input).value = str(rec / "2026-09-23 Weekly T3.wav")
        await pilot.click("#start")
        await pilot.pause()
        assert isinstance(app.screen, ProgressScreen)
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen) and app.listeners == [app.screen]
        await done(app, pilot)
        assert app.queue.jobs[0].status == "done"                      # it finished with nobody watching
    drive(steps)


def test_both_screens_fit_an_80x24_terminal(env):
    rec, vault, calls = env

    async def steps(app, s, pilot):
        for wid in ("#recording", "#outdir", "#fmt-md", "#profile", "#model", "#minspk", "#start", "#cancel"):
            r = s.query_one(wid).region
            assert r.height > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
        s.query_one("#recording", Input).value = str(rec / "plain.wav")
        await pilot.click("#start")
        await pilot.pause()
        for wid in ("#headline", "#state", "#log", "#cancel", "#open", "#back"):
            r = app.screen.query_one(wid).region
            assert r.height > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
        await done(app, pilot)
    drive(steps, size=(80, 24))
