"""User defaults for how transcription runs, in ~/.config/howl/config.toml.

    model = "large-v3"       # Whisper model
    device = "auto"          # auto | cpu | cuda | mps
    compute_type = "auto"    # auto | int8 | int8_float16 | float16 | float32

"auto" for the device uses the GPU (NVIDIA CUDA, or the Apple GPU via MLX/Metal) when this install can see one, else the CPU; "auto" for the compute type
picks float16 on a GPU and int8 on the CPU. Command-line flags override the file.
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

import tomlkit

DEVICES = ("auto", "cpu", "cuda", "mps")
COMPUTE_TYPES = ("auto", "int8", "int8_float16", "float16", "float32")
DEFAULTS = {"model": "small", "device": "auto", "compute_type": "auto"}


class ConfigError(ValueError):
    pass


def config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "howl" / "config.toml"


def _validate(values: dict) -> dict:
    unknown = sorted(set(values) - set(DEFAULTS))
    if unknown:
        raise ConfigError(f"unknown setting(s): {', '.join(unknown)} (known: {', '.join(DEFAULTS)})")
    if "device" in values and values["device"] not in DEVICES:
        raise ConfigError(f"device must be one of {', '.join(DEVICES)} (got {values['device']!r})")
    if "compute_type" in values and values["compute_type"] not in COMPUTE_TYPES:
        raise ConfigError(f"compute_type must be one of {', '.join(COMPUTE_TYPES)} (got {values['compute_type']!r})")
    if "model" in values and (not isinstance(values["model"], str) or not values["model"].strip()):
        raise ConfigError("model can't be empty")
    return values


def load_config(path: Path | None = None) -> dict:
    """What's written in the file (no defaults filled in). Missing file = empty."""
    path = path or config_path()
    if not path.exists():
        return {}
    try:
        return _validate(tomllib.loads(path.read_text()))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: not valid TOML: {e}") from None


def effective(path: Path | None = None) -> dict:
    """The settings in force: defaults overlaid with the file."""
    return {**DEFAULTS, **load_config(path)}


def save_config(values: dict, path: Path | None = None) -> Path:
    """Update the file with `values`, keeping any comments already in it."""
    path = path or config_path()
    _validate(values)
    try:
        doc = tomlkit.parse(path.read_text()) if path.exists() else tomlkit.document()
    except tomlkit.exceptions.ParseError as e:
        raise ConfigError(f"{path} isn't valid TOML ({e}); fix or delete it, then save again") from None
    for k, v in values.items():
        doc[k] = v
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(tomlkit.dumps(doc))
    return path
