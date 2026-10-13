# Past transcripts

Every transcript Howl makes is remembered, so you can come back to it later to name speakers, fix mistakes, tidy it, or export it to your notes. Open **Past transcripts** from the main menu (press **p**).

```
 When              Recording                Speakers     Length  Notes                   Folder
 2026-10-13 11:57  2026-09-23 Weekly T3.mp4 4/6 named    18:01   2026-09-23 - Weekly.md  ~/transcripts
 2026-10-07 09:12  standup.mp4              3/3 named    22:40                           ~/transcripts
```

Newest first. For each one you can see how many of its speakers are named (so you can spot the ones that still need work), how long it is, and which note it was exported to.

## What gets listed

- Every transcription Howl makes from now on, whether you ran it from the menu, the queue or the command line.
- Anything you **open from disk** (**o** on this screen, or **Open a transcript…** on the main menu).
- Anything you **export**, even if it wasn't listed before.
- Transcripts you already have: press **i**, choose a folder, and Howl adds every Howl transcript it finds in it and below (other `.json` files are ignored). It's safe to do repeatedly; nothing is listed twice.

The list only *points at* the transcript files: it never copies or moves them. It's kept in `~/.local/share/howl/history.json`.

## Keys

| Key | What it does |
|---|---|
| **Enter** | Open the transcript in the viewer: edit, name speakers, tidy, play, export. When you come back the list shows what changed |
| **x** | Export the highlighted transcript to your notes right away |
| **d** | Remove it from this list. **The transcript files are not touched** |
| **i** | Add a folder of existing transcripts |
| **o** | Open a transcript from anywhere on disk (it's added to the list) |
| **/** | Filter: type part of a recording name, folder or note name. **Enter** returns to the list |
| **Esc** | Back to the menu |

## If a file has moved or been deleted

It stays on the list marked **(missing)** in red, so you know it's gone rather than silently losing track. Opening or exporting it explains why it can't; press **d** to take it off the list. If you moved it, open it from its new place with **o** and it's listed again.

## Transcribing something again

If you transcribe the same recording a second time, the new result replaces the old one in the list (with the new date), and Howl keeps the earlier result next to it as `NAME.json.previous`, so naming and edits you'd done aren't lost.
