"""The main menu: logo, choosing items, getting back, quitting, and the queue running in the background."""
import asyncio
import json
import sys
import time
from pathlib import Path

from textual.widgets import DataTable, Input, OptionList

from howl import tui
from howl.browser import BrowserScreen
from howl.help_screen import HelpScreen
from howl.draw import word_width
from howl.logo import TAGLINE, WORD, Masthead, version
from howl.menu_screen import BLURB_MAX, ITEMS, MenuScreen
from howl.modals import ChoiceModal
from howl.queue_screen import QueueScreen
from howl.transcript import make_section
from howl.tui import HowlApp
from howl.viewer import ResultScreen


def run(coro):
    return asyncio.run(coro)


def queue_line(app):
    return next(l for l in menu_lines(app) if "Transcribe many" in l)


def menu_lines(app):
    m = app.screen.query_one("#menu", OptionList)
    return [m.get_option_at_index(i).prompt.plain for i in range(m.option_count)]


def result_file(tmp_path):
    r = {"source": "m.mp4", "model": "small", "language": "en",
         "speakers": {"SPEAKER_00": {"name": None, "score": None, "manual": False}}, "embeddings": {},
         "utterances": [make_section("SPEAKER_00", [{"start": 0, "end": 1, "text": "Hello."}])]}
    p = tmp_path / "m.json"
    p.write_text(json.dumps(r))
    return p


def slow_command(monkeypatch, seconds=30):
    monkeypatch.setattr(tui, "build_command", lambda src, o, m, l: [
        sys.executable, "-u", "-c", f"import time; print('working'); time.sleep({seconds if 'slow' in src.name else 0})"])


# ---- the logo -----------------------------------------------------------------------------------------------

def test_the_title_is_howl_in_big_letters_and_shrinks_with_the_terminal():
    async def go(size):
        app = HowlApp()
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            art = app.screen.query_one(Masthead)
            return art.render().plain, art.region.height
    (tall, big), (short, small) = asyncio.run(go((100, 36))), asyncio.run(go((80, 24)))
    assert word_width(WORD) * 4 <= 70 and "█" in tall and "█" in short and small < big
    assert all(line in tall for line in TAGLINE) and f"v{version()}" in tall and "READY" in tall
    assert TAGLINE[0] not in short and f"v{version()}" in short            # the tagline goes when space is tight


# ---- the menu --------------------------------------------------------------------------------------------------

def test_bare_howl_opens_the_menu_with_every_item_in_order():
    async def go():
        app = HowlApp()
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen)
            lines = menu_lines(app)
            assert len(lines) == len(ITEMS) and all(f" {i.key} " in l and i.label in l for i, l in zip(ITEMS, lines))
            assert app.screen.query_one("#logo").region.height >= 8
    run(go())


def test_pressing_a_letter_opens_that_screen_and_escape_comes_back(tmp_path):
    async def go():
        app = HowlApp()
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            await pilot.press("q")
            await pilot.pause()
            assert isinstance(app.screen, QueueScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen)
            await pilot.press("Q")                                        # capital letters work too
            await pilot.pause()
            assert isinstance(app.screen, QueueScreen)
            await pilot.press("escape")
            await pilot.pause()
            await pilot.press("question_mark")
            await pilot.pause()
            assert isinstance(app.screen, HelpScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen)
    run(go())


def test_enter_runs_the_highlighted_item_and_the_arrow_keys_move():
    async def go():
        app = HowlApp()
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            names = [i.action for i in ITEMS]
            await pilot.press("down", "enter")
            await pilot.pause()
            assert isinstance(app.screen, {"open": BrowserScreen, "queue": QueueScreen, "help": HelpScreen}[names[1]])
    run(go())


def test_open_a_transcript_from_the_menu(tmp_path):
    js = result_file(tmp_path)

    async def go():
        app = HowlApp()
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            await pilot.press("o")
            await pilot.pause()
            assert isinstance(app.screen, BrowserScreen) and app.screen.mode == "files"
            app.screen.cwd = tmp_path
            app.screen.render_columns()
            await pilot.pause()
            assert [e.path.name for e in app.screen.entries] == ["m.json"]           # only transcripts are offered
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen)                                # back to the menu, not a dead end
    run(go())


def test_a_result_argument_opens_the_viewer_over_the_menu_and_a_recording_prefills_the_queue(tmp_path):
    js = result_file(tmp_path)

    async def go():
        app = HowlApp(str(js))
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen)
        app = HowlApp(str(tmp_path / "talk.mp4"))
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, QueueScreen) and app.screen.query_one("#input", Input).value == str(tmp_path / "talk.mp4")
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen)
    run(go())


# ---- quitting ---------------------------------------------------------------------------------------------------

def test_quit_exits_straight_away_when_nothing_is_running():
    async def go():
        app = HowlApp()
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            await pilot.press("x")
            await pilot.pause()
            assert app._exit
    run(go())


def test_quit_asks_first_when_a_transcription_is_running(tmp_path, monkeypatch):
    slow_command(monkeypatch)
    f = tmp_path / "slow.wav"
    f.write_text("x")

    async def go():
        app = HowlApp()
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            job = app.queue.add(f, None, "small", None)
            app.queue.start()
            for _ in range(100):
                if job.status == "running":
                    break
                await pilot.pause(0.05)
            await pilot.press("x")
            await pilot.pause()
            assert isinstance(app.screen, ChoiceModal) and not app._exit
            await pilot.press("down", "enter")                                    # "Keep going"
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen) and not app._exit and job.status == "running"
            await pilot.press("ctrl+q")                                           # Ctrl+Q asks the same question
            await pilot.pause()
            assert isinstance(app.screen, ChoiceModal)
            pid = app.queue._proc.pid
            await pilot.press("enter")                                            # "Quit and stop it"
            await pilot.pause()
            assert app._exit
        stat = Path(f"/proc/{pid}/stat")
        deadline = time.time() + 5
        while time.time() < deadline and stat.exists() and stat.read_text().split()[2] not in ("Z", "X"):
            time.sleep(0.05)
        assert not stat.exists() or stat.read_text().split()[2] in ("Z", "X")   # the transcription was stopped with the app
    run(go())


# ---- the queue keeps working while you're elsewhere ----------------------------------------------------------------

def test_jobs_keep_running_in_the_background_and_the_queue_screen_shows_them_when_you_return(tmp_path, monkeypatch):
    slow_command(monkeypatch, seconds=1)
    f = tmp_path / "slow.wav"
    f.write_text("x")

    async def go():
        app = HowlApp()
        async with app.run_test(size=(100, 36)) as pilot:
            await pilot.pause()
            await pilot.press("q")
            await pilot.pause()
            app.screen.query_one("#input", Input).value = str(f)
            await pilot.click("#add")
            await pilot.pause(0.5)
            await pilot.press("escape")                                           # leave the queue screen while it runs
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen) and "running" in queue_line(app)         # the menu shows live status
            assert app.listeners == [app.screen]                                  # the queue screen unregistered itself
            await asyncio.wait_for(app.queue._task, 20)
            await pilot.pause()
            assert "1 done" in queue_line(app)
            await pilot.press("q")                                                # back in: the finished job is already listed
            await pilot.pause()
            table = app.screen.query_one("#jobs", DataTable)
            assert table.row_count == 1 and table.get_cell("1", "status").plain.strip() == "DONE"
            assert len(app.listeners) == 2
    run(go())


# ---- layout ----------------------------------------------------------------------------------------------------------

def test_the_whole_menu_fits_an_80x24_terminal():
    async def go():
        app = HowlApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            for wid in ("#logo", "#menu"):
                r = app.screen.query_one(wid).region
                assert r.height > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
            m = app.screen.query_one("#menu", OptionList)
            assert m.region.height >= len(ITEMS)                                  # every item has a row: none scrolled out of sight
    run(go())


def test_every_blurb_fits_its_column_so_nothing_is_cut_off_mid_word():
    assert [i.key for i in ITEMS if len(i.blurb) > BLURB_MAX] == []
    assert len({i.key for i in ITEMS}) == len(ITEMS)                       # and no two items share a letter


def test_the_footer_does_not_advertise_ctrl_q_or_ctrl_p():
    """Ctrl+Q still quits (and asks first), but neither it nor Textual's command palette is shown in the footer."""
    async def go():
        app = tui.HowlApp()
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen)
            shown = [key for key, active in app.screen.active_bindings.items() if active.binding.show]
            assert "ctrl+q" not in shown and "ctrl+p" not in shown
            assert "ctrl+q" in app.screen.active_bindings          # the key itself still works
            await pilot.press("ctrl+p")
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen)               # no command palette opened
    asyncio.run(go())
