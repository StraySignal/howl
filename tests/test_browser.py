"""The three-column file browser: columns, arrow-key navigation, choosing, marking."""
import asyncio
import os
from pathlib import Path

import pytest
from textual.app import App
from textual.widgets import OptionList, Static

from howl.browser import BrowserScreen, human_size, list_entries
from howl.jobqueue import MEDIA_EXTENSIONS


class Host(App):
    def __init__(self, **kw):
        super().__init__()
        self.kw, self.result = kw, "unset"

    def on_mount(self):
        self.push_screen(BrowserScreen(**self.kw), lambda r: setattr(self, "result", r))


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "root"
    (root / "Alpha" / "sub1").mkdir(parents=True)
    (root / "Alpha" / "a.txt").write_text("x")
    (root / "Alpha" / "rec1.mp4").write_text("12345")
    (root / "Beta").mkdir()
    (root / ".hidden").mkdir()
    (root / "notes.txt").write_text("x")
    (root / "talk.wav").write_text("x")
    (root / "ZED.MP4").write_text("x")
    return root


def drive(steps, size=(120, 36), **kw):
    async def go():
        app = Host(**kw)
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            await steps(app, app.screen, pilot)
        return app.result
    return asyncio.run(go())


def names(screen, col):
    w = screen.query_one(f"#{col}", OptionList)
    return [w.get_option_at_index(i).prompt.plain.strip() for i in range(w.option_count)]


def cursor(screen, col="mid"):
    w = screen.query_one(f"#{col}", OptionList)
    return None if w.highlighted is None else w.get_option_at_index(w.highlighted).prompt.plain.strip()


def where(screen):
    return str(screen.query_one("#where", Static).render())


FILES = dict(mode="files", extensions=MEDIA_EXTENSIONS)


# ---- the three columns ----------------------------------------------------------------

def test_three_columns_show_parent_here_and_the_highlighted_folders_contents(tree):
    async def steps(app, s, pilot):
        assert names(s, "mid") == ["Alpha/", "Beta/", "talk.wav", "ZED.MP4"]          # folders first, then files; .txt and hidden are out
        assert "root/" in names(s, "left") and cursor(s, "left") == "root/"            # one level up, with where we are highlighted
        assert cursor(s) == "Alpha/" and names(s, "right") == ["sub1/", "rec1.mp4"]    # preview of the highlighted folder
        await pilot.press("down")
        assert cursor(s) == "Beta/" and names(s, "right") == ["(empty)"]
        await pilot.press("down", "down")
        assert cursor(s) == "ZED.MP4"
        assert names(s, "right") == ["1 B", "modified " + names(s, "right")[1].split("modified ")[1]]   # a file shows its details
    drive(steps, start=tree, **FILES)


def test_right_goes_deeper_and_left_comes_back_to_where_you_were(tree):
    async def steps(app, s, pilot):
        await pilot.press("right")                                    # into Alpha
        assert where(s).endswith("Alpha") and names(s, "mid") == ["sub1/", "rec1.mp4"]
        assert cursor(s, "left") == "Alpha/" and "Beta/" in names(s, "left")            # left column: the level above, Alpha highlighted
        await pilot.press("down", "right")                            # a file: Right does nothing
        assert cursor(s) == "rec1.mp4" and where(s).endswith("Alpha")
        await pilot.press("up", "right")                              # into sub1 (empty)
        assert where(s).endswith("sub1") and names(s, "mid") == ["(empty)"]
        await pilot.press("left", "left")                             # back out to root, with Alpha selected again
        assert where(s).endswith("root") and cursor(s) == "Alpha/"
    drive(steps, start=tree, **FILES)


def test_left_at_the_top_of_the_filesystem_does_nothing():
    async def steps(app, s, pilot):
        assert names(s, "left") == []                                 # no level above /
        await pilot.press("left")
        assert where(s).endswith("/") and s.cwd == Path("/")
    drive(steps, start="/", mode="dir")


def test_escape_cancels(tree):
    async def steps(app, s, pilot):
        await pilot.press("escape")
    assert drive(steps, start=tree, **FILES) is None


# ---- choosing -------------------------------------------------------------------------

def test_enter_selects_the_highlighted_folder_or_file(tree):
    async def steps(app, s, pilot):
        await pilot.press("enter")
    assert drive(steps, start=tree, **FILES) == [tree / "Alpha"]          # a folder stands for the recordings inside it

    async def steps2(app, s, pilot):
        await pilot.press("down", "down", "enter")
    assert drive(steps2, start=tree, **FILES) == [tree / "talk.wav"]


def test_dir_mode_shows_only_folders_and_enter_picks_the_highlighted_one(tree):
    async def steps(app, s, pilot):
        assert names(s, "mid") == ["Alpha/", "Beta/"] and names(s, "right") == ["sub1/"]
        await pilot.press("down", "enter")
    assert drive(steps, start=tree, mode="dir") == [tree / "Beta"]


def test_dir_mode_enter_in_an_empty_folder_or_c_chooses_the_folder_you_are_in(tree):
    async def steps(app, s, pilot):
        await pilot.press("down", "right", "enter")                   # into empty Beta, then Enter
    assert drive(steps, start=tree, mode="dir") == [tree / "Beta"]

    async def steps2(app, s, pilot):
        await pilot.press("right", "c")                               # into Alpha, "choose this folder"
    assert drive(steps2, start=tree, mode="dir") == [tree / "Alpha"]

    async def steps3(app, s, pilot):
        await pilot.press("c")                                        # does nothing in files mode: the browser stays open
        assert app.result == "unset" and isinstance(app.screen, BrowserScreen)
        await pilot.press("escape")
    assert drive(steps3, start=tree, **FILES) is None


def test_space_marks_several_and_enter_returns_them_all(tree):
    async def steps(app, s, pilot):
        await pilot.press("down", "down")                             # talk.wav
        await pilot.press("space")                                    # mark it, cursor moves on to ZED.MP4
        assert cursor(s) == "ZED.MP4" and "● talk.wav" in names(s, "mid")
        await pilot.press("space")
        assert "2 marked" in where(s) and "● ZED.MP4" in names(s, "mid")
        await pilot.press("up", "up", "up", "space")                  # also Alpha (a folder); marks survive navigation
        await pilot.press("enter")
    assert drive(steps, start=tree, **FILES) == [tree / "Alpha", tree / "talk.wav", tree / "ZED.MP4"]   # display order


def test_a_marks_every_file_here_and_again_unmarks(tree):
    async def steps(app, s, pilot):
        await pilot.press("a")
        assert "2 marked" in where(s)
        await pilot.press("a")
        assert "marked" not in where(s)
        await pilot.press("a", "enter")
    assert drive(steps, start=tree, **FILES) == [tree / "talk.wav", tree / "ZED.MP4"]


# ---- other keys -----------------------------------------------------------------------

def test_dot_toggles_hidden_folders_and_keeps_your_place(tree):
    async def steps(app, s, pilot):
        assert ".hidden/" not in names(s, "mid")
        await pilot.press("down")                                     # Beta
        await pilot.press("full_stop")
        assert names(s, "mid")[0] == ".hidden/" and cursor(s) == "Beta/"
        await pilot.press("full_stop")
        assert ".hidden/" not in names(s, "mid") and cursor(s) == "Beta/"
    drive(steps, start=tree, **FILES)


def test_tilde_jumps_to_the_home_folder(tree):
    home = Path.home()
    (home / "Videos").mkdir(exist_ok=True)

    async def steps(app, s, pilot):
        await pilot.press("tilde")
        assert s.cwd == home.resolve() and "Videos/" in names(s, "mid")
    drive(steps, start=tree, **FILES)


def test_start_inside_a_file_or_a_missing_path_falls_back_to_a_real_folder(tree):
    async def steps(app, s, pilot):
        assert s.cwd == tree.resolve()
    drive(steps, start=tree / "talk.wav", **FILES)
    drive(steps, start=tree / "gone" / "deeper", **FILES)


def test_extension_filter_is_case_insensitive_and_files_can_be_shown_unfiltered(tree):
    entries = list_entries(tree, extensions=MEDIA_EXTENSIONS)
    assert [e.path.name for e in entries] == ["Alpha", "Beta", "talk.wav", "ZED.MP4"]
    assert [e.path.name for e in list_entries(tree)] == ["Alpha", "Beta", "notes.txt", "talk.wav", "ZED.MP4"]
    assert [e.path.name for e in list_entries(tree, dirs_only=True, show_hidden=True)] == [".hidden", "Alpha", "Beta"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read anything")
def test_an_unreadable_folder_is_reported_not_a_crash(tree):
    locked = tree / "Locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        async def steps(app, s, pilot):
            await pilot.press("down", "down")                         # Locked/ sorts after Beta/
            assert cursor(s) == "Locked/" and names(s, "right") == ["(can't read this folder)"]
            await pilot.press("right")                                # refuses to go in, stays put
            assert where(s).endswith("root")
        drive(steps, start=tree, **FILES)
    finally:
        locked.chmod(0o755)


def test_human_size():
    assert [human_size(n) for n in (0, 1, 1023, 1024, 1536, 5 * 1024 ** 2)] == ["0 B", "1 B", "1023 B", "1.0 KB", "1.5 KB", "5.0 MB"]


def test_the_three_columns_fit_an_80x24_terminal(tree):
    async def steps(app, s, pilot):
        for wid in ("#left", "#mid", "#right", "#where", "#hint"):
            r = s.query_one(wid).region
            assert r.height > 0 and r.width > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
        assert s.query_one("#left").region.x < s.query_one("#mid").region.x < s.query_one("#right").region.x
    drive(steps, size=(80, 24), start=tree, **FILES)
