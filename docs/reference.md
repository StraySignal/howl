# Reference

## Commands

Run `howl COMMAND --help` for the full option list.

| Command | What it does |
|---|---|
| `howl` | Open the main menu |
| `howl FILE…` | Shorthand for `howl transcribe FILE…` |
| `howl transcribe FILE…` | Transcribe, separate speakers, auto-name known speakers |
| `howl tui [FILE]` | Open the menu. A recording or folder path opens the [queue](queue.md) pre-filled; a result `.json` opens in the viewer (Esc returns to the menu) |
| `howl show RESULT.json` | Who is who: talk time and sample lines per speaker |
| `howl name RESULT.json LABEL NAME` | Name a speaker and save their voice |
| `howl relabel RESULT.json…` | Re-match results against the speaker library |
| `howl merge RESULT.json SRC DST` | Fold one speaker into another |
| `howl tidy RESULT.json` | Join consecutive same-speaker sentences into blocks |
| `howl speakers [list\|remove NAME\|rename OLD NEW\|export FILE\|import FILE]` | Manage and move the speaker library |
| `howl export RESULT.json -p PROFILE -t TITLE` | Write the transcript into a note |
| `howl profile [list\|show NAME\|init]` | Export profiles |
| `howl config [show\|set KEY VALUE]` | Default model / device / precision |
| `howl doctor` | Check the machine and the installation |
| `howl update` | Get the newest version of Howl |
| `howl setup` | Guided setup for a new computer |

### `howl transcribe`

| Option | Meaning |
|---|---|
| `--model` | `tiny`, `base`, `small`, `medium`, `distil-large-v3`, `large-v3` (default: your setting, else `small`) |
| `--device` | `auto` (default), `cpu`, `cuda` |
| `--compute-type` | `auto` (default), `int8`, `int8_float16`, `float16`, `float32` |
| `--language` | Force a language code such as `en` (default: detect) |
| `--min-speakers`, `--max-speakers` | If you know how many people there were |
| `--out-dir` | Where to write results (default: next to each recording) |
| `--formats` | Any of `md,txt,srt` (default `md,srt`); the `.json` is always written |
| `--threshold` | Similarity needed to auto-name a speaker (default 0.5) |
| `--export-profile NAME` | Export each transcript into your notes with this profile as soon as it's done |
| `--title TEXT` | Meeting name for that export (one file only; default: from the recording's file name) |

### `howl export`

`-p/--profile` and `-t/--title` are required. Others: `--date YYYY-MM-DD`, `--note PATH`, `--heading TEXT` (`""` = end of note), `--placement start|end|before`, `--audio/--no-audio`, `--people/--no-people`, `--media PATH`, `--dry-run`, `-y/--yes`.

### Others

- `howl tidy`: `--max-words 80`, `--max-gap 2` (seconds).
- `howl relabel`: `--threshold`.
- `howl name`: `--no-enroll` (rename without saving the voice).
- `howl tui`: `--media PATH` (the original recording, for playback).
- `howl setup`: `-y/--yes`, `--skip-downloads`, `--skip-selftest`.
- `howl doctor`: `--offline`.
- `howl update`: `--check` (only look), `-y/--yes`.

`howl doctor` exits with a non-zero status if a check fails, so it can be used in scripts.

## Keyboard shortcuts

### Main menu (`howl`)

| Key | Action |
|---|---|
| the letter next to an item | Go straight to it |
| **↑** / **↓**, **Enter** | Move, choose |
| **x** or **Ctrl+Q** | Quit (asks first if a transcription is running) |

The lettered items: **t** Transcribe a recording, **q** Transcribe many, **p** Past transcripts, **o** Open a transcript, **s** Speaker library, **e** Export profiles, **n** New export profile, **c** Settings & health check, **u** Guided setup, **?** Help.

### Settings & health check

| Key | Action |
|---|---|
| **Ctrl+S** | Save the settings |
| **r** / **o** | Re-run the checks / include the online checks |
| **Esc** | Back |

### Speaker library

| Key | Action |
|---|---|
| **Enter** | Which recordings this voice came from |
| **r** | Rename (combines if the name exists) |
| **d** | Remove (asks first) |
| **x** | Export the library |
| **i** | Import a library |
| **Esc** | Back |

### Export profiles

| Key | Action |
|---|---|
| **Enter**, **e** | Edit |
| **n** | New profile |
| **c** | Copy under a new name |
| **d** | Delete (asks first) |
| **Esc** | Back |

### Past transcripts

| Key | Action |
|---|---|
| **Enter** | Open in the viewer |
| **x** | Export |
| **d** | Remove from the list (files untouched) |
| **i** | Add a folder of existing transcripts |
| **o** | Open a transcript from disk |
| **/** | Filter |
| **Esc** | Back |

### Transcribe a recording

| Key | Action |
|---|---|
| **Ctrl+S**, or **Enter** in a text box | Start |
| **Esc** | Back to the menu |

The progress screen that follows: **Esc** returns to the menu (the transcription keeps running); the **Cancel**, **Open transcript** and **Back to menu** buttons do what they say.

### Queue screen

| Key | Action |
|---|---|
| **Enter** (in a text box) | Add to the queue |
| **→** (right arrow) | Accept the grey suggestion in a path box |
| **Enter** (on a finished job) | Open its result |
| **Ctrl+Q** | Quit (stops the running job) |

### File browser (the **…** buttons)

| Key | Action |
|---|---|
| **↑** / **↓** | Move within the middle column |
| **→** | Go into the highlighted folder |
| **←** | Go up a level |
| **Enter** | Select the highlighted item (a folder = its recordings) |
| **Space** | Mark / unmark the highlighted item and move down |
| **a** | Mark (or unmark) every recording in this folder |
| **c** | Output-folder mode: choose the folder you're in |
| **.** | Show / hide hidden folders |
| **~** | Jump to your home folder |
| **Esc** | Cancel |

### Batch review screen (after choosing files with **…**)

| Key | Action |
|---|---|
| **o** / **O** | Output folder for this file / for all |
| **p** / **P** | Export profile for this file / for all |
| **t** | Meeting name for this file |
| **d** | Same output and profile as the file above |
| **D** | Fill down: copy this row's settings to every row below |
| **r** | Reset this row |
| **x** | Remove this file from the batch |
| **Enter** or **Ctrl+S** | Add to the queue |
| **Esc** | Back without queuing |

### Viewer (`howl tui RESULT.json`)

| Key | Action |
|---|---|
| **p** or **Enter** | Play the line (or a speaker sample, with the speaker list focused) |
| **s** | Stop playing |
| **n** | Name the speaker |
| **a** | Accept an automatic match |
| **x** | Clear the name (not them) |
| **r** | Re-match speakers against the library |
| **m** | Merge the speaker into another |
| **e** | Edit the line's text |
| **g** | Give the line to another speaker (or a new one) |
| **j** | Join with the next line |
| **J** | Join the speaker's whole run of lines |
| **u** | Split a joined line |
| **T** | Tidy the whole transcript |
| **Ctrl+Z** / **Ctrl+Y** | Undo / redo |
| **E** | Export to a note |
| **L** | Locate (re-point) the original recording |
| **f** | Filter to the highlighted speaker |
| **Tab** | Switch between speaker list and transcript |
| **Esc** | Back |

### Export screen and profile editor

| Key | Action |
|---|---|
| **Ctrl+S** | Export (export screen) or Save (profile editor) |
| **Enter** (in the title or date box) | Export |
| **→** | Accept a title suggestion |
| **Esc** | Back, without writing anything |

### Dialogs

**Enter** confirms, **Esc** cancels. In a text box, **Ctrl+A** goes to the start of the line, **Ctrl+E** to the end.

## Where things live

| What | Where |
|---|---|
| Your transcripts | Next to each recording, or the output folder you chose: `NAME.json` (the real result), `NAME.md`, `NAME.srt`, and `NAME.json.orig` after the first edit |
| Settings | `~/.config/howl/config.toml` |
| Export profiles | `~/.config/howl/profiles.toml` (previous editor save: `profiles.toml.bak`) |
| Speaker library | `~/.local/share/howl/speakers.json` |
| The list of past transcripts | `~/.local/share/howl/history.json` |
| Backups of notes Howl changed | `~/.local/share/howl/backups/` |
| Whisper models | `~/.cache/huggingface/hub/` |
| Speaker-separation models | `~/.cache/torch/pyannote/` |
| Hugging Face login | Hugging Face's own cache (`~/.cache/huggingface/token`) |

Setting `XDG_CONFIG_HOME` or `XDG_DATA_HOME` moves the first four. On Windows, `~` is your user folder.

## Files Howl never touches

Your original recordings, and (except when you export) your notes. Exports change one note, only by adding or replacing the transcript block (and the `people:` entries if enabled), and keep a backup first.
