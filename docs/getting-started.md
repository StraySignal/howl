# Getting started

Run `howl` and you get the **main menu**. Everything is reached from there, by pressing the letter next to an item (or arrow keys and **Enter**), and **Esc** always goes back:

| Key | Item | What it's for |
|---|---|---|
| **t** | Transcribe a recording | One file; choose where the files go, or export into your notes |
| **q** | Transcribe many | A queue, each file with its own folder or profile |
| **p** | Past transcripts | Reopen, edit, name speakers, export: [Past transcripts](past-transcripts.md) |
| **o** | Open a transcript… | Pick one from disk |
| **s** | Speaker library | Who Howl knows; rename, remove, move: [Speakers](speakers.md) |
| **e** / **n** | Export profiles / New export profile | [Export profiles](profiles.md) |
| **c** | Settings & health check | Model, GPU, what's installed: [Hardware and models](hardware-and-models.md) |
| **u** | Guided setup | Re-run the setup wizard |
| **?** / **x** | Help / Quit | |


This takes you from a recording to a named, tidied transcript. It assumes Howl is [installed](installation.md) and `howl setup` has been run.

## 1. Transcribe a recording

**With the menu** (easiest): run `howl`, choose **Transcribe a recording** (press **t**), and fill in the form:

| Field | What it's for |
|---|---|
| **Recording** | Type or paste a path (the right arrow accepts the grey suggestion), or click **…** to browse |
| **Save the transcript files in** | A folder of your choice; blank means next to the recording. Click **…** to browse for it |
| **Markdown / Subtitles / Plain text** | Which readable files to write. The `.json` (the real result) is always written |
| **Also export into your notes with** | Optional: pick an [export profile](profiles.md) and the transcript is filed into your notes as soon as it's done. Then give the **meeting name** (it starts as the recording's file name, minus a date stamp) |
| **Whisper model**, **Language**, **Min / Max speakers** | The model to use (your default is preselected), the language (blank detects it), and how many people were speaking if you know |

Press **Start** (or **Ctrl+S**). A progress screen shows the status and a live log; when it's done, **Open transcript** takes you straight to the viewer. You can leave with **Esc** at any time: the transcription carries on in the background, and the menu shows it.

If a transcript of that recording already exists where it's going to be saved, Howl asks before replacing it, and keeps the old one as `NAME.json.previous` so your naming and edits aren't lost.

To transcribe a whole folder, or several files in one go, use **Transcribe many** (press **q** on the menu): see [Transcribing many files](queue.md).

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
howl meeting.mp4 --export-profile meetings       # also file it into your notes
```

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

To come back to a transcript later, choose **Past transcripts** (press **p**) on the main menu: see [Past transcripts](past-transcripts.md).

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
