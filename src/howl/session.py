"""A transcript result opened for viewing and editing speakers.

No UI code here. Results saved by older versions (paragraph utterances, no sentence parts) are
upgraded to sentence sections in memory on load; the file on disk isn't touched until a save.
Every mutating method saves straight away and returns a short status message for the UI.
The first save of a result copies the untouched original to `<name>.json.orig`.
"""
from __future__ import annotations

import copy
import functools
import json
import shutil
from pathlib import Path

import numpy as np

from . import formats
from .library import DEFAULT_THRESHOLD, SpeakerLibrary
from .transcript import join_sections, make_section, retext_parts, split_all, split_section, upgrade_result


def existing_formats(json_path: Path) -> list[str]:
    return [f for f in formats.RENDERERS if json_path.with_suffix("." + f).exists()]


def write_outputs(result: dict, json_path: Path, fmts: list[str]) -> None:
    json_path.write_text(json.dumps(result, indent=1))
    for f in fmts:
        json_path.with_suffix("." + f).write_text(formats.RENDERERS[f](result))


def apply_library(result: dict, lib: SpeakerLibrary, threshold: float = DEFAULT_THRESHOLD) -> None:
    """Fill in names for speakers the library recognises. Never overwrites names set by hand."""
    matches = lib.match(result["embeddings"], threshold)
    for label, info in result["speakers"].items():
        if info.get("manual"):
            continue
        hit = matches.get(label)
        info["name"], info["score"] = (hit[0], round(hit[1], 3)) if hit else (None, None)


HISTORY = 100  # undo steps kept per open result
NEW_SPEAKER = "__new__"  # pass to Session.reassign to move a section to a brand-new speaker
CROWD = "CROWD"          # the reserved "unimportant chatter" speaker: no name, no voice, never in the speaker library
CROWD_MSG = "Crowd is for unimportant chatter: it has no name and no voice profile"


def _undoable(description: str):
    """Make a mutating Session method undoable (one step per outermost call).

    Snapshots the editable state (sections, speakers, voice data) and the speaker library before the
    call. If the call changes nothing, no step is recorded; if it raises, it is rolled back.
    """
    def deco(method):
        @functools.wraps(method)
        def wrapper(self, *args, **kwargs):
            before = self._snapshot(description)
            self._depth += 1
            try:
                msg = method(self, *args, **kwargs)
            except Exception:
                self._depth -= 1
                if self._differs(before):  # leave no half-applied edit behind (but don't touch files if nothing changed)
                    self._restore(before)
                raise
            self._depth -= 1
            if self._depth == 0 and self._differs(before):  # nested calls (rename -> clear_name) count once
                self._undo.append(before)
                del self._undo[:-HISTORY]
                self._redo.clear()
            return msg
        return wrapper
    return deco


class Session:
    def __init__(self, path: Path, media: Path | None = None, library: SpeakerLibrary | None = None):
        self.path = Path(path)
        self.lib = library or SpeakerLibrary()
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        self.result: dict = json.loads(self.path.read_text())
        if "utterances" not in self.result or "speakers" not in self.result:
            raise ValueError(f"{self.path.name} is not a howl result (missing utterances/speakers)")
        self.upgraded = upgrade_result(self.result)
        if self.upgraded:
            split_all(self.result)  # legacy paragraphs -> one section per sentence, like new runs
        self._media_override = Path(media) if media else None
        self._undo: list[dict] = []
        self._redo: list[dict] = []
        self._depth = 0

    # ---- reading -------------------------------------------------------------------

    @property
    def sections(self) -> list[dict]:
        return self.result["utterances"]

    @property
    def speakers(self) -> dict[str, dict]:
        return self.result["speakers"]

    def labels(self) -> list[str]:
        return sorted(self.speakers)

    def display_name(self, label: str) -> str:
        return formats.display_name(self.result, label)

    def stats(self, label: str) -> dict:
        secs = [s for s in self.sections if s["speaker"] == label]
        info = self.speakers.get(label, {})
        return {
            "label": label, "name": info.get("name"), "score": info.get("score"),
            "manual": bool(info.get("manual")), "turns": len(secs),
            "talk": sum(s["end"] - s["start"] for s in secs),
            "has_voice": label in self.result.get("embeddings", {}), "crowd": label == CROWD,
        }

    def media_path(self) -> Path | None:
        """Find the original recording: explicit override, stored path, or next to the result."""
        stored = self.result.get("source_path")
        name = self.result.get("source", "")
        candidates = [self._media_override, Path(stored) if stored else None,
                      self.path.parent / name, self.path.parent.parent / name, Path.home() / name]
        return next((c for c in candidates if c and c.is_file()), None)

    def locate_media(self, path: Path) -> str:
        """Point this transcript at its original recording (when it has moved) and remember that in the result file.

        This is not an undoable edit; it only records where the recording is, so playback and audio export find it.
        """
        path = Path(path).expanduser().resolve()
        if not path.is_file():
            return f"{path} isn't a file"
        self._media_override = path
        self.result["source_path"] = str(path)
        self.save()
        return f"using {path.name} for playback; remembered for this transcript"

    def sample_segments(self, label: str, n: int = 3, max_len: float = 8.0) -> list[tuple[float, float]]:
        """(start, duration) clips for hearing a speaker: their longest turns, in time order."""
        secs = sorted((x for x in self.sections if x["speaker"] == label),
                      key=lambda x: x["end"] - x["start"], reverse=True)[:n]
        return [(x["start"], min(x["end"] - x["start"], max_len)) for x in sorted(secs, key=lambda x: x["start"])]

    def section_segment(self, index: int, pad: float = 0.2) -> tuple[float, float]:
        """(start, duration) for playing one section, with a little lead-in and tail."""
        sec = self.sections[index]
        start = max(0.0, sec["start"] - pad)
        return start, sec["end"] + pad - start

    # ---- persistence ---------------------------------------------------------------

    def _key(self, label: str) -> str:
        """Provenance tag for a library sample taken from this result's speaker."""
        return f"{self.path.resolve()}#{label}"

    def save(self) -> None:
        orig = self.path.with_name(self.path.name + ".orig")
        if not orig.exists():
            shutil.copy2(self.path, orig)
        write_outputs(self.result, self.path, existing_formats(self.path) or ["md"])

    # ---- speaker naming ------------------------------------------------------------

    @_undoable("name speaker")
    def rename(self, label: str, name: str) -> str:
        if label == CROWD:
            return CROWD_MSG
        """Name a speaker and enroll (or update) their voice sample in the library."""
        name = name.strip()
        if not name:
            return self.clear_name(label)
        self.speakers[label].update(name=name, score=None, manual=True)
        emb = self.result["embeddings"].get(label)
        msg = f"{label} is now {name}"
        if emb is None:
            msg += " (no voice data, not enrolled)"
        else:
            n = self.lib.enroll(name, emb, source=self._key(label))
            msg += f" (enrolled, {n} sample{'s' if n != 1 else ''})"
        twins = [l for l, i in self.speakers.items() if l != label and i.get("name") == name]
        if twins:
            msg += f"; {twins[0]} has the same name"
        self.save()
        return msg

    @_undoable("accept match")
    def accept(self, label: str) -> str:
        """Confirm an auto-match: keeps the name and adds this voice as a library sample."""
        if label == CROWD:
            return CROWD_MSG
        name = self.speakers[label].get("name")
        if not name:
            return f"{label} has no name to accept"
        return self.rename(label, name)

    @_undoable("clear name")
    def clear_name(self, label: str) -> str:
        """Mark a speaker as unknown: drops their library sample and stops auto-matching them."""
        if label == CROWD:
            return CROWD_MSG
        self.lib.unenroll_source(self._key(label))
        self.speakers[label].update(name=None, score=None, manual=True)
        self.save()
        return f"{label} cleared"

    @_undoable("re-match speakers")
    def rematch(self, threshold: float = DEFAULT_THRESHOLD) -> str:
        """Re-run library matching (picks up people enrolled since this result was made)."""
        before = {l: i.get("name") for l, i in self.speakers.items()}
        apply_library(self.result, self.lib, threshold)
        changed = [l for l, i in self.speakers.items() if i.get("name") != before[l]]
        if changed:
            self.save()
        return f"re-matched: {len(changed)} speaker{'s' if len(changed) != 1 else ''} changed"

    @_undoable("merge speakers")
    def merge(self, src: str, dst: str) -> str:
        """Fold speaker `src` into `dst` (one person that diarization split in two).

        Sections move to `dst`; the two voices are averaged, weighted by how much each spoke.
        `dst` keeps its own name and only takes `src`'s if it had none. A hand-named `dst` gets its
        library sample refreshed with the combined voice, and `src`'s sample is removed.
        """
        if src == dst:
            return "pick a different speaker"
        if dst == CROWD:
            self.ensure_crowd()
        if src not in self.speakers or dst not in self.speakers:
            raise KeyError(src if src not in self.speakers else dst)
        talk = {l: max(self.stats(l)["talk"], 1e-6) for l in (src, dst)}
        emb = self.result["embeddings"]
        # the crowd has no voice: folding someone into it drops their voice, and folding it into someone adds none
        voices = [] if CROWD in (src, dst) else [(np.asarray(emb[l], float), talk[l]) for l in (src, dst) if l in emb]
        for sec in self.sections:
            if sec["speaker"] == src:
                sec["speaker"] = dst
        self.lib.unenroll_source(self._key(src))
        info_src = self.speakers.pop(src)
        info_dst = self.speakers[dst]
        emb.pop(src, None)
        if voices:
            # average the unit-length voices so a long speaker doesn't dominate by vector length alone
            total = sum(w for _, w in voices)
            emb[dst] = (sum(v / (np.linalg.norm(v) or 1.0) * w for v, w in voices) / total).tolist()
        note = ""
        if src == CROWD:
            pass                                                   # "Crowd" is not a name to hand on
        elif not info_dst.get("name") and info_src.get("name"):
            info_dst.update(name=info_src["name"], score=info_src.get("score"), manual=info_src.get("manual", False))
        elif info_src.get("name") and info_src["name"] != info_dst.get("name"):
            note = f" (kept the name {info_dst['name']}, dropped {info_src['name']})"
        if info_dst.get("manual") and info_dst.get("name") and dst in emb:
            self.lib.enroll(info_dst["name"], emb[dst], source=self._key(dst))
        self.save()
        return f"merged {src} into {dst}{note}"

    # ---- section editing -----------------------------------------------------------

    def new_speaker(self) -> str:
        """Create an empty speaker (no voice data) to reassign sections to; returns its label."""
        n = 0
        while f"SPEAKER_{n:02d}" in self.speakers:
            n += 1
        label = f"SPEAKER_{n:02d}"
        self.speakers[label] = {"name": None, "score": None, "manual": False}
        return label

    def ensure_crowd(self) -> str:
        """Create the crowd speaker if it isn't there yet. It is marked manual, so library matching never touches it."""
        self.speakers.setdefault(CROWD, {"name": "Crowd", "score": None, "manual": True, "crowd": True})
        return CROWD

    @_undoable("edit text")
    def edit_text(self, index: int, text: str) -> str:
        text = " ".join(text.split())
        if not text:
            return "text can't be empty"
        sec = self.sections[index]
        if text == sec["text"]:
            return "no change"
        sec["parts"] = retext_parts(sec["parts"], text)
        self.sections[index] = make_section(sec["speaker"], sec["parts"])
        self.save()
        return "text updated"

    @_undoable("reassign section")
    def reassign(self, index: int, label: str) -> str:
        """Give a section to another speaker (NEW_SPEAKER creates one). A speaker left with no sections is removed."""
        sec = self.sections[index]
        old = sec["speaker"]
        if label == NEW_SPEAKER:
            label = self.new_speaker()
        elif label == CROWD:
            self.ensure_crowd()
        if label not in self.speakers:
            raise KeyError(label)
        if old == label:
            return "already that speaker"
        sec["speaker"] = label
        msg = f"moved to {self.display_name(label)}" + (" (not used for speaker profiles)" if label == CROWD else "")
        msg += self._drop_if_empty(old)
        self.save()
        return msg

    def _drop_if_empty(self, label: str) -> str:
        """Remove a speaker (and its voice data and library samples) once it has no sections left. Returns a note."""
        if any(x["speaker"] == label for x in self.sections):
            return ""
        self.speakers.pop(label, None)
        self.result["embeddings"].pop(label, None)
        self.lib.unenroll_source(self._key(label))
        return f"; {label} has no sections left and was removed"

    @_undoable("delete section")
    def delete(self, index: int) -> str:
        """Delete one section (a sentence or a joined block). The last section can't be deleted."""
        if len(self.sections) <= 1:
            return "can't delete the only section"
        gone = self.sections.pop(index)
        msg = "deleted the section" + self._drop_if_empty(gone["speaker"])
        self.save()
        return msg

    @_undoable("delete turn")
    def delete_turn(self, index: int) -> str:
        """Delete a section and the same speaker's sections around it (their whole turn)."""
        speaker = self.sections[index]["speaker"]
        start, end = index, index
        while start > 0 and self.sections[start - 1]["speaker"] == speaker:
            start -= 1
        while end + 1 < len(self.sections) and self.sections[end + 1]["speaker"] == speaker:
            end += 1
        if end - start + 1 >= len(self.sections):
            return "can't delete every section"
        del self.sections[start:end + 1]
        msg = f"deleted {end - start + 1} section(s)" + self._drop_if_empty(speaker)
        self.save()
        return msg

    @_undoable("join sections")
    def join(self, index: int) -> str:
        """Join a section with the one after it (same speaker) into one timecoded section."""
        if index + 1 >= len(self.sections):
            return "no section after this one"
        a, b = self.sections[index], self.sections[index + 1]
        if a["speaker"] != b["speaker"]:
            return f"next section is {self.display_name(b['speaker'])}; reassign it first to join"
        self.sections[index:index + 2] = [join_sections(a, b)]
        self.save()
        return "joined with the next section"

    @_undoable("join turn")
    def join_turn(self, index: int) -> str:
        """Join a section with every following section by the same speaker (their whole turn)."""
        speaker, end = self.sections[index]["speaker"], index
        while end + 1 < len(self.sections) and self.sections[end + 1]["speaker"] == speaker:
            end += 1
        if end == index:
            return "nothing to join: the next section is a different speaker"
        merged = self.sections[index]
        for nxt in self.sections[index + 1:end + 1]:
            merged = join_sections(merged, nxt)
        self.sections[index:end + 1] = [merged]
        self.save()
        return f"joined {end - index + 1} sections"

    @_undoable("split section")
    def split(self, index: int) -> str:
        """Split a joined section back into one section per sentence."""
        sec = self.sections[index]
        if len(sec["parts"]) < 2:
            return "already a single sentence"
        self.sections[index:index + 1] = split_section(sec)
        self.save()
        return f"split into {len(sec['parts'])} sections"

    # ---- undo / redo ---------------------------------------------------------------

    def _state(self) -> tuple:
        return (self.result["utterances"], self.result["speakers"], self.result["embeddings"])

    def _snapshot(self, description: str) -> dict:
        return {"desc": description, "state": copy.deepcopy(self._state()), "lib": copy.deepcopy(self.lib.people)}

    def _differs(self, snap: dict) -> bool:
        return self._state() != snap["state"] or self.lib.people != snap["lib"]

    def _restore(self, snap: dict) -> None:
        """Put the sections, speakers and speaker library back to a snapshot, and re-save."""
        self.result["utterances"], self.result["speakers"], self.result["embeddings"] = copy.deepcopy(snap["state"])
        if self.lib.people != snap["lib"]:
            self.lib.people = copy.deepcopy(snap["lib"])
            self.lib.save()
        self.save()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> str:
        if not self._undo:
            return "nothing to undo"
        snap = self._undo.pop()
        self._redo.append(self._snapshot(snap["desc"]))
        self._restore(snap)
        return f"undid: {snap['desc']}"

    def redo(self) -> str:
        if not self._redo:
            return "nothing to redo"
        snap = self._redo.pop()
        self._undo.append(self._snapshot(snap["desc"]))
        self._restore(snap)
        return f"redid: {snap['desc']}"

    @_undoable("tidy sections")
    def tidy(self, max_words: int | None = 80, max_gap: float | None = 2.0) -> str:
        """Join runs of consecutive same-speaker sections into blocks.

        A block ends at a speaker change, a pause longer than `max_gap` seconds, or when it would exceed
        `max_words` words, so a long monologue still comes out as several blocks. `None` for either limit means
        no limit: `tidy(None, None)` joins every speaker's whole turn (see `join_all_turns`).
        """
        before, out = len(self.sections), []
        for sec in self.sections:
            prev = out[-1] if out else None
            if (prev and prev["speaker"] == sec["speaker"] and (max_gap is None or sec["start"] - prev["end"] <= max_gap)
                    and (max_words is None or len(prev["text"].split()) + len(sec["text"].split()) <= max_words)):
                out[-1] = join_sections(prev, sec)
            else:
                out.append(sec)
        if len(out) == before:
            return "nothing to tidy"
        self.result["utterances"] = out
        self.save()
        return f"tidied: {before} -> {len(out)} sections"

    @_undoable("join all turns")
    def join_all_turns(self) -> str:
        """Join every speaker's run of consecutive sections into one section, however long or spread out."""
        before = len(self.sections)
        msg = self.tidy(None, None)
        return msg.replace("tidied", "joined all turns") if len(self.sections) != before else "every turn is already one section"
