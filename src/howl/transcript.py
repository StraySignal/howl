"""Sentence-level structure of a transcript.

A result's `utterances` are *sections*: one speaker, one timecode, and a list of `parts`
(the sentences inside it). By default every sentence is its own section; merging sections
(done by the editor) just concatenates their parts, and splitting reverses it.

    {"start": 3.1, "end": 7.9, "speaker": "SPEAKER_00", "text": "Hi. How are you?",
     "parts": [{"start": 3.1, "end": 3.9, "text": "Hi."}, {"start": 4.2, "end": 7.9, "text": "How are you?"}]}
"""
from __future__ import annotations

import re

# Tokens ending in "." that don't end a sentence.
ABBREVIATIONS = {"mr.", "mrs.", "ms.", "dr.", "prof.", "sr.", "jr.", "vs.", "etc.", "e.g.", "i.e.",
                 "st.", "no.", "inc.", "ltd.", "approx.", "a.m.", "p.m."}

_TERMINATORS = (".", "?", "!", "…")
_TRAILING_QUOTES = "\"')]”’"
_SPLIT_TEXT = re.compile(r"(?<=[.?!…])[\"')\]”’]*\s+")


def _ends_sentence(token: str, next_token: str | None) -> bool:
    t = token.strip().rstrip(_TRAILING_QUOTES)
    if not t.endswith(_TERMINATORS) or t.lower() in ABBREVIATIONS:
        return False
    if next_token is None:
        return True
    nxt = next_token.strip().lstrip("\"'([“‘")
    # Whisper capitalises sentence starts; a lowercase next word means "...and then" style runon
    return not nxt or nxt[0].isupper() or nxt[0].isdigit() or t.endswith(("?", "!"))


def split_words(words: list[dict]) -> list[list[dict]]:
    """Group timed words ({"start","end","word"}) into sentences."""
    sentences: list[list[dict]] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1]["word"] if i + 1 < len(words) else None
        if _ends_sentence(w["word"], nxt):
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)
    return sentences


def split_text(text: str) -> list[str]:
    """Split plain text into sentences (used for results that were saved without word timings)."""
    pieces, start = [], 0
    for m in _SPLIT_TEXT.finditer(text):
        piece = text[start:m.end()].strip()
        last = piece.rstrip(_TRAILING_QUOTES).split()[-1:] or [""]
        rest = text[m.end():m.end() + 1]
        # reuse the word-level rule so "Dr. Smith" and lowercase continuations don't split
        if _ends_sentence(last[0], rest or None):
            pieces.append(piece)
            start = m.end()
    tail = text[start:].strip()
    if tail:
        pieces.append(tail)
    return pieces or [text.strip()]


def make_section(speaker: str, parts: list[dict]) -> dict:
    """Build a section from parts [{"start","end","text"}]."""
    return {
        "start": parts[0]["start"], "end": parts[-1]["end"], "speaker": speaker,
        "text": " ".join(p["text"] for p in parts), "parts": parts,
    }


def upgrade_result(result: dict) -> bool:
    """Give legacy utterances (paragraph text, no parts) sentence parts, in place.

    Without word timings the sentence times are estimated from character counts, which is
    close enough for playback and display. Returns True if anything changed.
    """
    changed = False
    for u in result["utterances"]:
        if "parts" in u:
            continue
        changed = True
        sentences = split_text(u["text"])
        total = sum(len(s) for s in sentences) or 1
        span, t, parts = u["end"] - u["start"], u["start"], []
        for s in sentences:
            d = span * len(s) / total
            parts.append({"start": round(t, 3), "end": round(t + d, 3), "text": s})
            t += d
        u["parts"] = parts
    return changed


def split_all(result: dict) -> None:
    """Break every multi-sentence section into one section per sentence, in place."""
    out = []
    for u in result["utterances"]:
        for part in u.get("parts") or [{"start": u["start"], "end": u["end"], "text": u["text"]}]:
            out.append(make_section(u["speaker"], [part]))
    result["utterances"] = out


def retext_parts(parts: list[dict], text: str) -> list[dict]:
    """New parts for a section whose text was edited.

    Same sentence count as before: keep each sentence's timing (the common typo fix).
    Otherwise re-split the text and spread the sentences over the section's time span by length.
    """
    sentences = split_text(text)
    if len(sentences) == len(parts):
        return [{"start": p["start"], "end": p["end"], "text": s} for p, s in zip(parts, sentences)]
    start, end = parts[0]["start"], parts[-1]["end"]
    total, t, out = sum(len(x) for x in sentences) or 1, start, []
    for sent in sentences:
        d = (end - start) * len(sent) / total
        out.append({"start": round(t, 3), "end": round(t + d, 3), "text": sent})
        t += d
    return out


def join_sections(a: dict, b: dict) -> dict:
    """One section holding the parts of `a` then `b` (same speaker; timecode of `a`)."""
    return make_section(a["speaker"], a["parts"] + b["parts"])


def split_section(sec: dict) -> list[dict]:
    """One single-sentence section per part."""
    return [make_section(sec["speaker"], [p]) for p in sec["parts"]]
