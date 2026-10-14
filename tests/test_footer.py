"""The footer wraps its key hints onto more rows instead of cutting them off."""
import asyncio
import json

from howl.footer import pack_rows
from howl.menu_screen import MenuScreen
from howl.tui import HowlApp
from howl.viewer import ResultScreen
from howl.transcript import make_section


def test_pack_rows_wraps_like_text():
    assert pack_rows([10, 10, 10], 100) == [[0, 1, 2]]
    assert pack_rows([10, 10, 10], 25) == [[0, 1], [2]]
    assert pack_rows([30, 5], 20) == [[0], [1]]               # an item wider than the row still gets a row of its own
    assert pack_rows([], 80) == []
    assert pack_rows([40, 40, 40], 80) == [[0, 1], [2]]


def make_result() -> dict:
    parts = lambda t, a, b: [{"start": a, "end": b, "text": t}]
    return {"source": "meeting.mp4", "model": "small", "language": "en",
            "speakers": {"SPEAKER_00": {"name": None, "score": None, "manual": False}},
            "embeddings": {"SPEAKER_00": [1.0, 0.0]},
            "utterances": [make_section("SPEAKER_00", parts("Hello there.", 0.0, 2.0)),
                           make_section("SPEAKER_00", parts("How are you?", 2.0, 4.0))]}


def screen_text(app) -> str:
    """The screen as plain text (the SVG export turned back into lines)."""
    import html
    import re
    rows = {}
    for m in re.finditer(r'<text[^>]*x="([\d.]+)" y="([\d.]+)"[^>]*>(.*?)</text>', app.export_screenshot()):
        rows.setdefault(float(m.group(2)), []).append((float(m.group(1)), html.unescape(m.group(3)).replace("\xa0", " ")))
    return "\n".join("".join(t for _, t in sorted(rows[y])).rstrip() for y in sorted(rows))


def viewer_footer(tmp_path, size):
    p = tmp_path / "meeting.json"
    p.write_text(json.dumps(make_result()))
    out = {}

    async def go():
        app = HowlApp(input_path=str(p))
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
            footer = app.screen.query_one("WrapFooter")
            out["rows"] = footer.size.height
            out["text"] = screen_text(app)
            out["descriptions"] = [b.description for _, b, _, _ in app.screen.active_bindings.values() if b.show]
    asyncio.run(go())
    return out


def test_a_narrow_viewer_shows_every_key_hint_across_several_rows(tmp_path):
    out = viewer_footer(tmp_path, (70, 30))
    assert out["rows"] > 1
    assert "Delete section" in out["descriptions"] and "Locate recording" in out["descriptions"]
    for text in out["descriptions"]:
        assert text in out["text"], f"hint {text!r} is not visible on screen"


def test_a_wide_terminal_keeps_the_footer_short(tmp_path):
    narrow, wide = viewer_footer(tmp_path, (70, 30)), viewer_footer(tmp_path, (240, 30))
    assert wide["rows"] < narrow["rows"] and wide["rows"] <= 2


def test_the_menu_footer_is_one_row_when_it_fits():
    async def go():
        app = HowlApp()
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, MenuScreen)
            assert app.screen.query_one("WrapFooter").size.height == 1
    asyncio.run(go())
