# How Howl works

## What happens to a recording

```
recording ─▶ Whisper ─▶ the words, with times
         └▶ pyannote ─▶ who spoke when, plus a voice fingerprint per speaker
                          │
                          ▼
              words matched to speakers, cut into sentences
                          │
                          ▼
          result file (.json), plus .md and .srt you can read
                          │
        you review and fix it in the viewer (name people, tidy)
                          │
                          ▼
         export into a note (and a small audio file) using a profile
```

1. **Reading the recording.** `ffmpeg` converts any audio or video file to plain mono audio. Your original file is never modified.
2. **Transcribing** (Whisper, via faster-whisper). This produces the words and a timestamp for every word. Bigger Whisper models are more accurate and slower; see [Hardware and models](hardware-and-models.md).
3. **Working out who spoke** (pyannote). This splits the audio into speaker turns, labelled `SPEAKER_00`, `SPEAKER_01` and so on, and computes a **voice fingerprint** for each one. This is the slow part on a CPU.
4. **Putting them together.** Each word is given to the speaker talking at that moment, and the result is cut into **sentences**. Each sentence becomes one *section* with its own timecode.
5. **Naming.** Howl compares each speaker's voice fingerprint with the people it already knows. A good match gets that person's name automatically; the rest stay as `SPEAKER_nn` until you name them.

Everything runs on your computer. The only network use is downloading the models the first time and checking your Hugging Face login.

## The files it makes

For a recording called `meeting.mp4`, in the same folder (or the output folder you choose):

| File | What it is |
|---|---|
| `meeting.json` | **The real result.** Sentences, times, speakers and their voice fingerprints. Everything else is made from it. |
| `meeting.md` | A readable transcript |
| `meeting.srt` | Subtitles, if you want them |
| `meeting.json.orig` | Appears the first time you edit: an untouched copy of what Howl originally produced |
| `meeting.json.previous` | Appears if you transcribe the same recording again: the earlier result, with your naming and edits, kept instead of overwritten |

You edit the `.json` (through the viewer); the `.md` and `.srt` are re-written automatically after each edit. Don't edit the `.md` by hand, because the next edit regenerates it.

## Sections and sentences

By default every sentence is its own section, with its own timecode. That's the most precise, but it can look choppy ("Yeah." on its own line). You can **join** sentences into larger blocks, one timecode per block, and **split** them back apart whenever you like. See [Editing transcripts](editing.md).

## How speaker recognition works

A *voice fingerprint* is a list of numbers describing how a voice sounds. Two recordings of the same person produce similar fingerprints; different people produce different ones.

- When you name a speaker, Howl saves that fingerprint under the name in your **speaker library**.
- On the next recording, each speaker's fingerprint is compared with everyone in the library. If the similarity is high enough (0.5 on a scale where 1.0 is identical; that cut-off is a starting guess and can be changed with `--threshold`), the speaker is named automatically.
- A person can't be matched to two speakers in one recording, and a name you set by hand is never overwritten by automatic matching.
- The more recordings you name someone in, the better they're recognised, because their fingerprint is averaged over all the samples.

The library stores only fingerprints, never audio. Each sample remembers which result and speaker it came from, so if you rename or clear a speaker, exactly that sample is replaced or removed and a mistake doesn't leave junk behind.

See [Speakers and voices](speakers.md) for the how-to.

## Limits to expect

- **Overlapping speech** (people talking over each other) is the hardest case; words near the overlap can land on the wrong speaker. A typical symptom is a one-word fragment ("I") attributed to someone else, just before the real sentence. You can fix these by hand.
- **Similar voices** can be confused or merged into one speaker, and one person can sometimes be split into two speakers. There's a [merge](speakers.md#when-one-person-shows-up-as-two-speakers) for that.
- **Very short speech** (a few seconds) may not give enough audio for a reliable fingerprint. Howl says so and doesn't save a voice for that speaker.
- **Speed.** On a laptop CPU, the `small` model with speaker separation takes roughly as long as the recording (an 18-minute meeting took about 21 minutes in testing). A recent NVIDIA GPU should be much faster, but that hasn't been measured yet. The first run after installing is slower while the system warms up.
