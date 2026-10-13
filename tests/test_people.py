"""Adding named speakers to a note's front matter list, in the shapes real notes have."""
import json
from dataclasses import replace
from datetime import datetime

import pytest

from howl.cli import main
from howl.export import execute, plan_export, speaker_names
from howl.notes import add_to_list_property
from howl.profiles import Profile, ProfileError, load_profiles
from howl.session import Session
from howl.transcript import make_section

L = ['[[Alice]]', '[[Bob Smith]]']


def add(text, items=L, key="people"):
    return add_to_list_property(text, key, items)


def test_empty_inline_list_becomes_a_block_list():
    out, added, problem = add("---\ntype: x\npeople: []\ntopics: []\n---\nbody\n")
    assert out == '---\ntype: x\npeople:\n  - "[[Alice]]"\n  - "[[Bob Smith]]"\ntopics: []\n---\nbody\n'
    assert added == L and problem is None


def test_empty_key_and_missing_key():
    out, _, _ = add("---\npeople:\norg:\n---\n")
    assert out == '---\npeople:\n  - "[[Alice]]"\n  - "[[Bob Smith]]"\norg:\n---\n'
    out, _, _ = add("---\ntype: x\n---\n# Notes\n")
    assert out == '---\ntype: x\npeople:\n  - "[[Alice]]"\n  - "[[Bob Smith]]"\n---\n# Notes\n'


def test_existing_block_list_is_extended_with_its_own_indent_and_deduped():
    text = '---\npeople:\n    - "[[dave lee]]"\n    - [[Alice|Al]]\norg:\n  - "[[Acme]]"\n---\n'
    out, added, _ = add(text, ["[[Alice]]", "[[Dave Lee]]", "[[Carol]]"])
    assert added == ["[[Carol]]"]                                   # Alice (aliased) and Ken (case) already there
    assert out == '---\npeople:\n    - "[[dave lee]]"\n    - [[Alice|Al]]\n    - "[[Carol]]"\norg:\n  - "[[Acme]]"\n---\n'


def test_nothing_new_leaves_the_text_untouched_and_is_idempotent():
    text = '---\npeople:\n  - "[[Alice]]"\n  - "[[Bob Smith]]"\n---\nbody\n'
    assert add(text) == (text, [], None)
    out, _, _ = add("---\npeople: []\n---\n")
    assert add(out) == (out, [], None)


@pytest.mark.parametrize("text, expect", [
    ("# no front matter\n", "no front matter"),
    ('---\npeople: ["[[Zed]]"]\n---\n', "isn't a block list"),
    ("---\npeople: Zed\n---\n", "isn't a block list"),
])
def test_unrecognised_shapes_are_left_alone_with_a_reason(text, expect):
    out, added, problem = add(text)
    assert out == text and added == [] and expect in problem


def test_only_the_front_matter_is_touched_and_other_keys_with_the_same_prefix_are_ignored():
    text = '---\npeople_count: 3\n---\npeople:\n  - nope\n'
    out, added, _ = add(text)
    assert out.startswith('---\npeople_count: 3\npeople:\n  - "[[Alice]]"') and out.endswith("---\npeople:\n  - nope\n")
    assert "people_count: 3" in out


def test_quotes_in_names_are_escaped():
    out, _, _ = add("---\n---\n", ['[[Dwayne "The Rock" J]]'])
    assert '  - "[[Dwayne \\"The Rock\\" J]]"' in out


# ---- through export ---------------------------------------------------------------

def sec(start, end, speaker, text):
    return make_section(speaker, [{"start": start, "end": end, "text": text}])


@pytest.fixture
def ctx(tmp_path):
    root = tmp_path / "vault"
    (root / "t").mkdir(parents=True)
    (root / "t" / "Meeting.md").write_text("---\ncategories:\n  - \"[[Meetings]]\"\npeople: []\n---\n# Notes\n- \n")
    result = {"source": "2026-09-23 10-00-34.mp4", "model": "small", "language": "en",
              "speakers": {"SPEAKER_00": {"name": "Alice", "score": None, "manual": True},
                           "SPEAKER_01": {"name": None, "score": None, "manual": False},
                           "SPEAKER_02": {"name": "Ghost", "score": None, "manual": True}},   # named but never speaks
              "embeddings": {},
              "utterances": [sec(0, 2, "SPEAKER_00", "Hello."), sec(2, 4, "SPEAKER_01", "Hi."), sec(4, 6, "SPEAKER_00", "Ok.")]}
    js = tmp_path / "rec.json"
    js.write_text(json.dumps(result))
    p = Profile(name="m", root=root, note_path="Meetings/{date} - {title}.md", template="t/Meeting.md",
                heading="Notes", audio=False, people_property="people")
    return root, Session(js), p


def test_speaker_names_are_named_speakers_who_speak(ctx):
    _, s, _ = ctx
    assert speaker_names(s) == ["Alice"]


def test_export_creates_note_with_people_filled_in(ctx):
    root, s, p = ctx
    plan = plan_export(s, p, "Standup")
    assert plan.people_added == ["[[Alice]]"] and plan.warnings == []
    execute(plan)
    text = plan.note.read_text()
    assert 'people:\n  - "[[Alice]]"\n---' in text and "people: []" not in text


def test_reexport_after_naming_more_people_adds_only_the_new_ones(ctx):
    root, s, p = ctx
    execute(plan_export(s, p, "Standup"))
    s.rename("SPEAKER_01", "Bob Smith")
    plan = plan_export(s, p, "Standup")
    assert plan.action == "replace" and plan.people_added == ["[[Bob Smith]]"]
    execute(plan)
    assert plan.note.read_text().count("[[Alice]]") == 1 and plan.note.read_text().count("[[Bob Smith]]") == 1


def test_people_off_by_default_and_overridable(ctx):
    root, s, p = ctx
    assert plan_export(s, replace(p, people_property=""), "T").people_added == []
    plan = plan_export(s, replace(p, people_property=""), "T", people=True)       # forced on: property defaults to "people"
    assert plan.people_added == ["[[Alice]]"]
    assert plan_export(s, p, "T", people=False).people_added == []


def test_custom_link_format_and_warnings(ctx):
    root, s, p = ctx
    plan = plan_export(s, replace(p, people_link="{name}"), "T")
    assert plan.people_added == ["Alice"] and '  - "Alice"' in plan.text
    no_fm = plan_export(s, replace(p, template=None), "T")                         # created with no front matter at all
    assert no_fm.people_added == [] and any("no front matter" in w for w in no_fm.warnings)
    s.rename("SPEAKER_00", "")                                                      # nobody named any more
    assert any("no speakers have names" in w for w in plan_export(s, p, "T").warnings)


def test_profile_validation_and_cli(ctx, capsys, tmp_path):
    root, s, p = ctx
    with pytest.raises(ProfileError, match="bad people_link"):
        cfg = tmp_path / "p.toml"
        cfg.write_text(f'[profiles.x]\nroot = "{root}"\npeople_link = "[[{{nope}}]]"\n')
        load_profiles(cfg)
    from howl import profiles
    profiles.profiles_path().parent.mkdir(parents=True, exist_ok=True)
    profiles.profiles_path().write_text(f'[profiles.m]\nroot = "{root}"\nnote_path = "Meetings/{{date}} - {{title}}.md"\n'
                                        f'template = "t/Meeting.md"\nheading = "Notes"\naudio = false\npeople_property = "people"\n')
    assert main(["export", str(s.path), "-p", "m", "-t", "Standup", "--dry-run"]) == 0
    assert "people: adding [[Alice]]" in capsys.readouterr().out
    assert main(["export", str(s.path), "-p", "m", "-t", "Standup", "--dry-run", "--no-people"]) == 0
    assert "people: adding" not in capsys.readouterr().out
