"""howl setup, driven with scripted answers and fake dependencies (no network, no models)."""
import json
import sys
import types

import pytest

from howl import doctor, setup_wizard
from howl.config import load_config
from howl.doctor import Check
from howl.hardware import Gpu, Hardware
from howl.library import SpeakerLibrary
from howl.profiles import load_profiles
from howl.setup_wizard import FAIL, OK, SKIP, WARN, Deps, IO, Wizard


class ScriptIO(IO):
    """Answers prompts by matching their text: answers = [(substring, value), ...], each used once, in order.
    Unmatched prompts get their default. Records everything said and every prompt asked."""

    def __init__(self, answers=(), assume_yes=False):
        super().__init__(assume_yes)
        self.answers, self.out, self.prompts = list(answers), [], []

    def say(self, text=""):
        self.out.append(text)

    def _next(self, prompt, default):
        self.prompts.append(prompt)
        for i, (needle, value) in enumerate(self.answers):
            if needle.lower() in prompt.lower():
                del self.answers[i]
                return default if value is None else value
        return default

    def ask(self, prompt, default=""):
        return self._next(prompt, default)

    def confirm(self, prompt, default=True):
        return bool(self._next(prompt, default))

    def secret(self, prompt):
        return str(self._next(prompt, ""))

    def pause(self, prompt):
        self._next(prompt, "")

    @property
    def text(self):
        return "\n".join(self.out)


CPU = Hardware("linux", "x86_64", "Ryzen", 12, 14.0, [Gpu("AMD Radeon", "amd")])
RTX = Hardware("windows", "amd64", "Ryzen 7", 16, 32.0, [Gpu("NVIDIA GeForce RTX 3080", "nvidia", 10.0, "551.86", 8.6)])
OK_HF = [Check("Hugging Face login", doctor.OK, "logged in as x")]


def fake_torch(monkeypatch, cuda_ok=False):
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(
        __version__="2.5.1+cpu", version=types.SimpleNamespace(cuda="12.4" if cuda_ok else None),
        cuda=types.SimpleNamespace(is_available=lambda: cuda_ok, get_device_name=lambda i: "GPU")))


@pytest.fixture(autouse=True)
def tools_present(monkeypatch):
    monkeypatch.setattr(doctor, "check_ffmpeg", lambda os_name: [Check("ffmpeg", doctor.OK, "/x"), Check("ffplay", doctor.OK, "/x")])
    monkeypatch.setattr(doctor, "reinstall_command", lambda extra: f"REINSTALL[{extra}]")
    fake_torch(monkeypatch)


class Calls:
    def __init__(self):
        self.whisper, self.pyannote, self.logins, self.selftests = [], 0, [], 0


def deps(hw=CPU, hf=None, selftest=None, calls=None):
    calls = calls if calls is not None else Calls()
    hf_results = list(hf) if hf else [OK_HF]
    d = Deps(detect=lambda: hw,
             hf_checks=lambda: hf_results.pop(0) if len(hf_results) > 1 else hf_results[0],
             hf_login=calls.logins.append,
             download_whisper=calls.whisper.append,
             download_pyannote=lambda: setattr(calls, "pyannote", calls.pyannote + 1),
             selftest=lambda: (setattr(calls, "selftests", calls.selftests + 1) or
                               (selftest or {"ok": True, "seconds": 3, "device": "cpu", "compute_type": "int8", "model": "small"})))
    d.calls = calls
    return d


def run(io, d, **kw):
    w = Wizard(io, d, **kw)
    code = w.run()
    return w, code, {r.step: r for r in w.results}


def test_unattended_run_on_a_cpu_machine_sets_everything_up():
    d = deps()
    w, code, r = run(ScriptIO(assume_yes=True), d)
    assert code == 0 and all(x.status in (OK, SKIP) for x in w.results)
    assert load_config() == {"model": "small", "device": "auto", "compute_type": "int8"}
    assert d.calls.whisper == ["small"] and d.calls.pyannote == 1 and d.calls.selftests == 1
    assert r["hardware"].message == "small on the CPU" and r["export profile"].status == SKIP


def test_rtx_3080_with_a_gpu_build_gets_large_v3_float16(monkeypatch):
    fake_torch(monkeypatch, cuda_ok=True)
    d = deps(RTX, selftest={"ok": True, "seconds": 9, "device": "cuda", "compute_type": "float16", "model": "large-v3"})
    io = ScriptIO(assume_yes=True)
    w, code, r = run(io, d)
    assert code == 0 and load_config() == {"model": "large-v3", "device": "auto", "compute_type": "float16"}
    assert d.calls.whisper == ["large-v3"] and any("3 GB download" in p for p in io.prompts) and "RTX 3080" in io.text
    assert r["self-test"].message == "9s on the GPU"


def test_rtx_3080_with_the_cpu_build_stops_and_prints_the_exact_reinstall(monkeypatch):
    d = deps(RTX)                                       # torch stub is the CPU build
    io = ScriptIO(assume_yes=True)
    w, code, r = run(io, d)
    assert code == 2 and "REINSTALL[cu124]" in io.text
    assert r["PyTorch build"].status == FAIL and load_config() == {}                # nothing was configured
    assert d.calls.whisper == []
    # the user may choose to carry on anyway on the CPU
    w, code, r = run(ScriptIO([("Stop here", False)]), deps(RTX))
    assert r["PyTorch build"].status == WARN and code == 0

def test_choosing_a_different_model(monkeypatch):
    io = ScriptIO([("Use the recommended", False), ("Which model", "huge"), ("Which model", "medium")])   # a bad name, then a good one
    d = deps()
    w, code, r = run(io, d)
    assert d.calls.whisper == ["medium"] and load_config()["model"] == "medium" and "isn't one of the options" in io.text

def test_missing_ffmpeg_is_reported_and_rechecked(monkeypatch):
    states = iter([[Check("ffmpeg", doctor.FAIL, "not found", "sudo apt install ffmpeg"), Check("ffplay", doctor.WARN, "not found")],
                   [Check("ffmpeg", doctor.OK, "/x"), Check("ffplay", doctor.OK, "/x")]])
    monkeypatch.setattr(doctor, "check_ffmpeg", lambda os_name: next(states))
    io = ScriptIO()
    w, code, r = run(io, deps())
    assert "Install with:  sudo apt install ffmpeg" in io.text and r["ffmpeg"].status == OK         # fixed on the recheck
    monkeypatch.setattr(doctor, "check_ffmpeg", lambda os_name: [Check("ffmpeg", doctor.FAIL, "not found", "winget install Gyan.FFmpeg"),
                                                                 Check("ffplay", doctor.FAIL, "not found")])
    w, code, r = run(ScriptIO(), deps())
    assert r["ffmpeg"].status == FAIL and "winget install Gyan.FFmpeg" in r["ffmpeg"].message and code == 1


def test_huggingface_login_flow_with_a_token_that_is_never_echoed():
    nologin = [Check("Hugging Face login", doctor.FAIL, "not logged in", "hf auth login")]
    d = deps(hf=[nologin, OK_HF])
    io = ScriptIO([("Hugging Face token", "hf_secret_token")])
    w, code, r = run(io, d)
    assert d.calls.logins == ["hf_secret_token"] and r["Hugging Face"].status == OK
    assert "hf_secret_token" not in io.text            # never printed

def test_huggingface_blank_token_and_offline_are_warnings_not_failures():
    nologin = [Check("Hugging Face login", doctor.FAIL, "not logged in", "hf auth login")]
    w, code, r = run(ScriptIO([("Hugging Face token", "")]), deps(hf=[nologin]))
    assert r["Hugging Face"].status == WARN and "skipped" in r["Hugging Face"].message and code == 0
    offline = [Check("Hugging Face login", doctor.WARN, "couldn't verify the token (OSError); offline?")]
    w, code, r = run(ScriptIO(), deps(hf=[offline]))
    assert r["Hugging Face"].status == WARN and "offline" in r["Hugging Face"].message

def test_gated_models_walk_through_accepting_the_terms():
    gated = [Check("Hugging Face login", doctor.OK, "x"),
             Check("access to pyannote/segmentation-3.0", doctor.FAIL, "terms not accepted yet",
                   "open https://huggingface.co/pyannote/segmentation-3.0 and accept")]
    io = ScriptIO()
    w, code, r = run(io, deps(hf=[gated, OK_HF]))
    assert "open https://huggingface.co/pyannote/segmentation-3.0 and accept" in io.text and r["Hugging Face"].status == OK
    w, code, r = run(ScriptIO(), deps(hf=[gated]))                              # never granted: fails after three tries
    assert r["Hugging Face"].status == FAIL and code == 1


def test_model_download_choices_and_errors():
    d = deps()
    w, code, r = run(ScriptIO(assume_yes=True), d, skip_downloads=True)
    assert r["models"].status == SKIP and d.calls.whisper == []
    d = deps()
    w, code, r = run(ScriptIO([("Download them now", False)]), d)                 # decline when asked
    assert r["models"].status == SKIP and d.calls.whisper == []
    d = deps()
    d.download_whisper = lambda m: (_ for _ in ()).throw(OSError("no network"))
    w, code, r = run(ScriptIO(assume_yes=True), d)
    assert r["models"].status == FAIL and "no network" in r["models"].message and code == 1

def test_existing_settings_are_respected():
    from howl.config import save_config
    save_config({"model": "tiny"})
    w, code, r = run(ScriptIO([("Replace your existing settings", False)]), deps())
    assert load_config() == {"model": "tiny"} and r["settings"].status == SKIP
    save_config({"model": "small", "device": "auto", "compute_type": "int8"})
    w, code, r = run(ScriptIO(assume_yes=True), deps())
    assert r["settings"].message == "already set"

def test_speaker_library_import(tmp_path):
    lib = SpeakerLibrary()
    lib.enroll("Alice", [1.0, 0.0])
    export = tmp_path / "voices.json"
    export.write_text(json.dumps(lib.export_data()))
    lib.remove("Alice")
    w, code, r = run(ScriptIO([("Path to a library", str(export))]), deps())
    assert r["speaker library"].status == OK and SpeakerLibrary().names() == ["Alice"]
    w, code, r = run(ScriptIO([("Path to a library", str(tmp_path / "nope.json"))]), deps())
    assert r["speaker library"].status == WARN

def test_profile_step_validates_and_saves(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "t.md").write_text("# Notes\n")
    io = ScriptIO([("Set up a notes export", True), ("Profile name", "meetings"),
                   ("Notes / vault folder", str(tmp_path / "nowhere")), ("Notes / vault folder", str(vault)),
                   ("Where notes go", "Meetings/{date} - {title}.md"), ("Template file", "t.md"),
                   ("Heading to put", "Notes"), ("Folder for extracted audio", "Audio"), ("Front matter list", "people")])
    w, code, r = run(io, deps())
    assert r["export profile"].status == OK
    p = load_profiles()["meetings"]
    assert (p.root, p.heading, p.template, p.audio_dir, p.people_property) == (vault, "Notes", "t.md", "Audio", "people")
    assert "isn't an existing folder" in io.text and "an exported note would be:" in io.text

def test_profile_step_gives_up_after_three_bad_folders(tmp_path):
    io = ScriptIO([("Set up a notes export", True), ("Notes / vault folder", "/no/1"), ("Notes / vault folder", "/no/2"),
                   ("Notes / vault folder", "/no/3")])
    w, code, r = run(io, deps())
    assert r["export profile"].status == WARN and load_profiles() == {}

def test_selftest_outcomes():
    w, code, r = run(ScriptIO(assume_yes=True), deps(selftest={"ok": False, "log": "Traceback\nboom"}))
    assert r["self-test"].status == FAIL and code == 1
    w, code, r = run(ScriptIO(assume_yes=True), deps(), skip_selftest=True)
    assert r["self-test"].status == SKIP
    d = deps()
    w, code, r = run(ScriptIO([("Run it now", False)]), d)                      # decline the self-test
    assert r["self-test"].status == SKIP and d.calls.selftests == 0

def test_gpu_machine_whose_selftest_did_not_use_the_gpu_is_flagged(monkeypatch):
    fake_torch(monkeypatch, cuda_ok=True)
    bad = {"ok": True, "seconds": 20, "device": "cpu", "compute_type": "int8", "model": "large-v3",
           "fell_back": True, "log": "GPU transcription failed (RuntimeError: Library cublas64_12.dll is not found)"}
    io = ScriptIO(assume_yes=True)
    w, code, r = run(io, deps(RTX, selftest=bad))
    assert r["self-test"].status == WARN and "cublas64_12.dll" in io.text and code == 0


def test_cli_setup_passes_flags(monkeypatch):
    seen = {}
    monkeypatch.setattr(setup_wizard, "main", lambda yes, dl, st: seen.update(yes=yes, dl=dl, st=st) or 0)
    from howl.cli import main
    assert main(["setup", "--yes", "--skip-downloads"]) == 0 and seen == {"yes": True, "dl": True, "st": False}


# ---- which model file the download step fetches --------------------------------------

def _downloads(monkeypatch, model, *, mac, mlx_installed=True):
    import importlib.util
    import platform
    import sys
    import types

    from howl import setup_wizard

    got = []
    monkeypatch.setattr(sys, "platform", "darwin" if mac else "linux")
    monkeypatch.setattr(platform, "machine", lambda: "arm64" if mac else "x86_64")
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda n, *a: (object() if mlx_installed else None) if n == "mlx_whisper" else real(n, *a))
    monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(snapshot_download=lambda repo, **kw: got.append(("hub", repo))))
    monkeypatch.setitem(sys.modules, "faster_whisper.utils", types.SimpleNamespace(download_model=lambda m, **kw: got.append(("fw", m))))
    setup_wizard._download_whisper(model)
    return got


def test_parakeet_downloads_its_own_repo_on_any_machine(monkeypatch):
    assert _downloads(monkeypatch, "parakeet-tdt-0.6b-v3", mac=True) == [("hub", "mlx-community/parakeet-tdt-0.6b-v3")]


def test_whisper_on_an_apple_gpu_downloads_the_mlx_model_not_the_faster_whisper_one(monkeypatch):
    assert _downloads(monkeypatch, "large-v3-turbo", mac=True) == [("hub", "mlx-community/whisper-large-v3-turbo")]


def test_whisper_elsewhere_still_uses_faster_whisper(monkeypatch):
    assert _downloads(monkeypatch, "small", mac=False) == [("fw", "small")]
    assert _downloads(monkeypatch, "small", mac=True, mlx_installed=False) == [("fw", "small")]    # a Mac without the MLX extra
    assert _downloads(monkeypatch, "tiny.en", mac=True) == [("fw", "tiny.en")]                       # no MLX version of it
