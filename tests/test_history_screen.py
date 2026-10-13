"""The Past transcripts screen, driven headlessly from the menu."""
import asyncio
import json
from datetime import datetime
from pathlib import Path

import pytest
from textual.widgets import DataTable, Input, Static

from howl import history
from howl.browser import BrowserScreen
from howl.export_screen import ExportScreen
from howl.history_screen import HistoryScreen, summarise
from howl.menu_screen import MenuScreen
from howl.profiles import profiles_path
from howl.transcript import make_section
from howl.tui import HowlApp
from howl.viewer import ResultScreen


def result(source, named=("Alice",), unnamed=0, end=125.0):
    speakers = {f"SPEAKER_{i:02d}": {"name": n, "score": None, "manual": True} for i, n in enumerate(named)}
    speakers.update({f"SPEAKER_{len(named) + i:02d}": {"name": None, "score": None, "manual": False} for i in range(unnamed)})
    labels = list(speakers)
    return {"source": source, "model": "small", "language": "en", "speakers": speakers,
            "embeddings": {l: [1.0, 0.0] for l in labels[:1]},
            "utterances": [make_section(labels[0], [{"start": 0, "end": 2, "text": "Hello."}]),
                           make_section(labels[-1], [{"start": end - 3, "end": end, "text": "Bye."}])]}


@pytest.fixture
def lib(tmp_path):
    out = {}
    for name, source, kw, when in (("old", "old.mp4", dict(named=("Alice", "Bob")), "2026-01-05T09:00:00"),
                                   ("new", "2026-09-23 Weekly.mp4", dict(named=("Alice",), unnamed=2, end=3725.0), "2026-09-23T10:30:00")):
        p = tmp_path / "rec" / f"{name}.json"
        p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps(result(source, **kw)))
        history.record(p, source, "small", datetime.fromisoformat(when))
        out[name] = p
    return out


def drive(steps, size=(120, 36)):
    async def go():
        app = HowlApp()
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            await pilot.press("p")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)
            await app.workers.wait_for_complete()
            await pilot.pause()
            await steps(app, app.screen, pilot)
    asyncio.run(go())


async def settle(app, pilot):
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()


def rows(screen):
    t = screen.query_one("#entries", DataTable)
    return [[str(t.get_cell_at((r, c))) for c in range(len(t.columns))] for r in range(t.row_count)]


def hint(screen):
    return str(screen.query_one("#hint", Static).render())


def test_lists_newest_first_with_speakers_length_and_folder(lib, tmp_path):
    async def steps(app, s, pilot):
        r = rows(s)
        assert [x[1] for x in r] == ["2026-09-23 Weekly.mp4", "old.mp4"]                 # newest first
        assert r[0][0] == "2026-09-23 10:30" and r[0][2] == "1/3 named" and r[0][3] == "62:05"
        assert r[1][2] == "2/2 named" and r[1][3] == "2:05"
        assert r[0][5].endswith("rec") and s.sub_title == "past transcripts: 2"
    drive(steps)


def test_summarise_handles_damaged_files(tmp_path):
    assert summarise(str(tmp_path / "gone.json")).readable is False
    bad = tmp_path / "bad.json"
    bad.write_text("{nope")
    assert summarise(str(bad)).readable is False
    bad.write_text(json.dumps({"speakers": {}, "utterances": []}))
    s = summarise(str(bad))
    assert (s.readable, s.named, s.speakers, s.seconds) == (True, 0, 0, 0.0)


def test_empty_state_explains_what_to_do():
    async def steps(app, s, pilot):
        assert rows(s) == [] and "Nothing here yet" in hint(s) and "press i" in hint(s)
    drive(steps)


def test_enter_opens_the_transcript_and_returning_shows_what_changed(lib):
    async def steps(app, s, pilot):
        await pilot.press("enter")                                    # the newest: 1 of 3 speakers named
        await pilot.pause()
        v = app.screen
        assert isinstance(v, ResultScreen)
        v.session.rename("SPEAKER_01", "Carol")                       # name another speaker while it's open
        await pilot.press("escape")
        await settle(app, pilot)
        assert isinstance(app.screen, HistoryScreen)
        assert rows(app.screen)[0][2] == "2/3 named"                  # the list noticed
    drive(steps)


def test_a_missing_file_is_flagged_not_opened_and_can_be_removed(lib):
    lib["new"].unlink()

    async def steps(app, s, pilot):
        assert "(missing)" in rows(s)[0][1]
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, HistoryScreen) and any("isn't there any more" in n.message for n in app._notifications)
        await pilot.press("x")                                        # export is refused for the same reason
        await pilot.pause()
        assert isinstance(app.screen, HistoryScreen)
        await pilot.press("d")
        await settle(app, pilot)
        assert [x[1] for x in rows(s)] == ["old.mp4"]
    drive(steps)


def test_d_removes_the_entry_but_never_the_file(lib):
    async def steps(app, s, pilot):
        await pilot.press("d")
        await settle(app, pilot)
        assert [x[1] for x in rows(s)] == ["old.mp4"] and lib["new"].exists()
        assert [Path(e.path).name for e in history.load()] == ["old.json"]
    drive(steps)


def test_x_exports_the_highlighted_transcript_and_the_list_shows_the_note(lib, tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    cfg = profiles_path()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(f'[profiles.meetings]\nroot = "{vault}"\nnote_path = "Meetings/{{date}} - {{title}}.md"\naudio = false\n')

    async def steps(app, s, pilot):
        await pilot.press("x")
        await pilot.pause()
        assert isinstance(app.screen, ExportScreen)
        app.screen.query_one("#title", Input).value = "Weekly"
        await pilot.pause()
        await pilot.pause()
        await pilot.press("ctrl+s")
        await app.workers.wait_for_complete()
        await settle(app, pilot)
        assert isinstance(app.screen, HistoryScreen)
        assert rows(app.screen)[0][4] == "2026-09-23 - Weekly.md"      # the note shows in the Notes column
        assert history.load()[0].exports and Path(history.load()[0].exports[0]).is_file()
    drive(steps)


def test_i_adds_every_transcript_in_a_folder(lib, tmp_path):
    extra = tmp_path / "older"
    extra.mkdir()
    (extra / "a.json").write_text(json.dumps(result("a.mp4")))
    (extra / "b.json").write_text(json.dumps(result("b.mp4")))
    (extra / "notes.json").write_text(json.dumps({"not": "ours"}))

    async def steps(app, s, pilot):
        await pilot.press("i")
        await pilot.pause()
        assert isinstance(app.screen, BrowserScreen) and app.screen.mode == "dir"
        app.screen.cwd = tmp_path
        app.screen.render_columns()
        await pilot.pause()
        names = [e.path.name for e in app.screen.entries]
        await pilot.press(*(["down"] * names.index("older")), "enter")
        await settle(app, pilot)
        await settle(app, pilot)
        assert isinstance(app.screen, HistoryScreen)
        assert sorted(x[1] for x in rows(s)) == ["2026-09-23 Weekly.mp4", "a.mp4", "b.mp4", "old.mp4"]
        assert any("Added 2 transcripts" in n.message for n in app._notifications)
    drive(steps)


def test_o_opens_a_file_from_disk_and_lists_it(lib, tmp_path):
    other = tmp_path / "elsewhere" / "talk.json"
    other.parent.mkdir()
    other.write_text(json.dumps(result("talk.mp4")))

    async def steps(app, s, pilot):
        await pilot.press("o")
        await pilot.pause()
        app.screen.cwd = other.parent
        app.screen.render_columns()
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, ResultScreen)
        await pilot.press("escape")
        await settle(app, pilot)
        assert "talk.mp4" in [x[1] for x in rows(app.screen)]         # opening it put it on the list
    drive(steps)


def test_filter_narrows_the_list_and_enter_hands_the_keyboard_back(lib):
    async def steps(app, s, pilot):
        await pilot.press("slash")
        assert s.focused is s.query_one("#filter", Input)
        await pilot.press(*"weekly")
        assert [x[1] for x in rows(s)] == ["2026-09-23 Weekly.mp4"] and s.sub_title == "past transcripts: 1 of 2"
        await pilot.press("enter")
        assert s.focused is s.query_one("#entries", DataTable)
        s.query_one("#filter", Input).value = "zzz"
        await pilot.pause()
        assert rows(s) == [] and "Nothing matches" in hint(s)
        s.query_one("#filter", Input).value = ""
        await pilot.pause()
        assert len(rows(s)) == 2
    drive(steps)


def test_the_screen_fits_an_80x24_terminal(lib):
    async def steps(app, s, pilot):
        for wid in ("#filter", "#entries"):
            r = s.query_one(wid).region
            assert r.height > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
    drive(steps, size=(80, 24))
