"""scripts/install.sh in dry-run mode, with a fake nvidia-smi. Nothing is installed or changed."""
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
pytestmark = pytest.mark.skipif(sys.platform not in ("linux", "darwin") or shutil.which("bash") is None,
                                reason="needs bash on Linux or macOS")


linux_only = pytest.mark.skipif(sys.platform != "linux", reason="the NVIDIA detection path only runs on Linux")
apple_silicon_only = pytest.mark.skipif(sys.platform != "darwin" or os.uname().machine != "arm64", reason="needs an Apple Silicon Mac")


def run(tmp_path, *args, smi=None):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    if smi:
        driver, name = smi
        script = bindir / "nvidia-smi"
        script.write_text(f'#!/bin/sh\ncase "$*" in *driver_version*) echo "{driver}";; *name*) echo "{name}";; esac\n')
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "HOME": str(tmp_path)}
    env.pop("HOWL_SOURCE", None)
    done = subprocess.run(["bash", str(SCRIPTS / "install.sh"), "--dry-run", "--yes", "--no-setup", *args],
                          capture_output=True, text=True, env=env)
    return done.returncode, done.stdout + done.stderr


@linux_only
def test_nvidia_gpu_with_a_current_driver_picks_the_cuda_build(tmp_path):
    code, out = run(tmp_path, "--source", "git+ssh://git@github.com/StraySignal/howl", smi=("551.86", "NVIDIA GeForce RTX 3080"))
    assert code == 0 and "PyTorch build: cu124 (found NVIDIA GeForce RTX 3080 (driver 551))" in out
    assert 'uv tool install --force "howl[cu124] @ git+ssh://git@github.com/StraySignal/howl"' in out


@linux_only
def test_old_driver_falls_back_to_cpu_and_says_why(tmp_path):
    code, out = run(tmp_path, "--source", "https://github.com/StraySignal/howl", smi=("470.82", "NVIDIA GeForce GTX 970"))
    assert "PyTorch build: cpu" in out and "older than 525" in out
    assert 'howl[cpu] @ git+https://github.com/StraySignal/howl' in out          # a bare https URL gets the git+ prefix


@linux_only
def test_no_gpu_and_command_line_overrides(tmp_path):
    src = str(SCRIPTS.parent)
    code, out = run(tmp_path, "--source", src, smi=("", ""))             # an nvidia-smi that reports nothing, whatever this host has
    assert "PyTorch build: cpu (no NVIDIA GPU found)" in out and f"{src}[cpu]" in out
    code, out = run(tmp_path, "--gpu", "--source", src, smi=("470.1", "x"))
    assert "PyTorch build: cu124 (chosen on the command line)" in out and f"{src}[cu124]" in out
    code, out = run(tmp_path, "--cpu", "--source", src, smi=("551.86", "NVIDIA GeForce RTX 3080"))
    assert "PyTorch build: cpu (chosen on the command line)" in out and f"{src}[cpu]" in out


@apple_silicon_only
def test_apple_silicon_gets_the_mlx_extra(tmp_path):
    src = str(SCRIPTS.parent)
    code, out = run(tmp_path, "--source", src)
    assert "PyTorch build: cpu,apple (Apple Silicon" in out and f"{src}[cpu,apple]" in out
    code, out = run(tmp_path, "--cpu", "--source", src)                     # an explicit choice is respected: no MLX
    assert "PyTorch build: cpu (chosen on the command line)" in out and f"{src}[cpu]" in out


def test_errors_are_clear_and_nothing_runs(tmp_path):
    code, out = run(tmp_path, "--source", "/definitely/not/here")
    assert code == 1 and "source not found" in out
    code, out = run(tmp_path, "--bogus")
    assert code == 1 and "unknown option: --bogus" in out


def test_dry_run_never_executes_install_commands(tmp_path):
    code, out = run(tmp_path, "--cpu", "--source", str(SCRIPTS.parent))
    assert "(dry run: nothing will be changed)" in out and "[dry run] uv tool install" in out
    assert "Installed" not in out and not (tmp_path / ".local").exists()


def test_windows_script_has_the_pieces_it_promises():
    """No PowerShell here to run it, so at least guard against the key steps being edited away."""
    text = (SCRIPTS / "install.ps1").read_text()
    for needle in ("winget install --id", "Gyan.FFmpeg", "astral-sh.uv", "Git.Git", "uv tool install --force",
                   "cu124", "$MinNvidiaDriver = 525", "-DryRun", "howl setup"):
        assert needle in text, needle
