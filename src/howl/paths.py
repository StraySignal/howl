"""Small, UI-free helpers for turning a folder or file picked in the browser into the text a setting stores."""
from __future__ import annotations

from pathlib import Path


def tilde(path: Path) -> str:
    """Show a path under the home folder as ~/..., which reads better and travels between computers."""
    path = Path(path)
    try:
        rel = path.resolve().relative_to(Path.home().resolve())
    except ValueError:
        return str(path)
    return "~" if str(rel) == "." else "~/" + rel.as_posix()


def relative_to_root(root: Path, picked: Path) -> str | None:
    """`picked` as a forward-slash path relative to `root` ("." for the root itself), or None if it isn't inside it."""
    try:
        rel = Path(picked).resolve().relative_to(Path(root).expanduser().resolve())
    except ValueError:
        return None
    return rel.as_posix()


def literal_folder(pattern: str) -> str:
    """The folder part of a path pattern that comes before any {placeholder}: "Meetings/{yyyy}/x.md" -> "Meetings"."""
    cut = pattern.find("{")
    head = pattern if cut == -1 else pattern[:cut]
    return head.rsplit("/", 1)[0] if "/" in head else ""


def swap_folder(pattern: str, new_folder: str) -> str:
    """Replace the leading literal folder of a path pattern, keeping everything from the first placeholder (or the file
    name) onward. "Meetings/{yyyy}/{date}.md" + "Inbox/Calls" -> "Inbox/Calls/{yyyy}/{date}.md"."""
    old = literal_folder(pattern)
    rest = pattern[len(old) + 1:] if old else pattern
    new = "" if new_folder in ("", ".") else new_folder.strip("/")
    return f"{new}/{rest}" if new else rest
