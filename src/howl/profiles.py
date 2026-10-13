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
import shutil
import tomllib
from dataclasses import MISSING, dataclass, fields
from pathlib import Path

import tomlkit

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


def load_profiles_lenient(path: Path | None = None) -> tuple[dict[str, Profile], dict[str, str]]:
    """Like load_profiles, but one bad profile doesn't hide the rest: returns (valid profiles, {name: problem}).

    Used by the profile list screen, which has to show a broken profile precisely so it can be fixed. A file that isn't
    valid TOML at all still raises ProfileError, since there's nothing to list.
    """
    path = path or profiles_path()
    if not path.exists():
        return {}, {}
    try:
        tables = tomllib.loads(path.read_text()).get("profiles", {})
    except tomllib.TOMLDecodeError as e:
        raise ProfileError(f"{path}: not valid TOML: {e}") from None
    good: dict[str, Profile] = {}
    bad: dict[str, str] = {}
    for name, table in tables.items():
        try:
            good[name] = _from_table(name, table)
        except (ProfileError, TypeError) as e:
            bad[name] = str(e)
    return good, bad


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


# ---- editing the file (used by the TUI profile editor) ------------------------------
# tomlkit round-trips the file, so comments, ordering and untouched profiles survive a save.

def defaults() -> dict:
    """Every setting's default value, as it would be written in the file."""
    return {f.name: f.default for f in fields(Profile) if f.name not in ("name", "root") and f.default is not MISSING}


def raw_profile(name: str, path: Path | None = None) -> dict:
    """A profile's settings exactly as written in the file (no defaults filled in, no ~ expansion)."""
    path = path or profiles_path()
    if not path.exists():
        return {}
    return dict(tomllib.loads(path.read_text()).get("profiles", {}).get(name, {}))


def build_profile(name: str, values: dict) -> Profile:
    """Validate raw settings and return the Profile they describe (raises ProfileError). Writes nothing."""
    return _from_table(name.strip() or "unnamed", {k: v for k, v in values.items() if not (k in ("template", "heading") and not v)})


def unknown_settings(name: str, path: Path | None = None) -> list[str]:
    """Settings written in a profile that Howl doesn't know (typos, or from a newer version)."""
    known = {f.name for f in fields(Profile)} - {"name"}
    return sorted(set(raw_profile(name, path)) - known)


def save_profile(name: str, values: dict, path: Path | None = None, prune_unknown: bool = False) -> Path:
    """Create or update `[profiles.<name>]`, writing only what changed. Validates first; backs up to .bak.

    `values` holds raw settings. Optional text settings (template, heading) that are None or blank are removed.
    Settings equal to what the profile already has, or to the default for a new profile, aren't written.
    With `prune_unknown`, settings Howl doesn't recognise are removed from the profile's table (the editor does this,
    since its form can't show them and they would stop the profile from loading).
    """
    path = path or profiles_path()
    name = name.strip()
    if not name:
        raise ProfileError("a profile needs a name")
    clean = {k: v for k, v in values.items() if not (k in ("template", "heading") and not v)}
    _from_table(name, clean)                                    # raises ProfileError with a clear message
    text = path.read_text() if path.exists() else ""
    try:
        doc = tomlkit.parse(text)
    except tomlkit.exceptions.ParseError as e:
        raise ProfileError(f"{path} isn't valid TOML ({e}); fix it by hand, then save again") from None
    profiles = doc.get("profiles")
    if profiles is None:
        profiles = tomlkit.table(is_super_table=True)
        doc["profiles"] = profiles
    table = profiles.get(name)
    if table is None:
        table = tomlkit.table()
        profiles[name] = table
        baseline = {**defaults()}                               # new profile: only non-defaults (and root) are written
    else:
        baseline = {**defaults(), **table.unwrap()}             # existing: only changes are written
    for key, value in clean.items():
        if key == "root" or baseline.get(key, MISSING) != value:
            table[key] = value
    for key in ("template", "heading"):                         # blanked optional settings are removed
        if key not in clean and key in table:
            del table[key]
    if prune_unknown:
        known = {f.name for f in fields(Profile)} - {"name"}
        for key in [k for k in table if k not in known]:
            del table[key]
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(tomlkit.dumps(doc))
    return path


def delete_profile(name: str, path: Path | None = None) -> bool:
    path = path or profiles_path()
    if not path.exists():
        return False
    try:
        doc = tomlkit.parse(path.read_text())
    except tomlkit.exceptions.ParseError as e:
        raise ProfileError(f"{path} isn't valid TOML ({e}); fix it by hand first") from None
    profiles = doc.get("profiles")
    if profiles is None or name not in profiles:
        return False
    shutil.copy2(path, path.with_name(path.name + ".bak"))
    del profiles[name]
    path.write_text(tomlkit.dumps(doc))
    return True
