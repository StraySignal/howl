# howl

Local audio/video transcription with speaker diarization and a speaker library that learns voices over time. CPU only, nothing leaves the machine after the one-time model download.

Stack: faster-whisper (transcription), pyannote.audio 3.x (diarization + voice embeddings), ffmpeg (decoding).

## Installing on a new computer

The installer scripts do everything and finish by running the guided setup, `howl setup`.

**Linux / macOS**

```bash
bash scripts/install.sh                          # from the default git source (private repo: needs your GitHub SSH key or `gh auth login`)
bash scripts/install.sh --source ~/howl          # or from a source folder or a .tar.gz of one
bash scripts/install.sh --dry-run                # show the plan, change nothing
```

**Windows** (PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1            # git+https source; Git Credential Manager asks you to sign in to GitHub
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Source C:\src\howl
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -DryRun
```

Both install what's missing (ffmpeg, uv, and git when needed), asking first, then pick the **PyTorch build for the hardware**: an NVIDIA GPU with driver 525 or newer gets the CUDA build (`cu124`), everything else gets the small CPU build. Override with `--cpu` / `--gpu` (`-Torch cpu|gpu`). No GitHub access on the target machine? Carry a source archive instead: `git -C ~/Git/howl archive --format=tar.gz -o howl-src.tar.gz HEAD`, copy it across, and pass it as `--source howl-src.tar.gz`.

**`howl setup`** (re-runnable, `--yes` accepts every default) then walks through:

1. the hardware, and the Whisper model and precision to use on it (`large-v3` in float16 on an RTX 3080 class GPU; `small` on a typical laptop CPU), and whether this install's PyTorch matches, with the exact reinstall command if not;
2. ffmpeg / ffplay;
3. the Hugging Face login and access to the gated pyannote models (token typed at a hidden prompt; it's saved only in Hugging Face's own cache);
4. pre-downloading the models, so the first real transcription isn't slow;
5. saving your defaults (`~/.config/howl/config.toml`);
6. importing a speaker library from another machine, if you have one;
7. a notes export profile (vault folder, note path pattern, template, heading, audio folder, people property), validated against the real folder;
8. a self-test: a short generated sound through the real pipeline, reporting whether it actually ran on the GPU, and showing the reason if it fell back to the CPU.

`howl doctor` repeats the checks any time without changing anything.

**Moving your trained voices to the new machine**

```bash
howl speakers export voices.json      # on the old machine
howl speakers import voices.json      # on the new one (or give the path to `howl setup`); safe to repeat
```

The file holds voice fingerprints of the people in your library (embeddings only, no audio). Treat it as sensitive.

**What has and hasn't been tested.** Linux, CPU: everything, including a real run of `install.sh` and the wizard. GPU detection, the CUDA recommendation logic and the installer's driver check are unit-tested against real `nvidia-smi` output formats and fakes, but nothing has run on an actual NVIDIA GPU or on Windows yet: `install.ps1` and the Windows hardware detection are written but unexecuted. That's what the wizard's self-test is for: on a new machine it reports whether the GPU path really works, and transcription falls back to the CPU on its own if CUDA fails to load.

## Setup (manual)

PyTorch comes in two builds, chosen with an extra: `cpu` (small, for machines without a usable NVIDIA GPU) and `cu124` (CUDA 12.4, for an NVIDIA GPU with driver 525 or newer). **Always install with one of them.** With neither, Linux would pull PyPI's CUDA build, a couple of GB, onto any machine. `howl doctor` says which one this machine wants.

```bash
sudo apt install ffmpeg pipx
pipx install uv && pipx ensurepath   # then open a new terminal
uv tool install --editable "~/Git/howl[cpu]"      # or [cu124] for an NVIDIA GPU; puts `howl` on PATH
howl setup                                        # guided setup (or `howl doctor` to just check)
```

Install from the source folder or from git, never from a built `.whl`: a wheel doesn't carry the PyTorch index settings, so it would fetch the wrong build.

Pyannote models are gated. One time, in a browser: create a free Hugging Face account, accept the terms on
`pyannote/speaker-diarization-3.1` and `pyannote/segmentation-3.0`, then create a read token and run `hf auth login` (the wizard does this for you).

Developing in this repo: use `uv sync --extra cpu` once, then `uv run --extra cpu pytest` (a bare `uv run` would re-sync the environment without an extra and swap in the CUDA build).

## Use

```bash
howl                                                 # interactive TUI: a transcription queue (add files or a folder)
howl tui meeting.json                                # browse/edit a finished result (keys below)
howl tui meeting.json --media ~/rec/meeting.mp4      # if the original recording isn't found automatically
howl meeting.mp4                                     # same as `howl transcribe`; writes meeting.json/.md/.srt next to the file
howl show meeting.json                      # who is SPEAKER_00 / _01 ...
howl name meeting.json SPEAKER_01 "Alice"   # names them and enrolls their voice
howl merge meeting.json SPEAKER_03 SPEAKER_01       # fold SPEAKER_03 into SPEAKER_01
howl relabel old1.json old2.json            # apply new library entries to older results
howl speakers                               # list library; `speakers remove NAME` to drop one
```

In the result viewer: `p` plays the highlighted section (with the speakers table focused, a sample of that speaker), `s` stops, `n` names a speaker (names from your library autocomplete), `a` accepts an auto-match, `x` marks a speaker as not-that-person, `m` merges a speaker into another (same person split in two; voices are averaged by talk time), `r` re-runs library matching, `e` edits the highlighted section's text, `g` gives it to another speaker (or a new one), `j` joins it with the next section when it's the same speaker, `J` joins the speaker's whole run of consecutive sections, `u` splits a joined section back into sentences, `T` tidies the whole transcript (joins consecutive same-speaker sentences into blocks of up to N words, stopping at pauses over 2 s; also `howl tidy FILE`), `f` filters to one speaker, `Ctrl+Z` / `Ctrl+Y` undo and redo any edit (including speaker library changes) for as long as the result is open, `E` opens the export screen, `Tab` switches pane, `Esc` goes back. Playback needs `ffplay` (part of ffmpeg). The first edit to a result saves the untouched original as `<name>.json.orig`.

Next recording, enrolled people are labelled automatically. Names you set by hand are never overwritten by auto-matching. Enrolling the same person from several recordings improves matching. Each voice sample remembers which result and speaker it came from, so renaming or clearing a speaker replaces or removes exactly that sample (`speakers remove NAME` drops a whole person).

Library: `~/.local/share/howl/speakers.json` (embeddings only, no audio). The result `.json` is the source of truth; md/srt/txt are re-rendered from it.

## Hardware, GPU and model choice

```bash
howl doctor            # what this machine has, what Howl recommends, and whether this install matches it
howl config show       # the defaults in force (model, device, compute type)
howl config set model large-v3
```

`howl doctor` detects the CPU, RAM and any NVIDIA GPU (via `nvidia-smi`: name, memory, driver, compute capability) and recommends a device, Whisper model and numeric precision: for example an RTX 3080 (10 GB) gets `large-v3` in float16 on the GPU, a 6 GB card gets `large-v3` in int8_float16, and a CPU-only laptop gets `small` or smaller depending on cores and RAM. AMD GPUs and macOS use the CPU. It then checks the install against that: ffmpeg/ffplay, whether PyTorch can actually see the GPU, the Hugging Face login and access to the gated pyannote models (and which models are already downloaded), each problem with the exact fix command. It changes nothing.

Settings live in `~/.config/howl/config.toml`; `--model`, `--device` and `--compute-type` on `howl transcribe` override them. `device = "auto"` (the default) uses the GPU when this install of PyTorch can see one, else the CPU. If the GPU path fails for any reason (missing CUDA libraries, out of memory) the transcription is reported and rerun on the CPU rather than crashing.

## Export to notes (Obsidian or any markdown folder)

An export *profile* says where a transcript goes and how it's written. Create the example, then edit it:

```bash
howl profile init                  # writes ~/.config/howl/profiles.toml with a commented example
howl profile list                  # profiles and their modes
howl export meeting.json -p meetings -t "Weekly T3 Meeting" --dry-run   # show what would happen, write nothing
howl export meeting.json -p meetings -t "Weekly T3 Meeting"             # asks before writing (-y to skip)
```

What a profile controls (see the example file for every setting):

- **Where the note goes:** `root` + `note_path`, e.g. `980 - Meetings/{yyyy}/{yyyy}-{mm}/{date} - {title}.md`. Folders are created as needed. `{date}` and `{time}` come from the recording's file name (`2026-09-23 10-00-34.mp4`), else its file time; `--date` overrides. Titles are cleaned of characters that can't go in a file name or that break Obsidian links.
- **New note or existing note:** `mode = "auto"` injects into the note if it exists and otherwise creates it from `template`. `"new"` refuses to touch an existing note; `"inject"` requires one.
- **Placement:** `heading` picks the heading to put the transcript under (`"Notes"`, or `"## Notes"` to pin the level) and `placement` is `start` (right under it), `end` (end of its section, including sub-headings) or `before` it. No heading means the end of the note.
- **Audio:** the recording's audio is extracted to a small mono m4a (`audio_bitrate`, 48k by default; about 7 MB for 18 minutes) in `audio_dir` and embedded as `![[name.m4a]]` before or after the transcript (`audio_position`). Existing audio files are reused, never overwritten.
- **People:** with `people_property = "people"`, speakers you've named are added to that front matter list as `[[Name]]` links (`people_link` changes the format). Existing entries are never duplicated (matching ignores quotes, `|alias` and case), existing indentation is followed, and shapes Howl doesn't recognise (an inline non-empty list, a scalar) are left alone with a warning. `--people` / `--no-people` override it; the export screen has a checkbox.
- **Transcript style:** `line_format` (default `{speaker} **{time}** {text}`) inside a collapsed `> [!note]- Transcript` callout (`callout = false` for plain lines).

In the viewer, press `E` to export without leaving the TUI: pick the profile, type the meeting name (existing meeting names autocomplete; Tab or right arrow accepts), check the date, choose the heading from the headings actually in the note or template, and the placement. The preview is the real plan, updated as you type: which file will be created or changed, where the audio goes, warnings, and the first lines of the block. `Ctrl+S` (or Enter in the title field) writes it. "(end of note)" overrides a profile's heading; on the command line that is `--heading ""`.

You don't have to edit the TOML by hand: in the export screen, **Edit profile** and **New profile** (a copy of the current one) open a form for every setting with live validation and an example of the resulting note path, and **Delete** removes one after asking. Saving writes only what you changed and keeps your comments, your `~/` paths and the other profiles as they were (the previous file is kept as `profiles.toml.bak`).

Safety: the block is wrapped in hidden `<!-- howl:begin/end -->` comments, so exporting again after more edits *replaces* it instead of duplicating it. Changing an existing note first saves a copy in `~/.local/share/howl/backups/`; creating a note never overwrites one. `--dry-run` writes nothing.

Templates: `{{title}}`, `{{date}}`, `{{time}}`, `{{source}}` and `<% moment().format("YYYY-MM-DD") %>` (filled with the recording's date) are filled in. Other Templater code can't run outside Obsidian and is copied as-is with a warning. For templates that use it, create the note in Obsidian first and export into it (inject).

## Layout

`tui.py` is a thin front-end over `jobqueue.py`: add a file or a whole folder of recordings (Tab completes paths; folders skip files that already have a result) and they are transcribed one after another, each as its own `howl transcribe` subprocess (one at a time, since transcription uses every core). Select a job to see its log, **Cancel current** to stop the running one (the queue moves on), **Remove** to drop a queued or finished one, and **View result** (or Enter on a finished row) to open it in the viewer while the rest keep running. Quitting stops the running job.

Results are split into one section per sentence by default; joining sections gives one timecode per block in the md/txt/srt output. Each section keeps its sentence(s) in `parts`, so sections can later be merged into one timecoded block and split apart again. Results saved by older versions are upgraded in memory when opened; the file isn't rewritten until you edit it.

`pipeline.py` (transcribe, diarize, merge) and `library.py` (speaker store) have no CLI code, so a TUI can import them directly.

## Tests

```bash
uv run pytest
```

## For contributors and AI agents

See [docs/agents/AGENTS.md](docs/agents/AGENTS.md): how to set up, test and extend Howl, the conventions, the gotchas, and what is and isn't verified.
