# Getting started

This takes you from a recording to a named, tidied transcript. It assumes Howl is [installed](installation.md) and `howl setup` has been run.

## 1. Transcribe a recording

**With the interactive screen** (easiest): run `howl` to open the main menu, choose **Transcribe many** (press **q**), type or paste the path to a recording into **File or folder**, and press **Enter**. As you type, a grey suggestion appears; press the **right arrow** to accept it. The job appears in the list and starts running; select it to watch its log. When its status turns green (`done`), select it and press **Enter** (or click **View result**) to open it.

**From the command line:**

```bash
howl meeting.mp4
```

Either way you get `meeting.json`, `meeting.md` and `meeting.srt` next to the recording. Useful options:

```bash
howl meeting.mp4 --out-dir ~/transcripts         # put the results somewhere else
howl meeting.mp4 --model medium                  # a more accurate (slower) model
howl meeting.mp4 --language en                   # skip language detection
howl meeting.mp4 --min-speakers 2 --max-speakers 4   # if you know how many people there were
```

Many files at once: see [Transcribing many files](queue.md).

## 2. Look at the result

```bash
howl tui meeting.json
```

You'll see the speakers on the left (with how long each talked and how many turns) and the transcript on the right, one sentence per line, each speaker in a colour. Move with the arrow keys.

| Key | What it does |
|---|---|
| **p** (or **Enter**) | Play the highlighted sentence. With the speaker list focused, plays a short sample of that speaker |
| **s** | Stop playing |
| **f** | Show only the highlighted speaker's lines; press again to show everyone |
| **Tab** | Switch between the speaker list and the transcript |
| **Esc** | Go back |

If the original recording has moved, pressing **p** opens the file browser so you can pick it; Howl plays it and **remembers the choice** in the transcript. **L** re-points it at a different file at any time. (`howl tui meeting.json --media PATH` still works.)

To open a transcript you made earlier, choose **Open a transcript…** (press **o**) on the main menu.

## 3. Name the speakers

Move to a line, press **p** to hear who it is, then press **n** and type their name. Howl saves that voice, and next time that person is recognised. Details and tips: [Speakers and voices](speakers.md).

## 4. Fix and tidy

- **e** edits a line's text; **g** gives it to a different speaker; **j** joins it to the next line; **T** tidies the whole transcript by joining runs of the same speaker into readable blocks.
- **Ctrl+Z** undoes anything; **Ctrl+Y** redoes.

See [Editing transcripts](editing.md).

## 5. Send it to your notes

Press **E** in the viewer to export into a note, pick a profile, type the meeting name and press **Ctrl+S**. To set that up the first time, see [Export profiles](profiles.md).

## Everything is saved as you go

Every edit is written to the `.json` straight away and the `.md`/`.srt` are refreshed. There's no Save button to forget. The first time you edit a result, Howl keeps the original as `meeting.json.orig`.
