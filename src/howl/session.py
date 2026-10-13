"""A transcript result opened for viewing (and, in later branches, editing).

No UI code here. Results saved by older versions (paragraph utterances, no sentence parts) are
upgraded to sentence sections in memory on load; the file on disk isn't touched until a save.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import formats
from .transcript import split_all, upgrade_result


class Session:
    def __init__(self, path: Path, media: Path | None = None):
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        self.result: dict = json.loads(self.path.read_text())
        if "utterances" not in self.result or "speakers" not in self.result:
            raise ValueError(f"{self.path.name} is not a howl result (missing utterances/speakers)")
        self.upgraded = upgrade_result(self.result)
        if self.upgraded:
            split_all(self.result)  # legacy paragraphs -> one section per sentence, like new runs
        self._media_override = Path(media) if media else None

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
            "has_voice": label in self.result.get("embeddings", {}),
        }

    def media_path(self) -> Path | None:
        """Find the original recording: explicit override, stored path, or next to the result."""
        stored = self.result.get("source_path")
        name = self.result.get("source", "")
        candidates = [self._media_override, Path(stored) if stored else None,
                      self.path.parent / name, self.path.parent.parent / name, Path.home() / name]
        return next((c for c in candidates if c and c.is_file()), None)
