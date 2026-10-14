"""Which model files each Whisper-style model name means on each backend. No imports of the ML stack."""
from __future__ import annotations

# Whisper model name -> the MLX conversion on Hugging Face (a name with a "/" is used as given)
MLX_REPOS = {
    "tiny": "mlx-community/whisper-tiny-mlx",
    "base": "mlx-community/whisper-base-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "turbo": "mlx-community/whisper-large-v3-turbo",
    "distil-large-v3": "mlx-community/distil-whisper-large-v3",
}

# NVIDIA Parakeet (not Whisper): a transducer that is very fast and rarely invents text over silence.
# Runs on the Apple GPU through MLX only, for now; 25 European languages.
PARAKEET_REPOS = {
    "parakeet": "mlx-community/parakeet-tdt-0.6b-v3",
    "parakeet-tdt-0.6b-v3": "mlx-community/parakeet-tdt-0.6b-v3",
}

WHISPER_FALLBACK = "small"   # the Whisper model used on the CPU when a GPU-only model fails


def mlx_repo(model_name: str) -> str | None:
    """The MLX model for a Whisper model name, or None if there isn't one (the CPU path handles it)."""
    return model_name if "/" in model_name else MLX_REPOS.get(model_name)


def is_parakeet(model_name: str) -> bool:
    return model_name in PARAKEET_REPOS or "parakeet" in model_name.lower()


def parakeet_repo(model_name: str) -> str:
    return model_name if "/" in model_name else PARAKEET_REPOS.get(model_name, PARAKEET_REPOS["parakeet"])


def faster_whisper_repo(model: str) -> str:
    return {"distil-large-v3": "Systran/faster-distil-whisper-large-v3"}.get(model, f"Systran/faster-whisper-{model}")


def model_repo(model: str, device: str = "cpu") -> str:
    """The Hugging Face repo that holds this model for the device it will run on (used to check the download)."""
    if is_parakeet(model):
        return parakeet_repo(model)
    if device == "mps":
        return mlx_repo(model) or faster_whisper_repo(model)
    return faster_whisper_repo(model)
