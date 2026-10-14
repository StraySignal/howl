"""Plan and perform an export: transcript into a note, audio extracted next to it.

`plan_export` reads but never writes (so a CLI dry run and the TUI preview are free);
`execute` does the writing. A note is never overwritten wholesale: creating refuses to clobber an
existing file, and changing an existing note first saves a backup copy outside the vault.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import history, notes
from .formats import _ts
from .profiles import Profile
from .session import Session

_BAD_FILENAME = re.compile(r'[\\/:*?"<>|#^\[\]]')  # not allowed in file names, or break Obsidian links


class ExportError(ValueError):
    pass


def safe_name(s: str) -> str:
    s = " ".join(_BAD_FILENAME.sub("", s).split()).strip(" .")
    if not s:
        raise ExportError("the title is empty once characters that can't go in a file name are removed")
    return s


def recording_time(session: Session) -> datetime:
    """When the recording was made: from its file name (2026-09-23 10-00-34.mp4), else file time, else now."""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})(?:[ T_](\d{2})[-:.](\d{2})(?:[-:.](\d{2}))?)?", session.result.get("source", ""))
    if m:
        y, mo, d, h, mi, s = (int(g) if g else 0 for g in m.groups())
        try:
            return datetime(y, mo, d, h, mi, s)
        except ValueError:
            pass
    media = session.media_path()
    return datetime.fromtimestamp(media.stat().st_mtime) if media else datetime.now()


def _values(title: str, when: datetime, source: str, *, filename: bool) -> dict[str, str]:
    return {"yyyy": f"{when:%Y}", "mm": f"{when:%m}", "dd": f"{when:%d}", "date": f"{when:%Y-%m-%d}",
            "time": f"{when:%H-%M}", "title": safe_name(title) if filename else title.strip(), "source": source}


def _under_root(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ExportError(f"{relative!r} points outside {root}")
    return path


def source_stem(session: Session) -> str:
    return Path(session.result.get("source", session.path.stem)).stem


def note_path_for(profile: Profile, title: str, when: datetime, source: str) -> Path:
    return _under_root(profile.root, profile.note_path.format(**_values(title, when, source, filename=True)))


_DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}\s*-\s*")


def known_titles(profile: Profile, limit: int = 5000) -> list[str]:
    """Meeting names already used under the profile's note folder, most frequent first (for autocomplete).

    Looks under the part of note_path before its first {placeholder}, and strips a leading "YYYY-MM-DD - ".
    """
    literal = profile.note_path.split("{", 1)[0]
    base = profile.root / literal.rsplit("/", 1)[0] if "/" in literal else profile.root  # the folder part only
    counts: dict[str, int] = {}
    if base.is_dir():
        for i, f in enumerate(base.rglob("*.md")):
            if i >= limit:
                break
            title = _DATE_PREFIX.sub("", f.stem).strip()
            if title:
                counts[title] = counts.get(title, 0) + 1
    return sorted(counts, key=lambda t: (-counts[t], t.casefold()))


def available_headings(session: Session, profile: Profile, title: str, when: datetime) -> list[notes.Heading]:
    """Headings in the note this export would go into (existing note, else the template)."""
    source = source_stem(session)
    try:
        note = note_path_for(profile, title, when, source)
    except (ExportError, KeyError, ValueError):
        return []
    if note.exists():
        return notes.parse_headings(note.read_text())
    template = profile.template_file()
    if template and template.is_file():
        text, _ = notes.apply_placeholders(template.read_text(), _values(title, when, source, filename=False), when)
        return notes.parse_headings(text)
    return []


def transcript_lines(session: Session, profile: Profile) -> list[str]:
    lines = [profile.line_format.format(speaker=session.display_name(s["speaker"]), time=_ts(s["start"]), text=s["text"])
             for s in session.sections]
    if not profile.callout:
        return lines
    sign = "-" if profile.callout_collapsed else "+"
    return [f"> [!note]{sign} {profile.callout_title}"] + [f"> {l}" for l in lines]


def build_block(session: Session, profile: Profile, key: str, audio_file: str | None) -> list[str]:
    body = transcript_lines(session, profile)
    embed = [f"![[{audio_file}]]"] if audio_file else []
    parts = embed + body if profile.audio_position == "before" else body + embed
    return [notes.begin_marker(key), *parts, notes.end_marker(key)] if profile.markers else parts


@dataclass
class ExportPlan:
    profile: Profile
    title: str
    when: datetime
    note: Path
    action: str                      # create | inject | replace (re-export over a previous block)
    text: str                        # the note as it will be written
    block: list[str]
    audio_src: Path | None = None
    audio_dst: Path | None = None
    heading: str | None = None
    placement: str = "end"
    warnings: list[str] = field(default_factory=list)
    people_added: list[str] = field(default_factory=list)   # entries added to the people list (empty if none)
    result_path: Path | None = None                         # the transcript this plan exports (for the history list)

    @property
    def audio_exists(self) -> bool:
        return bool(self.audio_dst and self.audio_dst.exists())


def speaker_names(session: Session) -> list[str]:
    """Names of the named speakers who actually speak, in order of first appearance."""
    out: list[str] = []
    for sec in session.sections:
        info = session.speakers.get(sec["speaker"]) or {}
        name = None if info.get("crowd") else info.get("name")     # the crowd is never a person to link
        if name and name not in out:
            out.append(name)
    return out


def plan_export(session: Session, profile: Profile, title: str, when: datetime | None = None, *,
                note: Path | None = None, heading: str | None = None, placement: str | None = None,
                audio: bool | None = None, people: bool | None = None) -> ExportPlan:
    """Work out what an export would do. Reads the template / existing note; writes nothing."""
    when = when or recording_time(session)
    heading = (heading if heading is not None else profile.heading) or None   # "" means: no heading, end of note
    placement = placement or profile.placement
    source = source_stem(session)
    key = source.replace("--", "-")
    warnings: list[str] = []

    root = profile.root
    note_path = note or note_path_for(profile, title, when, source)
    exists = note_path.exists()
    if profile.mode == "new" and exists:
        raise ExportError(f"{note_path.name} already exists (mode is 'new'; use mode 'auto' or 'inject' to add to it)")
    if profile.mode == "inject" and not exists:
        raise ExportError(f"{note_path} doesn't exist (mode is 'inject'; create the note first, or use mode 'auto')")

    # audio
    want_audio = profile.audio if audio is None else audio
    audio_src = audio_dst = None
    if want_audio:
        audio_src = session.media_path()
        if audio_src is None:
            warnings.append("original recording not found: audio skipped (use --media to point at it)")
        else:
            adir = _under_root(root, profile.audio_dir.format(**_values(title, when, source, filename=True)))
            stem = safe_name(profile.audio_name.format(**_values(title, when, source, filename=True)))
            audio_dst = adir / f"{stem}.{profile.audio_format}"
    block = build_block(session, profile, key, audio_dst.name if audio_dst else None)

    try:
        if exists:
            current = note_path.read_text()
            text, replaced = notes.replace_marked(current, key, block)
            action = "replace" if replaced else "inject"
            if not replaced:
                text = notes.insert_block(current, block, heading, placement)
        else:
            action = "create"
            template = profile.template_file()
            if template is None:
                base = ""
            elif not template.is_file():
                raise ExportError(f"template not found: {template}")
            else:
                base, templater = notes.apply_placeholders(
                    template.read_text(), _values(title, when, source, filename=False), when)
                if templater:
                    warnings.append("the template has Templater tags (<% %>) that Howl can't run; they'll be copied as-is."
                                    " Create the note in Obsidian first, then export into it (inject).")
            if base.strip():
                text = notes.insert_block(base, block, heading, placement)  # no heading set: appended at the end
            else:
                text = "\n".join(block) + "\n"
    except notes.HeadingNotFound as e:
        raise ExportError(str(e)) from None

    people_added: list[str] = []
    want_people = bool(profile.people_property) if people is None else people
    if want_people:
        names = speaker_names(session)
        if names:
            text, people_added, problem = notes.add_to_list_property(
                text, profile.people_property or "people", [profile.people_link.format(name=n) for n in names])
            if problem:
                warnings.append(f"people not added: {problem}")
        else:
            warnings.append("people not added: no speakers have names yet")

    return ExportPlan(profile, title, when, note_path, action, text, block, audio_src, audio_dst,
                      heading, placement, warnings, people_added, session.path)


def extract_audio(src: Path, dst: Path, fmt: str, bitrate: str) -> None:
    """Small mono speech-quality copy of the recording's audio."""
    if shutil.which("ffmpeg") is None:
        raise ExportError("ffmpeg not found. Install it: sudo apt install ffmpeg")
    codec = ["-c:a", "aac", "-movflags", "+faststart"] if fmt == "m4a" else ["-c:a", "libmp3lame"]
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f"{dst.stem}.howl-tmp{dst.suffix}")
    done = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "24000",
                           *codec, "-b:a", bitrate, str(tmp)], capture_output=True, text=True)
    if done.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise ExportError(f"ffmpeg failed extracting audio: {done.stderr.strip()[-300:]}")
    os.replace(tmp, dst)


def backup_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "howl" / "backups"


def execute(plan: ExportPlan) -> list[str]:
    """Do it. Audio first, so a failure there leaves the note untouched. Returns status lines."""
    msgs = []
    if plan.audio_src and plan.audio_dst:
        if plan.audio_exists:
            msgs.append(f"audio already exists, reusing {plan.audio_dst.name}")
        else:
            extract_audio(plan.audio_src, plan.audio_dst, plan.profile.audio_format, plan.profile.audio_bitrate)
            msgs.append(f"audio: {plan.audio_dst} ({plan.audio_dst.stat().st_size / 1e6:.1f} MB)")
    plan.note.parent.mkdir(parents=True, exist_ok=True)
    if plan.action == "create":
        try:
            with open(plan.note, "x") as f:     # "x": fail rather than overwrite if it appeared since planning
                f.write(plan.text)
        except FileExistsError:
            raise ExportError(f"{plan.note.name} appeared while exporting; nothing written, run again") from None
        msgs.append(f"created {plan.note}")
    else:
        backups = backup_dir()
        backups.mkdir(parents=True, exist_ok=True)
        saved = backups / f"{datetime.now():%Y%m%d-%H%M%S} {plan.note.name}"
        shutil.copy2(plan.note, saved)
        tmp = plan.note.with_name(plan.note.name + ".howl-tmp")
        tmp.write_text(plan.text)
        os.replace(tmp, plan.note)
        msgs.append(f"{'replaced the earlier transcript in' if plan.action == 'replace' else 'added transcript to'} "
                    f"{plan.note} (backup: {saved})")
    if plan.result_path is not None:
        history.record_export(plan.result_path, plan.note)
    return msgs


_LEADING_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[ T_-]+\d{2}[-.:]\d{2}(?:[-.:]\d{2})?)?[\s_-]*")


def default_title(recording: Path, fallback: str = "Recording") -> str:
    """A starting meeting name from a recording's file name, minus a leading date/time stamp.

    "2026-09-23 10-00-34.mp4" -> "Recording" (nothing left); "2026-09-23 Weekly T3.mp4" -> "Weekly T3".
    """
    name = _LEADING_DATE.sub("", recording.stem).replace("_", " ")
    return " ".join(name.split()) or fallback


def export_result(result_path: Path, profile_name: str, title: str, media: Path | None = None) -> list[str]:
    """Export a finished result with a named profile (no UI). Returns status lines, warnings first.

    Raises ProfileError / ExportError / OSError / ValueError on problems; the caller reports them.
    """
    from .profiles import get_profile

    session = Session(result_path, media)
    plan = plan_export(session, get_profile(profile_name), title)
    return [f"warning: {w}" for w in plan.warnings] + execute(plan)
