# howl

Local audio/video transcription with speaker diarization and a speaker library that learns voices over time. CPU only, nothing leaves the machine after the one-time model download.

Stack: faster-whisper (transcription), pyannote.audio 3.x (diarization + voice embeddings), ffmpeg (decoding).

## Setup

```bash
sudo apt install ffmpeg pipx
pipx install uv && pipx ensurepath   # then open a new terminal
cd ~/Git/howl && uv sync           # Python 3.12 env + CPU torch
uv tool install --editable .       # puts `howl` on PATH (run from any directory)
```

Pyannote models are gated. One time, in a browser: create a free Hugging Face account, accept the terms on
`pyannote/speaker-diarization-3.1` and `pyannote/segmentation-3.0`, then create a read token and run:

```bash
uv run hf auth login
```

## Use

```bash
howl                                                 # interactive TUI: pick a file + output folder, watch progress
howl tui meeting.json                                # browse/edit a finished result (keys below)
howl tui meeting.json --media ~/rec/meeting.mp4      # if the original recording isn't found automatically
howl meeting.mp4                                     # same as `howl transcribe`; writes meeting.json/.md/.srt next to the file
howl show meeting.json                      # who is SPEAKER_00 / _01 ...
howl name meeting.json SPEAKER_01 "Alice"   # names them and enrolls their voice
howl merge meeting.json SPEAKER_03 SPEAKER_01       # fold SPEAKER_03 into SPEAKER_01
howl relabel old1.json old2.json            # apply new library entries to older results
howl speakers                               # list library; `speakers remove NAME` to drop one
```

In the result viewer: `p` plays the highlighted section (with the speakers table focused, a sample of that speaker), `s` stops, `n` names a speaker (names from your library autocomplete), `a` accepts an auto-match, `x` marks a speaker as not-that-person, `m` merges a speaker into another (same person split in two; voices are averaged by talk time), `r` re-runs library matching, `e` edits the highlighted section's text, `g` gives it to another speaker (or a new one), `j` joins it with the next section when it's the same speaker, `J` joins the speaker's whole run of consecutive sections, `u` splits a joined section back into sentences, `f` filters to one speaker, `Tab` switches pane, `Esc` goes back. Playback needs `ffplay` (part of ffmpeg). The first edit to a result saves the untouched original as `<name>.json.orig`.

Next recording, enrolled people are labelled automatically. Names you set by hand are never overwritten by auto-matching. Enrolling the same person from several recordings improves matching. Each voice sample remembers which result and speaker it came from, so renaming or clearing a speaker replaces or removes exactly that sample (`speakers remove NAME` drops a whole person).

Library: `~/.local/share/howl/speakers.json` (embeddings only, no audio). The result `.json` is the source of truth; md/srt/txt are re-rendered from it.

## Layout

`tui.py` is a thin front-end: it runs `howl transcribe` as a subprocess and streams its output (Tab completes paths; Cancel kills the run).

Results are split into one section per sentence by default; joining sections gives one timecode per block in the md/txt/srt output. Each section keeps its sentence(s) in `parts`, so sections can later be merged into one timecoded block and split apart again. Results saved by older versions are upgraded in memory when opened; the file isn't rewritten until you edit it.

`pipeline.py` (transcribe, diarize, merge) and `library.py` (speaker store) have no CLI code, so a TUI can import them directly.

## Tests

```bash
uv run pytest
```
