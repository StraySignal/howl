# Hardware and models

Howl looks at your computer and recommends how to run. You can accept that or change it.

## From the main menu: Settings & health check

Choose **Settings & health check** (press **c**). It shows the model, where to run, and the precision as three dropdowns, the recommendation for this computer, and the live output of `howl doctor` underneath.

| Control | What it does |
|---|---|
| **Use recommended** | Fills the dropdowns with what Howl recommends for this computer (it doesn't save yet) |
| **Save** (or **Ctrl+S**) | Writes your choices to `~/.config/howl/config.toml`; new transcriptions use them |
| **Re-check** (or **r**) | Runs the health check again |
| **Check online** (or **o**) | Also checks your Hugging Face login and model access (needs the internet) |

If the settings file has a syntax error, the screen says so and leaves the file alone rather than overwriting it.

## Ask Howl: `howl doctor`

```bash
howl doctor
```

It prints what it found (processor, memory, graphics card), what it recommends, and a checklist for this installation: ffmpeg, whether PyTorch can see your GPU, your Hugging Face login and access to the gated models, and which models are already downloaded. Every problem comes with the command to fix it. It changes nothing, so run it whenever something seems off. (`howl doctor --offline` skips the checks that need the internet.)

## How the recommendation is made

Howl reads the facts from your machine and applies simple rules:

**NVIDIA graphics card** (it asks `nvidia-smi` for the card's name, memory, driver and generation):

| Card memory | Recommended |
|---|---|
| 8 GB or more | `large-v3`, full speed (`float16`) |
| 5–8 GB | `large-v3`, compact (`int8_float16`) |
| 3–5 GB | `medium` |
| less than 3 GB, or unreadable | `small` |

Older cards (before the "Volta" generation) use plain `int8` instead of `float16`. Cards too old for current PyTorch, or a **driver older than version 525**, are not used; Howl says why and runs on the CPU. For example an RTX 3080 (10 GB) is recommended `large-v3` on the GPU.

**No usable NVIDIA card** (AMD, Intel, no graphics card, or a Mac): the CPU is used, and the model depends on cores and memory:

| Processor | Recommended |
|---|---|
| 6+ cores and 8+ GB memory | `small` |
| 4+ cores and 6+ GB memory | `base` |
| less | `tiny` |

These thresholds are sensible starting points, not benchmark results. If you have the patience for a bigger model than recommended, use it.

### Apple Silicon (M1/M2/…)

Howl recognises an Apple chip and uses its CPU cores. It does not use the Mac's GPU: the transcription engine (faster-whisper) has no Apple GPU support. Macs have not been tested yet, so speeds are unknown.

### AMD and Intel graphics

Detected and reported, but not used for the same reason: the GPU build of PyTorch that Howl installs is NVIDIA-only.

## Choosing a Whisper model

| Model | Download | Notes |
|---|---|---|
| `tiny` | 75 MB | Fastest, roughest. For very weak computers or quick looks |
| `base` | 145 MB | Fast, rough |
| `small` | 465 MB | A good default on a laptop CPU |
| `medium` | 1.5 GB | More accurate; noticeably slower on a CPU |
| `distil-large-v3` | 1.5 GB | Close to `large-v3` accuracy and faster. **English only** |
| `large-v3` | 3 GB | Most accurate, any language. Best with a GPU |

Bigger models cope better with accents, jargon and poor audio. They don't change *who* is speaking: speaker separation is the same whichever you pick.

Models are downloaded the first time they're used (or during `howl setup`), then kept.

## Settings: `howl config`

```bash
howl config show                    # the settings in force
howl config set model medium        # change the default model
howl config set device cpu          # auto (default) | cpu | cuda
howl config set compute_type int8   # auto (default) | int8 | int8_float16 | float16 | float32
```

They live in `~/.config/howl/config.toml`. A command-line option overrides them for one run:

```bash
howl meeting.mp4 --model large-v3 --device cuda --compute-type float16
```

- **`device = auto`** uses the GPU when this installation of PyTorch can see one, and the CPU otherwise.
- **Precision (`compute_type`)** trades speed and memory for exactness. `auto` picks `float16` on a GPU and `int8` on a CPU. A CPU can't use `float16`, so it quietly uses `int8` instead.

## If the GPU path fails

If the GPU fails for any reason (a missing CUDA library, not enough graphics memory), Howl doesn't give up: it prints what went wrong (`GPU transcription failed (…); retrying on the CPU`) and redoes the transcription on the CPU. The result records which device it actually used. Run `howl doctor` to see why the GPU wasn't usable. For a graphics-memory error, a smaller model or `--compute-type int8_float16` usually helps.

## The PyTorch build must match

The GPU needs the **GPU build** of PyTorch (`cu124`), and a CPU-only machine is better off with the small **CPU build**. The installer picks correctly. If you move to a different computer or add a GPU later, `howl doctor` tells you if the installed build doesn't match, and prints the exact command to reinstall the right one. See [Installation](installation.md).

## Speed, honestly

- **CPU:** about real time with `small` (an 18-minute recording took about 21 minutes in testing on a 12-thread laptop). The speaker-separation step is most of that.
- **NVIDIA GPU:** expected to be several times faster than real time, but this hasn't been measured on real hardware yet.
- **First run after installing** is slower while everything loads for the first time; a short test file can take a minute or two instead of seconds.
