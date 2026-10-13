"""Export: planning, writing, audio extraction, re-export, and safety rules. Uses real ffmpeg."""
import json
import shutil
import subprocess
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from howl.cli import main
from howl.export import (ExportError, available_headings, backup_dir, execute, known_titles, plan_export,
                         recording_time, safe_name)
from howl.profiles import Profile
from howl.session import Session
from howl.transcript import make_section

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")

TEMPLATE = """---
categories:
  - "[[Meetings]]"
date: <% moment().format("YYYY-MM-DD") %>
---
# Agenda
- 
# Notes
- 
# Actions
- """


def sec(start, end, speaker, text):
    return make_section(speaker, [{"start": start, "end": end, "text": text}])


@pytest.fixture
def vault(tmp_path):
    """A vault with a template, and a recording named like the real screen recordings."""
    root = tmp_path / "vault"
    (root / "templates").mkdir(parents=True)
    (root / "templates" / "Meeting.md").write_text(TEMPLATE)
    rec = tmp_path / "rec"
    rec.mkdir()
    media = rec / "2026-09-23 10-00-34.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=20",
                    "-ac", "2", "-ar", "44100", "-c:a", "aac", "-b:a", "192k", str(media)], check=True)
    result = {
        "source": media.name, "model": "small", "language": "en",
        "speakers": {"SPEAKER_00": {"name": "Alice", "score": None, "manual": True},
                     "SPEAKER_01": {"name": None, "score": None, "manual": False}},
        "embeddings": {},
        "utterances": [sec(2.0, 4.0, "SPEAKER_00", "Hello everyone."), sec(65.0, 70.0, "SPEAKER_01", "Sounds good.")],
    }
    js = rec / "2026-09-23 10-00-34.json"
    js.write_text(json.dumps(result))
    return root, js


@pytest.fixture
def profile(vault):
    root, _ = vault
    return Profile(name="meetings", root=root, note_path="Meetings/{yyyy}/{yyyy}-{mm}/{date} - {title}.md",
                   template="templates/Meeting.md", heading="Notes", placement="end",
                   audio_dir="Recordings")


def probe(path, entries):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", entries,
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)["streams"][0]


def test_creates_note_from_template_with_block_under_heading(vault, profile):
    root, js = vault
    plan = plan_export(Session(js), profile, "All Hands")
    assert plan.action == "create" and plan.warnings == []
    assert plan.note == (root / "Meetings/2026/2026-09/2026-09-23 - All Hands.md").resolve()
    assert not plan.note.exists()                                         # planning writes nothing
    execute(plan)
    text = plan.note.read_text()
    assert "date: 2026-09-23" in text and "<%" not in text                # moment() filled from the recording date
    lines = text.splitlines()
    i = lines.index("# Notes")
    assert lines[i + 1] == "- " and lines[i + 2].startswith("<!-- howl:begin 2026-09-23 10-00-34 -->")
    assert lines[i + 3] == "![[2026-09-23 - All Hands.m4a]]"              # audio embed before the transcript
    assert lines[i + 4] == "> [!note]- Transcript"                       # collapsed callout
    assert lines[i + 5] == "> Alice **00:00:02** Hello everyone."
    assert lines[i + 6] == "> SPEAKER_01 **00:01:05** Sounds good."      # unnamed speakers keep their label
    assert lines[i + 8] == "# Actions"                                    # ended before the next heading


def test_audio_is_small_mono_aac_m4a(vault, profile):
    root, js = vault
    plan = plan_export(Session(js), profile, "All Hands")
    execute(plan)
    audio = root / "Recordings" / "2026-09-23 - All Hands.m4a"
    info = probe(audio, "stream=codec_name,channels,sample_rate")
    assert (info["codec_name"], info["channels"], info["sample_rate"]) == ("aac", 1, "24000")
    assert audio.stat().st_size < 0.4 * (js.parent / "2026-09-23 10-00-34.mp4").stat().st_size   # much smaller than the source
    assert not list((root / "Recordings").glob("*.howl-tmp*"))                                  # no temp leftovers


def test_audio_after_transcript_and_no_callout_and_no_markers(vault, profile):
    _, js = vault
    p = replace(profile, audio_position="after", callout=False, markers=False)
    block = plan_export(Session(js), p, "T").block
    assert block == ["Alice **00:00:02** Hello everyone.", "SPEAKER_01 **00:01:05** Sounds good.", "![[2026-09-23 - T.m4a]]"]


def test_mp3_format_and_expanded_callout(vault, profile):
    root, js = vault
    p = replace(profile, audio_format="mp3", callout_collapsed=False)
    plan = plan_export(Session(js), p, "T")
    assert plan.block[2] == "> [!note]+ Transcript"
    if shutil.which("ffmpeg") and "libmp3lame" in subprocess.run(["ffmpeg", "-encoders"], capture_output=True, text=True).stdout:
        execute(plan)
        assert probe(root / "Recordings" / "2026-09-23 - T.m4a".replace("m4a", "mp3"), "stream=codec_name")["codec_name"] == "mp3"


def test_inject_into_existing_note_with_backup_and_untouched_rest(vault, profile):
    root, js = vault
    note = root / "Meetings/2026/2026-09/2026-09-23 - All Hands.md"
    note.parent.mkdir(parents=True)
    original = "---\ntype: x\n---\n# Notes\n- my own bullet\n# Actions\n- [ ] do it #t <!-- abc -->\n"
    note.write_text(original)
    plan = plan_export(Session(js), profile, "All Hands")
    assert plan.action == "inject"
    msgs = execute(plan)
    new = note.read_text()
    assert "- my own bullet" in new and "- [ ] do it #t <!-- abc -->" in new          # nothing else disturbed
    assert new.index("my own bullet") < new.index("howl:begin") < new.index("# Actions")
    saved, = backup_dir().glob("* 2026-09-23 - All Hands.md")
    assert saved.read_text() == original and "backup:" in msgs[-1]


def test_reexport_replaces_the_block_instead_of_duplicating(vault, profile):
    root, js = vault
    s = Session(js)
    execute(plan_export(s, profile, "All Hands"))
    s.edit_text(0, "Hello, team.")                                         # edit in the viewer, then export again
    plan = plan_export(Session(js), profile, "All Hands")
    assert plan.action == "replace"
    execute(plan)
    text = plan.note.read_text()
    assert text.count("howl:begin") == 1 and text.count("![[") == 1
    assert "Hello, team." in text and "Hello everyone." not in text
    assert len(list(backup_dir().glob("*"))) == 1


def test_modes_new_and_inject_enforce_their_rules(vault, profile):
    root, js = vault
    s = Session(js)
    with pytest.raises(ExportError, match="doesn't exist"):
        plan_export(s, replace(profile, mode="inject"), "All Hands")
    execute(plan_export(s, profile, "All Hands"))
    with pytest.raises(ExportError, match="already exists"):
        plan_export(s, replace(profile, mode="new"), "All Hands")


def test_create_never_overwrites_a_note_that_appears_after_planning(vault, profile):
    _, js = vault
    plan = plan_export(Session(js), profile, "All Hands")
    plan.note.parent.mkdir(parents=True, exist_ok=True)
    plan.note.write_text("written by someone else in the meantime")
    with pytest.raises(ExportError, match="appeared while exporting"):
        execute(plan)
    assert plan.note.read_text() == "written by someone else in the meantime"


def test_heading_not_found_lists_the_available_ones(vault, profile):
    _, js = vault
    with pytest.raises(ExportError, match="available: # Agenda, # Notes, # Actions"):
        plan_export(Session(js), replace(profile, heading="Minutes"), "T")
    assert plan_export(Session(js), profile, "T", heading="Actions", placement="before").text.index("howl:begin") \
        < plan_export(Session(js), profile, "T").text.index("# Actions")


def test_empty_heading_means_end_of_note_even_when_the_profile_has_one(vault, profile):
    _, js = vault
    plan = plan_export(Session(js), profile, "T", heading="")          # profile says Notes; "" overrides it
    assert plan.heading is None
    assert plan.text.rstrip().splitlines()[-1].startswith("<!-- howl:end") and plan.text.index("# Actions") < plan.text.index("howl:begin")


def test_no_template_creates_just_the_block(vault, profile):
    _, js = vault
    plan = plan_export(Session(js), replace(profile, template=None, audio=False, markers=False), "T")
    assert plan.text.startswith("> [!note]- Transcript\n") and plan.text.endswith("Sounds good.\n")


def test_templater_tags_trigger_a_warning(vault, profile):
    root, js = vault
    (root / "templates" / "Meeting.md").write_text("<%* await tp.file.title %>\n# Notes\n")
    assert any("Templater" in w for w in plan_export(Session(js), profile, "T").warnings)


def test_missing_recording_skips_audio_with_a_warning(vault, profile):
    _, js = vault
    (js.parent / "2026-09-23 10-00-34.mp4").unlink()
    plan = plan_export(Session(js), profile, "T")
    assert plan.audio_dst is None and any("audio skipped" in w for w in plan.warnings)
    assert not any(l.startswith("![[") for l in plan.block)


def test_existing_audio_is_reused_not_overwritten(vault, profile):
    root, js = vault
    audio = root / "Recordings" / "2026-09-23 - T.m4a"
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b"precious")
    msgs = execute(plan_export(Session(js), profile, "T"))
    assert audio.read_bytes() == b"precious" and "reusing" in msgs[0]


def test_titles_are_sanitised_and_paths_cannot_escape_the_root(vault, profile):
    _, js = vault
    assert safe_name('A/B: C? #1 [x]|^') == "AB C 1 x"
    with pytest.raises(ExportError, match="title is empty"):
        safe_name(" ./?:")
    with pytest.raises(ExportError, match="outside"):
        plan_export(Session(js), replace(profile, note_path="../elsewhere/{title}.md"), "T")
    plan = plan_export(Session(js), profile, "Q3/Review: kickoff")
    assert plan.note.name == "2026-09-23 - Q3Review kickoff.md"


def test_recording_time_from_filename_then_mtime(vault, tmp_path):
    _, js = vault
    assert recording_time(Session(js)) == datetime(2026, 9, 23, 10, 0, 0) + (datetime(2026, 9, 23, 10, 0, 34) - datetime(2026, 9, 23, 10, 0, 0))
    r = json.loads(js.read_text())
    r["source"] = "no-date-here.mp4"
    other = tmp_path / "other.json"
    other.write_text(json.dumps(r))
    assert recording_time(Session(other)).year >= 2026


def test_cli_dry_run_then_write(vault, profile, capsys, monkeypatch):
    root, js = vault
    from howl import profiles
    cfg = profiles.profiles_path()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(f'[profiles.meetings]\nroot = "{root}"\nnote_path = "Meetings/{{date}} - {{title}}.md"\n'
                   f'template = "templates/Meeting.md"\nheading = "Notes"\naudio_dir = "Recordings"\n')
    note = root / "Meetings" / "2026-09-23 - All Hands.md"
    assert main(["export", str(js), "-p", "meetings", "-t", "All Hands", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"will create: {note.resolve()}" in out and "placement: end of heading 'Notes'" in out
    assert not note.exists() and not (root / "Recordings").exists()          # dry run touched nothing
    monkeypatch.setattr("builtins.input", lambda _: "n")
    assert main(["export", str(js), "-p", "meetings", "-t", "All Hands"]) == 1 and not note.exists()
    assert main(["export", str(js), "-p", "meetings", "-t", "All Hands", "--date", "2026-10-01", "-y"]) == 0
    assert (root / "Meetings" / "2026-10-01 - All Hands.md").exists()
    with pytest.raises(SystemExit, match="no profile"):
        main(["export", str(js), "-p", "nope", "-t", "x"])


def test_known_titles_by_frequency_with_date_prefix_stripped(vault, profile):
    root, _ = vault
    folder = root / "Meetings" / "2026" / "2026-09"
    folder.mkdir(parents=True)
    for name in ("2026-09-02 - Weekly T3.md", "2026-09-09 - Weekly T3.md", "2026-09-10 - All Hands.md", "Loose note.md"):
        (folder / name).write_text("x")
    assert known_titles(profile) == ["Weekly T3", "All Hands", "Loose note"]
    assert known_titles(replace(profile, root=root / "nowhere")) == []


def test_available_headings_come_from_the_template_or_the_existing_note(vault, profile):
    root, js = vault
    s, when = Session(js), datetime(2026, 9, 23)
    assert [h.text for h in available_headings(s, profile, "All Hands", when)] == ["Agenda", "Notes", "Actions"]
    note = root / "Meetings/2026/2026-09/2026-09-23 - All Hands.md"
    note.parent.mkdir(parents=True)
    note.write_text("# Only this\n")
    assert [h.text for h in available_headings(s, profile, "All Hands", when)] == ["Only this"]
    assert available_headings(s, replace(profile, template=None), "Fresh", when) == []
