"""`howl doctor`: what hardware this is, what Howl would recommend, and whether this install matches it.

Every check returns a Check with an optional fix command. Read-only: nothing is changed or downloaded.
"""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

from .config import ConfigError, effective
from .models import model_repo
from .hardware import Hardware, Recommendation, describe, detect, recommend

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"
PYANNOTE_REPOS = ("pyannote/speaker-diarization-3.1", "pyannote/segmentation-3.0")
# (repo, file) pairs that must be present for diarization to work offline; pyannote keeps its own cache folder
PYANNOTE_FILES = (("pyannote/speaker-diarization-3.1", "config.yaml"), ("pyannote/segmentation-3.0", "pytorch_model.bin"),
                  ("pyannote/wespeaker-voxceleb-resnet34-LM", "pytorch_model.bin"))


def pyannote_cache() -> Path:
    return Path(os.environ.get("PYANNOTE_CACHE", Path.home() / ".cache" / "torch" / "pyannote"))


@dataclass
class Check:
    name: str
    status: str
    detail: str
    fix: str | None = None


def install_hint(tool: str, os_name: str) -> str:
    return {
        "linux": f"sudo apt install {tool}",
        "macos": f"brew install {tool}",
        "windows": "winget install Gyan.FFmpeg" if tool == "ffmpeg" else f"winget install {tool}",
    }.get(os_name, f"install {tool}")


def install_source() -> tuple[str, str] | None:
    """How this copy of Howl was installed: ("editable", path), ("path", path) or ("vcs", url); None if unknown."""
    try:
        info = json.loads(metadata.distribution("howl").read_text("direct_url.json") or "null")
    except (metadata.PackageNotFoundError, ValueError):
        return None
    if not info or "url" not in info:
        return None
    if "vcs_info" in info:
        return "vcs", info["url"]
    path = url2pathname(urlparse(info["url"]).path)
    return ("editable" if (info.get("dir_info") or {}).get("editable") else "path"), path


def reinstall_command(extra: str) -> str:
    """The command that reinstalls Howl from wherever it came from, with the given extras (cpu | cu124, plus apple on a Mac)."""
    src = install_source()
    if src is None:
        return f'uv tool install --force "howl[{extra}]"   (from the same place you installed it)'
    kind, where = src
    if kind == "editable":
        return f'uv tool install --force --editable "{where}[{extra}]"'
    if kind == "path":
        return f'uv tool install --force "{where}[{extra}]"'
    return f'uv tool install --force "howl[{extra}] @ git+{where}"'


def whisper_repo(model: str, device: str = "cpu") -> str:
    return model_repo(model, device)


def check_ffmpeg(os_name: str) -> list[Check]:
    out = []
    for tool, needed in (("ffmpeg", "decoding recordings and extracting audio"), ("ffplay", "playing audio in the viewer")):
        path = shutil.which(tool)
        if path:
            out.append(Check(tool, OK, path))
        else:
            out.append(Check(tool, FAIL if tool == "ffmpeg" else WARN, f"not found (needed for {needed})",
                             install_hint("ffmpeg", os_name)))
    return out


def check_torch(rec: Recommendation) -> list[Check]:
    try:
        import torch
    except ImportError:
        return [Check("PyTorch", FAIL, "not installed", "reinstall Howl (see README)")]
    version = torch.__version__
    if torch.cuda.is_available():
        name = torch.cuda.get_device_name(0)
        out = [Check("PyTorch", OK, f"{version}, GPU usable: {name} (CUDA {torch.version.cuda})")]
        if rec.device == "cpu":
            out[0].status, out[0].detail = INFO, out[0].detail + " (recommendation is the CPU, but the GPU works)"
        return out
    mps = getattr(getattr(torch, "backends", None), "mps", None)
    if mps is not None and mps.is_available():
        out = [Check("PyTorch", OK, f"{version}, Apple GPU usable (Metal / mps)")]
        if rec.device == "cpu":
            out[0].status, out[0].detail = INFO, out[0].detail + " (recommendation is the CPU, but the GPU works)"
        return out
    built_for = "a GPU-capable build" if torch.version.cuda else "the CPU-only build"
    if rec.device == "mps":
        return [Check("PyTorch", WARN, f"{version} can't use the Apple GPU, but this machine has one",
                      "needs a Mac with Apple Silicon and macOS 12.3+; reinstall Howl if this one just moved from an Intel Mac")]
    if rec.device == "cuda":
        return [Check("PyTorch", WARN, f"{version} ({built_for}) can't use the GPU, but this machine has one",
                      reinstall_command(rec.torch_extra))]
    if torch.version.cuda:  # a GPU build with nothing to use it on: works, but wastes a couple of GB
        return [Check("PyTorch", INFO, f"{version} (GPU build) installed, but no usable GPU was found; works, but the CPU "
                      f"build is about 2 GB smaller", reinstall_command("cpu"))]
    return [Check("PyTorch", OK, f"{version} ({built_for}); running on the CPU")]


def check_mlx(rec: Recommendation) -> list[Check]:
    """Whisper runs on the Apple GPU through MLX; without mlx-whisper it falls back to the (much slower) CPU."""
    if rec.device != "mps":
        return []
    import importlib.util
    if importlib.util.find_spec("mlx_whisper") is not None:
        return [Check("MLX Whisper", OK, "installed (transcription runs on the Apple GPU)")]
    return [Check("MLX Whisper", WARN, "not installed, so transcription would run on the CPU",
                  reinstall_command(f"{rec.torch_extra},{rec.backend_extra}"))]


def check_config(rec: Recommendation) -> list[Check]:
    try:
        cfg = effective()
    except ConfigError as e:
        return [Check("settings", FAIL, str(e), "fix or delete ~/.config/howl/config.toml")]
    out = [Check("settings", INFO, f"model={cfg['model']}, device={cfg['device']}, compute_type={cfg['compute_type']}")]
    if cfg["model"] != rec.model or cfg["device"] not in ("auto", rec.device):
        out.append(Check("settings vs recommendation", INFO,
                         f"recommended here: model={rec.model}, device={rec.device}, compute_type={rec.compute_type}",
                         f"howl config set model {rec.model}"))
    return out


def check_version() -> list[Check]:
    """Is there a newer Howl where this one came from? Only looks; `howl update` does the updating."""
    from .update import UpdateError, is_uv_tool, status
    if not is_uv_tool():                    # a development checkout
        return []
    try:
        st = status()
    except UpdateError as e:
        return [Check("Howl version", INFO, f"couldn't check for a newer one: {e}")]
    if st.current:
        return [Check("Howl version", OK, f"up to date ({st.have[:7]})")]
    return [Check("Howl version", WARN, f"a newer one is available ({st.newest[:7]}, this is {st.have[:7]})", "howl update")]


def check_huggingface(api=None, cached=None) -> list[Check]:
    """Login, access to the gated pyannote models, and whether the models are already downloaded.

    `api` and `cached` are injectable for tests (an HfApi-like object, and a repo -> bool function).
    """
    try:
        from huggingface_hub import HfApi, get_token, try_to_load_from_cache
        from huggingface_hub.errors import GatedRepoError, HfHubHTTPError, RepositoryNotFoundError
    except ImportError:
        return [Check("Hugging Face", FAIL, "huggingface_hub isn't installed", "reinstall Howl")]
    api = api or HfApi()
    cached = cached or (lambda repo, name: isinstance(try_to_load_from_cache(repo, name, cache_dir=pyannote_cache()), str))
    if not get_token():
        return [Check("Hugging Face login", FAIL, "not logged in (the diarization models are gated)", "hf auth login")]
    try:
        user = api.whoami()["name"]
        out = [Check("Hugging Face login", OK, f"logged in as {user}")]
    except Exception as e:  # noqa: BLE001  (offline, expired token, ...)
        return [Check("Hugging Face login", WARN, f"couldn't verify the token ({type(e).__name__}); offline?", "hf auth login")]
    for repo in PYANNOTE_REPOS:
        try:
            api.auth_check(repo)
            out.append(Check(f"access to {repo}", OK, "terms accepted"))
        except GatedRepoError:
            out.append(Check(f"access to {repo}", FAIL, "terms not accepted yet", f"open https://huggingface.co/{repo} and accept"))
        except (RepositoryNotFoundError, HfHubHTTPError):
            out.append(Check(f"access to {repo}", FAIL, "this token can't see the repo (needs read access)",
                             f"open https://huggingface.co/{repo}, accept the terms, and use a token with Read access"))
        except Exception as e:  # noqa: BLE001
            out.append(Check(f"access to {repo}", WARN, f"couldn't check ({type(e).__name__})"))
    have = all(cached(repo, name) for repo, name in PYANNOTE_FILES)
    out.append(Check("diarization models downloaded", OK if have else INFO,
                     "yes" if have else "not yet (a small download on first use)"))
    return out


def check_whisper_cached(model: str, cached=None, device: str = "cpu") -> Check:
    from huggingface_hub import try_to_load_from_cache
    repo = whisper_repo(model, device)
    cached = cached or (lambda r: isinstance(try_to_load_from_cache(r, "config.json"), str))
    label = "Speech model" if "parakeet" in model else "Whisper model"
    return Check(f"{label} '{model}'", OK if cached(repo) else INFO,
                 "downloaded" if cached(repo) else "not downloaded yet (fetched on first use)")


def run_checks(hw: Hardware | None = None, offline: bool = False) -> tuple[Hardware, Recommendation, list[Check]]:
    hw = hw or detect()
    rec = recommend(hw)
    checks = check_ffmpeg(hw.os) + check_torch(rec) + check_mlx(rec) + check_config(rec)
    if not offline:
        checks += check_version() + check_huggingface()
    try:
        cfg_model = effective()["model"]
        checks.append(check_whisper_cached(rec.model if cfg_model == "small" else cfg_model, device=rec.device))
    except (ConfigError, ImportError):
        pass
    return hw, rec, checks


SYMBOL = {OK: "[ok]  ", WARN: "[!]   ", FAIL: "[FAIL]", INFO: "[i]   "}


def render(hw: Hardware, rec: Recommendation, checks: list[Check]) -> str:
    lines = ["This machine", *[f"  {l}" for l in describe(hw)], "", "Recommended"]
    lines.append(f"  device={rec.device}, model={rec.model}, compute_type={rec.compute_type}, torch build={rec.torch_extra}"
                 + (f", backend={rec.backend_extra}" if rec.backend_extra else ""))
    lines += [f"  - {n}" for n in rec.notes] + [f"  Expect: {rec.expect}", "", "This install"]
    for c in checks:
        lines.append(f"  {SYMBOL[c.status]} {c.name}: {c.detail}")
        if c.fix and c.status != OK:
            lines.append(f"           fix: {c.fix}")
    problems = [c for c in checks if c.status in (FAIL, WARN)]
    lines += ["", "Everything looks good." if not problems else f"{len(problems)} thing(s) to fix (see 'fix:' lines above)."]
    return "\n".join(lines)


def main(offline: bool = False) -> int:
    hw, rec, checks = run_checks(offline=offline)
    print(render(hw, rec, checks))
    return 1 if any(c.status == FAIL for c in checks) else 0
