"""Queue -> browse -> batch screen -> transcription -> automatic export into the notes, through the real UI."""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from textual.widgets import DataTable, Input

from howl import tui
from howl.batch import BatchScreen
from howl.browser import BrowserScreen
from howl.export import ExportError, export_result
from howl.profiles import ProfileError, profiles_path
from howl.transcript import make_section
from howl.tui import HowlApp


def result(source):
    return {"source": source, "model": "small", "language": "en",
            "speakers": {"SPEAKER_00": {"name": "Alice", "score": None, "manual": True}}, "embeddings": {},
            "utterances": [make_section("SPEAKER_00", [{"start": 2.0, "end": 4.0, "text": "Hello everyone."}])]}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    vault, rec, out = tmp_path / "vault", tmp_path / "rec", tmp_path / "out"
    for d in (vault, rec, out):
        d.mkdir()
    names = ["2026-09-23 10-00-34.wav", "2026-09-24 Weekly T3.wav", "plain.wav"]
    for n in names:
        (rec / n).write_text("x")
        (out / f"{Path(n).stem}.json").write_text(json.dumps(result(n)))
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
    # stand-in for `howl transcribe`: reports the result file that already exists for that recording
    monkeypatch.setattr(tui, "build_command", lambda src, o, m, l: [
        sys.executable, "-u", "-c", f"print('wrote {out}/{src.stem}.json (+md)')"])
    return vault, rec, out, names


async def finish(app, pilot):
    if app.queue._task:
        await asyncio.wait_for(app.queue._task, 30)
    await pilot.pause()


def cell(app, job_id, col):
    return app.screen.query_one("#jobs", DataTable).get_cell(str(job_id), col)


def test_full_flow_browse_set_a_profile_for_all_and_notes_appear_in_the_vault(setup):
    vault, rec, out, names = setup

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            app.screen.query_one("#input", Input).value = str(rec)
            await pilot.click("#browse-in")
            await pilot.pause()
            assert isinstance(app.screen, BrowserScreen)
            await pilot.press("a", "enter")                               # mark all three recordings, choose
            await pilot.pause()
            assert isinstance(app.screen, BatchScreen) and len(app.screen.items) == 3
            await pilot.press("P")                                        # one profile for all of them
            await pilot.pause()
            await pilot.pause()
            await pilot.press("down", "enter")                            # "meetings" (first is "(no export)")
            await pilot.pause()
            await pilot.press("down", "down", "p")                        # ...but the last file shouldn't be exported
            await pilot.pause()
            await pilot.press("enter")                                    # "(no export)"
            await pilot.pause()
            assert [i.profile for i in app.screen.items] == ["meetings", "meetings", None]
            await pilot.press("up", "up", "t")                            # back to the first one: give it a name
            await pilot.pause()
            await pilot.press("end", "ctrl+u", *"Team sync", "enter")
            await pilot.pause()
            await pilot.press("ctrl+s")
            await pilot.pause()
            await finish(app, pilot)
            jobs = app.queue.jobs
            assert [(j.profile, j.title, j.export) for j in jobs] == [
                ("meetings", "Team sync", "done"), ("meetings", "Weekly T3", "done"), (None, None, "")]
            assert all(j.status == "done" for j in jobs)
            assert (vault / "Meetings" / "2026-09-23 - Team sync.md").is_file()
            assert (vault / "Meetings" / "2026-09-24 - Weekly T3.md").is_file()
            assert not any("plain" in p.name for p in (vault / "Meetings").iterdir())
            text = (vault / "Meetings" / "2026-09-23 - Team sync.md").read_text()
            assert "Alice **00:00:02** Hello everyone." in text
            assert [cell(app, j.id, "export").plain for j in jobs] == ["exported", "exported", ""]
            assert any(l.startswith("created ") for l in jobs[0].log)
    asyncio.run(go())


def test_a_failed_export_is_reported_but_the_transcription_and_the_queue_are_fine(setup):
    vault, rec, out, names = setup

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            a = app.queue.add(rec / names[0], out, "small", None, "broken", "Doomed")      # profile whose template doesn't exist
            b = app.queue.add(rec / names[1], out, "small", None, "meetings", "Fine")
            app.queue.start()
            await finish(app, pilot)
            assert (a.status, a.export) == ("done", "failed") and (b.status, b.export) == ("done", "done")
            assert any("export failed" in l and "template not found" in l for l in a.log)
            assert cell(app, a.id, "export").plain == "export failed" and cell(app, b.id, "export").plain == "exported"
            assert not (vault / "Broken").exists() and (vault / "Meetings" / "2026-09-24 - Fine.md").is_file()
    asyncio.run(go())


def test_the_export_state_is_visible_while_it_waits_and_runs(setup):
    vault, rec, out, names = setup

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            job = app.queue.add(rec / names[0], out, "small", None, "meetings", "Waiting")
            app._job_changed(job)
            assert cell(app, job.id, "export").plain == "→ meetings"      # not started: shows where it will go
    asyncio.run(go())


def test_export_result_helper_and_its_errors(setup):
    vault, rec, out, names = setup
    lines = export_result(out / f"{Path(names[1]).stem}.json", "meetings", "Weekly T3", rec / names[1])
    assert any(l.startswith("created ") for l in lines)
    again = export_result(out / f"{Path(names[1]).stem}.json", "meetings", "Weekly T3", rec / names[1])
    assert any("replaced the earlier transcript" in l for l in again)     # exporting again replaces, never duplicates
    with pytest.raises(ProfileError, match="no profile 'nope'"):
        export_result(out / f"{Path(names[1]).stem}.json", "nope", "x")
    with pytest.raises(ExportError, match="template not found"):
        export_result(out / f"{Path(names[0]).stem}.json", "broken", "x")


# ---- regression: messages from other screens must not trigger the queue screen's own handlers -------------------

def test_enter_in_a_dialogs_text_box_does_not_trigger_add_to_queue(setup):
    vault, rec, out, names = setup

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            app.screen.query_one("#input", Input).value = str(rec)               # the main form still holds a path
            await pilot.click("#browse-in")
            await pilot.pause()
            await pilot.press("a", "enter")
            await pilot.pause()
            assert isinstance(app.screen, BatchScreen)
            await pilot.press("t")
            await pilot.pause()
            await pilot.press(*"New name", "enter")                       # Enter inside the dialog's Input
            await pilot.pause()
            assert app.queue.jobs == []                                   # it used to re-add everything from the main form
            await pilot.click("#add")                                     # the batch screen's own Add button
            await pilot.pause()
            await pilot.pause()
            assert [j.src.name for j in app.queue.jobs] == sorted(names)  # exactly once each, not twice
            await finish(app, pilot)
    asyncio.run(go())


def test_cancel_on_other_screens_does_not_cancel_the_running_transcription(setup, monkeypatch):
    vault, rec, out, names = setup
    monkeypatch.setattr(tui, "build_command", lambda src, o, m, l: [
        sys.executable, "-u", "-c",
        f"import time; print('wrote {out}/{src.stem}.json (+md)'); time.sleep(30 if 'plain' in '{src.name}' else 0)"])

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            done = app.queue.add(rec / names[0], out, "small", None)
            slow = app.queue.add(rec / "plain.wav", out, "small", None)
            app.queue.start()
            for _ in range(200):
                if slow.status == "running":
                    break
                await pilot.pause(0.05)
            assert done.status == "done" and slow.status == "running"
            # 1. the batch screen's Cancel
            app.screen.query_one("#input", Input).value = str(rec)
            await pilot.click("#browse-in")
            await pilot.pause()
            await pilot.press("a", "enter")
            await pilot.pause()
            assert isinstance(app.screen, BatchScreen)
            await pilot.click("#cancel")
            await pilot.pause()
            assert slow.status == "running" and len(app.queue.jobs) == 2
            # 2. the export screen's Cancel, reached the way a user would: open a finished result, press E
            app.screen.query_one("#jobs", DataTable).move_cursor(row=0)
            await pilot.pause()
            await pilot.click("#view")
            await pilot.pause()
            await pilot.press("E")
            await pilot.pause()
            await pilot.pause(0.3)
            await pilot.click("#cancel")
            await pilot.pause()
            assert slow.status == "running"
            app.screen.dismiss() if len(app.screen_stack) > 1 else None
            app.queue.cancel_current()                                    # tidy up: the real Cancel current still works
            await finish(app, pilot)
            assert slow.status == "cancelled"
    asyncio.run(go())
