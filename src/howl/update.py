"""`howl update`: get the newest Howl from wherever this copy came from.

A copy installed from git is compared with the newest commit there. One installed from a source folder pulls that folder
first, and only if it can simply move forward: local changes and commits are never touched. Then `uv tool upgrade` does
the installing, which keeps the PyTorch build chosen at install time. Checking alone changes nothing.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from .doctor import install_source      # everything is imported up front: the files are replaced while this runs

UPGRADE = ["uv", "tool", "upgrade", "howl"]


class UpdateError(Exception):
    """Why there is no answer, or no update; the text is for the user."""


@dataclass
class Status:
    kind: str               # "vcs", "editable" or "path", see doctor.install_source
    source: str             # git URL or folder
    have: str               # commit this copy is at
    newest: str             # commit the source is at now
    current: bool           # nothing newer to get
    branch: str = ""        # folder installs: the branch it follows


def is_uv_tool() -> bool:
    return (Path(sys.prefix) / "uv-receipt.toml").exists()


def git(*args: str, cwd: str | None = None, ask: bool = False) -> str:
    """Run git and return what it says. Unless `ask`, it fails instead of stopping to ask for a password."""
    env = dict(os.environ)
    if not ask:
        env["GIT_TERMINAL_PROMPT"] = "0"
        env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o ConnectTimeout=10")
    try:
        done = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, errors="replace",
                              stdin=None if ask else subprocess.DEVNULL, timeout=None if ask else 30)
    except FileNotFoundError:
        raise UpdateError("git isn't installed, and Howl's source is a git repository") from None
    except subprocess.TimeoutExpired:
        raise UpdateError("the source didn't answer within 30 seconds") from None
    if done.returncode:
        said = done.stderr.strip().splitlines()
        raise UpdateError(f"git {args[0]} failed" + (f": {said[-1]}" if said else ""))
    return done.stdout.strip()


def newest_commit(url: str, ref: str, cwd: str | None = None, ask: bool = False) -> str | None:
    """The commit `ref` (a branch, a tag or HEAD) is at in the source; None if it has no such name."""
    lines = [line.split("\t") for line in git("ls-remote", url, ref, f"{ref}^{{}}", cwd=cwd, ask=ask).splitlines() if "\t" in line]
    names = {name: commit for commit, name in lines}
    for name in (ref, f"refs/heads/{ref}", f"refs/tags/{ref}^{{}}", f"refs/tags/{ref}"):
        if name in names:
            return names[name]
    return None


def status(ask: bool = False) -> Status:
    """Compare this copy with its source. Changes nothing."""
    found = install_source()
    if not found or not is_uv_tool():
        raise UpdateError("this copy of Howl wasn't installed with `uv tool install`, so it can't update itself")
    kind, source = found
    return _git_status(source, ask) if kind == "vcs" else _folder_status(kind, source, ask)


def _vcs_info() -> dict:
    return json.loads(metadata.distribution("howl").read_text("direct_url.json") or "{}").get("vcs_info", {})


def _git_status(url: str, ask: bool) -> Status:
    info = _vcs_info()
    have, ref = info.get("commit_id", ""), info.get("requested_revision") or "HEAD"
    newest = newest_commit(url, ref, ask=ask)
    if newest is None:
        if have.startswith(ref):
            raise UpdateError(f"this copy was installed at one fixed commit ({ref[:7]}); reinstall without it to get updates")
        raise UpdateError(f"{url} has no branch or tag called {ref} any more")
    return Status("vcs", url, have, newest, have == newest)


def _folder_status(kind: str, folder: str, ask: bool) -> Status:
    if not (Path(folder) / ".git").exists():
        raise UpdateError(f"Howl was installed from {folder}, which isn't a git folder. Put the new version there "
                          "(or run the installer again), then run: uv tool upgrade howl")
    have = git("rev-parse", "HEAD", cwd=folder)
    try:
        branch = git("symbolic-ref", "--short", "HEAD", cwd=folder)
        remote = git("config", f"branch.{branch}.remote", cwd=folder)
        ref = git("config", f"branch.{branch}.merge", cwd=folder)
    except UpdateError:
        raise UpdateError(f"{folder} isn't on a branch that follows a remote one, so there is nothing to compare it with") from None
    newest = newest_commit(remote, ref, cwd=folder, ask=ask)
    if newest is None:
        raise UpdateError(f"the remote no longer has the branch {folder} follows ({branch})")
    return Status(kind, folder, have, newest, _contains(folder, newest), branch)


def _contains(folder: str, commit: str) -> bool:
    try:
        git("merge-base", "--is-ancestor", commit, "HEAD", cwd=folder)
        return True
    except UpdateError:         # not an ancestor, or a commit this folder has never seen
        return False


def pull(st: Status) -> list[str]:
    """Move the source folder forward to its remote branch. Returns the titles of the new commits, newest first."""
    if git("status", "--porcelain", "--untracked-files=no", cwd=st.source):
        raise UpdateError(f"{st.source} has changes that aren't committed. Commit or undo them, then try again")
    git("fetch", "--quiet", cwd=st.source, ask=True)
    if git("rev-list", "--count", "@{u}..HEAD", cwd=st.source) != "0":
        raise UpdateError(f"{st.source} has commits of its own as well as missing new ones; bring them together with git first")
    titles = git("log", "--format=%s", "HEAD..@{u}", cwd=st.source).splitlines()
    git("merge", "--quiet", "--ff-only", "@{u}", cwd=st.source)
    return titles


def upgrade() -> None:
    uv = shutil.which("uv") or shutil.which("uv", path=str(Path.home() / ".local" / "bin"))
    if not uv:
        raise UpdateError("uv isn't on the PATH; open a new terminal and run: " + " ".join(UPGRADE))
    sys.stdout.flush()              # so what was said so far comes before what uv says
    if subprocess.run([uv, *UPGRADE[1:]]).returncode:
        raise UpdateError("the install didn't finish (see above). Howl may need it repeated: " + " ".join(UPGRADE))


def _confirm() -> bool:
    try:
        return input("Update now? Let running transcriptions finish and close Howl first. [Y/n] ").strip().lower() in ("", "y", "yes")
    except EOFError:
        return False


def main(check: bool = False, yes: bool = False) -> int:
    try:
        st = status(ask=True)
        where = st.source + (f" ({st.branch})" if st.branch else "")
        copied = st.kind == "path"      # a copy of the folder: it can be behind the folder, and nothing records by how much
        if st.current:
            print(f"Howl's source is up to date: {st.have[:7]}, from {where}")
            if check or not copied:
                return 0
            print("This copy was made from that folder, so it will be made again in case the folder has moved on since.")
        else:
            print(f"A newer Howl is available: {st.newest[:7]} (this one is {st.have[:7]}), from {where}")
            if check:
                print("Get it with: howl update")
                return 0
        if not yes and not _confirm():
            print("Nothing was changed.")
            return 1
        if st.kind != "vcs" and not st.current:
            for title in pull(st)[:10]:
                print(f"  - {title}")
        if sys.platform == "win32":     # Windows won't let a running program be replaced, and this is it
            print("Now close Howl everywhere and run: " + " ".join(UPGRADE))
            return 0
        upgrade()
        now = _vcs_info().get("commit_id", "") if st.kind == "vcs" else git("rev-parse", "HEAD", cwd=st.source)
        if st.kind == "vcs" and now == st.have:
            raise UpdateError("uv finished, but this is still the old version. Run the installer again")
        print(f"Howl is now at {now[:7]}.")
        return 0
    except UpdateError as e:
        print(f"howl update: {e}", file=sys.stderr)
        return 1
