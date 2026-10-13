# Export profiles: sending transcripts into your notes

An **export profile** tells Howl where a transcript goes and how it's written: which folder, what the note is called, which template to use, under which heading, whether to extract the audio and link it, and what the transcript looks like. Set one up once and exporting a meeting is a few keystrokes.

It's built for Obsidian, but it only writes ordinary markdown files, so it works with any notes folder.

## What an export does

For a meeting called "Weekly T3" recorded on 2026-09-23, with the profile used in the example below, it:

1. works out the note: `Meetings/2026/2026-09/2026-09-23 - Weekly T3.md` (creating folders as needed);
2. extracts the recording's audio to a small file, `Recordings/2026-09-23 - Weekly T3.m4a`;
3. if the note **doesn't exist**, creates it from your template; if it **does exist**, leaves everything in it alone;
4. inserts a block under the heading you chose: the audio link, then a collapsed "Transcript" box with the transcript;
5. optionally adds the speakers' names to the note's `people:` list.

Nothing is written until you confirm, and you see exactly what will happen first.

## Set up a profile

### From the main menu (easiest)

- **New export profile** (press **n** on the menu) opens the form straight away.
- **Export profiles** (press **e**) lists every profile you have: its notes folder, the note path pattern, the mode, the template and the audio setting. On that list:

| Key | What it does |
|---|---|
| **Enter** or **e** | Edit the highlighted profile |
| **n** | New profile |
| **c** | Copy the highlighted profile under a new name (a quick way to make a variation) |
| **d** | Delete it (asks first; a copy of the file is kept as `profiles.toml.bak`; notes you've already exported aren't affected) |
| **Esc** | Back to the menu |

A profile with a mistake in it (a typo in `profiles.toml`, say) is **still listed**, in red, with what's wrong, so you can open it and fix it or delete it. Opening one resets any invalid dropdown value to its default and tells you, and saving removes settings Howl doesn't recognise.

### From the viewer

1. Open any transcript in the viewer, or run `howl tui meeting.json`.
2. Press **E** (export).
3. If you have no profiles yet, choose **Create example profile**; otherwise choose **New profile** (it starts as a copy of the current one).

### Filling in the form

4. Fill in the form. The **vault folder, template, audio folder and note path** have a **…** button that opens the file browser, so you never need to type a path (see below). The status line at the bottom shows an **example note path** and whether your template file was found, and turns red with a plain explanation if something is invalid, so you can't save a broken profile.
5. Give it a name (for example `meetings`) and press **Ctrl+S**.

**Choosing paths with the browser.** Click **…** beside a path setting:

| Setting | What **…** does |
|---|---|
| Vault / notes folder | Pick the folder. One under your home folder is stored as `~/…` so the profile works on any computer |
| Template | Pick a file (`.md`, `.markdown` or `.txt`). It opens beside the current template and is stored relative to the vault, or as a full path if it's outside it |
| Audio folder | Pick a folder inside the vault; it's stored relative to it (`.` for the vault folder itself) |
| Note path | Pick the **folder part** of the pattern. The placeholders after it are kept: choosing `Inbox/Calls` for `Meetings/{yyyy}/{date} - {title}.md` gives `Inbox/Calls/{yyyy}/{date} - {title}.md` |

The relative ones need the vault folder set first (they're relative to it), and a folder outside the vault is refused with a message. See [Transcribing many files](queue.md#browsing-for-files) for the browser's keys.

The same screen has **Edit profile** and **Delete**. To save a variation, open **Edit profile**, change the name, and save: the original is kept.

`howl setup` also offers to create a profile when you set up a new computer.

### The file way

```bash
howl profile init       # writes a commented example to ~/.config/howl/profiles.toml
howl profile list       # your profiles
howl profile show meetings
```

Edit `~/.config/howl/profiles.toml` in any editor. The editor and the file are interchangeable; the screen keeps your comments and formatting when it saves.

## A worked example

```toml
[profiles.meetings]
root = "~/Obsidian/Work"                                    # your vault; every other path is relative to it
note_path = "Meetings/{yyyy}/{yyyy}-{mm}/{date} - {title}.md"
template = "templates/Meeting.md"                           # used only when the note doesn't exist yet
heading = "Notes"                                           # put the transcript under this heading
placement = "end"                                           # at the end of that section
audio_dir = "Recordings"
people_property = "people"                                  # add named speakers to the note's people list
```

Everything you leave out takes its default (listed below).

## Settings

| Setting | Default | What it does |
|---|---|---|
| `root` | *(required)* | Your vault or notes folder. `~` is allowed. All paths below are inside it |
| `note_path` | `{date} - {title}.md` | Where the note lives. Must end in `.md`. See placeholders below |
| `mode` | `auto` | `auto`: add to the note if it exists, otherwise create it. `new`: only ever create (refuse if it exists). `inject`: only add to an existing note (refuse if it doesn't) |
| `template` | none | A template file (relative to `root`, or absolute) used when creating a new note |
| `heading` | none (end of note) | The heading to put the transcript under: `"Notes"`, or `"## Notes"` to pin the level when several share a name |
| `placement` | `end` | `start`: right under the heading. `end`: at the end of that heading's section (after anything under sub-headings too). `before`: just above the heading |
| `audio` | `true` | Extract the audio and link it |
| `audio_dir` | `Recordings` | Folder for the audio files |
| `audio_name` | `{date} - {title}` | Audio file name, without the extension |
| `audio_format` | `m4a` | `m4a` or `mp3` |
| `audio_bitrate` | `48k` | Small mono speech quality: about 7 MB for 18 minutes |
| `audio_position` | `before` | Put the audio link `before` or `after` the transcript |
| `line_format` | `{speaker} **{time}** {text}` | How each line looks (see below) |
| `callout` | `true` | Wrap the transcript in a collapsible Obsidian callout |
| `callout_title` | `Transcript` | The callout's title |
| `callout_collapsed` | `true` | Start collapsed |
| `markers` | `true` | Hidden comments around the block so a re-export replaces it (see below) |
| `people_property` | *(off)* | Front matter list to add named speakers to, e.g. `people` |
| `people_link` | `[[{name}]]` | How each person is written there |

### Placeholders

Usable in `note_path`, `audio_dir` and `audio_name`:

| Placeholder | Example |
|---|---|
| `{yyyy}` `{mm}` `{dd}` | `2026` `09` `23` |
| `{date}` | `2026-09-23` |
| `{time}` | `10-00` (hour-minute) |
| `{title}` | the meeting name you type |
| `{source}` | the recording's file name without its extension |

The **date** comes from the recording's file name when it looks like `2026-09-23 10-00-34.mp4` (the format screen recorders use), otherwise from the file's modified time. You can change it when you export. The **title** is cleaned of characters that aren't allowed in file names or that break Obsidian links (`\ / : * ? " < > | # ^ [ ]`).

## Where in the note the transcript goes

Say your template has these headings and you chose `heading = "Notes"`:

```
# Agenda
- 
# Notes
- 
# Actions
- 
```

| `placement` | Result |
|---|---|
| `start` | the block is inserted right below `# Notes`, above the empty bullet |
| `end` *(default)* | the block goes after the last line of the Notes section, just before `# Actions` |
| `before` | the block goes above `# Notes` |

No `heading` means the block is added at the very end of the note. If the heading you asked for isn't in the note or template, the export stops and lists the headings that *are* there, so nothing lands in the wrong place. In the export screen you pick from the real headings, so this can't happen.

A heading's "section" runs until the next heading of the same or higher level, so choosing a top-level heading with sub-headings under it places the block after those too.

## Templates

When Howl **creates** a note it starts from your template file. These are filled in:

- `{{title}}`, `{{date}}`, `{{time}}`, `{{source}}`
- `<% moment().format("YYYY-MM-DD") %>`, the common Templater date line, filled in with **the recording's date** (it understands `YYYY`, `YY`, `MM`, `DD`, `HH`, `mm`, `ss`).

**Other Templater code can't run** outside Obsidian (for example `<%* … %>` blocks or `tp.file.title`). Howl copies it into the note unchanged and warns you. If your template relies on that, use this workflow instead: create the note in Obsidian first (so Templater runs as usual), then export into it: with `mode = "auto"` Howl sees the note exists and just adds the transcript, leaving everything else untouched.

## Audio

The recording's audio is extracted to a **small mono file** (AAC in an `.m4a` by default), and linked with an Obsidian embed: `![[2026-09-23 - Weekly T3.m4a]]`, which Obsidian shows as an audio player. For an 18-minute recording that's about 7 MB, versus 45 MB for the original video. If the audio file already exists, it's reused and never overwritten. If the original recording can't be found, the export carries on without audio and warns you.

## How the transcript looks

The default is a collapsed callout:

```
<!-- howl:begin 2026-09-23 10-00-34 -->
![[2026-09-23 - Weekly T3.m4a]]
> [!note]- Transcript
> Alice **00:00:02** Welcome everyone, let's get started.
> Bob **00:00:09** Thanks. First item is the migration.
<!-- howl:end 2026-09-23 10-00-34 -->
```

- Each line uses `line_format`. Its placeholders are `{speaker}` (their name, or `SPEAKER_nn` if unnamed), `{time}` and `{text}`. For example `{time} {speaker}: {text}` gives `00:00:02 Alice: Welcome…`.
- `callout = false` writes plain lines instead.
- Join and tidy the transcript before exporting ([Editing](editing.md)) to get one timecode per block instead of one per sentence.

## People

Set `people_property = "people"` and Howl adds the **named** speakers who actually spoke to the note's `people:` list in its front matter, as `[[Name]]` links (change the form with `people_link`). It:

- skips anyone already in the list (it ignores quotes, `|aliases` and capitals, so `"[[Alice|Al]]"` counts as Alice);
- follows the list's existing indentation and always quotes new entries;
- creates the property if the note doesn't have it;
- leaves the note alone, with a warning, if the property is written in a form it doesn't recognise (such as an inline list `people: [a, b]`) or if the note has no front matter.

Use the **Add speakers to people** checkbox in the export screen, or `--people` / `--no-people` on the command line.

## Exporting automatically after transcribing

You don't have to transcribe first and export later. From the command line:

```bash
howl meeting.mp4 --export-profile meetings --title "Weekly T3"
howl mon.mp4 tue.mp4 wed.mp4 --export-profile meetings      # one note each, named from each file's name
```

Each file is exported as soon as its transcription finishes. `--export-profile` is checked **before** anything slow starts, so a typo in the profile name fails in a second. `--title` names one note, so it can only be used with a single file; with several files each note's name comes from its recording's file name (minus any date stamp; a timestamp-only name becomes "Recording"). A failed export keeps the transcript, carries on with the other files, and makes the command exit with status 1; retry that one with `howl export`. The queue screen does the same thing per file: see [Choosing an output folder and an export profile for each file](queue.md#choosing-an-output-folder-and-an-export-profile-for-each-file).

## Exporting

**In the viewer:** press **E**.

1. Choose the **profile**.
2. Type the **meeting name**. Names you've used before appear as a grey suggestion; press the **right arrow** to accept.
3. Check the **date**, the **heading** (a list of the headings that are really in the note or template) and the **placement**, and tick or untick audio and people.
4. Read the **preview**. It's the real plan: which file will be created or changed, where the audio goes, any warnings, and the first lines of what will be written.
5. Press **Ctrl+S** (or **Enter** in the title field).

**From the command line:**

```bash
howl export meeting.json -p meetings -t "Weekly T3" --dry-run   # show what would happen, write nothing
howl export meeting.json -p meetings -t "Weekly T3"             # asks before writing; -y skips the question
```

Other options: `--date 2026-09-23`, `--note PATH` (write into this exact note), `--heading "Notes"` (use `--heading ""` for "end of note"), `--placement start|end|before`, `--audio/--no-audio`, `--people/--no-people`, `--media PATH` (the original recording if Howl can't find it).

## Exporting again

Edited the transcript afterwards, or named more speakers? Just export again with the same title. Because the block is wrapped in the hidden `<!-- howl:begin/end -->` comments, Howl **replaces** the earlier block in place instead of adding a second one. Anything you wrote around it is untouched. (If you set `markers = false`, re-exporting would add a second copy, so leave them on unless you have a reason.)

## Safety

- **Creating** a note never overwrites one: if a note appears at that path between the preview and the write, Howl stops.
- **Changing** an existing note first saves a copy of it in `~/.local/share/howl/backups/` (outside your vault, named with the time).
- Only the transcript block (and the `people:` entries, if enabled) are changed in an existing note; the rest of the note is left exactly as it was.
- A note path that tries to escape the root folder (for example with `..`) is refused.
- The audio is extracted first; if that fails, the note isn't touched.

## Several profiles

Make as many as you like, for example `meetings`, `client-calls` and `interviews`, each with its own folder pattern, template and heading. Pick one in the export screen, or with `-p NAME`.
