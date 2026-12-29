"""howl update, against real git repositories in a temporary folder. uv is a stand-in: nothing is installed."""
import json
import os
import shutil
import subprocess

import pytest

from howl import doctor, update
from howl.cli import main

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def git(folder, *args):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    return subprocess.run(["git", *args], cwd=folder, env=env, check=True, capture_output=True, text=True).stdout.strip()


def commit(folder, text):
    (folder / "f.txt").write_text(text)
    git(folder, "add", "f.txt")
    git(folder, "commit", "-qm", f"add: {text}")
    return git(folder, "rev-parse", "HEAD")


class World:
    """A source repository, a clone of it, and the install that howl update believes it is."""

    def __init__(self, tmp_path, monkeypatch):
        self.up, self.clone, self.patch = tmp_path / "up", tmp_path / "clone", monkeypatch
        self.up.mkdir()
        git(self.up, "init", "-q", "-b", "main")
        self.first = commit(self.up, "one")
        git(tmp_path, "clone", "-q", str(self.up), str(self.clone))
        self.vcs = {}
        self.upgrades = []
        monkeypatch.setattr(update, "is_uv_tool", lambda: True)
        monkeypatch.setattr(update, "_vcs_info", lambda: self.vcs)
        monkeypatch.setattr(update.sys, "platform", "linux")
        monkeypatch.setattr(update, "upgrade", self.upgrade)

    def installed(self, kind, revision=None):
        self.patch.setattr(update, "install_source", lambda: (kind, str(self.up if kind == "vcs" else self.clone)))
        self.vcs = {"commit_id": git(self.up, "rev-parse", "HEAD"), **({"requested_revision": revision} if revision else {})}

    def upgrade(self):
        self.upgrades.append(git(self.clone, "rev-parse", "HEAD"))
        self.vcs = {**self.vcs, "commit_id": git(self.up, "rev-parse", "HEAD")}


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


@pytest.mark.parametrize("kind", ["vcs", "editable"])
def test_nothing_newer_means_nothing_happens(world, kind, capsys):
    world.installed(kind)
    assert main(["update", "--yes"]) == 0
    assert "up to date" in capsys.readouterr().out and world.upgrades == []


def test_a_git_install_is_updated_to_the_newest_commit(world, capsys):
    world.installed("vcs")
    new = commit(world.up, "two")
    assert main(["update", "--yes"]) == 0
    out = capsys.readouterr().out
    assert f"A newer Howl is available: {new[:7]} (this one is {world.first[:7]})" in out and f"now at {new[:7]}" in out
    assert len(world.upgrades) == 1


@pytest.mark.parametrize("kind", ["editable", "path"])
def test_a_folder_is_pulled_before_installing(world, kind, capsys):
    world.installed(kind)
    new = commit(world.up, "two")
    assert main(["update", "--yes"]) == 0
    assert world.upgrades == [new] and "add: two" in capsys.readouterr().out


def test_a_copied_folder_is_installed_again_even_if_the_folder_is_current(world):
    world.installed("path")                         # someone may have pulled it by hand since
    assert main(["update", "--yes"]) == 0 and len(world.upgrades) == 1


@pytest.mark.parametrize("kind", ["vcs", "editable", "path"])
def test_check_only_looks(world, kind, capsys):
    world.installed(kind)
    commit(world.up, "two")
    refs = git(world.clone, "for-each-ref")
    assert main(["update", "--check"]) == 0
    assert "howl update" in capsys.readouterr().out and world.upgrades == []
    assert git(world.clone, "rev-parse", "HEAD") == world.first and git(world.clone, "for-each-ref") == refs


def test_saying_no_changes_nothing(world, monkeypatch, capsys):
    world.installed("editable")
    commit(world.up, "two")
    for answer in ("n", None):
        def ask(_, answer=answer):
            if answer is None:
                raise EOFError                      # no terminal to ask on
            return answer
        monkeypatch.setattr("builtins.input", ask)
        assert main(["update"]) == 1 and "Nothing was changed" in capsys.readouterr().out
    assert world.upgrades == [] and git(world.clone, "rev-parse", "HEAD") == world.first


def test_your_own_changes_in_the_folder_are_never_touched(world, capsys):
    world.installed("editable")
    commit(world.up, "two")
    (world.clone / "f.txt").write_text("mine")
    assert main(["update", "--yes"]) == 1 and "aren't committed" in capsys.readouterr().err
    assert (world.clone / "f.txt").read_text() == "mine"
    mine = commit(world.clone, "mine")
    assert main(["update", "--yes"]) == 1 and "commits of its own" in capsys.readouterr().err
    assert git(world.clone, "rev-parse", "HEAD") == mine and world.upgrades == []


def test_a_folder_with_only_extra_commits_is_up_to_date(world):
    world.installed("editable")
    commit(world.clone, "mine")
    assert update.status().current


def test_it_follows_the_branch_it_was_installed_from(world):
    git(world.up, "branch", "steady")
    world.installed("vcs", "steady")
    commit(world.up, "two")                         # on main only
    assert update.status().current


def test_a_fixed_commit_and_a_vanished_branch_say_so(world, capsys):
    world.installed("vcs", world.first)
    assert main(["update"]) == 1 and "one fixed commit" in capsys.readouterr().err
    world.installed("vcs", "gone")
    assert main(["update"]) == 1 and "no branch or tag called gone" in capsys.readouterr().err


def test_places_that_cannot_be_compared_say_what_to_do(world, tmp_path, monkeypatch, capsys):
    (tmp_path / "plain").mkdir()
    monkeypatch.setattr(update, "install_source", lambda: ("path", str(tmp_path / "plain")))
    assert main(["update"]) == 1 and "isn't a git folder" in capsys.readouterr().err
    world.installed("editable")
    git(world.clone, "checkout", "-q", "--detach")
    assert main(["update"]) == 1 and "isn't on a branch" in capsys.readouterr().err
    monkeypatch.setattr(update, "install_source", lambda: ("vcs", str(tmp_path / "nowhere")))
    assert main(["update"]) == 1 and "git ls-remote failed" in capsys.readouterr().err
    monkeypatch.setattr(update, "is_uv_tool", lambda: False)
    assert main(["update"]) == 1 and "uv tool install" in capsys.readouterr().err


def test_an_upgrade_that_did_not_take_is_not_called_a_success(world, monkeypatch, capsys):
    world.installed("vcs")
    commit(world.up, "two")
    monkeypatch.setattr(update, "upgrade", lambda: None)
    assert main(["update", "--yes"]) == 1
    said = capsys.readouterr()
    assert "still the old version" in said.err and "now at" not in said.out


def test_windows_is_told_the_last_step(world, monkeypatch, capsys):
    world.installed("vcs")
    commit(world.up, "two")
    monkeypatch.setattr(update.sys, "platform", "win32")
    assert main(["update", "--yes"]) == 0
    assert "uv tool upgrade howl" in capsys.readouterr().out and world.upgrades == []


def test_a_failed_or_missing_uv_is_an_error(monkeypatch, tmp_path):
    monkeypatch.setattr(update.shutil, "which", lambda *a, **k: None)
    with pytest.raises(update.UpdateError, match="uv isn't on the PATH"):
        update.upgrade()
    monkeypatch.setattr(update.shutil, "which", lambda *a, **k: "uv")
    monkeypatch.setattr(update.subprocess, "run", lambda cmd: subprocess.CompletedProcess(cmd, 2))
    with pytest.raises(update.UpdateError, match="uv tool upgrade howl"):
        update.upgrade()


def test_the_health_check_mentions_a_newer_version(world, monkeypatch):
    world.installed("vcs")
    assert [c.status for c in doctor.check_version()] == [doctor.OK]
    commit(world.up, "two")
    [found] = doctor.check_version()
    assert found.status == doctor.WARN and found.fix == "howl update"
    monkeypatch.setattr(update, "install_source", lambda: None)
    assert [c.status for c in doctor.check_version()] == [doctor.INFO]
    monkeypatch.setattr(update, "is_uv_tool", lambda: False)
    assert doctor.check_version() == []


def test_this_checkout_is_not_a_uv_tool():
    assert not update.is_uv_tool()


def test_the_installed_commit_is_read_from_the_package(monkeypatch):
    class Dist:
        def read_text(self, name):
            return json.dumps({"url": "x", "vcs_info": {"vcs": "git", "commit_id": "abc"}})
    monkeypatch.setattr(update.metadata, "distribution", lambda name: Dist())
    assert update._vcs_info()["commit_id"] == "abc"
