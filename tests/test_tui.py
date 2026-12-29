"""Headless tests for the queue UI. A stand-in command replaces `howl transcribe`, so no models load."""
import asyncio
import sys
import time
from pathlib import Path

from textual.widgets import Button, DataTable, Input, Label, RichLog

from howl import tui
from howl.jobqueue import CANCELLED, DONE, QUEUED, RUNNING
from howl.tui import HowlApp, PathSuggester, build_command
from howl.batch import BatchScreen
from howl.browser import BrowserScreen
from howl.viewer import ResultScreen


def run(coro):
    return asyncio.run(coro)


def fake(monkeypatch, code: str):
    """Replace the transcribe command with `python -c code` (SRC is replaced by the file's name)."""
    monkeypatch.setattr(tui, "build_command", lambda src, out, model, lang: [
        sys.executable, "-u", "-c", code.replace("SRC", src.name)])


def touch(folder: Path, *names) -> list[Path]:
    out = []
    for n in names:
        p = folder / n
        p.write_text("x")
        out.append(p)
    return out


async def add(app, pilot, path, out=""):
    app.screen.query_one("#input", Input).value = str(path)
    app.screen.query_one("#output", Input).value = str(out)
    await pilot.click("#add")
    await pilot.pause(0.3)   # a Button ignores clicks for ~0.2 s after a press (its "active" effect)


async def finish(app, pilot):
    if app.queue._task:
        await asyncio.wait_for(app.queue._task, 30)
    await pilot.pause()


def cell(app, job_id, col):
    return app.screen.query_one("#jobs", DataTable).get_cell(str(job_id), col)


def log_lines(app):
    return [l.text for l in app.screen.query_one("#log", RichLog).lines]


def error_text(app):
    return str(app.screen.query_one("#error", Label).render())


def test_build_command_minimal_and_full():
    cmd = build_command(Path("/a/b.mp4"), None, "small", None)
    assert cmd[-3:] == ["/a/b.mp4", "--model", "small"] and "--out-dir" not in cmd
    cmd = build_command(Path("/a/b.mp4"), Path("/out"), "medium", "en")
    assert ["--out-dir", "/out"] == cmd[cmd.index("--out-dir"):cmd.index("--out-dir") + 2]
    assert ["--language", "en"] == cmd[cmd.index("--language"):cmd.index("--language") + 2]


def test_path_suggester(tmp_path):
    (tmp_path / "meeting.mp4").write_text("x")
    (tmp_path / "notes").mkdir()
    s = PathSuggester()
    assert run(s.get_suggestion(str(tmp_path / "mee"))) == str(tmp_path / "meeting.mp4")
    assert run(s.get_suggestion(str(tmp_path / "no"))) == str(tmp_path / "notes") + "/"
    assert run(PathSuggester(dirs_only=True).get_suggestion(str(tmp_path / "mee"))) is None
    assert run(s.get_suggestion(str(tmp_path / "zzz"))) is None


def test_bad_paths_show_an_error_and_add_nothing(tmp_path):
    (tmp_path / "plain.txt").write_text("x")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test() as pilot:
            await add(app, pilot, tmp_path / "nope.mp4")
            assert "Not found" in error_text(app) and not app.queue.jobs
            await add(app, pilot, tmp_path)                                  # a folder with no recordings in it
            assert "No new audio or video files" in error_text(app) and not app.queue.jobs
            await add(app, pilot, tmp_path / "plain.txt", out=tmp_path / "plain.txt")   # output is a file, not a folder
            assert "not a folder" in error_text(app) and not app.queue.jobs
    run(go())


def test_added_file_runs_and_streams_into_the_table_and_log(tmp_path, monkeypatch):
    fake(monkeypatch, "print('== SRC'); print('wrote /out/SRC.json (+md)')")
    src, = touch(tmp_path, "a.wav")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test() as pilot:
            await add(app, pilot, src)
            assert app.screen.query_one("#input", Input).value == ""                # cleared, ready for the next one
            await finish(app, pilot)
            assert cell(app, 1, "status").plain.strip() == "DONE" and cell(app, 1, "file") == "a.wav"
            assert log_lines(app) == ["== a.wav", "wrote /out/a.wav.json (+md)"]
            assert "1 done" in app.screen.sub_title
            assert not app.screen.query_one("#view", Button).disabled and app.screen.query_one("#cancel", Button).disabled
    run(go())


def test_a_folder_adds_its_recordings_and_skips_already_transcribed(tmp_path, monkeypatch):
    fake(monkeypatch, "print('ok')")
    touch(tmp_path, "b.mp4", "a.wav", "notes.txt", "done.m4a", "done.json")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test() as pilot:
            await add(app, pilot, tmp_path)
            await finish(app, pilot)
            assert [j.src.name for j in app.queue.jobs] == ["a.wav", "b.mp4"]      # sorted; media only; done.m4a skipped
            assert any("Skipped 1 already transcribed" in n.message for n in app._notifications)
            await add(app, pilot, tmp_path)                                       # again: everything has a result now?
    run(go())


def test_jobs_run_in_order_and_selecting_a_row_shows_that_jobs_log(tmp_path, monkeypatch):
    fake(monkeypatch, "import time; print('log for SRC'); time.sleep(0.2)")
    a, b = touch(tmp_path, "a.wav", "b.wav")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test() as pilot:
            await add(app, pilot, a)
            await add(app, pilot, b)
            await finish(app, pilot)
            assert [j.status for j in app.queue.jobs] == [DONE, DONE]
            assert app.queue.jobs[0].finished <= app.queue.jobs[1].started        # strictly one after the other
            table = app.screen.query_one("#jobs", DataTable)
            table.move_cursor(row=0)
            await pilot.pause()
            assert log_lines(app) == ["log for a.wav"]
            table.move_cursor(row=1)
            await pilot.pause()
            assert log_lines(app) == ["log for b.wav"]
    run(go())


def test_cancel_current_then_the_next_job_runs(tmp_path, monkeypatch):
    fake(monkeypatch, "import time; print('go'); time.sleep(60 if 'slow' in 'SRC' else 0)")
    slow, quick = touch(tmp_path, "slow.wav", "quick.wav")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test() as pilot:
            await add(app, pilot, slow)
            await add(app, pilot, quick)
            for _ in range(100):
                if app.queue.jobs[0].log:
                    break
                await pilot.pause(0.05)
            assert not app.screen.query_one("#cancel", Button).disabled
            await pilot.click("#cancel")
            await finish(app, pilot)
            assert [j.status for j in app.queue.jobs] == [CANCELLED, DONE]
            assert app.screen.query_one("#cancel", Button).disabled
    run(go())


def test_remove_a_queued_job_but_not_a_running_one(tmp_path, monkeypatch):
    fake(monkeypatch, "import time; time.sleep(30 if 'a.' in 'SRC' else 0)")   # a runs "forever"; b waits behind it
    a, b = touch(tmp_path, "a.wav", "b.wav")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test() as pilot:
            await add(app, pilot, a)
            await add(app, pilot, b)
            table = app.screen.query_one("#jobs", DataTable)
            for _ in range(100):
                if app.queue.jobs[0].status == RUNNING:
                    break
                await pilot.pause(0.05)
            table.move_cursor(row=0)
            await pilot.pause()
            assert app.screen.query_one("#remove", Button).disabled                  # the running job can't be removed
            table.move_cursor(row=1)
            await pilot.pause()
            assert not app.screen.query_one("#remove", Button).disabled
            await pilot.click("#remove")
            await pilot.pause()
            assert [j.src.name for j in app.queue.jobs] == ["a.wav"] and table.row_count == 1
            app.queue.cancel_current()
            await finish(app, pilot)
            assert app.queue.jobs[0].status == CANCELLED
    run(go())


def test_view_result_opens_the_viewer_for_a_finished_job(tmp_path, monkeypatch):
    import json
    from howl.transcript import make_section
    result = {"source": "meet.wav", "model": "small", "language": "en",
              "speakers": {"SPEAKER_00": {"name": None, "score": None, "manual": False}}, "embeddings": {},
              "utterances": [make_section("SPEAKER_00", [{"start": 0, "end": 1, "text": "Hello."}])]}
    js = tmp_path / "meet.json"
    js.write_text(json.dumps(result))
    src, = touch(tmp_path, "meet.wav")
    js_other = tmp_path / "x"
    fake(monkeypatch, f"import time; print('wrote {js} (+md)'); time.sleep(1)")   # result is known before it's done

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 30)) as pilot:
            await add(app, pilot, src, out=tmp_path)
            assert app.queue.jobs[0].status == RUNNING and app.screen.query_one("#view", Button).disabled   # not until it's done
            await finish(app, pilot)
            await pilot.click("#view")
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
            await pilot.press("escape")
            await pilot.pause()
            app.screen.query_one("#jobs", DataTable).focus()
            await pilot.press("enter")                                        # Enter on the row opens it too
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
    run(go())


def test_json_argument_opens_the_viewer_and_bad_json_only_notifies(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("not json")

    async def go():
        app = HowlApp(str(bad))
        async with app.run_test() as pilot:
            await pilot.pause()
            assert not isinstance(app.screen, ResultScreen)
            assert any("Can't open bad.json" in n.message for n in app._notifications)
    run(go())


def test_quitting_mid_run_stops_the_child_process(tmp_path, monkeypatch):
    fake(monkeypatch, "import time; time.sleep(60)")
    src, = touch(tmp_path, "a.wav")
    pids = []

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test() as pilot:
            await add(app, pilot, src)
            await pilot.pause(0.5)
            pids.append(app.queue._proc.pid)
        # leaving the context quits the app

    run(go())
    stat = Path(f"/proc/{pids[0]}/stat")
    deadline = time.time() + 5
    while time.time() < deadline and stat.exists() and stat.read_text().split()[2] not in ("Z", "X"):
        time.sleep(0.05)
    assert not stat.exists() or stat.read_text().split()[2] in ("Z", "X"), "child still running after quit"


def test_controls_fit_an_80x24_terminal():
    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            for wid in ("#input", "#browse-in", "#output", "#browse-out", "#model", "#add", "#jobs", "#log", "#cancel", "#view", "#remove"):
                r = app.screen.query_one(wid).region
                assert r.height > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
    run(go())


def test_browse_for_recordings_queues_everything_marked_and_expands_folders(tmp_path, monkeypatch):
    fake(monkeypatch, "print('ok')")
    rec = tmp_path / "rec"
    (rec / "week1").mkdir(parents=True)
    touch(rec / "week1", "mon.wav", "tue.wav", "notes.txt")
    touch(rec, "solo.mp4", "readme.txt")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            app.screen.query_one("#input", Input).value = str(rec)               # the browser opens where the box points
            await pilot.click("#browse-in")
            await pilot.pause()
            assert isinstance(app.screen, BrowserScreen) and app.screen.cwd == rec.resolve()
            await pilot.press("space", "space")                           # mark the week1 folder, then solo.mp4
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, BatchScreen)                    # review before queuing; the folder is already expanded
            assert [i.path.name for i in app.screen.items] == ["mon.wav", "tue.wav", "solo.mp4"]
            await pilot.press("enter")                                    # accept
            await pilot.pause()
            await finish(app, pilot)
            assert [j.src.name for j in app.queue.jobs] == ["mon.wav", "tue.wav", "solo.mp4"]   # the folder became its recordings
            assert all(j.status == DONE for j in app.queue.jobs)
    run(go())


def test_browse_uses_the_forms_output_folder_and_files_you_mark_are_always_queued(tmp_path, monkeypatch):
    fake(monkeypatch, "print('ok')")
    rec, out = tmp_path / "rec", tmp_path / "out"
    rec.mkdir(); out.mkdir()
    touch(rec, "a.wav", "b.wav")
    (out / "a.json").write_text("{}")                                     # a.wav already has a result in the output folder

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            app.screen.query_one("#input", Input).value = str(rec)
            app.screen.query_one("#output", Input).value = str(out)
            await pilot.click("#browse-in")
            await pilot.pause()
            await pilot.press("a", "enter")                               # mark every file here, choose
            await pilot.pause()
            assert [i.out_dir for i in app.screen.items] == [out, out]    # the form's output folder is the starting point
            await pilot.press("enter")
            await pilot.pause()
            await finish(app, pilot)
            assert [j.src.name for j in app.queue.jobs] == ["a.wav", "b.wav"]     # marked by hand: queued even though a.wav has a result
            assert all(j.out_dir == out for j in app.queue.jobs)
    run(go())


def test_choosing_a_folder_skips_recordings_that_already_have_a_result(tmp_path, monkeypatch):
    fake(monkeypatch, "print('ok')")
    base, rec, out = tmp_path, tmp_path / "rec", tmp_path / "out"
    rec.mkdir(); out.mkdir()
    touch(rec, "a.wav", "b.wav")
    (out / "a.json").write_text("{}")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            app.screen.query_one("#input", Input).value = str(base)
            app.screen.query_one("#output", Input).value = str(out)
            await pilot.click("#browse-in")
            await pilot.pause()
            assert app.screen.cwd == base.resolve()
            await pilot.press("down", "enter")                            # out/ comes first; rec/ is next. Enter on a folder = its recordings
            await pilot.pause()
            assert [i.path.name for i in app.screen.items] == ["b.wav"]
            await pilot.press("enter")
            await pilot.pause()
            await finish(app, pilot)
            assert [j.src.name for j in app.queue.jobs] == ["b.wav"]
            assert any("Skipped 1 already transcribed" in n.message for n in app._notifications)
    run(go())


def test_browse_for_an_output_folder_fills_the_box(tmp_path):
    (tmp_path / "Alpha").mkdir()
    (tmp_path / "Beta").mkdir()

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            app.screen.query_one("#output", Input).value = str(tmp_path)
            await pilot.click("#browse-out")
            await pilot.pause()
            assert isinstance(app.screen, BrowserScreen) and app.screen.mode == "dir"
            await pilot.press("down", "enter")                            # Beta
            await pilot.pause()
            assert app.screen.query_one("#output", Input).value == str(tmp_path / "Beta")
            await pilot.pause(0.3)
            await pilot.click("#browse-out")                              # cancelling leaves it alone
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            assert app.screen.query_one("#output", Input).value == str(tmp_path / "Beta")
    run(go())


def test_cancelled_or_empty_browse_adds_nothing(tmp_path):
    touch(tmp_path, "notes.txt")

    async def go():
        app = HowlApp(start="queue")
        async with app.run_test(size=(120, 36)) as pilot:
            app.screen.query_one("#input", Input).value = str(tmp_path)
            await pilot.click("#browse-in")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            assert not app.queue.jobs
    run(go())
