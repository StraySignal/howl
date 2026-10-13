"""Headless tests for the TUI harness. Uses a stand-in command, so no ML models are loaded."""
import asyncio
import sys
import time
from pathlib import Path

from textual.widgets import Input, Label, RichLog

from howl import tui
from howl.tui import HowlApp, PathSuggester, build_command


def run(coro):
    return asyncio.run(coro)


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


def test_missing_file_shows_error_and_stays_on_form(tmp_path):
    async def go():
        app = HowlApp()
        async with app.run_test() as pilot:
            app.query_one("#input", Input).value = str(tmp_path / "nope.mp4")
            await pilot.click("#start")
            await pilot.pause()
            assert "File not found" in str(app.query_one("#error", Label).render())
            assert app.query_one("#form").display and not app.query_one("#run").display
    run(go())


def test_run_streams_output_and_finishes(tmp_path, monkeypatch):
    src = tmp_path / "a.wav"
    src.write_text("x")
    # stand-in for `howl transcribe`: prints two lines and exits 0
    monkeypatch.setattr(tui, "build_command", lambda *a, **k: [
        sys.executable, "-c", "print('== a.wav'); print('wrote out.json')"])

    async def go():
        app = HowlApp(str(src))
        async with app.run_test() as pilot:
            await pilot.click("#start")
            await app.workers.wait_for_complete()
            await pilot.pause()
            lines = [l.text for l in app.query_one("#log", RichLog).lines]
            assert lines == ["== a.wav", "wrote out.json"]
            assert str(app.query_one("#status", Label).render()) == "Done."
            assert not app.query_one("#again").disabled
    run(go())


def test_failure_and_cancel_are_reported(tmp_path, monkeypatch):
    src = tmp_path / "a.wav"
    src.write_text("x")

    async def go(code_cmd, expect, cancel=False):
        monkeypatch.setattr(tui, "build_command", lambda *a, **k: code_cmd)
        app = HowlApp(str(src))
        async with app.run_test() as pilot:
            await pilot.click("#start")
            if cancel:
                await pilot.pause(0.5)
                await pilot.click("#cancel")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert expect in str(app.query_one("#status", Label).render())

    run(go([sys.executable, "-c", "import sys; sys.exit(3)"], "Failed (exit code 3)"))
    run(go([sys.executable, "-c", "import time; time.sleep(30)"], "Cancelled", cancel=True))


def test_quitting_mid_run_stops_the_child_process(tmp_path, monkeypatch):
    src = tmp_path / "a.wav"
    src.write_text("x")
    monkeypatch.setattr(tui, "build_command", lambda *a, **k: [
        sys.executable, "-c", "import time; time.sleep(60)"])
    pids = []

    async def go():
        app = HowlApp(str(src))
        async with app.run_test() as pilot:
            await pilot.click("#start")
            await pilot.pause(0.5)
            pids.append(app._proc.pid)
        # leaving the context quits the app

    run(go())
    stat = Path(f"/proc/{pids[0]}/stat")
    deadline = time.time() + 5
    while time.time() < deadline and stat.exists() and stat.read_text().split()[2] not in ("Z", "X"):
        time.sleep(0.05)
    assert not stat.exists() or stat.read_text().split()[2] in ("Z", "X"), "child still running after quit"
