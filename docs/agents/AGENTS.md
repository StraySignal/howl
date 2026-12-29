# Working on Howl: a guide for the next agent

Written 2026-10-13 (status last updated the same day). If this disagrees with the code or `git log`, the code wins: fix this file in the same change.

## What Howl is

A local, free tool that transcribes audio/video with speaker diarization and learns voices over time, then files the transcript into notes (built for Obsidian, works with any markdown folder). CLI + a Textual TUI. Python 3.12 (`requires-python <3.13`), managed with `uv`. Repo: `StraySignal/howl` (GitHub). It's a personal project.

Stack: faster-whisper (transcription), pyannote.audio 3.x (diarization + voice embeddings), ffmpeg/ffplay, Textual, tomlkit.

## Ground rules from the owner

- Be direct and brief. Tests with every change. Verify against **real data** when you can (read-only), and say plainly what you could not verify. Do not claim Windows or NVIDIA-GPU behaviour works: neither has been run (see Status).
- Git: branches are `feat/…`, `fix/…`, `docs/…`; commits are `type: lowercase summary` (`add:`, `fix:`, `update:`, `docs:`…). Do not add a `Co-Authored-By` trailer or any Claude attribution or session link (the owner's rule; older history has the trailer, don't copy it). Features were built as **stacked branches**, then PR'd bottom-up and merged with **merge commits** (squash/rebase would rewrite the commits the next branch is built on). Open the PR for each branch with its base set to the branch below, then retarget to `main` just before merging it. `gh pr edit` fails on a GitHub GraphQL deprecation: use `gh api -X PATCH repos/StraySignal/howl/pulls/N -f base=main` and `gh api -X PUT repos/StraySignal/howl/pulls/N/merge -f merge_method=merge`. Ask before merging into `main` unless told to; don't delete remote branches unasked.
- Never touch real user data while experimenting: the Obsidian vault (`~/Obsidian/Work`), `~/.config/howl/`, `~/.local/share/howl/` (speaker library, note backups), shell rc files. Use temp dirs and the env vars below; for the vault, `howl export --dry-run` and read-only planning only.
- Secrets: never print or store a Hugging Face token (the wizard reads it with a hidden prompt; Hugging Face keeps it in its own cache). The speaker library is voice fingerprints of real people: treat as sensitive.
- Deleting: use literal paths. A safety check blocks `rm` on `$(…)` or `$VAR` targets; print the path first, then remove that literal. Say when something is local-only scratch.

## Set up and run

```bash
uv sync --extra cpu                        # once. PyTorch comes from exactly one extra: cpu or cu124
uv run --extra cpu pytest                  # ~260 tests, about a minute
uv tool install --editable ".[cpu]" --force   # makes `howl` on PATH; REDO after changing dependencies
```

**Never run a bare `uv run`.** It re-syncs without an extra, and the lock then resolves to the CUDA build (pulls NVIDIA libraries, several GB). Always `uv run --extra cpu …`. Likewise never install from a built `.whl`: wheels don't carry `tool.uv.sources`, so PyTorch comes from PyPI (CUDA on Linux). Install from the source folder or a git URL.

Pins that look arbitrary but aren't: `torch/torchaudio >=2.2,<2.6` (pyannote 3.x needs `torchaudio.AudioMetaData`, removed in 2.9, and its checkpoints fail torch>=2.6 weights_only loading), `huggingface_hub <1.0` (pyannote 3.x passes `use_auth_token=`), `pyannote.audio <4`, `faster-whisper >=1.1` (CTranslate2 4.5+ wants cuDNN 9, which the cu124 torch bundles).

Where state lives (all overridable, and **tests redirect them**): `~/.config/howl/{profiles.toml,config.toml}` (`XDG_CONFIG_HOME`), `~/.local/share/howl/{speakers.json,backups/}` (`XDG_DATA_HOME`), Hugging Face cache `~/.cache/huggingface`, **pyannote's own cache `~/.cache/torch/pyannote`** (`PYANNOTE_CACHE`; it does not use the Hugging Face one).

## Architecture

```
recording ─ffmpeg→ 16 kHz mono wav ─faster-whisper→ timed words ┐
                                  └─pyannote→ speaker turns + voice embeddings ┤
                                                    pipeline.merge → result.json (sentence "sections")
result.json ─Session (rename/merge/edit/join/tidy, undo)→ viewer TUI ─export→ note (+ audio) via a profile
```

| Module | Role |
|---|---|
| `cli.py` | argparse front door; bare `howl` opens the TUI, `howl FILE` = `transcribe` |
| `pipeline.py` | whisper + pyannote + merge; device/compute type (`cuda`, `mps` = Apple GPU via MLX Whisper + Metal diarization, `cpu`); each GPU path falls back to the CPU if it fails |
| `transcript.py` | sentence splitting; sections and their `parts`; legacy upgrade |
| `session.py` | an open result: all edits, undo/redo (`_undoable`), library upkeep. **No UI code** |
| `library.py` | speaker library; every sample carries a `src` provenance tag; export/import |
| `export.py`, `notes.py`, `profiles.py` | `plan_export` (reads, never writes) → `execute`; heading placement; TOML profiles (tomlkit) |
| `hardware.py`, `doctor.py`, `config.py`, `setup_wizard.py` | detect hardware, recommend model/device, check the install, guided setup |
| `update.py` | `howl update`: compare the installed commit with its source (`git ls-remote`, changes nothing), fast-forward a source folder, then `uv tool upgrade howl`. Files are replaced while it runs, so nothing may be imported after `upgrade()` starts |
| `jobqueue.py` | sequential subprocess queue, **no UI code** |
| `tui.py` | `HowlApp`: the menu is the root screen; owns the transcription queue and fans its updates out to listening screens |
| `settings_screen.py` | Settings (model/device/precision) + the health check, which runs `howl doctor` as a subprocess so the TUI never imports PyTorch; Guided setup is `MenuScreen.go_setup` (suspends the UI, runs the plain-terminal wizard) |
| `speakers_screen.py` | The speaker-library screen (rename/remove/export/import); library changes never touch existing transcripts |
| `profiles_screen.py` | The export-profile list (edit/new/copy/delete); uses `load_profiles_lenient` so a broken profile stays listed and fixable |
| `history.py`, `history_screen.py` | The remembered list of transcripts (recorded by the CLI and export code) and its screen |
| `look.py`, `draw.py` | How every screen looks: the theme, the one shared stylesheet, the title plate, waveform and big number (`look.py`); colours, block letters and character drawing (`draw.py`). Pink means failed and nothing else; anything that moves shows something real. Rules that depend on `.short`/`.tiny` go in `look.CSS`: a screen's own CSS can't see classes on the app |
| `progress.py`, `waveform.py` | How far a job has got, read from its log lines; how loud its recording is over time, from one low-priority ffmpeg pass. **No UI code** |
| `menu_screen.py`, `logo.py`, `queue_screen.py`, `transcribe_screen.py`, `progress_screen.py`, `help_screen.py`, `uiutil.py` | The main menu (items are the `ITEMS` list), title art, the queue screen, help, shared helpers |
| `viewer.py`, `export_screen.py`, `profile_editor.py`, `modals.py`, `browser.py`, `batch.py` | Textual UI (`browser.py` = the three-column file browser, `batch.py` = the per-file output/profile review screen) |
| `player.py`, `audio.py` | ffplay clip playback, ffmpeg decode |
| `scripts/install.sh`, `scripts/install.ps1` | bootstrap installers (dry-run capable) |

Design habits to keep: core logic has no UI imports and takes injectable dependencies (`Runner`, `Deps`, `IO`, command factories) so it is testable without models, network or a terminal. The TUI never imports the ML stack; each transcription is a `howl transcribe` subprocess.

## The result file (`<recording>.json`, the source of truth; `.md/.srt/.txt` are re-rendered from it)

`source`, `source_path`, `model`, `device`, `compute_type`, `language`, `speakers` (`{label: {name, score, manual}}`), `embeddings` (`{label: [256 floats]}`), `utterances` (a list of **sections**: `{start, end, speaker, text, parts:[{start,end,text}]}`). Each sentence is its own section by default; joining sections concatenates their `parts`, splitting reverses it. Older files without `parts` are upgraded in memory on load and only rewritten on save. The first save of a result copies the original to `<name>.json.orig`.

Invariants worth protecting: `manual: true` means a human decided the name (auto-matching must never overwrite it, including "cleared" = `manual` with no name); a library sample's `src` is `"<abs result path>#<label>"` so renaming/merging/clearing replaces or removes exactly that sample; exported blocks are wrapped in `<!-- howl:begin/end <recording> -->` so re-export replaces instead of duplicating; creating a note never overwrites (`open(..., "x")`), changing one backs it up first to `~/.local/share/howl/backups/`.

## Testing

`tests/conftest.py` (autouse) points `HOME`, `XDG_DATA_HOME`, `XDG_CONFIG_HOME` at temp dirs. Keep it that way: `HOME` matters because the viewer falls back to looking for a recording in `~`, and a same-named real file once leaked into a test.

- TUI tests are headless Textual pilot tests (`app.run_test()`); they use a stand-in command instead of `howl transcribe`. Pattern: `drive()` helpers, `await pilot.pause()` twice to settle.
- A Textual `Button` ignores clicks for about 0.2 s after a press. Two programmatic clicks in a row need `await pilot.pause(0.3)` between them. This is a test artefact, not a UI bug.
- Make stand-in commands slow enough (a `time.sleep`) when a test asserts a job is still running.
- Assert layout on 80x24 (`run_test(size=(80, 24))`) for new screens: controls must be inside the region.
- To look at a screen without a terminal, dump `app.export_screenshot()` (SVG) back to text:

  ```python
  import html, re
  def dump(app):
      rows = {}
      for m in re.finditer(r'<text[^>]*x="([\d.]+)" y="([\d.]+)"[^>]*>(.*?)</text>', app.export_screenshot()):
          rows.setdefault(float(m.group(2)), []).append((float(m.group(1)), html.unescape(m.group(3)).replace("\xa0", " ")))
      return "\n".join("".join(t for _, t in sorted(rows[y])).rstrip() for y in sorted(rows))
  ```
- Hardware/installer tests use real command-output fixtures (`nvidia-smi`, `lspci`) and a fake `nvidia-smi` on `PATH`; `install.sh` is tested in `--dry-run`.
- `howl.cli.main(["…"])` can be called directly in tests.

## Hard-won gotchas

- **`app.query_one` searches the app's *default* screen, not the active one.** Screens are pushed over it, so in tests use `app.screen.query_one(...)` for whatever is on top.
- **Messages bubble from every screen to the app.** (The queue is now its own screen, so its handlers are screen-level and only hear their own widgets; this still bites any new app-level `@on` handler.) The queue UI lives on the app's default screen, so an app-level `@on(Button.Pressed, "#cancel")` also hears *any other screen's* button with that id, and `@on(Input.Submitted)` hears Enter in any dialog's text box. That once cancelled the running transcription when you pressed Cancel on the export screen, and re-added the main form's files when you pressed Enter in a dialog. Queue-screen handlers must check where the event came from (`HowlApp._from_main(event)`); checking the screen *depth* is wrong, because a button that closes its own screen has already left the stack when its message arrives. Give new screens' widgets ids that don't clash anyway.
- Don't name a method `name()` (or other Textual attributes) on a `Screen`/`App`: it shadows `Widget.name` and recurses forever in `__repr__`.
- In a Textual `Input`, `Ctrl+E`/`Ctrl+A` are cursor keys; don't bind them app-wide. Export is `Ctrl+S`.
- `Select.set_options` / programmatic `.value=` post `Changed` events later: guard with a `_quiet` flag, or you loop.
- `torch.cuda` access in `pipeline.py` is deliberately lazy; importing torch first also loads the CUDA DLLs CTranslate2 needs (and on Windows we add torch's `lib` dir with `os.add_dll_directory`).
- faster-whisper's own audio decoding breaks on PyAV 19: we pass it the already-decoded samples (soundfile).
- `uv tool update-shell` edits the user's `~/.bashrc`/`~/.profile`. A test run once added a temp PATH line there (reverted). The installer now asks first and skips it when `UV_TOOL_BIN_DIR` is overridden. When testing installs, set `UV_TOOL_DIR`/`UV_TOOL_BIN_DIR` and md5 the rc files before/after.
- Editing `pyproject.toml` with scripts: slicing between markers once deleted the `[dependency-groups]` table. Diff `pyproject.toml` before committing.
- First run after (re)creating the tool env is slow (cold bytecode and caches, memory pressure): 45–120 s vs 7 s warm for a short clip. Don't chase it as a regression.
- Real speed reference (12-thread Ryzen laptop, CPU, `small`): an 18-minute meeting takes about 21 minutes end to end; diarization is the slow part. A GPU is expected to be much faster but that is unmeasured.

## How to verify a change

1. `uv run --extra cpu pytest` (all green, run twice if you touched async/UI code).
2. Run it on real data without writing to user data: copy a result `.json` to a temp dir, point `XDG_*` at temp dirs, drive the code or `howl … --dry-run`.
3. For anything touching install or hardware: `bash scripts/install.sh --dry-run …`, `howl doctor`, and say what the dry run cannot show.
4. Read your own diff. Several real bugs in this project were caught by a test that looked like a test problem; don't "fix" the test until you know which side is wrong.

## Status (2026-10-13) and backlog

Everything built so far is merged to `main` (PRs 1–15 on GitHub): the CLI, TUI, result viewer, speaker naming/merge, section editing, export profiles + screen, undo, auto-tidy, `people:` links, profile editor, transcription queue, hardware detection + `howl doctor`/`config`, the `cpu`/`cu124` install extras, `howl setup` + the installers, speaker library export/import, the three-column file browser (`browser.py`, used for every path the TUI asks for), the per-file output/profile review screen with automatic export (`batch.py`), `howl transcribe --export-profile`, and these docs. No feature branches are pending; check `git branch -r` and `git log main..` for the truth.

Verified: Linux + CPU, end to end, including a real `install.sh` run, `howl setup --yes`, and a real transcription of an 18-minute recording. Apple Silicon (M1 Pro, macOS 27): `howl doctor`, a real transcription on the GPU (MLX Whisper + pyannote on `mps`), the installer dry run and the full test suite. **Never run:** any NVIDIA GPU path, Windows (`install.ps1`, Windows hardware detection, CUDA DLL loading). Cross-recording voice recognition (same person in two real recordings) has not been seen working with real audio; the 0.5 cosine threshold is a guess.

Ideas the owner has liked or asked about: NVIDIA Nemotron 3 Diarization as an optional speaker-turn backend (100M params, up to 8 speakers, per-frame speaker activity only: no voice embeddings, so keep pyannote's embedding model for the speaker library; documented for NeMo/PyTorch, Apple support unverified: spike it on a real meeting recording before promising) and NVIDIA's Nemotron streaming ASR as a Whisper alternative (MLX and Core ML ports exist; word timestamps unconfirmed); pluggable transcription/diarization backends chosen from the hardware report (Apple: MLX + mps, done; NVIDIA: faster-whisper CUDA + pyannote, exists; AMD/Intel GPUs on Windows/Linux: whisper.cpp Vulkan or ONNX Runtime DirectML, untested; Core ML only if a benchmark shows it beating MLX/mps); a Core ML diarization path (converted pyannote models run on the Neural Engine and are reported much faster than `mps`, but there is no Python package for it yet); showing MLX progress during transcription (it reports nothing until it is done); tuning the hardware thresholds with real benchmarks; running the Windows installer and wizard self-test on the owner's RTX 3080 machine and fixing what breaks (likeliest: CUDA DLLs, winget IDs); a `howl bundle` command for making a source archive.
