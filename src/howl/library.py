"""Persistent speaker library: named people -> voice embeddings.

Stored as one JSON file under the XDG data dir (no audio is kept, only embeddings).
Each person holds a list of samples ({"emb": [...], "src": "<result.json>#<label>"}).
`src` records where a sample came from, so fixing a mistake in the UI (renaming, merging,
clearing a speaker) can replace or remove exactly that sample instead of polluting the
library. Matching uses cosine similarity against the mean of a person's samples.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np

# Cosine similarity needed to auto-label a speaker. Tune with real recordings.
DEFAULT_THRESHOLD = 0.5


def library_path() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "howl" / "speakers.json"


def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n else v


class SpeakerLibrary:
    def __init__(self, path: Path | None = None):
        self.path = path or library_path()
        self.people: dict[str, list[dict]] = {}
        if self.path.exists():
            raw = json.loads(self.path.read_text())
            for name, samples in raw.items():
                # tolerate the early format: a bare list of floats per sample
                self.people[name] = [s if isinstance(s, dict) else {"emb": s, "src": None}
                                     for s in samples]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.people))
        tmp.replace(self.path)  # atomic: never leave a half-written library

    def names(self) -> list[str]:
        return sorted(self.people)

    def enroll(self, name: str, embedding, source: str | None = None) -> int:
        """Add one sample for `name`; returns how many samples they now have.

        With a `source`, any earlier sample from the same source (under any name) is
        replaced, so enrolling is idempotent and re-enrolling after a merge just updates.
        """
        if source:
            self._drop_source(source)
        sample = {"emb": _unit(np.asarray(embedding, float)).tolist(), "src": source}
        self.people.setdefault(name, []).append(sample)
        self.save()
        return len(self.people[name])

    def unenroll_source(self, source: str) -> bool:
        """Remove the sample(s) that came from `source`. Returns True if anything changed."""
        changed = self._drop_source(source)
        if changed:
            self.save()
        return changed

    def _drop_source(self, source: str) -> bool:
        changed = False
        for name in list(self.people):
            kept = [s for s in self.people[name] if s.get("src") != source]
            if len(kept) != len(self.people[name]):
                changed = True
                if kept:
                    self.people[name] = kept
                else:
                    del self.people[name]  # a person with no samples can't be matched
        return changed

    # ---- moving a library between machines ------------------------------------------------

    EXPORT_FORMAT = "howl-speakers"

    def export_data(self) -> dict:
        return {"format": self.EXPORT_FORMAT, "version": 1, "people": self.people}

    def merge_from(self, data: dict) -> tuple[int, int]:
        """Add the people and voice samples from an exported file. Returns (people added, samples added).

        Safe to repeat: a sample with a source tag replaces any earlier one with the same tag, and untagged
        samples that are already present (same voice) are skipped, so importing the same file twice adds nothing.
        """
        if not isinstance(data, dict) or data.get("format") != self.EXPORT_FORMAT or not isinstance(data.get("people"), dict):
            raise ValueError("not a Howl speaker library export")
        new_people = samples_added = 0
        for name, samples in data["people"].items():
            if name not in self.people:
                new_people += 1
            for sample in samples:
                sample = sample if isinstance(sample, dict) else {"emb": sample, "src": None}
                if not sample.get("emb"):
                    continue
                have = self.people.get(name, [])
                if sample.get("src"):
                    if any(h.get("src") == sample["src"] and h["emb"] == sample["emb"] for h in have):
                        continue
                    self._drop_source(sample["src"])
                elif any(h["emb"] == sample["emb"] for h in have):
                    continue
                self.people.setdefault(name, []).append({"emb": sample["emb"], "src": sample.get("src")})
                samples_added += 1
        if samples_added:
            self.save()
        return new_people, samples_added

    def rename(self, old: str, new: str) -> int:
        """Rename a person. If `new` already exists the two are combined. Returns how many samples `new` now has.

        This changes the library only: transcripts you already named keep the name they were given.
        """
        new = new.strip()
        if old not in self.people:
            raise KeyError(old)
        if not new:
            raise ValueError("a name can't be empty")
        if new != old:
            self.people.setdefault(new, []).extend(self.people.pop(old))
            self.save()
        return len(self.people[new])

    def sources(self, name: str) -> list[str]:
        """Which recordings a person's voice samples came from (result file names), for display."""
        return sorted({Path(s["src"].split("#")[0]).name for s in self.people.get(name, []) if s.get("src")})

    def remove(self, name: str) -> bool:
        found = self.people.pop(name, None) is not None
        if found:
            self.save()
        return found

    def sample_count(self, name: str) -> int:
        return len(self.people.get(name, []))

    def match(self, embeddings: dict[str, list[float]], threshold: float = DEFAULT_THRESHOLD):
        """Map diarization labels to library names.

        Greedy best-first assignment so one person can't claim two labels in the
        same recording. Returns {label: (name, score)} for matches above threshold.
        """
        if not self.people or not embeddings:
            return {}
        centroids = {n: _unit(np.mean([s["emb"] for s in v], axis=0))
                     for n, v in self.people.items()}
        scores = []
        for label, emb in embeddings.items():
            e = _unit(np.asarray(emb, float))
            for name, c in centroids.items():
                scores.append((float(e @ c), label, name))
        scores.sort(reverse=True)
        out: dict[str, tuple[str, float]] = {}
        used = set()
        for score, label, name in scores:
            if score < threshold:
                break
            if label in out or name in used:
                continue
            out[label] = (name, score)
            used.add(name)
        return out
