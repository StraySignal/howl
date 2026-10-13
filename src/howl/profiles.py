"""Export profiles: where a transcript goes and how it's written.

Stored in ~/.config/howl/profiles.toml (XDG_CONFIG_HOME respected), one table per profile:

    [profiles.meetings]
    root = "~/Obsidian/Work"
    note_path = "980 - Meetings/{yyyy}/{yyyy}-{mm}/{date} - {title}.md"
    ...

Path patterns may use {yyyy} {mm} {dd} {date} {time} {title} {source}; paths are relative to `root`.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

MODES = ("auto", "new", "inject")
PLACEMENTS = ("start", "end", "before")
AUDIO_POSITIONS = ("before", "after")
AUDIO_FORMATS = ("m4a", "mp3")
PATH_KEYS = ("yyyy", "mm", "dd", "date", "time", "title", "source")
LINE_KEYS = ("speaker", "time", "text")


class ProfileError(ValueError):
    pass


def profiles_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "howl" / "profiles.toml"


@dataclass
class Profile:
    name: str
    root: Path
    note_path: str = "{date} - {title}.md"
    mode: str = "auto"                # auto: inject if the note exists, else create; or force "new" / "inject"
    template: str | None = None       # template file (relative to root, or absolute) used when creating a note
    heading: str | None = None        # heading to place the transcript under ("Notes" or "## Notes")
    placement: str = "end"            # start (under the heading), end (of its section), before (the heading)
    audio: bool = True                # extract the audio and embed it
    audio_dir: str = "Recordings"
    audio_name: str = "{date} - {title}"
    audio_format: str = "m4a"
    audio_bitrate: str = "48k"
    audio_position: str = "before"    # embed before or after the transcript
    line_format: str = "{speaker} **{time}** {text}"
    callout: bool = True              # wrap the transcript in an Obsidian callout
    callout_title: str = "Transcript"
    callout_collapsed: bool = True
    markers: bool = True              # hidden comments around the block so re-exporting replaces it
    people_property: str = ""         # front matter list to add named speakers to, e.g. "people" ("" = off)
    people_link: str = "[[{name}]]"   # how each person is written there

    def validate(self) -> None:
        def one_of(field: str, allowed: tuple[str, ...]) -> None:
            if getattr(self, field) not in allowed:
                raise ProfileError(f"profile {self.name!r}: {field} must be one of {', '.join(allowed)} "
                                   f"(got {getattr(self, field)!r})")

        one_of("mode", MODES)
        one_of("placement", PLACEMENTS)
        one_of("audio_position", AUDIO_POSITIONS)
        one_of("audio_format", AUDIO_FORMATS)
        for field, keys in (("note_path", PATH_KEYS), ("audio_name", PATH_KEYS), ("audio_dir", PATH_KEYS),
                            ("line_format", LINE_KEYS)):
            try:
                getattr(self, field).format(**{k: "x" for k in keys})
            except (KeyError, IndexError, ValueError) as e:
                raise ProfileError(f"profile {self.name!r}: bad {field} {getattr(self, field)!r} "
                                   f"(allowed placeholders: {', '.join('{' + k + '}' for k in keys)}); {e!r}") from None
        try:
            self.people_link.format(name="x")
        except (KeyError, IndexError, ValueError) as e:
            raise ProfileError(f"profile {self.name!r}: bad people_link {self.people_link!r} (use {{name}}); {e!r}") from None
        if not self.note_path.endswith(".md"):
            raise ProfileError(f"profile {self.name!r}: note_path should end in .md")

    def template_file(self) -> Path | None:
        if not self.template:
            return None
        p = Path(self.template).expanduser()
        return p if p.is_absolute() else self.root / p


def _from_table(name: str, table: dict) -> Profile:
    known = {f.name for f in fields(Profile)} - {"name"}
    unknown = sorted(set(table) - known)
    if unknown:
        raise ProfileError(f"profile {name!r}: unknown setting(s): {', '.join(unknown)}")
    if "root" not in table:
        raise ProfileError(f"profile {name!r}: 'root' is required (the vault or notes folder)")
    kwargs = dict(table)
    kwargs["root"] = Path(str(kwargs["root"])).expanduser()
    p = Profile(name=name, **kwargs)
    p.validate()
    return p


def load_profiles(path: Path | None = None) -> dict[str, Profile]:
    path = path or profiles_path()
    if not path.exists():
        return {}
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ProfileError(f"{path}: not valid TOML: {e}") from None
    return {name: _from_table(name, table) for name, table in data.get("profiles", {}).items()}


def get_profile(name: str, path: Path | None = None) -> Profile:
    profiles = load_profiles(path)
    if name not in profiles:
        have = ", ".join(sorted(profiles)) or "none yet (run `howl profile init`)"
        raise ProfileError(f"no profile {name!r}; have: {have}")
    return profiles[name]


EXAMPLE = '''# howl export profiles. One table per profile; see README for every setting.
# Placeholders in paths: {yyyy} {mm} {dd} {date} {time} {title} {source}

[profiles.meetings]
root = "~/Obsidian/Work"                                   # your vault; every path below is relative to it
note_path = "980 - Meetings/{yyyy}/{yyyy}-{mm}/{date} - {title}.md"
mode = "auto"                                              # inject if the note exists, else create from the template
template = "999 - Resources/templates/Meeting Template.md" # used only when the note doesn't exist yet
heading = "Notes"                                          # put the transcript under this heading ("## Notes" pins the level)
placement = "end"                                          # start (under it) | end (of its section) | before (it)
audio = true
audio_dir = "999 - Resources/Recordings"
audio_name = "{date} - {title}"                            # file name without extension
audio_format = "m4a"                                       # m4a | mp3
audio_bitrate = "48k"                                      # small, speech-quality mono
audio_position = "before"                                  # embed before or after the transcript
line_format = "{speaker} **{time}** {text}"                # placeholders: {speaker} {time} {text}
callout = true                                             # collapsed "> [!note]- Transcript" callout
people_property = "people"                                 # add named speakers to this front matter list ("" = off)
people_link = "[[{name}]]"                                 # how each person is written
'''


def init_example(path: Path | None = None) -> Path:
    """Write the commented example profile file. Never overwrites one that has content (a blank file is fine)."""
    path = path or profiles_path()
    if path.exists() and path.read_text().strip():
        raise ProfileError(f"{path} already exists; edit it instead")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(EXAMPLE)
    return path
