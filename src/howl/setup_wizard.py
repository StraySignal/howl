"""`howl setup`: an interactive, re-runnable wizard that gets a machine ready to use Howl.

Steps: hardware + recommendation, does this install match it, system tools, Hugging Face access, model
downloads, saved defaults, speaker library import, an export profile, and a self-test. Every step is safe to
repeat. All input/output and every external action go through `IO` and `Deps`, so tests drive it with scripted
answers and fakes; `--yes` accepts the defaults without prompting.
"""
from __future__ import annotations

import getpass
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import doctor
from .config import ConfigError, config_path, effective, load_config, save_config
from .export import note_path_for
from .hardware import GPU_DEVICES, Hardware, Recommendation, describe, detect, recommend
from .library import SpeakerLibrary
from .profiles import ProfileError, build_profile, defaults, load_profiles, raw_profile, save_profile

MODELS = ["tiny", "base", "small", "medium", "distil-large-v3", "large-v3-turbo", "large-v3", "parakeet-tdt-0.6b-v3"]
MODEL_SIZES = {"tiny": "75 MB", "base": "145 MB", "small": "465 MB", "medium": "1.5 GB", "distil-large-v3": "1.5 GB",
               "large-v3-turbo": "1.6 GB", "large-v3": "3 GB", "parakeet-tdt-0.6b-v3": "2.5 GB"}
OK, WARN, SKIP, FAIL = "ok", "warn", "skipped", "failed"


class IO:
    """Console input/output. With assume_yes every prompt returns its default and nothing waits."""

    def __init__(self, assume_yes: bool = False):
        self.assume_yes = assume_yes

    def say(self, text: str = "") -> None:
        print(text, flush=True)

    def ask(self, prompt: str, default: str = "") -> str:
        if self.assume_yes:
            return default
        try:
            raw = input(f"{prompt}" + (f" [{default}]" if default else "") + ": ")
        except EOFError:
            return default
        return raw.strip() or default

    def confirm(self, prompt: str, default: bool = True) -> bool:
        if self.assume_yes:
            return default
        try:
            raw = input(f"{prompt} {'[Y/n]' if default else '[y/N]'} ").strip().lower()
        except EOFError:
            return default
        return default if not raw else raw in ("y", "yes")

    def secret(self, prompt: str) -> str:
        if self.assume_yes:
            return ""
        try:
            return getpass.getpass(f"{prompt}: ").strip()
        except EOFError:
            return ""

    def pause(self, prompt: str) -> None:
        if not self.assume_yes:
            try:
                input(f"{prompt} ")
            except EOFError:
                pass


# ---- real implementations of the external actions ---------------------------------------

def _hf_login(token: str) -> None:
    from huggingface_hub import login
    login(token=token, add_to_git_credential=False)


def _download_whisper(model: str) -> None:
    """Download the speech model for the backend that will run it: Parakeet, and Whisper on an Apple GPU (MLX), each
    come from their own Hugging Face repo; everywhere else it is the faster-whisper model."""
    import importlib.util
    import platform

    from .models import is_parakeet, mlx_repo, parakeet_repo
    apple_gpu = sys.platform == "darwin" and platform.machine() == "arm64" and importlib.util.find_spec("mlx_whisper") is not None
    repo = parakeet_repo(model) if is_parakeet(model) else (mlx_repo(model) if apple_gpu else None)
    if repo:
        from huggingface_hub import snapshot_download
        snapshot_download(repo)
    else:
        from faster_whisper.utils import download_model
        download_model(model)


def _download_pyannote() -> None:
    from pyannote.audio import Pipeline
    from .pipeline import DIARIZATION_MODEL
    if Pipeline.from_pretrained(DIARIZATION_MODEL) is None:
        raise RuntimeError("could not load the pyannote pipeline (check the Hugging Face login and terms)")


def run_selftest() -> dict:
    """Transcribe a generated 4-second tone through the real pipeline and report how it ran."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return {"ok": False, "error": "ffmpeg not found"}
    with tempfile.TemporaryDirectory(prefix="howl-selftest-") as tmp:
        wav = Path(tmp) / "tone.wav"
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=4", str(wav)],
                       check=True, capture_output=True)
        started = time.time()
        proc = subprocess.run([sys.executable, "-u", "-m", "howl.cli", "transcribe", str(wav), "--out-dir", tmp,
                               "--formats", "md"], capture_output=True, text=True, timeout=1800,
                              env={**os.environ, "PYTHONWARNINGS": "ignore"})
        seconds = time.time() - started
        log = (proc.stdout + proc.stderr).strip()
        out = Path(tmp) / "tone.json"
        result = json.loads(out.read_text()) if out.exists() else {}
        return {"ok": proc.returncode == 0 and bool(result), "seconds": seconds, "device": result.get("device"),
                "compute_type": result.get("compute_type"), "model": result.get("model"),
                "fell_back": "GPU transcription failed" in log, "log": log[-700:]}


@dataclass
class Deps:
    detect: Callable[[], Hardware] = detect
    hf_checks: Callable[[], list[doctor.Check]] = doctor.check_huggingface
    hf_login: Callable[[str], None] = _hf_login
    download_whisper: Callable[[str], None] = _download_whisper
    download_pyannote: Callable[[], None] = _download_pyannote
    selftest: Callable[[], dict] = run_selftest


@dataclass
class StepResult:
    step: str
    status: str
    message: str = ""


@dataclass
class Choice:
    model: str = "small"
    device: str = "auto"
    compute_type: str = "auto"


class Wizard:
    def __init__(self, io: IO | None = None, deps: Deps | None = None, skip_downloads: bool = False,
                 skip_selftest: bool = False):
        self.io = io or IO()
        self.deps = deps or Deps()
        self.skip_downloads, self.skip_selftest = skip_downloads, skip_selftest
        self.results: list[StepResult] = []
        self.hw: Hardware | None = None
        self.rec: Recommendation | None = None
        self.choice = Choice()

    def record(self, step: str, status: str, message: str = "") -> StepResult:
        r = StepResult(step, status, message)
        self.results.append(r)
        return r

    # ---- the run -------------------------------------------------------------------

    def run(self) -> int:
        say = self.io.say
        say("howl setup: checking this machine and getting it ready. Safe to re-run any time.\n")
        if not self.step_hardware():
            return 2
        for step in (self.step_tools, self.step_huggingface, self.step_models, self.step_config, self.step_speakers,
                     self.step_profile, self.step_selftest):
            say("")
            try:
                step()
            except (KeyboardInterrupt, EOFError):
                say("\nstopped.")
                self.record(step.__name__.removeprefix("step_"), SKIP, "interrupted")
                break
        return self.summary()

    def summary(self) -> int:
        say = self.io.say
        mark = {OK: "[ok]  ", WARN: "[!]   ", SKIP: "[skip]", FAIL: "[FAIL]"}
        say("\n---- summary ----")
        for r in self.results:
            say(f"  {mark[r.status]} {r.step}" + (f": {r.message}" if r.message else ""))
        bad = [r for r in self.results if r.status == FAIL]
        warn = [r for r in self.results if r.status == WARN]
        say("")
        if bad:
            say("Some steps failed. Fix them (see above) and re-run `howl setup`; `howl doctor` shows the current state.")
            return 1
        say("Ready. Start with `howl` (the queue) or `howl FILE`." if not warn else
            "Mostly ready; see the [!] items above. `howl doctor` shows the current state any time.")
        return 0

    # ---- 1. hardware and the recommendation ------------------------------------------

    def step_hardware(self) -> bool:
        """Returns False if the user chose to stop (to reinstall with a different PyTorch build)."""
        say = self.io.say
        self.hw = self.deps.detect()
        self.rec = rec = recommend(self.hw)
        say("This machine:")
        for line in describe(self.hw):
            say(f"  {line}")
        say("\nRecommended setup:")
        for n in rec.notes:
            say(f"  - {n}")
        say(f"  -> {rec.model} on the {'GPU' if rec.device in GPU_DEVICES else 'CPU'} ({rec.compute_type}). {rec.expect}")
        self.choice = Choice(rec.model, "auto", rec.compute_type)
        if not self.io.confirm(f"Use the recommended Whisper model '{rec.model}' ({MODEL_SIZES.get(rec.model, '?')} download)?", True):
            for _ in range(3):
                model = self.io.ask(f"Which model? ({', '.join(MODELS)})", rec.model)
                if model in MODELS:
                    self.choice.model = model
                    break
                say(f"  '{model}' isn't one of the options.")
        mismatch = [c for c in doctor.check_torch(rec) + doctor.check_mlx(rec) if c.status == doctor.WARN]
        if mismatch:
            c = mismatch[0]
            say(f"\n[!] {c.name}: {c.detail}")
            say(f"    To fix, run:  {c.fix}")
            if not self.io.confirm("Stop here so you can run that, then re-run `howl setup`?", True):
                self.record("PyTorch build", WARN, "does not match this hardware; continuing on the CPU")
            else:
                self.record("PyTorch build", FAIL, "reinstall needed, then re-run setup")
                self.summary()
                return False
        else:
            self.record("hardware", OK, f"{rec.model} on the {'GPU' if rec.device in GPU_DEVICES else 'CPU'}")
        return True

    # ---- 2. ffmpeg / ffplay ----------------------------------------------------------

    def step_tools(self) -> None:
        say, os_name = self.io.say, self.hw.os if self.hw else "linux"
        say("System tools:")
        for attempt in range(2):
            checks = doctor.check_ffmpeg(os_name)
            missing = [c for c in checks if c.status in (doctor.FAIL, doctor.WARN)]
            if not missing:
                break
            for c in missing:
                say(f"  [{'FAIL' if c.status == doctor.FAIL else '!'}] {c.name}: {c.detail}")
            say(f"  Install with:  {missing[0].fix}")
            if attempt == 0:
                self.io.pause("Press Enter after installing it (or just Enter to skip)...")
        by = {c.name: c for c in checks}
        if by["ffmpeg"].status != doctor.OK:
            self.record("ffmpeg", FAIL, f"missing; install with: {by['ffmpeg'].fix}")
        elif by["ffplay"].status != doctor.OK:
            self.record("ffmpeg", WARN, "ffmpeg found, but ffplay is missing (audio playback in the viewer won't work)")
        else:
            say("  ffmpeg and ffplay found.")
            self.record("ffmpeg", OK)

    # ---- 3. Hugging Face -------------------------------------------------------------

    def step_huggingface(self) -> None:
        say = self.io.say
        say("Hugging Face (the speaker-separation models are gated, so this needs a free account):")
        for round_ in range(3):
            checks = self.deps.hf_checks()
            failing = [c for c in checks if c.status in (doctor.FAIL, doctor.WARN)]
            if not failing:
                say("  logged in, and access to the models is granted.")
                self.record("Hugging Face", OK)
                return
            first = failing[0]
            if first.name == "Hugging Face login":
                if first.status == doctor.WARN:   # token exists but couldn't be verified: offline or expired
                    say(f"  {first.detail}")
                    self.record("Hugging Face", WARN, "couldn't verify the login (offline?)")
                    return
                say("  Not logged in. In a browser: create a free account at https://huggingface.co/join, then make a token at")
                say("  https://huggingface.co/settings/tokens (type: Read). Paste it below; it isn't shown or printed, and is")
                say("  saved only in Hugging Face's own cache on this machine.")
                token = self.io.secret("Hugging Face token (blank to skip)")
                if not token:
                    self.record("Hugging Face", WARN, "skipped; run `hf auth login` and `howl doctor` later")
                    return
                try:
                    self.deps.hf_login(token)
                except Exception as e:  # noqa: BLE001
                    say(f"  login failed: {type(e).__name__}: {str(e)[:120]}")
                continue
            for c in failing:
                say(f"  [!] {c.name}: {c.detail}")
                if c.fix:
                    say(f"      {c.fix}")
            if round_ == 2:
                break
            self.io.pause("Press Enter after accepting the terms in your browser (or just Enter to skip)...")
        self.record("Hugging Face", FAIL, "model access isn't granted yet; see the pages above, then re-run `howl setup`")

    # ---- 4. model downloads ----------------------------------------------------------

    def step_models(self) -> None:
        say, model = self.io.say, self.choice.model
        if self.skip_downloads:
            self.record("models", SKIP, "downloads skipped (they happen on first use)")
            return
        kind = "Parakeet" if "parakeet" in model else "Whisper"
        say(f"Models: {kind} '{model}' ({MODEL_SIZES.get(model, '?')}) and the speaker-separation models (small).")
        say("  Downloading now means the first real transcription isn't slow.")
        if not self.io.confirm("Download them now?", True):
            self.record("models", SKIP, "will download on first use")
            return
        try:
            say(f"  downloading {kind} '{model}'...")
            self.deps.download_whisper(model)
            say("  downloading the speaker-separation models...")
            self.deps.download_pyannote()
        except Exception as e:  # noqa: BLE001  (offline, no access yet, disk full...)
            self.record("models", FAIL, f"{type(e).__name__}: {str(e)[:150]}")
            return
        self.record("models", OK, f"{kind} {model} + speaker models downloaded")

    # ---- 5. saved defaults -----------------------------------------------------------

    def step_config(self) -> None:
        wanted = {"model": self.choice.model, "device": self.choice.device, "compute_type": self.choice.compute_type}
        try:
            current = load_config()
        except ConfigError as e:
            self.io.say(f"  {e}")
            self.record("settings", FAIL, str(e))
            return
        if all(current.get(k) == v for k, v in wanted.items()):
            self.io.say(f"Settings already match ({config_path()}).")
            self.record("settings", OK, "already set")
            return
        if current and not self.io.confirm(f"Replace your existing settings {current} with {wanted}?", True):
            self.record("settings", SKIP, "kept your existing settings")
            return
        save_config(wanted)
        self.io.say(f"Saved defaults to {config_path()}: {wanted}")
        self.record("settings", OK, f"model={wanted['model']}, device={wanted['device']}")

    # ---- 6. speaker library ----------------------------------------------------------

    def step_speakers(self) -> None:
        say, lib = self.io.say, SpeakerLibrary()
        say(f"Speaker library: {len(lib.names())} people so far." if lib.names() else "Speaker library: empty.")
        raw = self.io.ask("Path to a library exported from another machine (`howl speakers export FILE`), blank to skip", "")
        if not raw:
            self.record("speaker library", SKIP)
            return
        path = Path(raw).expanduser()
        try:
            people, samples = lib.merge_from(json.loads(path.read_text()))
        except (OSError, ValueError) as e:
            say(f"  can't import {path}: {e}")
            self.record("speaker library", WARN, f"couldn't import {path.name}")
            return
        say(f"  imported {people} new people, {samples} new voice samples.")
        self.record("speaker library", OK, f"{people} people, {samples} samples imported")

    # ---- 7. an export profile --------------------------------------------------------

    def step_profile(self) -> None:
        say = self.io.say
        existing = list(load_profiles().keys()) if _profiles_loadable() else []
        say("Notes export (writes transcripts into a notes folder such as an Obsidian vault):" +
            (f" profiles so far: {', '.join(existing)}." if existing else ""))
        if not self.io.confirm("Set up a notes export profile now?", False):
            self.record("export profile", SKIP, "set one up later with `howl profile init` or the export screen")
            return
        name = self.io.ask("Profile name", existing[0] if existing else "meetings")
        base = {**defaults(), **raw_profile(name)}
        for _ in range(3):
            root = self.io.ask("Notes / vault folder", str(base.get("root", "")))
            if root and Path(root).expanduser().is_dir():
                break
            say(f"  {root or '(nothing)'} isn't an existing folder.")
        else:
            self.record("export profile", WARN, "no valid folder given")
            return
        values = {**base, "root": root,
                  "note_path": self.io.ask("Where notes go (placeholders {yyyy} {mm} {dd} {date} {title})",
                                           base["note_path"] if name in existing else "Meetings/{yyyy}/{yyyy}-{mm}/{date} - {title}.md"),
                  "template": self.io.ask("Template file for new notes (relative to that folder, blank = none)", base.get("template") or ""),
                  "heading": self.io.ask("Heading to put the transcript under (blank = end of note)", base.get("heading") or ""),
                  "audio_dir": self.io.ask("Folder for extracted audio", base["audio_dir"]),
                  "people_property": self.io.ask("Front matter list to add named speakers to (blank = off)", base.get("people_property") or "")}
        try:
            profile = build_profile(name, values)
            from datetime import datetime
            say(f"  an exported note would be: {note_path_for(profile, 'Example Meeting', datetime.now(), 'recording')}")
            template = profile.template_file()
            if template is not None and not template.is_file():
                say(f"  note: the template {template} doesn't exist yet")
            path = save_profile(name, values)
        except (ProfileError, OSError) as e:
            say(f"  can't save that profile: {e}")
            self.record("export profile", WARN, str(e)[:120])
            return
        say(f"  saved profile '{name}' to {path}")
        self.record("export profile", OK, name)

    # ---- 8. self-test ----------------------------------------------------------------

    def step_selftest(self) -> None:
        say = self.io.say
        if self.skip_selftest:
            self.record("self-test", SKIP)
            return
        say("Self-test: transcribing a short generated sound through the real pipeline.")
        if not self.io.confirm("Run it now (a minute or two the first time on a machine)?", True):
            self.record("self-test", SKIP)
            return
        r = self.deps.selftest()
        if not r.get("ok"):
            say("  the self-test failed:")
            say("  " + str(r.get("error") or r.get("log", ""))[-500:].replace("\n", "\n  "))
            self.record("self-test", FAIL, "the pipeline didn't complete (details above)")
            return
        used = r.get("device")
        want_gpu = self.rec is not None and self.rec.device in GPU_DEVICES
        say(f"  completed in {r['seconds']:.0f}s on the {'GPU' if used in GPU_DEVICES else 'CPU'} "
            f"(model {r.get('model')}, {r.get('compute_type')}).")
        if want_gpu and (used != self.rec.device or r.get("fell_back")):
            say("  [!] This machine has a GPU Howl could use, but the run did not use it:")
            say("  " + (r.get("log") or "")[-500:].replace("\n", "\n  "))
            self.record("self-test", WARN, "ran, but not on the GPU; see `howl doctor` and the log above")
            return
        self.record("self-test", OK, f"{r['seconds']:.0f}s on the {'GPU' if used in GPU_DEVICES else 'CPU'}")


def _profiles_loadable() -> bool:
    try:
        load_profiles()
        return True
    except ProfileError:
        return False


def main(assume_yes: bool = False, skip_downloads: bool = False, skip_selftest: bool = False) -> int:
    return Wizard(IO(assume_yes), skip_downloads=skip_downloads, skip_selftest=skip_selftest).run()
