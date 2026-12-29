# Installation

Howl runs entirely on your computer. After the one-time model downloads it needs no internet.

## What you need

- **A computer.** Linux is the tested platform. Windows (including an NVIDIA GPU) is supported by the installer but **has not been run yet**. macOS has been run on an Apple Silicon Mac (M1 Pro), including the GPU path; expect to help iron out small problems the first time.
- **Disk space.** About 1.5 GB for the CPU install, or 3–4 GB with the NVIDIA GPU build, plus the models: Whisper (75 MB to 3 GB depending on the model) and about 100 MB of speaker-separation models.
- **A free Hugging Face account.** The speaker-separation models are "gated": you accept their terms once, with your account. The setup wizard walks you through it.
- **Access to the code.** The repository is private (`StraySignal/howl` on GitHub). Either the new computer can sign in to GitHub, or you carry a source archive across (see below).

## The easy way: the installer, then the wizard

The installer installs what's missing (asking before each step), picks the right build of PyTorch for your hardware, installs Howl, and then starts the guided setup.

**Linux / macOS**

```bash
git clone git@github.com:StraySignal/howl.git ~/Git/howl      # or copy the folder over
bash ~/Git/howl/scripts/install.sh --source ~/Git/howl
```

Without `--source` it installs straight from GitHub over SSH, which needs your SSH key on that machine.

**Windows** (PowerShell)

```powershell
git clone https://github.com/StraySignal/howl.git $HOME\howl   # Git Credential Manager asks you to sign in
powershell -ExecutionPolicy Bypass -File $HOME\howl\scripts\install.ps1 -Source $HOME\howl
```

Useful options:

| Linux / macOS | Windows | What it does |
|---|---|---|
| `--dry-run` | `-DryRun` | Show the plan, change nothing |
| `--cpu` / `--gpu` | `-Torch cpu` / `-Torch gpu` | Force the CPU or NVIDIA build instead of detecting |
| `--yes` | `-Yes` | Don't ask questions |
| `--no-setup` | `-NoSetup` | Install only; run `howl setup` yourself later |
| `--source X` | `-Source X` | Install from a folder, a `.tar.gz`/`.zip` of one, or a `git+https://…` URL |

### Which PyTorch build?

PyTorch (the engine under the speaker models) comes in two builds, and the installer chooses:

- **NVIDIA GPU with driver 525 or newer → the GPU build (`cu124`).** Much faster.
- **Everything else → the small CPU build.** This includes AMD GPUs, Intel graphics and Macs.

If your NVIDIA driver is older than 525 the installer says so and uses the CPU build; update the driver and run the installer again to switch.

> Always install with one of the two builds. Installing without choosing would pull a very large GPU build onto any computer. The installers and the commands below always choose.

### No GitHub access on the new machine?

Make an archive on the machine that has the code, copy it across, and install from it:

```bash
git -C ~/Git/howl archive --format=tar.gz -o howl-src.tar.gz HEAD
bash install.sh --source howl-src.tar.gz       # Windows: -Source .\howl-src.zip or .tar.gz
```

Install from the source folder or from git, never from a pre-built `.whl` file: a wheel doesn't remember which PyTorch build to use, so it would fetch the wrong one.

## The guided setup: `howl setup`

The installer ends by running it. You can run it again any time (it's safe to repeat), and `howl setup --yes` accepts every default without asking.

It walks through, in order:

1. **Your hardware**, and the Whisper model and precision to use on it. For example a laptop CPU gets `small`; an RTX 3080 class GPU gets `large-v3`. If the installed PyTorch doesn't match the hardware, it prints the exact command to reinstall and stops so you can run it.
2. **ffmpeg and ffplay.** ffmpeg reads recordings; ffplay plays audio in the viewer. It tells you the install command for your system if either is missing.
3. **Hugging Face.** If you aren't logged in it explains where to create an account and a token (type **Read**), then asks you to paste the token. The token is typed at a hidden prompt, never shown, and kept only in Hugging Face's own cache on that computer. It then checks you've accepted the terms for the two gated models and tells you which page to open if not:
   - `pyannote/speaker-diarization-3.1`
   - `pyannote/segmentation-3.0`
4. **Model downloads**, so your first real transcription isn't slow.
5. **Saving your defaults** (model, device, precision) to `~/.config/howl/config.toml`.
6. **Importing a speaker library** exported from another computer, if you have one.
7. **A notes export profile**: your vault folder, where notes go, the template, heading and so on, checked against the real folder. (See [Export profiles](profiles.md).)
8. **A self-test**: a short generated sound run through the whole pipeline. It reports how long it took and whether it really used the GPU. If a GPU was available but the run fell back to the CPU, it shows why. The first run on a computer can take a minute or two.

You can run the wizard again from the main menu (**Guided setup**, press **u**): the screen steps aside so the wizard can use your terminal, then returns. If your terminal can't do that, it tells you to run `howl setup` yourself.

At any time, `howl doctor` repeats the checks (hardware, ffmpeg, PyTorch build, Hugging Face access, downloaded models) without changing anything, and prints the fix for each problem.

## Installing by hand

```bash
sudo apt install ffmpeg pipx                       # macOS: brew install ffmpeg; Windows: winget install Gyan.FFmpeg
pipx install uv && pipx ensurepath                 # then open a new terminal
uv tool install --editable "~/Git/howl[cpu]"       # or [cu124] for an NVIDIA GPU
howl setup
```

If `howl` isn't found afterwards, open a new terminal; if it still isn't, run `uv tool update-shell` and open another.

## Moving your trained voices to the new computer

On the old computer:

```bash
howl speakers export voices.json
```

Copy the file across, then on the new one either give its path to `howl setup` when it asks, or run:

```bash
howl speakers import voices.json
```

Importing is safe to repeat; it never creates duplicates. The file contains **voice fingerprints of the people in your library** (numbers, not audio). Treat it as sensitive and don't share it widely.

## Updating

```bash
howl update            # get the newest version
howl update --check    # only say whether there is one
```

Let running transcriptions finish and close Howl first. It keeps the PyTorch build you chose, your settings and your data.

- **Installed from git**: it installs the newest commit.
- **Installed from a source folder**: it pulls that folder first, then installs. It stops without changing anything if the folder has uncommitted changes or commits of its own.
- **On Windows** a running program can't be replaced, so it ends by telling you the one command to run yourself: `uv tool upgrade howl`.
- **An older Howl without `howl update`**: run `uv tool upgrade howl` once (after a `git pull` in the folder, if you installed from one).

**Settings & health check** also says when there's a newer version, if you choose **Check online**.

`howl doctor` prints the exact reinstall command for how your copy was installed.

## Uninstalling

```bash
uv tool uninstall howl
```

That removes the program. Your data stays until you delete it yourself:

| What | Where |
|---|---|
| Settings and export profiles | `~/.config/howl/` |
| Speaker library and note backups | `~/.local/share/howl/` |
| Downloaded models | `~/.cache/huggingface/` and `~/.cache/torch/pyannote/` |
| Your transcripts | next to your recordings (or the output folder you chose) |

On Windows these live under your user folder with the same relative names (for example `C:\Users\you\.config\howl`).
