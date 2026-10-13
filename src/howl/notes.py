"""Markdown helpers for export: headings, inserting a block under one, re-export markers, placeholders.

Everything here works on plain text; no Obsidian-specific parsing beyond ATX headings and front matter.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_SPEC = re.compile(r"^(#{1,6})\s+(.*)$")


@dataclass(frozen=True)
class Heading:
    level: int
    text: str
    line: int  # index into the note's lines


class HeadingNotFound(ValueError):
    def __init__(self, spec: str, available: list[Heading]):
        self.spec, self.available = spec, available
        shown = ", ".join(f"{'#' * h.level} {h.text}" for h in available) or "none"
        super().__init__(f"heading {spec!r} not found; available: {shown}")


def front_matter_end(lines: list[str]) -> int:
    """Index of the first line after YAML front matter (0 if the note has none)."""
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return i + 1
    return 0


def parse_headings(text: str) -> list[Heading]:
    """ATX headings outside front matter and fenced code blocks."""
    lines = text.splitlines()
    out, fenced = [], False
    for i in range(front_matter_end(lines), len(lines)):
        if _FENCE.match(lines[i]):
            fenced = not fenced
            continue
        m = None if fenced else _HEADING.match(lines[i])
        if m:
            out.append(Heading(len(m.group(1)), m.group(2).strip(), i))
    return out


def _norm(s: str) -> str:
    return " ".join(s.split()).casefold()


def find_heading(headings: list[Heading], spec: str, occurrence: int = 0) -> Heading:
    """Match by text ("Notes"), or by level and text ("## Notes") to tell same-named headings apart."""
    m = _SPEC.match(spec.strip())
    level, text = (len(m.group(1)), m.group(2)) if m else (None, spec)
    hits = [h for h in headings if _norm(h.text) == _norm(text) and (level is None or h.level == level)]
    if occurrence >= len(hits):
        raise HeadingNotFound(spec, headings)
    return hits[occurrence]


def _section_end(lines: list[str], headings: list[Heading], h: Heading) -> int:
    """Index just after the last non-blank line of h's section (ends at the next heading of equal or higher level)."""
    end = len(lines)
    for other in headings:
        if other.line > h.line and other.level <= h.level:
            end = other.line
            break
    while end > h.line + 1 and not lines[end - 1].strip():
        end -= 1
    return end


def insert_block(text: str, block: list[str], spec: str | None, placement: str = "end", occurrence: int = 0) -> str:
    """Insert `block` lines relative to a heading: "start" (right under it), "end" (end of its section), or "before" it.

    With no heading spec the block goes at the end of the note. Blocks go in with no blank lines around
    them, matching the vault's style.
    """
    lines = text.splitlines()
    if spec is None:
        while lines and not lines[-1].strip():  # appending at EOF: drop the old trailing blank lines
            lines.pop()
        idx = len(lines)
    else:
        headings = parse_headings(text)
        h = find_heading(headings, spec, occurrence)
        if placement == "start":
            idx = h.line + 1
        elif placement == "before":
            idx = h.line
        elif placement == "end":
            idx = _section_end(lines, headings, h)
        else:
            raise ValueError(f"unknown placement {placement!r} (use start, end or before)")
    lines[idx:idx] = block
    return "\n".join(lines) + "\n"


def begin_marker(key: str) -> str:
    return f"<!-- howl:begin {key} -->"


def end_marker(key: str) -> str:
    return f"<!-- howl:end {key} -->"


def replace_marked(text: str, key: str, block: list[str]) -> tuple[str, bool]:
    """Swap the content between this key's markers for `block`. Returns (text, found)."""
    lines = text.splitlines()
    try:
        a = lines.index(begin_marker(key))
        b = lines.index(end_marker(key), a)
    except ValueError:
        return text, False
    lines[a:b + 1] = block
    return "\n".join(lines) + "\n", True


# ---- template placeholders ---------------------------------------------------------

_MOMENT = re.compile(r'<%\s*moment\(\)\.format\(\s*["\']([^"\']*)["\']\s*\)\s*-?%>')
_TOKENS = re.compile(r"YYYY|YY|MM|DD|HH|mm|ss")


def moment_format(fmt: str, when: datetime) -> str:
    """The few Moment.js tokens Templater date lines use (YYYY MM DD HH mm ss)."""
    table = {"YYYY": f"{when:%Y}", "YY": f"{when:%y}", "MM": f"{when:%m}", "DD": f"{when:%d}",
             "HH": f"{when:%H}", "mm": f"{when:%M}", "ss": f"{when:%S}"}
    return _TOKENS.sub(lambda m: table[m.group(0)], fmt)


def apply_placeholders(text: str, values: dict[str, str], when: datetime) -> tuple[str, bool]:
    """Fill {{name}} placeholders and `<% moment().format("...") %>` (using the recording's time, not now).

    Returns (text, templater_left): True if other Templater tags remain, which Howl can't run.
    """
    text = _MOMENT.sub(lambda m: moment_format(m.group(1), when), text)
    for key, val in values.items():
        text = text.replace("{{" + key + "}}", val)
    return text, "<%" in text
