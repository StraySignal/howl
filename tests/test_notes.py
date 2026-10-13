"""Markdown helpers: headings, insertion points, re-export markers, template placeholders."""
from datetime import datetime

import pytest

from howl import notes
from howl.notes import HeadingNotFound, find_heading, insert_block, parse_headings

T3 = """---
type: x
---
# What I've been working on
- 
## Upcoming
- 
# Misc
- 
# Notes
- """


def test_parse_headings_skips_front_matter_and_code_fences():
    text = "---\n# not a heading\n---\n# Real\n```\n# in code\n```\n## Also real ##\n"
    assert [(h.level, h.text) for h in parse_headings(text)] == [(1, "Real"), (2, "Also real")]


def test_find_heading_by_text_level_and_occurrence():
    text = "# Notes\n## Notes\n# Other\n# Notes\n"
    hs = parse_headings(text)
    assert find_heading(hs, "notes").line == 0                      # case-insensitive, first match
    assert find_heading(hs, "## Notes").line == 1                   # level pins the match
    assert find_heading(hs, "Notes", occurrence=2).line == 3
    with pytest.raises(HeadingNotFound) as e:
        find_heading(hs, "Missing")
    assert "available: # Notes, ## Notes, # Other, # Notes" in str(e.value)


def test_insert_end_of_section_before_next_same_level_heading():
    out = insert_block(T3, ["BLOCK"], "Misc", "end").splitlines()
    i = out.index("BLOCK")
    assert out[i - 1] == "- " and out[i + 1] == "# Notes"


def test_insert_end_of_parent_section_goes_after_its_subsections():
    out = insert_block(T3, ["BLOCK"], "What I've been working on", "end").splitlines()
    assert out.index("BLOCK") > out.index("## Upcoming") and out[out.index("BLOCK") + 1] == "# Misc"


def test_insert_start_and_before():
    out = insert_block(T3, ["BLOCK"], "Misc", "start").splitlines()
    assert out[out.index("# Misc") + 1] == "BLOCK"
    out = insert_block(T3, ["BLOCK"], "Misc", "before").splitlines()
    assert out[out.index("BLOCK") + 1] == "# Misc"


def test_insert_before_a_heading_on_the_first_line():
    assert insert_block("# Top\ntext\n", ["BLOCK"], "Top", "before") == "BLOCK\n# Top\ntext\n"


def test_insert_with_no_heading_appends_and_trims_trailing_blanks():
    assert insert_block("a\nb\n\n\n", ["BLOCK"], None) == "a\nb\nBLOCK\n"
    assert insert_block("", ["BLOCK"], None) == "BLOCK\n"


def test_insert_last_section_and_bad_placement():
    out = insert_block(T3, ["BLOCK"], "Notes", "end").splitlines()
    assert out[-1] == "BLOCK" and out[-2] == "- "
    with pytest.raises(ValueError):
        insert_block(T3, ["X"], "Notes", "middle")


def test_replace_marked_block():
    text = "intro\n<!-- howl:begin k -->\nold\n<!-- howl:end k -->\noutro\n"
    new, found = notes.replace_marked(text, "k", ["<!-- howl:begin k -->", "new", "<!-- howl:end k -->"])
    assert found and new == "intro\n<!-- howl:begin k -->\nnew\n<!-- howl:end k -->\noutro\n"
    assert notes.replace_marked(text, "other", ["x"]) == (text, False)


def test_placeholders_and_templater():
    when = datetime(2026, 9, 23, 10, 0, 34)
    text = 'date: <% moment().format("YYYY-MM-DD") %>\ntitle: {{title}}\nat: <% moment().format("HH:mm") %>\n'
    out, left = notes.apply_placeholders(text, {"title": "All Hands"}, when)
    assert out == "date: 2026-09-23\ntitle: All Hands\nat: 10:00\n" and left is False
    _, left = notes.apply_placeholders("<%* await tp.file.title %>", {}, when)
    assert left is True
