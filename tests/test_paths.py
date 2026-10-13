"""Helpers that turn a picked folder or file into the text a profile setting stores."""
from pathlib import Path

import pytest

from howl.paths import literal_folder, relative_to_root, swap_folder, tilde


def test_tilde_shortens_paths_under_home_only():
    home = Path.home()
    assert tilde(home) == "~" and tilde(home / "Obsidian" / "Work") == "~/Obsidian/Work"
    assert tilde(Path("/opt/vault")) == "/opt/vault"
    assert tilde(home.parent / "someone-else") == str(home.parent / "someone-else")      # a sibling of home is not "under" it


def test_relative_to_root(tmp_path):
    root = tmp_path / "vault"
    (root / "a" / "b").mkdir(parents=True)
    assert relative_to_root(root, root / "a" / "b") == "a/b"
    assert relative_to_root(root, root) == "."
    assert relative_to_root(root, tmp_path / "elsewhere") is None
    assert relative_to_root(root, root / ".." / "vault" / "a") == "a"                 # resolved before comparing


@pytest.mark.parametrize("pattern, folder", [
    ("980 - Meetings/{yyyy}/{yyyy}-{mm}/{date} - {title}.md", "980 - Meetings"),
    ("Meetings/Inbox/{date}.md", "Meetings/Inbox"),
    ("{date} - {title}.md", ""),
    ("Notes/plain.md", "Notes"),
    ("plain.md", ""),
    ("", ""),
])
def test_literal_folder(pattern, folder):
    assert literal_folder(pattern) == folder


@pytest.mark.parametrize("pattern, new, expected", [
    ("Meetings/{yyyy}/{date}.md", "Inbox/Calls", "Inbox/Calls/{yyyy}/{date}.md"),
    ("{date} - {title}.md", "Notes", "Notes/{date} - {title}.md"),                      # a pattern with no folder gains one
    ("Meetings/{date}.md", ".", "{date}.md"),                                           # "." = the root itself: no folder
    ("Meetings/Inbox/note.md", "Archive", "Archive/note.md"),
    ("note.md", "A/B", "A/B/note.md"),
    ("Meetings/{date}.md", "Inbox/", "Inbox/{date}.md"),                                # a stray trailing slash is tidied
])
def test_swap_folder_keeps_the_placeholder_part(pattern, new, expected):
    assert swap_folder(pattern, new) == expected
