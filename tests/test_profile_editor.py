"""The profile editor screen, opened from the export screen (headless)."""
import asyncio
import json
from pathlib import Path

import pytest
from textual.widgets import Button, Checkbox, Input, Select, Static

from howl.export_screen import ExportScreen
from howl.profile_editor import ProfileEditor
from howl.profiles import load_profiles, profiles_path
from howl.session import Session
from howl.transcript import make_section
from howl.tui import HowlApp
from howl.viewer import ResultScreen


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / "vault"
    (root / "templates").mkdir(parents=True)
    (root / "templates" / "Meeting.md").write_text("# Notes\n")
    result = {"source": "2026-09-23 10-00-34.mp4", "model": "small", "language": "en",
              "speakers": {"SPEAKER_00": {"name": "Alice", "score": None, "manual": True}}, "embeddings": {},
              "utterances": [make_section("SPEAKER_00", [{"start": 0, "end": 2, "text": "Hello."}])]}
    js = tmp_path / "rec.json"
    js.write_text(json.dumps(result))
    cfg = profiles_path()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(f'''# hand-written profiles
[profiles.meetings]
root = "{root}"            # my vault
note_path = "Meetings/{{date}} - {{title}}.md"
template = "templates/Meeting.md"
heading = "Notes"
audio = false

[profiles.other]
root = "{root}"
''')
    return root, js, cfg


def drive(js, steps, size=(120, 50)):
    async def go():
        app = HowlApp(str(js))
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, ResultScreen)
            await pilot.press("E")
            await pilot.pause()
            assert isinstance(app.screen, ExportScreen)
            await steps(app, pilot)
    asyncio.run(go())


async def open_editor(app, pilot, button):
    await pilot.click(button)
    await pilot.pause()
    await pilot.pause()
    assert isinstance(app.screen, ProfileEditor)
    return app.screen


def status(screen) -> str:
    return str(screen.query_one("#status", Static).render())


def test_editor_shows_current_values_example_path_and_template_status(setup):
    root, js, cfg = setup

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        assert ed.query_one("#name", Input).value == "meetings"
        assert ed.query_one("#f-heading", Input).value == "Notes"
        assert ed.query_one("#f-audio", Checkbox).value is False
        assert ed.query_one("#f-placement", Select).value == "end"          # default filled in
        assert "Example note:" in status(ed) and "Example Meeting.md" in status(ed) and "(found)" in status(ed)
        assert not ed.query_one("#save", Button).disabled
    drive(js, steps)


def test_saving_an_edit_updates_the_file_keeps_comments_and_refreshes_the_export_screen(setup):
    root, js, cfg = setup

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        ed.query_one("#f-placement", Select).value = "start"
        ed.query_one("#f-heading", Input).value = "Actions"
        ed.query_one("#f-people_property", Input).value = "people"
        await pilot.pause()
        await pilot.click("#save")
        await pilot.pause()
        await pilot.pause()
        assert isinstance(app.screen, ExportScreen)
        p = app.screen.profiles["meetings"]
        assert (p.placement, p.heading, p.people_property) == ("start", "Actions", "people")
        assert app.screen.query_one("#placement", Select).value == "start"   # the export form picked it up
        assert app.screen.query_one("#people", Checkbox).value is True
    drive(js, steps)
    text = cfg.read_text()
    assert "# hand-written profiles" in text and "# my vault" in text and "[profiles.other]" in text
    assert cfg.with_name("profiles.toml.bak").exists()


def test_invalid_input_disables_save_and_explains(setup):
    root, js, cfg = setup

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        save = ed.query_one("#save", Button)
        ed.query_one("#f-note_path", Input).value = "{nope}/{title}.md"
        await pilot.pause()
        assert save.disabled and "bad note_path" in status(ed)
        ed.query_one("#f-note_path", Input).value = "Meetings/{title}.txt"
        await pilot.pause()
        assert save.disabled and "should end in .md" in status(ed)
        ed.query_one("#f-note_path", Input).value = "Meetings/{title}.md"
        ed.query_one("#f-template", Input).value = "templates/Missing.md"
        await pilot.pause()
        assert not save.disabled and "NOT FOUND" in status(ed)               # a warning, not an error
        await pilot.press("ctrl+s")                                           # saving still works from the keyboard
        await pilot.pause()
        await pilot.pause()
        assert isinstance(app.screen, ExportScreen)
    drive(js, steps)
    assert load_profiles()["meetings"].note_path == "Meetings/{title}.md"


def test_new_profile_starts_from_a_copy_and_needs_a_name(setup):
    root, js, cfg = setup

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#new")
        assert ed.query_one("#name", Input).value == "" and ed.query_one("#f-heading", Input).value == "Notes"
        assert ed.query_one("#save", Button).disabled and "Enter a profile name" in status(ed)
        ed.query_one("#name", Input).value = "Client calls"
        ed.query_one("#f-note_path", Input).value = "Calls/{date} - {title}.md"
        await pilot.pause()
        await pilot.click("#save")
        await pilot.pause()
        await pilot.pause()
        assert set(app.screen.profiles) == {"meetings", "other", "Client calls"}
        assert str(app.screen.query_one("#profile", Select).value) == "Client calls"    # the new one is selected
    drive(js, steps)
    assert "# hand-written profiles" in cfg.read_text() and load_profiles()["Client calls"].heading == "Notes"


def test_delete_asks_first_then_removes_only_that_profile(setup):
    root, js, cfg = setup

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        await pilot.click("#delete")
        await pilot.pause()
        await pilot.press("down", "enter")                                    # "Keep it": nothing happens
        await pilot.pause()
        assert isinstance(app.screen, ProfileEditor) and "meetings" in load_profiles()
        await pilot.click("#delete")
        await pilot.pause()
        await pilot.press("enter")                                            # "Delete it"
        await pilot.pause()
        await pilot.pause()
        assert isinstance(app.screen, ExportScreen) and list(app.screen.profiles) == ["other"]
    drive(js, steps)
    assert list(load_profiles()) == ["other"] and "# hand-written profiles" in cfg.read_text()


def test_deleting_the_last_profile_returns_to_the_create_example_prompt(setup):
    root, js, cfg = setup
    cfg.write_text(f'[profiles.only]\nroot = "{root}"\n')

    async def steps(app, pilot):
        await open_editor(app, pilot, "#edit")
        await pilot.click("#delete")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        await pilot.pause()
        assert isinstance(app.screen, ExportScreen) and not app.screen.profiles
    drive(js, steps)


def test_cancel_and_escape_write_nothing(setup):
    root, js, cfg = setup
    before = cfg.read_text()

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        ed.query_one("#f-placement", Select).value = "before"
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, ExportScreen) and app.screen.profiles["meetings"].placement == "end"
    drive(js, steps)
    assert cfg.read_text() == before and not cfg.with_name("profiles.toml.bak").exists()


def test_save_and_cancel_are_visible_on_an_80x24_terminal(setup):
    root, js, cfg = setup

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        for wid in ("#save", "#cancel"):
            r = ed.query_one(wid).region
            assert r.height > 0 and r.bottom <= 24 and r.right <= 80, (wid, r)
    drive(js, steps, size=(80, 24))


# ---- the "…" buttons: choosing paths with the file browser ----------------------------------------------------

from howl.browser import BrowserScreen


def tree(root: Path):
    """Vault folders (alphabetical): Inbox/Calls, Meetings, Recordings, templates/{Meeting,Other}.md."""
    (root / "templates").mkdir(exist_ok=True)
    (root / "templates" / "Meeting.md").write_text("# Notes\n")
    (root / "templates" / "Other.md").write_text("x")
    for d in ("Meetings", "Recordings", "Inbox/Calls"):
        (root / d).mkdir(parents=True, exist_ok=True)


def field(ed, key):
    return ed.query_one(f"#f-{key}", Input).value


def test_browse_for_the_vault_folder_uses_home_shorthand_when_under_home(setup):
    root, js, cfg = setup
    (Path.home() / "Notes" / "Vault").mkdir(parents=True)

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        await pilot.click("#b-root")
        await pilot.pause()
        assert isinstance(app.screen, BrowserScreen) and app.screen.mode == "dir" and app.screen.cwd == root.resolve()
        await pilot.press("tilde", "right", "right", "c")                # home -> Notes -> Vault, choose the folder we're in
        await pilot.pause()
        assert field(ed, "root") == "~/Notes/Vault"                      # shortened, so the profile works on any computer
        assert "Example note" in status(ed)                              # and the editor re-validated with it
    drive(js, steps)


def test_browse_for_the_template_is_relative_to_the_vault_and_opens_beside_the_current_one(setup):
    root, js, cfg = setup
    tree(root)

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        await pilot.click("#b-template")
        await pilot.pause()
        b = app.screen
        assert isinstance(b, BrowserScreen) and b.mode == "files" and b.cwd == (root / "templates").resolve()
        assert [e.path.name for e in b.entries] == ["Meeting.md", "Other.md"]
        await pilot.press("down", "enter")
        await pilot.pause()
        assert field(ed, "template") == "templates/Other.md" and "(found)" in status(ed)
    drive(js, steps)


def test_a_template_outside_the_vault_keeps_its_full_path(setup, tmp_path):
    root, js, cfg = setup
    tree(root)
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "T.md").write_text("x")

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        await pilot.click("#b-template")
        await pilot.pause()
        await pilot.press("left", "left")                                # templates/ -> the vault -> the folder above it
        assert app.screen.cwd == tmp_path.resolve()
        await pilot.press("up", "right", "enter")                        # elsewhere/ is before vault/; into it; pick T.md
        await pilot.pause()
        assert field(ed, "template") == str((tmp_path / "elsewhere" / "T.md").resolve())
    drive(js, steps)


def test_choosing_a_folder_for_the_template_is_refused(setup):
    root, js, cfg = setup
    tree(root)

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        before = field(ed, "template")
        await pilot.click("#b-template")
        await pilot.pause()
        await pilot.press("left", "enter")                               # up to the vault with templates/ highlighted; Enter on it
        await pilot.pause()
        assert field(ed, "template") == before
        assert any("Choose a file" in n.message for n in app._notifications)
    drive(js, steps)


def test_browse_needs_the_vault_folder_first(setup):
    root, js, cfg = setup

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        ed.query_one("#f-root", Input).value = "/no/such/folder"
        await pilot.pause()
        for key in ("template", "audio_dir", "note_path"):
            await pilot.click(f"#b-{key}")
            await pilot.pause()
            assert isinstance(app.screen, ProfileEditor), key            # no browser opened
            await pilot.pause(0.3)
        assert sum("Choose the vault" in n.message for n in app._notifications) == 3
    drive(js, steps)


def test_browse_for_the_audio_folder_inside_the_vault(setup):
    root, js, cfg = setup
    tree(root)

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        await pilot.click("#b-audio_dir")
        await pilot.pause()
        assert app.screen.cwd == root.resolve() and [e.path.name for e in app.screen.entries] == ["Inbox", "Meetings", "Recordings", "templates"]
        await pilot.press("down", "down", "enter")                       # Recordings
        await pilot.pause()
        assert field(ed, "audio_dir") == "Recordings"
        await pilot.pause(0.3)
        await pilot.click("#b-audio_dir")
        await pilot.pause()
        await pilot.press("c")                                           # the vault folder itself
        await pilot.pause()
        assert field(ed, "audio_dir") == "."
    drive(js, steps)


def test_a_folder_outside_the_vault_is_refused_for_relative_settings(setup, tmp_path):
    root, js, cfg = setup
    tree(root)

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        before = field(ed, "audio_dir")
        await pilot.click("#b-audio_dir")
        await pilot.pause()
        await pilot.press("left", "c")                                   # up to the folder above the vault, choose it
        await pilot.pause()
        assert field(ed, "audio_dir") == before
        assert any("outside the vault" in n.message for n in app._notifications)
    drive(js, steps)


def test_browse_for_the_note_folder_keeps_the_placeholders(setup):
    root, js, cfg = setup
    tree(root)

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        ed.query_one("#f-note_path", Input).value = "Meetings/{yyyy}/{yyyy}-{mm}/{date} - {title}.md"
        await pilot.pause()
        await pilot.click("#b-note_path")
        await pilot.pause()
        assert app.screen.cwd == (root / "Meetings").resolve()           # opens in the folder the pattern already names
        await pilot.press("left", "up", "right", "right", "c")           # vault; Meetings -> Inbox; into Inbox, into Calls; choose
        await pilot.pause()
        assert field(ed, "note_path") == "Inbox/Calls/{yyyy}/{yyyy}-{mm}/{date} - {title}.md"
        assert "Inbox/Calls" in status(ed)
    drive(js, steps)


def test_cancelling_the_browser_changes_nothing(setup):
    root, js, cfg = setup
    tree(root)

    async def steps(app, pilot):
        ed = await open_editor(app, pilot, "#edit")
        before = {k: field(ed, k) for k in ("root", "template", "audio_dir", "note_path")}
        for key in before:
            await pilot.click(f"#b-{key}")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            await pilot.pause(0.3)
        assert {k: field(ed, k) for k in before} == before
    drive(js, steps)
