"""A remembered list of the transcripts Howl has made, for the "Past transcripts" screen.

Stored as one JSON file next to the speaker library (~/.local/share/howl/history.json). It only *points at* result
files (it never copies them), plus the notes each was exported to. A result that has since moved or been deleted
stays listed, flagged as missing, until you remove it. Writes are atomic and a damaged file is set aside, never fatal.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path


def history_path() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "howl" / "history.json"


@dataclass
class Entry:
    path: str                                  # the result .json (absolute)
    source: str = ""                           # the recording's file name
    when: str = ""                             # ISO local time it was made (or first seen)
    model: str = ""
    exports: list[str] = field(default_factory=list)   # notes it has been exported to

    @property
    def exists(self) -> bool:
        return Path(self.path).is_file()


def _read() -> list[Entry]:
    p = history_path()
    if not p.exists():
        return []
    try:
        raw = json.loads(p.read_text())
        return [Entry(**{k: v for k, v in e.items() if k in Entry.__dataclass_fields__}) for e in raw["entries"]]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        p.rename(p.with_name(f"history.json.damaged-{int(time.time())}"))     # keep it for inspection; start fresh
        return []


def _write(entries: list[Entry]) -> None:
    p = history_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": 1, "entries": [asdict(e) for e in entries]}, indent=1))
    tmp.replace(p)   # atomic: never leave a half-written history


def _key(path: str | Path) -> str:
    return str(Path(path).expanduser().resolve())


def load() -> list[Entry]:
    """All entries, newest first."""
    return sorted(_read(), key=lambda e: e.when, reverse=True)


def record(result_path: str | Path, source: str = "", model: str = "", when: datetime | None = None) -> None:
    """Note that a transcript was made (or re-made: its date is refreshed, its exports are kept)."""
    key = _key(result_path)
    entries = _read()
    stamp = (when or datetime.now()).isoformat(timespec="seconds")
    for e in entries:
        if e.path == key:
            e.when, e.source, e.model = stamp, source or e.source, model or e.model
            break
    else:
        entries.append(Entry(key, source, stamp, model))
    _write(entries)


def ensure(result_path: str | Path) -> bool:
    """List a result that isn't listed yet (e.g. one opened from disk), dated by its file. Returns True if it was added."""
    key = _key(result_path)
    if any(e.path == key for e in _read()):
        return False
    p = Path(key)
    try:
        when = datetime.fromtimestamp(p.stat().st_mtime)
        source = json.loads(p.read_text()).get("source", p.stem)
    except (OSError, ValueError, AttributeError):
        return False
    record(key, source, "", when)
    return True


def record_export(result_path: str | Path, note: str | Path) -> None:
    key, note_s = _key(result_path), str(note)
    entries = _read()
    for e in entries:
        if e.path == key:
            if note_s not in e.exports:
                e.exports.append(note_s)
            _write(entries)
            return
    entries.append(Entry(key, Path(key).stem, datetime.now().isoformat(timespec="seconds"), "", [note_s]))
    _write(entries)


def forget(result_path: str | Path) -> bool:
    """Remove an entry from the list. The files themselves are never touched."""
    key = _key(result_path)
    entries = _read()
    kept = [e for e in entries if e.path != key]
    if len(kept) == len(entries):
        return False
    _write(kept)
    return True


def looks_like_a_result(path: Path) -> bool:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and "utterances" in data and "speakers" in data


def import_folder(folder: str | Path, recursive: bool = True) -> int:
    """List every Howl result found in a folder. Returns how many were new. Safe to repeat."""
    folder = Path(folder).expanduser()
    found = folder.rglob("*.json") if recursive else folder.glob("*.json")
    added = 0
    for p in sorted(found):
        if p.is_file() and looks_like_a_result(p) and ensure(p):
            added += 1
    return added
