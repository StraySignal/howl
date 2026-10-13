# Troubleshooting

Start with `howl doctor`. It checks the common causes below and prints the fix for each.

## Installing and starting

**`howl: command not found`**
Open a new terminal. If it still isn't found, run `uv tool update-shell`, then open another. Tools installed with uv live in `~/.local/bin` (Windows: `%USERPROFILE%\.local\bin`), which has to be on your PATH.

**`ffmpeg not found`**
Install it: `sudo apt install ffmpeg` (Linux), `brew install ffmpeg` (macOS), `winget install Gyan.FFmpeg` (Windows). Playing audio in the viewer additionally needs `ffplay`, which normally comes with ffmpeg; `howl doctor` tells you if it's missing.

**An import or `TypeError` mentioning `use_auth_token`, `AudioMetaData` or `weights_only`**
The installed library versions are out of step. Howl pins the ones that matter, so reinstall rather than upgrading things by hand: `howl doctor` prints the exact reinstall command, or rerun the [installer](installation.md).

**Something downloaded 2–4 GB I didn't expect**
The GPU build of PyTorch was installed on a computer without a usable GPU. It works, but the CPU build is much smaller. `howl doctor` says so and gives the command to switch.

## Hugging Face and the models

**`Could not load the pyannote pipeline`, or an error with 401, 403 or "gated"**
You're not logged in, or you haven't accepted the terms for the two models. In a browser, open both pages while logged in to your Hugging Face account and accept:

- https://huggingface.co/pyannote/speaker-diarization-3.1
- https://huggingface.co/pyannote/segmentation-3.0

Then make sure you're logged in with a token of type **Read** (`hf auth login`). `howl setup` walks through all this, and `howl doctor` shows which of the two is missing.

**It's offline and complains**
After the models are downloaded Howl works offline. `howl doctor --offline` skips the internet checks.

## Slow or stuck

**The first transcription is very slow**
Normal on a brand-new install: everything is loaded for the first time and the models are downloading. Later runs are much quicker. If it stays slow, see [Hardware and models](hardware-and-models.md) for choosing a smaller model.

**An hour of recording will take about an hour (CPU)**
That's expected on a CPU. Use the [queue](queue.md) and let it run, or use a smaller model, or a computer with an NVIDIA GPU.

## The GPU isn't used

- `howl doctor` says whether PyTorch can see it. If it reports the **CPU build**, reinstall with the printed command.
- A **driver older than 525** can't be used. Update the NVIDIA driver, then rerun the installer.
- During a run you may see `GPU transcription failed (…); retrying on the CPU`. The text in brackets is the reason. On Windows a message about a missing `cublas64_12.dll` or `cudnn…dll` means the GPU build of PyTorch isn't fully installed; reinstall it. (Windows and GPU use are new and not yet tested; please report what you see.)
- **Out of memory** on the graphics card: choose a smaller model, or use `--compute-type int8_float16`.

## The transcript

**Wrong language, or gibberish in another language**
Tell Howl: `--language en` (or `fr`, `de`, …). In the queue screen use the **Language** box.

**One word attributed to the wrong person**
A boundary glitch where two people overlap. Fix it in the viewer: [give the line to the right speaker and join](editing.md#give-a-line-to-a-different-speaker).

**One person appears as two speakers, or two people as one**
[Merge](speakers.md#when-one-person-shows-up-as-two-speakers) the first; for the second, reassign the lines that belong to someone else.

**Speakers aren't recognised (or recognised wrongly)**
- Each person needs to have been named at least once, with the same spelling.
- Name them in more than one recording (and press **a** to confirm correct matches) to make recognition robust.
- Wrong matches: press **x** and name the right person. You can raise the cut-off (`--threshold 0.6`) if wrong matches are common, or lower it (`--threshold 0.4`) if people aren't being recognised. See [Speakers](speakers.md).
- Very short speech can't be fingerprinted ("no voice data").

**Nothing was transcribed (empty result)**
The recording may have no speech, or no sound at all (screen recordings made without a microphone are silent). Check by playing the file.

**The viewer says the original recording wasn't found**
The file browser opens; pick the recording and Howl plays it and remembers where it is. Press **L** any time to choose a different one. (`howl tui meeting.json --media PATH` also works.)

**No sound when pressing `p`**
Playback needs `ffplay` and a working audio output. `howl doctor` checks ffplay.

## Exporting

**`heading … not found; available: …`**
The note or template has no such heading. Use one from the list (the export screen offers only real headings), or choose "(end of note)" / `--heading ""`.

**`… already exists (mode is 'new'…)` / `… doesn't exist (mode is 'inject'…)`**
Your profile's `mode` is stricter than what you're doing. Use `mode = "auto"` to add to a note if it exists and create it if not.

**A warning about Templater tags**
Your template uses Templater code Howl can't run. Create the note in Obsidian first, then export into it. See [Templates](profiles.md#templates).

**`template not found`**
The `template` path is relative to the profile's `root` folder. The profile editor shows `(found)` or `(NOT FOUND)` as you type.

**`people not added: …`**
The note has no front matter, or its `people` property is in a form Howl won't touch (like `people: [a, b]`). Convert it to a list with `-` lines, or add the names yourself.

**`the title is empty once characters that can't go in a file name are removed`**
The meeting name was only symbols. Give it a real name.

**I exported twice and want only one copy**
Exporting again with the same title **replaces** the block in place. If you see two copies, the hidden `<!-- howl:begin … -->` comments were removed (or `markers = false`); delete the older block by hand.

**I want the note as it was before an export**
Each change to an existing note saved a copy first, in `~/.local/share/howl/backups/`, named with the time.

## Profiles

**`profile … : unknown setting(s)`, `mode must be one of…`, `bad note_path…`**
A typo in `profiles.toml`; the message names the setting. The profile editor (`E` → Edit profile) validates as you type, so it's the easiest way to fix one.

**`not valid TOML`**
The file has a syntax error. Fix it in an editor; a one-step backup of the last editor save is `profiles.toml.bak`.

## Still stuck?

Run `howl doctor` and keep its output. It shows the hardware, versions and the state of every check, which is usually what's needed to work out the problem.
