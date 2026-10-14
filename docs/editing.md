# Editing transcripts

Open a result in the viewer with `howl tui meeting.json`, or select a finished job in the [queue](queue.md) and press Enter.

## How a transcript is laid out

Each line is a **section**: one speaker, one timecode, and one or more sentences. A new transcript has one sentence per section, which is precise but can look choppy:

```
00:00:09 Alex: I
00:00:09 Sam: think we should move the deadline.
00:00:13 Sam: Oh, that
00:00:15 Jo: does make sense.
00:00:17 Jo: Yeah.
```

Editing lets you fix words and speakers, and join sentences into blocks with a single timecode.

Everything you do is **saved immediately** to the `.json`, and the `.md`/`.srt` are rewritten. The first edit also keeps the original as `meeting.json.orig`.

## Keys

| Key | What it does |
|---|---|
| **e** | Edit the highlighted line's text |
| **g** | Give the line to a different speaker (or a new one, or the **crowd**) |
| **j** | Join the line with the next one (same speaker only) |
| **J** | Join the speaker's whole run of consecutive lines |
| **u** | Split a joined line back into sentences |
| **d** | Delete the highlighted line |
| **D** | Delete the speaker's whole run of consecutive lines around it |
| **T** | Tidy the whole transcript into blocks of up to N words (a pause over 2 seconds also starts a new block) |
| **A** | Join all turns: every speaker's consecutive lines become one line, with no word or pause limit |
| **Ctrl+Z** / **Ctrl+Y** | Undo / redo |
| **f** | Show only the highlighted speaker's lines |
| **n a x r m** | Naming and matching speakers: see [Speakers](speakers.md) |

## Fix the words

Press **e**, change the text, press **Enter**. If you keep the same number of sentences (a typo fix), the sentence timings are kept. If you add or remove sentences, the times are re-estimated across the line.

## Give a line to a different speaker

Press **g** and choose a speaker from the list, or **(new speaker)** for someone Howl missed. If that leaves the old speaker with no lines at all, they're removed from the speaker list.

This is the fix for the common boundary glitch where the first word of someone's sentence lands on the previous speaker:

1. Highlight the stray fragment ("I") and press **g**, choose the right speaker.
2. Press **j** to join it with the rest of the sentence.

## Join and split

- **j** joins the highlighted line with the *next* one. They must be the same speaker. If the next line is someone else, Howl tells you (give it to the right speaker first). Joining happens between neighbours in the full transcript, even when you've filtered to one speaker with **f**.
- **J** joins the highlighted line with every following line by the same speaker, until someone else speaks. That's one whole turn.
- A joined line shows the **first sentence's timecode** and all the text. Repeat to build bigger blocks.
- **u** splits a joined line back into its sentences, with their original times. Nothing is lost by joining.
- **Crowd.** For chatter that doesn't matter to the meeting (side conversations, people talking over each other, a room before it starts), press **g** and choose **(crowd: unimportant chatter)**, or press **m** on a whole speaker and merge them into it. The lines show up as "Crowd". The crowd is not a person: it can't be named, it has no voice, it never goes into the speaker library or matches anyone, and it is never added to a note's `people` list. It is created when you first use it and disappears when it has no lines left. Give a line to someone else with **g** to take it back out. **Ctrl+Z** undoes any of this.
- **d** deletes the highlighted line (a sentence or a joined block), and **D** deletes that speaker's whole turn: the highlighted line plus the same speaker's lines on either side of it. Use it for hallucinated text, small talk you don't want in the notes, or a stretch of someone else's call. **Ctrl+Z** brings it back. A speaker left with no lines is removed from the speaker list, and their voice samples leave the library, just as when you give away their last line. The last remaining line can't be deleted.

## Tidy everything at once

**T** asks for a maximum number of words per block (default 80), then joins each speaker's consecutive sentences into blocks of up to that size. A block also ends at a **pause longer than 2 seconds**, so a long monologue still comes out as several readable paragraphs and a long silence starts a new one. On an 18-minute meeting this took 273 lines down to 106.

**A** (join all turns) does the same with no limits: every speaker's run of consecutive lines becomes a single line, however long it is and however long the pauses are. Typing `all` at the **T** prompt does the same. Use **T** when you want readable paragraphs, **A** when you want one block per turn.

From the command line: `howl tidy meeting.json --max-words 80 --max-gap 2`, or `howl tidy meeting.json --all` to join whole turns.

Tidy is a single undo step, so it's safe to try different sizes.

## Undo

**Ctrl+Z** undoes the last change and **Ctrl+Y** redoes it, as many steps as you like (the last 100). This covers speaker naming too: undoing a naming also removes the voice it saved to the library.

Undo history lasts while the result is open; closing the viewer clears it.

## Getting the original back

The file `meeting.json.orig` is the transcript exactly as Howl first made it, before any edits. To discard all your edits, copy it back over `meeting.json`. (The `.md` and `.srt` will look out of date until your next edit or export.)

## Older transcripts

Transcripts made by early versions of Howl (before sentence-level lines) are converted to one line per sentence when you open them. The file on disk isn't rewritten until you make an edit.
