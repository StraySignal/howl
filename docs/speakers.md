# Speakers and voices

Howl separates the speakers in a recording on its own, but it can't know their *names* until you tell it once. After that it recognises them.

## Name a speaker

In the [viewer](getting-started.md#2-look-at-the-result):

1. Move to one of their lines and press **p** to hear them (or switch to the speaker list with **Tab** and press **p** to hear a short sample: their three longest turns).
2. Press **n**. A box asks for the name. Names you've used before appear as a grey suggestion; press the **right arrow** to accept one, so the same person is always spelled the same way.
3. Press **Enter**.

The speaker list now shows the name, and the **Match** column says `set`. Howl saved this voice under that name: **next time that person speaks in any recording, they're named automatically.**

`n` acts on the speaker under the cursor in the speaker list, or on the speaker of the highlighted line if you're in the transcript.

> Spell names consistently. "Alexandra Reed" and "Alex" are two different people to Howl. Use the form you want in your notes: names are used in the transcript lines, and in the `people:` list if you've turned that on in a profile.

## What the Match column tells you

| Match shows | Meaning |
|---|---|
| a number like `0.81` | Named automatically because their voice matched someone in your library; 1.0 would be identical. Not yet confirmed by you |
| `set` | You named (or confirmed) them |
| empty | Not named |

For an automatic match you can:

- **a, accept**: "yes, that's them". Keeps the name and adds this recording's voice as another sample, which makes future matching more reliable.
- **x, not them**: clears the name and stops automatic matching for that speaker in this result.
- Do nothing; the name still appears in the transcript.

**r, re-match** re-runs matching against the whole library. Use it on an older transcript after you've since named people elsewhere.

## Training it over time

There's no separate "training" step: every time you name or accept a speaker you add a sample of that voice. A few habits make recognition good:

- **Name everyone you can in the first few recordings.** Each person needs at least one sample to be recognised.
- **Confirm correct matches with `a`.** More samples from different recordings (different rooms, different microphones) make a person's voice more robust.
- **Correct wrong matches with `x`, then name the right person.** Don't leave a wrong match in place.
- **Check before naming.** If a speaker's lines sound like two different people, the diarization mixed them. Play the lines; reassign the strays ([Editing](editing.md#give-a-line-to-a-different-speaker)) before naming, so you don't teach Howl a blend of two voices.
- **Very short speech isn't enough.** If a speaker talked for only a few seconds, Howl can't compute a reliable fingerprint; it says so ("no voice data, not enrolled") and the name only applies to this transcript.
- **Mistakes are cheap.** **Ctrl+Z** undoes a naming, including the voice saved to the library. Renaming a speaker replaces the voice you'd saved for that speaker instead of adding a second one.

The recognition cut-off is 0.5 (similarity, where 1.0 is identical). It's a starting guess. If you get too many wrong matches, raise it; if people aren't being recognised, lower it. Set it with `--threshold` on `howl transcribe` or `howl relabel`.

## When one person shows up as two speakers

Sometimes Howl splits one person into two labels (`SPEAKER_02` and `SPEAKER_05`, same voice). Put the cursor on the one to remove and press **m**, then choose the speaker to merge it into. Their lines move across, and their two voice fingerprints are averaged (weighted by how much each talked). If both were named, the destination's name wins. It's one **Ctrl+Z** away from undone.

The reverse problem (two people merged into one label) can't be split automatically. Give the lines that belong to someone else to another speaker, one at a time with **g**.

## The speaker library screen

Choose **Speaker library** on the main menu (press **s**) to see everyone Howl knows by voice:

```
 Person   Voice samples   From recordings
 Alice                 4                3
 Bob                   1                -
```

**Voice samples** is how many examples of their voice Howl holds; **From recordings** is how many different transcripts those came from (a dash means samples with no recorded source, from an early version or an import). Press **Enter** on a person to see which recordings.

| Key | What it does |
|---|---|
| **r** | **Rename** the person. If the new name already exists, Howl asks and then combines the two |
| **d** | **Remove** them and their voice samples (asks first) |
| **x** | **Export** the whole library: pick a folder, then a file name (default `howl-voices.json`) |
| **i** | **Import** a library exported from another computer. Safe to repeat |
| **Esc** | Back to the menu |

Renaming or removing here changes the **library only**. Transcripts you've already named keep the names they were given (open one and rename the speaker there to change it), and removing someone just means Howl won't recognise their voice automatically from now on.

## From the command line

```bash
howl show meeting.json                       # who is who: talk time and sample lines per speaker
howl name meeting.json SPEAKER_01 "Alice"    # name a speaker and save the voice
howl name meeting.json SPEAKER_01 "Alice" --no-enroll    # rename without touching the library
howl relabel old1.json old2.json             # re-match older results against the library
howl merge meeting.json SPEAKER_05 SPEAKER_02            # fold SPEAKER_05 into SPEAKER_02
howl speakers                                # list everyone in the library, with sample counts
howl speakers rename "Bob" "Robert"          # rename a person (combines if "Robert" exists)
howl speakers remove "Alice"                 # forget a person entirely
```

## Moving the library between computers

```bash
howl speakers export voices.json
howl speakers import voices.json             # safe to repeat
```

## Privacy

The library holds voice fingerprints, numbers that identify how a person sounds, in `~/.local/share/howl/speakers.json`. No audio is stored in it. These are still personal data about the people you record: keep the file private, and be careful where you copy an export.
