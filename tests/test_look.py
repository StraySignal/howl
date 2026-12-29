"""The drawn parts of the screens: they must fit, stay readable in a small terminal, and show only what is real."""
import asyncio
import shutil
import sys
import wave as wavefile
from pathlib import Path

import pytest

from howl import draw, tui
from howl.draw import FONT, Grid, has_braille, huge_word, small_word, wave, word_width
from howl.jobqueue import CANCELLED, DONE, FAILED, RUNNING, Job
from howl.look import Plate, Readout, Steps, Wave
from howl.menu_screen import MenuScreen
from howl.progress_screen import ProgressScreen
from howl.tui import HowlApp


def test_every_letter_of_the_titles_is_in_the_font_and_five_rows_tall():
    for w, bits in FONT.values():
        assert bits < 1 << (w * 5)
    for word in ("TRANSCRIBE", "LISTENING", "VOICES", "PROFILES", "SETTINGS", "FINISHED", "CANCELLED", "0123456789:%"):
        assert set(word) <= set(FONT)


def test_words_draw_at_the_width_they_claim():
    g = Grid(60, 5)
    assert small_word(g, 0, 0, "HOWL", "") == word_width("HOWL")
    assert huge_word(Grid(60, 5), 0, 0, "HOWL", "") == word_width("HOWL") * 2


def test_drawing_off_the_edge_is_cut_off():
    g = Grid(4, 1)
    g.put(-2, 0, "abcdefgh", "")
    g.put(0, 5, "x", "")
    assert g.text().plain == "cdef"


@pytest.mark.parametrize("braille", [True, False])
def test_the_wave_has_a_marker_where_the_transcription_is(braille):
    g = Grid(40, 3)
    wave(g, 0, 0, 40, 3, [0.5] * 40, 0.5, "red", "blue", braille)
    marker = "⣿" if braille else "█"
    assert all(g.cells[y][20] == (marker, draw.BONE) for y in range(3))
    styles = {st for row in g.cells for ch, st in row[:20] if ch != " "}
    assert styles == {"red"} and {st for row in g.cells for ch, st in row[21:] if ch != " "} == {"blue"}
    if not braille:
        assert not any(0x2800 <= ord(ch) < 0x2900 for ch in g.text().plain)


def test_old_consoles_get_blocks_instead_of_dots(monkeypatch):
    monkeypatch.setattr(draw.sys, "platform", "linux")
    monkeypatch.setenv("TERM", "linux")
    assert not has_braille()
    monkeypatch.setenv("TERM", "xterm-256color")
    assert has_braille()
    monkeypatch.setattr(draw.sys, "platform", "win32")
    for v in ("WT_SESSION", "TERM_PROGRAM", "ConEmuANSI", "ALACRITTY_WINDOW_ID"):
        monkeypatch.delenv(v, raising=False)
    assert not has_braille()
    monkeypatch.setenv("WT_SESSION", "x")
    assert has_braille()


# ---- the progress screen ------------------------------------------------------------------------------------

LINES = ["loading whisper model 'small' on cpu (int8)", "transcribing (language=en, duration=1084s)", "  transcribed to 412s / 1084s"]
VOICES = LINES + ["loading diarization pipeline x", "  diarizing: fingerprinting voices 60%"]


def show(status, lines, size=(100, 30)):
    """(plate word, readout word, wave marker, facts, everything on screen fits) for a job in this state."""
    async def go():
        app = HowlApp()
        async with app.run_test(size=size) as pilot:
            job = Job(1, Path("harbour-council.m4a"), Path("."), "small", None)
            job.status = status
            for line in lines:
                job.log.append(line)
                job.progress.feed(line)
            app.queue.jobs.append(job)
            app.waves[job.id] = [5, 90, 40, 70] * 50
            app.push_screen(ProgressScreen(job))
            await pilot.pause()
            await pilot.pause()
            s = app.screen
            w, h = size
            fits = all(0 <= r.x and r.right <= w and 0 <= r.y and r.bottom <= h
                       for r in (s.query_one(i).region for i in ("#cancel", "#open", "#back", "#state", "#steps", "#log")))
            out = (s.query_one(Plate).word, s.query_one(Readout).word, s.query_one(Wave).at, dict(s.query_one(Readout).facts), fits)
            app.queue.jobs.clear()
            return out
    return asyncio.run(go())


def test_listening_shows_the_time_heard_and_no_guess_at_the_rest():
    title, big, at, facts, fits = show(RUNNING, LINES)
    assert (title, big) == ("LISTENING", "06:52") and abs(at - 0.38) < 0.001 and fits
    assert facts["of"] == "18:04" and facts["heard"] == "38%" and facts["step"] == "2 of 7"


def test_telling_voices_apart_shows_that_steps_own_percentage():
    title, big, at, facts, _ = show(RUNNING, VOICES)
    assert (title, big, at) == ("VOICES", "60%", None) and facts["now"] == "fingerprinting voices"


def test_the_ends_of_a_job():
    assert show(DONE, VOICES)[:3] == ("FINISHED", "DONE", None)
    title, big, at, facts, _ = show(FAILED, LINES)
    assert (title, big) == ("FAILED", "STOP") and at and facts["while"] == "transcribing"
    assert show(CANCELLED, LINES)[:2] == ("CANCELLED", "OFF")


@pytest.mark.parametrize("size", [(80, 24), (60, 18), (52, 15)])
def test_the_progress_screen_fits_a_small_terminal(size):
    assert show(RUNNING, LINES, size)[4]


def test_a_menu_in_a_tiny_terminal_still_shows_every_item():
    async def go():
        app = HowlApp()
        async with app.run_test(size=(60, 16)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen) and app.screen.query_one("#logo").region.height == 1
            menu = app.screen.query_one("#menu")
            assert menu.region.height >= menu.option_count
    asyncio.run(go())


# ---- moving ---------------------------------------------------------------------------------------------------

def test_the_marker_moves_only_on_news_and_the_timer_stops_when_it_arrives():
    async def go():
        app = HowlApp()
        async with app.run_test(size=(100, 30)) as pilot:
            app.animation_level = "full"
            job = Job(1, Path("a.wav"), Path("."), "small", None)
            job.status = RUNNING
            app.queue.jobs.append(job)
            app.push_screen(ProgressScreen(job))
            await pilot.pause()
            w = app.screen.query_one(Wave)
            assert w._timer is None
            job.progress.feed("  transcribed to 50s / 100s")
            app.screen.draw()
            assert w._timer is not None
            for _ in range(60):
                await pilot.pause(0.1)
                if w._timer is None:
                    break
            assert w._timer is None and w.shown == w.at == 0.5
            app.animation_level = "none"
            job.progress.feed("  transcribed to 90s / 100s")
            app.screen.draw()
            assert w._timer is None and w.shown == 0.9
            app.queue.jobs.clear()
    asyncio.run(go())


def test_the_steps_shrink_to_numbers_when_they_do_not_fit():
    async def go():
        app = HowlApp()
        async with app.run_test(size=(50, 30)) as pilot:
            app.push_screen(ProgressScreen(Job(1, Path("a.wav"), Path("."), "small", None)))
            await pilot.pause()
            text = app.screen.query_one(Steps).render().plain
            assert "TRANSCRIBE" not in text and all(str(i) in text for i in range(1, 8))
    asyncio.run(go())


# ---- the recording's own shape ------------------------------------------------------------------------------

@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_a_running_job_gets_the_picture_of_its_own_recording(tmp_path, monkeypatch):
    with wavefile.open(str(tmp_path / "tone.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(bytes(16000) + b"\x00\x40\x00\xc0" * 8000)        # a second of silence, then two of noise
    monkeypatch.setattr(tui, "build_command", lambda *a, **k: [sys.executable, "-c", "import time; time.sleep(30)"])

    async def go():
        app = HowlApp()
        async with app.run_test(size=(100, 30)) as pilot:
            job = app.queue.add(tmp_path / "tone.wav", tmp_path, "small", None)
            app.push_screen(ProgressScreen(job))
            app.queue.start()
            for _ in range(100):
                await pilot.pause(0.05)
                if app.waves.get(job.id):
                    break
            heights = app.screen.query_one(Wave).heights(30)
            app.queue.stop()
            assert len(heights) == 30 and heights[2] < 0.1 and heights[-3] > 0.8
    asyncio.run(go())


def test_a_picture_that_arrives_late_does_not_bring_back_a_removed_job(tmp_path, monkeypatch):
    async def go():
        app = HowlApp()
        hold = asyncio.Event()

        async def read(src):
            await hold.wait()
            return [1, 2, 3]
        monkeypatch.setattr(app._reader, "read", read)
        monkeypatch.setattr(tui, "build_command", lambda *a, **k: [sys.executable, "-c", "raise SystemExit(1)"])
        async with app.run_test(size=(100, 30)) as pilot:
            app.push_screen(tui.QueueScreen())
            await pilot.pause()
            job = app.queue.add(tmp_path / "a.wav", tmp_path, "small", None)
            app.queue.start()
            for _ in range(100):
                await pilot.pause(0.05)
                if job.status == FAILED:
                    break
            assert job.status == FAILED
            app.queue.remove(job.id)
            table = app.screen.query_one("#jobs")
            table.clear()
            hold.set()
            await pilot.pause(0.2)
            assert app.waves[job.id] == [1, 2, 3] and table.row_count == 0
    asyncio.run(go())
