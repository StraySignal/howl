#!/usr/bin/env bash
# Howl installer for Linux and macOS. Safe to re-run.
#
#   bash scripts/install.sh                      install from the default git source
#   bash scripts/install.sh --source ~/howl      install from a source folder (or a .tar.gz of one)
#   bash scripts/install.sh --dry-run            show what it would do and change nothing
#
# It installs ffmpeg and uv if they're missing (asking first), picks the right PyTorch build for the
# hardware (NVIDIA GPU -> cu124, Apple Silicon -> cpu + MLX, otherwise cpu), installs Howl with uv, then runs `howl setup`.
set -euo pipefail

SOURCE="${HOWL_SOURCE:-git+ssh://git@github.com/StraySignal/howl}"
TORCH=""          # cpu | cu124 | "" = detect
ASSUME_YES=0
DRY_RUN=0
RUN_SETUP=1
MIN_NVIDIA_DRIVER=525

usage() { sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; }
say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --source) SOURCE="${2:?--source needs a value}"; shift 2 ;;
    --cpu) TORCH=cpu; shift ;;
    --gpu) TORCH=cu124; shift ;;
    -y|--yes) ASSUME_YES=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --no-setup) RUN_SETUP=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1 (try --help)" ;;
  esac
done

confirm() {   # confirm "question" -> 0 if yes. Reads from the terminal even when the script is piped.
  [ "$ASSUME_YES" = 1 ] && return 0
  local ans
  printf '%s [Y/n] ' "$1"
  if [ -r /dev/tty ]; then read -r ans </dev/tty || ans=""; else ans=""; fi
  case "${ans:-y}" in y|Y|yes|YES) return 0 ;; *) return 1 ;; esac
}

run() {       # run a command, or just show it in --dry-run
  if [ "$DRY_RUN" = 1 ]; then say "  [dry run] $*"; else "$@"; fi
}

OS="$(uname -s)"
case "$OS" in Linux|Darwin) ;; *) die "this script is for Linux and macOS; on Windows use scripts/install.ps1" ;; esac
say "Howl installer ($OS)"; [ "$DRY_RUN" = 1 ] && say "(dry run: nothing will be changed)"

# ---- 1. ffmpeg (decoding, audio extraction, playback via ffplay) ------------------------------
if command -v ffmpeg >/dev/null 2>&1 && command -v ffplay >/dev/null 2>&1; then
  say "ffmpeg and ffplay: found"
else
  if [ "$OS" = Darwin ]; then
    command -v brew >/dev/null 2>&1 || die "ffmpeg is missing and Homebrew isn't installed (https://brew.sh); install one of them and re-run"
    INSTALL=(brew install ffmpeg)
  elif command -v apt-get >/dev/null 2>&1; then INSTALL=(sudo apt-get install -y ffmpeg)
  elif command -v dnf >/dev/null 2>&1;     then INSTALL=(sudo dnf install -y ffmpeg)
  elif command -v pacman >/dev/null 2>&1;  then INSTALL=(sudo pacman -S --noconfirm ffmpeg)
  elif command -v zypper >/dev/null 2>&1;  then INSTALL=(sudo zypper install -y ffmpeg)
  else die "ffmpeg is missing and I don't know this system's package manager; install ffmpeg (with ffplay) and re-run"
  fi
  say "ffmpeg/ffplay are missing. This will run: ${INSTALL[*]}"
  confirm "Install ffmpeg?" && run "${INSTALL[@]}" || say "skipping ffmpeg (Howl needs it to read recordings; \`howl doctor\` will remind you)"
fi

# ---- 2. uv (Python + package manager) ----------------------------------------------------------
if command -v uv >/dev/null 2>&1; then
  say "uv: found ($(uv --version 2>/dev/null || echo unknown))"
else
  say "uv (a Python package manager) is missing. This will run Astral's official installer:"
  say "  curl -LsSf https://astral.sh/uv/install.sh | sh"
  confirm "Install uv?" || die "uv is required; install it from https://docs.astral.sh/uv/ and re-run"
  if [ "$DRY_RUN" = 1 ]; then say "  [dry run] (would install uv)"; else
    command -v curl >/dev/null 2>&1 || die "curl is needed to install uv"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
  fi
fi

# ---- 3. which PyTorch build ---------------------------------------------------------------------
if [ -z "$TORCH" ]; then
  TORCH=cpu; WHY="no NVIDIA GPU found"
  if [ "$OS" = Linux ] && command -v nvidia-smi >/dev/null 2>&1; then
    DRIVER="$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -n1 | cut -d. -f1 || true)"
    GPU="$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -n1 || true)"
    if [ -n "${DRIVER:-}" ] && [ "$DRIVER" -ge "$MIN_NVIDIA_DRIVER" ] 2>/dev/null; then
      TORCH=cu124; WHY="found $GPU (driver $DRIVER)"
    elif [ -n "${GPU:-}" ]; then
      WHY="found $GPU, but its driver (${DRIVER:-unknown}) is older than $MIN_NVIDIA_DRIVER; update the driver to use the GPU"
    fi
  elif [ "$OS" = Darwin ]; then
    if [ "$(uname -m)" = arm64 ]; then TORCH="cpu,apple"; WHY="Apple Silicon: the GPU is used through MLX (Whisper) and Metal (speaker detection)"
    else WHY="Intel Mac: no GPU path"; fi
  fi
  say "PyTorch build: $TORCH ($WHY)"
else
  say "PyTorch build: $TORCH (chosen on the command line)"
fi

# ---- 4. install Howl ----------------------------------------------------------------------------
case "$SOURCE" in
  git+*) SPEC="howl[$TORCH] @ $SOURCE" ;;
  http*://*|ssh://*) SPEC="howl[$TORCH] @ git+$SOURCE" ;;
  *.tar.gz|*.tgz)
    [ -f "$SOURCE" ] || die "no such file: $SOURCE"
    DEST="$HOME/.local/share/howl/src"
    say "unpacking $SOURCE into $DEST"
    run mkdir -p "$DEST"; run tar -xzf "$SOURCE" -C "$DEST"
    TOP="$(tar -tzf "$SOURCE" | head -n1 | cut -d/ -f1)"
    SPEC="$DEST/$TOP[$TORCH]" ;;
  *) [ -d "$SOURCE" ] || die "source not found: $SOURCE (a folder, a .tar.gz, or a git+ URL)"
     SPEC="$(cd "$SOURCE" && pwd)[$TORCH]" ;;
esac
say "Installing Howl: uv tool install --force \"$SPEC\""
say "(a first install downloads around 1.5-4 GB of Python packages)"
run uv tool install --force "$SPEC"
# `howl` lives in uv's tool bin dir (~/.local/bin by default). If that isn't on the PATH yet, offer to add it;
# that edits your shell startup file, so it asks first, and it never does this when the bin dir was overridden.
if [ -z "${UV_TOOL_BIN_DIR:-}" ] && ! printf '%s' ":$PATH:" | grep -q ":$HOME/.local/bin:"; then
  say "~/.local/bin isn't on your PATH yet, so a new terminal won't find \`howl\`."
  if confirm "Add it to your shell startup file (runs: uv tool update-shell)?"; then
    run uv tool update-shell || say "couldn't update your shell; add ~/.local/bin to your PATH yourself"
  fi
fi
export PATH="${UV_TOOL_BIN_DIR:-$HOME/.local/bin}:$PATH"

# ---- 5. guided setup ----------------------------------------------------------------------------
if [ "$RUN_SETUP" = 1 ]; then
  say ""; say "Next: the guided setup (hardware check, Hugging Face login, models, notes export)."
  if [ "$ASSUME_YES" = 1 ]; then run howl setup --yes; else run howl setup; fi
else
  say ""; say "Done. Run \`howl setup\` next (and open a new terminal if \`howl\` isn't found)."
fi
