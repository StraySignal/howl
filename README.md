# Howl

Transcribes recordings on your own computer, works out who said what, **learns people's voices** so it can name them next time, and files the result into your notes (built for Obsidian, works with any markdown folder). Free, local, and nothing leaves your machine after the one-time model download.

- **Speaker separation and recognition**: name someone once, and they're recognised in later recordings.
- **A transcription queue**: drop in a folder of recordings and let it run.
- **A viewer and editor** (in the terminal): play any line, fix words, give lines to the right speaker, join sentences into readable blocks, undo anything.
- **Export profiles**: choose the folder, template, heading and look of the note once; export a meeting in a few keystrokes, with the audio extracted and linked.
- **Hardware-aware**: recommends the model for your computer and uses an NVIDIA GPU when there is one.

## Quick start

```bash
# install (Linux / macOS); Windows: scripts\install.ps1
bash scripts/install.sh --source .

howl                       # the main menu: transcribe, review past work, profiles, speakers, settings
howl meeting.mp4           # or straight from the command line
howl tui meeting.json      # review the result: p play, n name a speaker, E export
```

## Documentation

| | |
|---|---|
| [Installation](docs/installation.md) | Linux, Windows and macOS; the setup wizard; moving to a new computer |
| [How it works](docs/how-it-works.md) | What happens to a recording, and what to expect |
| [Getting started](docs/getting-started.md) | Your first transcript, start to finish |
| [Transcribing many files](docs/queue.md) | The queue, folders, batches |
| [Speakers and voices](docs/speakers.md) | Naming, training, merging, moving your library |
| [Editing transcripts](docs/editing.md) | Fix, join, tidy, undo |
| [Export profiles](docs/profiles.md) | Setting up and using the export to your notes |
| [Hardware and models](docs/hardware-and-models.md) | Picking a model, using a GPU |
| [Troubleshooting](docs/troubleshooting.md) | Problems and fixes |
| [Reference](docs/reference.md) | Every command, key, setting and file location |

**Status.** Everything has been run end to end on Linux with a CPU. Apple Silicon (GPU via MLX and Metal) has been run end to end on one M1 Pro Mac. NVIDIA GPU and Windows support is written and unit-tested but **not yet run on those systems**.

**Working on Howl itself?** See [docs/agents/AGENTS.md](docs/agents/AGENTS.md).
