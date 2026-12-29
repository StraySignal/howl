# Transcribing many files

Transcription uses every processor core (or the GPU), so Howl does one recording at a time and lines the rest up behind it. You can add as many as you like and walk away.

## The queue screen

Run `howl` to open the main menu, then choose **Transcribe many** (press **q**). This is the queue screen:

```
File or folder [ … ]    Output folder [ … ]
[ ~/recordings/…      ] [ blank = next to each recording ]
Whisper model           Language
[ small            ▼ ] [ auto-detect ]   [ Add to queue ]

 #  File          Model   Status    Export        Time
 1  mon-am.mp4    small   done      exported      18:42
 2  mon-pm.mp4    small   running   → meetings     3:10
 3  tue.mp4       small   queued
┌ Log: mon-pm.mp4 ──────────────────────────────┐
│ loading whisper model 'small' on cpu (int8)   │
│ transcribing (language=en, duration=2711s)    │
└───────────────────────────────────────────────┘
 [Cancel current]  [View result]  [Remove]
```

### Adding recordings

- Type or paste a path into **File or folder**. As you type a grey suggestion appears; press the **right arrow** to accept it.
- Press **Enter** (or click **Add to queue**) for the quick route: the recordings are queued straight away with the model, language and output folder shown on the form, and no export. The box clears so you can add another.
- Or click **…** to browse and choose several, and review them first (below).
- **A folder adds every recording inside it** (audio and video: mp4, mkv, mov, webm, avi, m4v, m4a, mp3, wav, flac, ogg, opus, aac), in name order. Only files directly in that folder are added, not subfolders.
- Files that **already have a result** (a `.json` with the same name, in the output folder or next to the recording) are skipped, and Howl tells you how many. So you can point it at the same folder again later and it only picks up the new recordings.
- **Output folder**: leave blank to put each result next to its recording, or choose a folder (the same suggestions apply; the folder is created if needed).
- **Whisper model** and **Language** apply to the recordings you add *at that moment*. You can add one batch with `small` and the next with `medium`; each job remembers its own.

### Browsing for files

Click **…** next to **File or folder** to browse instead of typing. It's a three-column browser:

```
┌ parent folder ┐┌ where you are ──────┐┌ the highlighted folder ┐
│ Desktop/      ││ client-a/           ││ week1/                 │
│ Documents/    ││ client-b/           ││ week2/                 │
│ recordings/ ◀ ││ ▶ interviews/       ││ intro.mp4              │
│ Videos/       ││ standup.mp4         ││ outro.mp4              │
└───────────────┘└─────────────────────┘└────────────────────────┘
```

- **Left column:** the folder one level up, with the folder you're in highlighted.
- **Middle column:** where you are now. **↑ ↓** move through it.
- **Right column:** a preview of whatever is highlighted: a folder's contents, or a file's size and date.
- **→** goes into the highlighted folder. **←** goes up a level (and highlights the folder you came from).
- **Enter** selects the highlighted item. A **folder** stands for the recordings inside it.
- **Space** marks the highlighted item and moves down, so you can tick several files (or folders) and then press Enter to queue them all. **a** marks every recording in the folder you're in (press again to unmark).
- **.** shows or hides hidden folders; **~** jumps to your home folder; **Esc** cancels.

The browser opens where the box points (or your home folder), and only shows folders and audio/video files. Everything you choose is queued with the model, language and output folder currently shown on the form.

The **…** next to **Output folder** opens the same browser showing only folders: **Enter** picks the highlighted folder, or **c** picks the folder you're standing in (handy in a brand-new empty folder).

### Choosing an output folder and an export profile for each file

When you choose recordings with the **…** browser, a review screen opens before anything is queued:

```
 #  File              Output             Profile    Meeting name
 1  standup.mp4       ~/transcripts      meetings   Standup
 2  client-call.mp4   ~/transcripts      meetings   Client call
 3  interview.mp4     next to recording  -          -
```

Each row has its own **Output** folder and **Profile**. Rows start with the output folder from the form and no profile. Press **Enter** (or **Ctrl+S**, or click **Add to queue**) when you're happy.

| Key | What it does |
|---|---|
| **o** | Choose this file's output folder (opens the browser; **Enter** picks the highlighted folder, **c** the one you're in) |
| **p** | Choose this file's export profile, or "(no export)" |
| **t** | Set this file's meeting name (used to name the note and the audio file) |
| **O** / **P** | Set the output folder / profile for **every** file at once |
| **d** | **Same as the file above**: copy the previous row's output folder and profile onto this one |
| **D** | **Fill down**: copy this row's output folder and profile onto every row below |
| **r** | Reset this row to the form's defaults |
| **x** | Take this file out of the batch |
| **Esc** | Go back without queuing anything |

Common ways to use it:

- *Everything the same:* press **O** and **P** once.
- *Mostly the same, one different:* **O**/**P** for all, then **o**/**p** on the odd one.
- *A run that matches the file above:* **d** on each row, or set the first row and press **D** to fill the rest.
- *Different destinations per file:* set each row with **o**, **p** and **t**.

**What a profile does here.** A file with a profile is **exported to your notes automatically as soon as its transcription finishes**, using the profile's folder, template, heading and audio settings ([Export profiles](profiles.md)). The meeting name starts as the recording's file name without any date stamp (`2026-09-23 Weekly T3.mp4` becomes "Weekly T3"; a file named only by a timestamp becomes "Recording"), so rename those with **t**. A file with no profile is only transcribed.

That first export is of the raw transcript: speakers Howl recognises are named, the rest appear as `SPEAKER_00` and so on. You can open the result afterwards, name speakers, fix and tidy it, and press **E** to export again with the same title: the earlier block is **replaced**, not duplicated. See [Export profiles](profiles.md#exporting-again).

The **Export** column on the queue screen shows how each one is going: `→ meetings` (waiting), `exporting…`, `exported` or `export failed` (select the job to read why in its log). A failed export never marks the transcription as failed, and it doesn't stop the queue.

If you have no profiles yet, the review screen tells you how to make one: open any finished result, press **E**, and use **Create example profile** or **New profile**.

### Watching and managing jobs

| Status | Meaning |
|---|---|
| `QUEUED` (grey) | Waiting its turn |
| `RUNNING` (violet) | In progress; the **Time** column counts up |
| `DONE` (white) | Finished; the result files are written |
| `FAILED` (pink) | Something went wrong; select it and read the log |
| `CANCELLED` (grey) | You stopped it |

- **Select a job** (arrow keys) to see *its* log underneath. The title of the log box names the job.
- **Cancel current** stops the running job. The queue carries on with the next one.
- **View result** (or press **Enter** on a finished job) opens it in the [viewer](editing.md) *while the others keep running*.
- **Open result…** opens the file browser (showing only `.json` transcripts) so you can open a transcript made earlier, in a previous session or from the command line. It starts in the folder of the latest finished job, else your output folder. Press **Esc** to come back to the queue.
- **Remove** takes a queued, finished or failed job off the list. It can't remove the running one; cancel it first. Removing a finished job doesn't delete its files.
- The header shows a summary such as `queue: 1 running, 2 queued, 3 done`.

### Good to know

- **The queue lives in memory.** If you quit (**Ctrl+Q**, or **x** on the menu) while something is running or waiting, Howl asks first; if you go ahead, the running job is stopped and the queued ones are forgotten. Results of jobs that had finished are already on disk. Re-add the folder later and the finished ones are skipped.
- A failed job doesn't stop the queue.
- Closing the terminal window also ends it. For a long batch, run Howl somewhere that won't be closed or put to sleep (a laptop that sleeps will pause the work).
- **Esc** goes back to the menu, and **the queue keeps running** while you're elsewhere (the menu shows how many are running, waiting or done). Come back with **q** and everything is still listed.
- Start the screen with a folder already filled in: `howl tui ~/recordings`.

## From the command line

Several files in one command:

```bash
howl mon-am.mp4 mon-pm.mp4 tue.mp4
```

They're processed one after another in the same way, and each result is written as soon as it's done. Every option from [Getting started](getting-started.md) works (`--model`, `--out-dir`, `--language`, …).

A whole folder tree:

```bash
find ~/recordings -name '*.mp4' -print0 | xargs -0 howl --out-dir ~/transcripts
```

(Results with the same file name from different folders would overwrite each other in one output folder; leave `--out-dir` off to keep each result beside its recording.)

## How long will it take?

Roughly: on a laptop CPU, about as long as the recordings themselves with the `small` model (an 18-minute recording took about 21 minutes in testing). Bigger models are slower; a recent NVIDIA GPU should be much faster, though that hasn't been measured. The first job after installing is slower while the system warms up. See [Hardware and models](hardware-and-models.md).
