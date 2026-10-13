"""The export screen, driven headlessly through the viewer (real planning, real ffmpeg for the audio)."""
import asyncio
import json
import shutil
import subprocess

import pytest
from textual.widgets import Button, Checkbox, Input, Select, Static

from howl.export_screen import END_OF_NOTE, ExportScreen
from howl.profiles import profiles_path
from howl.session import Session
from howl.tui import HowlApp
from howl.transcript import make_section
from howl.viewer import ResultScreen

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")

TEMPLATE = "---\ndate: <% moment().format(\"YYYY-MM-DD\") %>\n---\n# Agenda\n- \n# Notes\n- \n# Actions\n- \n"


def sec(start, end, speaker, text):
    return make_section(speaker, [{"start": start, "end": end, "text": text}])


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    (root / "templates").mkdir(parents=True)
    (root / "templates" / "Meeting.md").write_text(TEMPLATE)
    folder = root / "Meetings" / "2026" / "2026-09"
    folder.mkdir(parents=True)
    for n in ("2026-09-02 - Weekly T3.md", "2026-09-09 - Weekly T3.md", "2026-09-10 - All Hands.md"):
        (folder / n).write_text("x")
    rec = tmp_path / "rec"
    rec.mkdir()
    media = rec / "2026-09-23 10-00-34.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
                    "-c:a", "aac", str(media)], check=True)
    result = {"source": media.name, "model": "small", "language": "en",
              "speakers": {"SPEAKER_00": {"name": "Alice", "score": None, "manual": True}}, "embeddings": {},
              "utterances": [sec(2.0, 4.0, "SPEAKER_00", "Hello everyone.")]}
    js = rec / "2026-09-23 10-00-34.json"
    js.write_text(json.dumps(result))
    cfg = profiles_path()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(f'''[profiles.meetings]
root = "{root}"
note_path = "Meetings/{{yyyy}}/{{yyyy}}-{{mm}}/{{date}} - {{title}}.md"
template = "templates/Meeting.md"
heading = "Notes"
audio_dir = "Recordings"

[profiles.plain]
root = "{root}"
note_path = "Plain/{{date}} - {{title}}.md"
placement = "start"
audio = false
''')
    return root, js


def drive(js, steps, size=(120, 40)):
    async def go():
        app = HowlApp(str(js))
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
            await pilot.press("E")
            await pilot.pause()
            assert isinstance(app.screen, ExportScreen)
            await steps(app, app.screen, pilot)
    asyncio.run(go())


async def settle(pilot):
    await pilot.pause()
    await pilot.pause()


def preview_text(screen) -> str:
    return screen.render_plan().plain


def test_no_profiles_offers_to_create_the_example(vault):
    root, js = vault
    profiles_path().write_text("")                       # exists but empty: no profiles

    async def steps(app, screen, pilot):
        assert "No export profiles yet" in str(screen.query_one("#msg", Static).render())
        await pilot.click("#init")
        await settle(pilot)
        assert "meetings" in screen.profiles and screen.query_one("#title", Input)    # the form appeared
    drive(js, steps)


def test_broken_profiles_show_the_error_and_no_create_button(vault):
    root, js = vault
    profiles_path().write_text('[profiles.x]\nroot = "/v"\nmode = "sideways"\n')

    async def steps(app, screen, pilot):
        assert "mode must be one of" in str(screen.query_one("#msg", Static).render())
        assert not screen.query("#init")
    drive(js, steps)


def test_preview_follows_the_form(vault):
    root, js = vault

    async def steps(app, screen, pilot):
        export = screen.query_one("#export", Button)
        assert export.disabled and screen.error == "Enter a meeting name."
        screen.query_one("#title", Input).value = "All Hands"
        await settle(pilot)
        assert screen.plan and screen.plan.action == "create" and not export.disabled
        assert screen.plan.note.name == "2026-09-23 - All Hands.md"
        assert screen.plan.heading == "# Notes"                                        # profile default, matched in the template
        assert "Alice **00:00:02** Hello everyone." in preview_text(screen)
        screen.query_one("#date", Input).value = "2026-13-45"
        await settle(pilot)
        assert screen.plan is None and "YYYY-MM-DD" in screen.error and export.disabled
        screen.query_one("#date", Input).value = "2026-10-01"
        await settle(pilot)
        assert screen.plan.note.name == "2026-10-01 - All Hands.md" and screen.plan.note.parent.name == "2026-10"
    drive(js, steps)


def test_headings_come_from_the_template_and_choices_change_the_plan(vault):
    root, js = vault

    async def steps(app, screen, pilot):
        screen.query_one("#title", Input).value = "Something new"
        await settle(pilot)
        heading = screen.query_one("#heading", Select)
        assert [str(v) for _, v in heading._options] == [END_OF_NOTE, "# Agenda", "# Notes", "# Actions"]
        heading.value = "# Actions"
        screen.query_one("#placement", Select).value = "before"
        await settle(pilot)
        lines = screen.plan.text.splitlines()
        assert (screen.plan.heading, screen.plan.placement) == ("# Actions", "before")
        assert lines.index("# Actions") > lines.index("<!-- howl:end 2026-09-23 10-00-34 -->")
        heading.value = END_OF_NOTE
        await settle(pilot)
        assert screen.plan.heading is None and screen.plan.text.rstrip().splitlines()[-1].startswith("<!-- howl:end")
    drive(js, steps)


def test_audio_options_and_profile_switch(vault):
    root, js = vault

    async def steps(app, screen, pilot):
        screen.query_one("#title", Input).value = "T"
        await settle(pilot)
        assert screen.plan.audio_dst is not None and screen.plan.block[1].startswith("![[")
        screen.query_one("#position", Select).value = "after"
        await settle(pilot)
        assert screen.plan.block[-2].startswith("![[")
        screen.query_one("#audio", Checkbox).value = False
        await settle(pilot)
        assert screen.plan.audio_dst is None and not any(l.startswith("![[") for l in screen.plan.block)
        screen.query_one("#profile", Select).value = "plain"                           # its own defaults take over
        await settle(pilot)
        assert screen.query_one("#placement", Select).value == "start"
        assert screen.query_one("#audio", Checkbox).value is False
        assert screen.plan.note.parent.name == "Plain"
    drive(js, steps)


def test_title_autocompletes_from_existing_meeting_names(vault):
    root, js = vault

    async def steps(app, screen, pilot):
        s = screen.query_one("#title", Input).suggester
        assert await s.get_suggestion("wee") == "Weekly T3" and await s.get_suggestion("all") == "All Hands"
    drive(js, steps)


def test_export_writes_note_and_audio_then_returns_to_the_viewer(vault):
    root, js = vault

    async def steps(app, screen, pilot):
        screen.query_one("#title", Input).value = "All Hands"
        await settle(pilot)
        await pilot.press("ctrl+s")
        await app.workers.wait_for_complete()
        await settle(pilot)
        assert isinstance(app.screen, ResultScreen)
        note = root / "Meetings/2026/2026-09/2026-09-23 - All Hands.md"
        audio = root / "Recordings/2026-09-23 - All Hands.m4a"
        assert note.is_file() and audio.is_file() and audio.stat().st_size > 0
        text = note.read_text()
        assert "date: 2026-09-23" in text and "![[2026-09-23 - All Hands.m4a]]" in text
        assert text.index("# Notes") < text.index("howl:begin") < text.index("# Actions")
        # exporting again offers to replace rather than duplicate
        await pilot.press("E")
        await pilot.pause()
        app.screen.query_one("#title", Input).value = "All Hands"
        await settle(pilot)
        assert app.screen.plan.action == "replace" and "Replace the earlier transcript" in preview_text(app.screen)
    drive(js, steps)


def test_export_failure_is_shown_and_screen_stays(vault):
    root, js = vault

    async def steps(app, screen, pilot):
        screen.query_one("#title", Input).value = "T"
        await settle(pilot)
        screen.plan.note.parent.mkdir(parents=True, exist_ok=True)
        screen.plan.note.write_text("appeared meanwhile")                              # planned as "create", now exists
        await pilot.press("ctrl+s")
        await app.workers.wait_for_complete()
        await settle(pilot)
        assert isinstance(app.screen, ExportScreen) and not screen.busy
        note = root / "Meetings/2026/2026-09/2026-09-23 - T.md"
        assert note.read_text() == "appeared meanwhile"                                # never overwritten
        assert "Failed: " in preview_text(screen) and "appeared while exporting" in preview_text(screen)
    drive(js, steps)


def test_buttons_are_visible_on_an_80x24_terminal(vault):
    root, js = vault

    async def steps(app, screen, pilot):
        for wid in ("#export", "#cancel", "#title", "#profile"):
            r = screen.query_one(wid).region
            assert r.height > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
    drive(js, steps, size=(80, 24))


def test_escape_goes_back_without_writing(vault):
    root, js = vault

    async def steps(app, screen, pilot):
        screen.query_one("#title", Input).value = "Never written"
        await settle(pilot)
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, ResultScreen)
        assert not (root / "Meetings/2026/2026-09/2026-09-23 - Never written.md").exists()
    drive(js, steps)


def test_enter_in_the_title_field_exports(vault):
    root, js = vault

    async def steps(app, screen, pilot):
        await pilot.press(*"Quick one", "enter")
        await app.workers.wait_for_complete()
        await settle(pilot)
        assert isinstance(app.screen, ResultScreen)
        assert (root / "Meetings/2026/2026-09/2026-09-23 - Quick one.md").is_file()
    drive(js, steps)


def test_profiles_file_with_content_but_no_profiles_explains_itself(vault):
    root, js = vault
    profiles_path().write_text("# my notes about profiles\n")

    async def steps(app, screen, pilot):
        assert "has no [profiles.NAME] tables" in str(screen.query_one("#msg", Static).render())
        assert not screen.query("#init")
    drive(js, steps)


def test_people_checkbox_adds_named_speakers_to_the_plan(vault):
    root, js = vault

    async def steps(app, screen, pilot):
        screen.query_one("#title", Input).value = "T"
        await settle(pilot)
        box = screen.query_one("#people", Checkbox)
        assert box.value is False and screen.plan.people_added == []        # profile has no people_property
        box.value = True
        await settle(pilot)
        assert screen.plan.people_added == ["[[Alice]]"]
        assert "People" in preview_text(screen) and "+ [[Alice]]" in preview_text(screen)
        assert 'people:\n  - "[[Alice]]"' in screen.plan.text
    drive(js, steps)
