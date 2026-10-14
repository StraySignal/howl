"""howl doctor checks, the settings file, and the GPU-to-CPU fallback in the pipeline."""
import sys
import types

import pytest

from howl import models, pipeline
from howl.cli import main
from howl.config import ConfigError, config_path, effective, load_config, save_config
from howl.doctor import FAIL, INFO, OK, WARN, install_source, reinstall_command, check_config, check_ffmpeg, check_huggingface, check_torch, install_hint, \
    render, run_checks, whisper_repo
from howl.hardware import Gpu, Hardware, Recommendation, recommend


def rec(device="cpu", model="small"):
    return Recommendation(device, "int8" if device == "cpu" else "float16", model, "cu124" if device == "cuda" else "cpu",
                          backend_extra="apple" if device == "mps" else "")


def fake_torch(monkeypatch, version="2.5.1+cpu", cuda_ok=False, cuda_version=None, name="GPU", mps_ok=False):
    mod = types.SimpleNamespace(__version__=version, __file__="/x/torch/__init__.py", version=types.SimpleNamespace(cuda=cuda_version),
                                cuda=types.SimpleNamespace(is_available=lambda: cuda_ok, get_device_name=lambda i: name,
                                                           empty_cache=lambda: None),
                                backends=types.SimpleNamespace(mps=types.SimpleNamespace(is_available=lambda: mps_ok)),
                                mps=types.SimpleNamespace(empty_cache=lambda: None))
    monkeypatch.setitem(sys.modules, "torch", mod)
    return mod


# ---- doctor ---------------------------------------------------------------------------

def test_install_hints_per_os():
    assert install_hint("ffmpeg", "linux") == "sudo apt install ffmpeg"
    assert install_hint("ffmpeg", "windows") == "winget install Gyan.FFmpeg" and install_hint("ffmpeg", "macos") == "brew install ffmpeg"
    assert whisper_repo("small") == "Systran/faster-whisper-small" and whisper_repo("distil-large-v3").endswith("distil-whisper-large-v3")


def test_ffmpeg_missing_is_a_failure_and_ffplay_only_a_warning(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    a, b = check_ffmpeg("windows")
    assert (a.status, a.fix) == (FAIL, "winget install Gyan.FFmpeg") and b.status == WARN
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    assert [c.status for c in check_ffmpeg("linux")] == [OK, OK]


def test_torch_check_flags_a_cpu_build_on_a_gpu_machine(monkeypatch):
    fake_torch(monkeypatch)
    (c,) = check_torch(rec("cuda"))
    assert c.status == WARN and "can't use the GPU" in c.detail and "[cu124]" in c.fix and c.fix.startswith("uv tool install --force")
    (c,) = check_torch(rec("cpu"))
    assert c.status == OK and "CPU-only build" in c.detail
    fake_torch(monkeypatch, "2.5.1+cu124", True, "12.4", "NVIDIA GeForce RTX 3080")
    (c,) = check_torch(rec("cuda"))
    assert c.status == OK and "RTX 3080" in c.detail and "CUDA 12.4" in c.detail


def test_config_check_reports_broken_file_and_recommendation_difference():
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text("model = [oops")
    assert check_config(rec())[0].status == FAIL
    config_path().write_text('model = "tiny"\n')
    notes = check_config(rec(model="large-v3"))
    assert any("recommended here: model=large-v3" in c.detail and c.fix == "howl config set model large-v3" for c in notes)


class FakeApi:
    def __init__(self, whoami=None, auth=None):
        self._who, self._auth = whoami or {"name": "alex"}, auth or {}

    def whoami(self):
        if isinstance(self._who, Exception):
            raise self._who
        return self._who

    def auth_check(self, repo):
        if isinstance(self._auth.get(repo), Exception):
            raise self._auth[repo]


def test_huggingface_checks(monkeypatch):
    from huggingface_hub.errors import GatedRepoError
    monkeypatch.setattr("huggingface_hub.get_token", lambda: "hf_x")
    gated = {"pyannote/segmentation-3.0": GatedRepoError("gated")}
    out = check_huggingface(FakeApi(auth=gated), cached=lambda repo, name: True)
    status = {c.name: c for c in out}
    assert status["Hugging Face login"].status == OK
    assert status["access to pyannote/speaker-diarization-3.1"].status == OK
    seg = status["access to pyannote/segmentation-3.0"]
    assert seg.status == FAIL and seg.fix == "open https://huggingface.co/pyannote/segmentation-3.0 and accept"
    assert status["diarization models downloaded"].status == OK
    assert check_huggingface(FakeApi(), cached=lambda r, n: False)[-1].status == INFO            # not downloaded yet: informational
    offline = check_huggingface(FakeApi(whoami=OSError("no network")))
    assert [c.status for c in offline] == [WARN]
    monkeypatch.setattr("huggingface_hub.get_token", lambda: None)
    (c,) = check_huggingface(FakeApi())
    assert (c.status, c.fix) == (FAIL, "hf auth login")


def test_render_and_exit_code(monkeypatch, capsys):
    hw = Hardware("windows", "amd64", "Ryzen", 16, 32.0, [Gpu("NVIDIA GeForce RTX 3080", "nvidia", 10.0, "551.86", 8.6)])
    fake_torch(monkeypatch)                                                    # CPU build on a GPU machine
    monkeypatch.setattr("shutil.which", lambda name: None if name == "ffmpeg" else "/x/ffplay")
    hw2, r, checks = run_checks(hw, offline=True)
    text = render(hw2, r, checks)
    assert "device=cuda, model=large-v3, compute_type=float16, torch build=cu124" in text
    assert "[FAIL] ffmpeg" in text and "fix: winget install Gyan.FFmpeg" in text and "can't use the GPU" in text
    assert "thing(s) to fix" in text
    monkeypatch.setattr("howl.doctor.detect", lambda: hw)
    assert main(["doctor", "--offline"]) == 1                                  # a FAIL means a non-zero exit code
    assert "RTX 3080" in capsys.readouterr().out


# ---- config ---------------------------------------------------------------------------

def test_config_defaults_validation_and_comment_preserving_save(tmp_path):
    p = tmp_path / "c.toml"
    assert effective(p) == {"model": "small", "device": "auto", "compute_type": "auto"}
    p.write_text('# my settings\nmodel = "medium"   # tried small, too noisy\n')
    save_config({"device": "cuda"}, p)
    assert "# my settings" in p.read_text() and "# tried small" in p.read_text()
    assert effective(p) == {"model": "medium", "device": "cuda", "compute_type": "auto"}
    for bad, msg in (({"device": "gpu"}, "device must be"), ({"compute_type": "fp8"}, "compute_type must be"),
                     ({"colour": "red"}, "unknown setting"), ({"model": " "}, "can't be empty")):
        with pytest.raises(ConfigError, match=msg):
            save_config(bad, p)
    p.write_text("model = [")
    with pytest.raises(ConfigError, match="not valid TOML"):
        load_config(p)
    with pytest.raises(ConfigError, match="isn't valid TOML"):          # saving into a broken file explains it instead of crashing
        save_config({"model": "tiny"}, p)
    assert p.read_text() == "model = ["


def test_cli_config_show_and_set(capsys):
    assert main(["config"]) == 0 and "device = auto   (default)" in capsys.readouterr().out
    assert main(["config", "set", "model", "large-v3"]) == 0
    assert main(["config", "show"]) == 0 and "model = large-v3\n" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="device must be"):
        main(["config", "set", "device", "tpu"])
    with pytest.raises(SystemExit, match="usage"):
        main(["config", "set", "model"])


# ---- pipeline device handling ---------------------------------------------------------

def test_resolve_device(monkeypatch):
    assert pipeline.resolve_device("cpu") == "cpu"
    fake_torch(monkeypatch, cuda_ok=False)
    assert pipeline.resolve_device("auto") == "cpu"
    with pytest.raises(SystemExit, match="can't see a GPU"):
        pipeline.resolve_device("cuda")
    fake_torch(monkeypatch, cuda_ok=True)
    assert pipeline.resolve_device("auto") == "cuda" and pipeline.resolve_device("cuda") == "cuda"


def test_resolve_device_apple_gpu(monkeypatch):
    fake_torch(monkeypatch, mps_ok=True)
    assert pipeline.resolve_device("auto") == "mps" and pipeline.resolve_device("mps") == "mps"
    assert pipeline.resolve_device("cpu") == "cpu"
    fake_torch(monkeypatch, mps_ok=False)
    assert pipeline.resolve_device("auto") == "cpu"
    with pytest.raises(SystemExit, match="Apple GPU"):
        pipeline.resolve_device("mps")
    fake_torch(monkeypatch, cuda_ok=True, mps_ok=True)
    assert pipeline.resolve_device("auto") == "cuda"          # an NVIDIA GPU still wins when both are visible


def test_mlx_model_names():
    assert models.mlx_repo("large-v3-turbo") == "mlx-community/whisper-large-v3-turbo"
    assert models.mlx_repo("small") == "mlx-community/whisper-small-mlx"
    assert models.mlx_repo("someone/their-model") == "someone/their-model" and models.mlx_repo("tiny.en") is None


def test_apple_gpu_transcription_uses_mlx_and_falls_back_to_the_cpu(monkeypatch, tmp_path):
    fake_torch(monkeypatch, mps_ok=True)
    seen, said = [], []
    monkeypatch.setattr(pipeline, "_mlx_once", lambda *a: seen.append("mlx") or (["w"], "en"))
    monkeypatch.setattr(pipeline, "_whisper_once", lambda *a: seen.append(a[-2:]) or (["cpu word"], "en"))
    assert pipeline.transcribe_words(tmp_path / "a.wav", "small", None, said.append, "mps", "float16") == (["w"], "en")
    assert seen == ["mlx"]
    monkeypatch.setattr(pipeline, "_mlx_once", lambda *a: (_ for _ in ()).throw(ImportError("No module named 'mlx_whisper'")))
    out = pipeline.transcribe_words(tmp_path / "a.wav", "small", None, said.append, "mps", "float16")
    assert out == (["cpu word"], "en") and seen[-1] == ("cpu", "int8")
    assert any("GPU transcription failed" in m and "mlx_whisper" in m and "retrying on the CPU" in m for m in said)


def test_default_compute_type():
    d = pipeline.default_compute_type
    assert (d("cuda"), d("cpu"), d("mps")) == ("float16", "int8", "float16")
    assert d("cpu", "float16") == "int8" and d("cpu", "int8_float16") == "int8"    # the CPU can't do fp16
    assert d("cuda", "int8_float16") == "int8_float16" and d("cpu", "float32") == "float32"


def test_gpu_failure_retries_on_the_cpu_and_says_so(monkeypatch, tmp_path):
    fake_torch(monkeypatch)
    calls, said = [], []

    def once(wav, model, language, progress, device, compute):
        calls.append((device, compute))
        if device == "cuda":
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
        return ["word"], "en"

    monkeypatch.setattr(pipeline, "_whisper_once", once)
    out = pipeline.transcribe_words(tmp_path / "a.wav", "large-v3", None, said.append, "cuda", "float16")
    assert out == (["word"], "en") and calls == [("cuda", "float16"), ("cpu", "int8")]
    assert any("GPU transcription failed" in m and "cublas64_12" in m and "retrying on the CPU" in m for m in said)


def test_cpu_failures_are_not_swallowed_and_gpu_success_is_not_retried(monkeypatch, tmp_path):
    fake_torch(monkeypatch)
    monkeypatch.setattr(pipeline, "_whisper_once", lambda *a: (_ for _ in ()).throw(RuntimeError("real problem")))
    with pytest.raises(RuntimeError, match="real problem"):
        pipeline.transcribe_words(tmp_path / "a.wav", "small", None, lambda m: None, "cpu", "int8")
    calls = []
    monkeypatch.setattr(pipeline, "_whisper_once", lambda *a: calls.append(a[-2:]) or ([], "en"))
    pipeline.transcribe_words(tmp_path / "a.wav", "small", None, lambda m: None, "cuda", "float16")
    assert calls == [("cuda", "float16")]


def fake_dist(monkeypatch, direct_url):
    from importlib import metadata
    monkeypatch.setattr(metadata, "distribution", lambda name: types.SimpleNamespace(read_text=lambda f: direct_url))


def test_install_source_and_reinstall_commands(monkeypatch):
    fake_dist(monkeypatch, '{"url":"file:///home/alex/Git/howl","dir_info":{"editable":true}}')
    assert install_source() == ("editable", "/home/alex/Git/howl")
    assert reinstall_command("cu124") == 'uv tool install --force --editable "/home/alex/Git/howl[cu124]"'
    fake_dist(monkeypatch, '{"url":"file:///opt/howl-src","dir_info":{}}')
    assert reinstall_command("cpu") == 'uv tool install --force "/opt/howl-src[cpu]"'
    fake_dist(monkeypatch, '{"url":"ssh://git@github.com/StraySignal/howl.git","vcs_info":{"vcs":"git"}}')
    assert reinstall_command("cu124") == 'uv tool install --force "howl[cu124] @ git+ssh://git@github.com/StraySignal/howl.git"'
    fake_dist(monkeypatch, "null")
    assert install_source() is None and "[cpu]" in reinstall_command("cpu")
    fake_dist(monkeypatch, "{not json")
    assert install_source() is None


def test_windows_file_url_becomes_a_windows_path(monkeypatch):
    fake_dist(monkeypatch, '{"url":"file:///C:/Users/alex/howl","dir_info":{"editable":true}}')
    kind, path = install_source()
    assert kind == "editable" and path.replace("\\", "/").lstrip("/").endswith("Users/alex/howl")


def test_gpu_build_without_a_gpu_is_informational_with_a_cpu_reinstall(monkeypatch):
    fake_dist(monkeypatch, "null")
    fake_torch(monkeypatch, "2.5.1+cu124", cuda_ok=False, cuda_version="12.4")
    (c,) = check_torch(rec("cpu"))
    assert c.status == INFO and "about 2 GB smaller" in c.detail and "[cpu]" in c.fix


# ---- Apple GPU checks -----------------------------------------------------------------

def test_check_torch_on_apple_silicon(monkeypatch):
    fake_torch(monkeypatch, mps_ok=True)
    (c,) = check_torch(rec("mps"))
    assert c.status == OK and "Apple GPU usable" in c.detail
    (c,) = check_torch(rec("cpu"))
    assert c.status == INFO and "recommendation is the CPU" in c.detail
    fake_torch(monkeypatch, mps_ok=False)
    (c,) = check_torch(rec("mps"))
    assert c.status == WARN and "can't use the Apple GPU" in c.detail


def test_check_mlx(monkeypatch):
    import importlib.util
    from howl.doctor import check_mlx
    assert check_mlx(rec("cpu")) == [] and check_mlx(rec("cuda")) == []
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    (c,) = check_mlx(rec("mps"))
    assert c.status == OK and "Apple GPU" in c.detail
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    (c,) = check_mlx(rec("mps"))
    assert c.status == WARN and "[cpu,apple]" in c.fix
