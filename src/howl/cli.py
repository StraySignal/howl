"""howl command line interface.

  howl                               open the interactive TUI
  howl tui [FILE]                    same; FILE pre-fills the form, or opens a result .json
                                     (p play, n name, a accept, m merge, e edit, g reassign, j/J join, T tidy, u split, E export)
  howl FILE...                       shorthand for `howl transcribe FILE...`
  howl transcribe FILE...            transcribe + diarize + auto-label known speakers
  howl show RESULT.json              who is who (talk time + sample lines)
  howl name RESULT.json LABEL NAME   name a speaker; enrolls their voice for next time
  howl export RESULT.json -p PROFILE -t TITLE   write the transcript into a note (see README: profiles)
  howl profile [list|show NAME|init]   manage export profiles
  howl tidy RESULT.json              join consecutive same-speaker sentences into blocks
  howl setup                         guided setup for a new machine (hardware, models, logins, notes export)
  howl doctor                        check this machine and install; recommends model / GPU use
  howl config [show|set KEY VALUE]   default model / device / compute type
  howl merge RESULT.json SRC DST     fold speaker SRC into DST (same person split in two)
  howl relabel RESULT.json...        re-run library matching (after enrolling new people)
  howl speakers [list|remove NAME|export FILE|import FILE]   manage / move the speaker library
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import formats, history
from .library import DEFAULT_THRESHOLD, SpeakerLibrary
from .session import Session, apply_library, write_outputs


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def cmd_transcribe(args) -> int:
    from . import pipeline
    from .audio import decoded_wav

    from .config import ConfigError, effective

    try:
        cfg = effective()
    except ConfigError as e:
        raise SystemExit(str(e))
    # Check the export request before the slow part, so a typo costs seconds, not a whole transcription.
    if args.export_profile:
        from .profiles import ProfileError, get_profile
        try:
            get_profile(args.export_profile)
        except ProfileError as e:
            raise SystemExit(str(e))
    if args.title and not args.export_profile:
        raise SystemExit("--title is only used with --export-profile")
    if args.title and len(args.files) > 1:
        raise SystemExit("--title names one note, but several files were given. Leave it off to name each note from its "
                         "recording's file name, or run howl once per file.")
    export_failures = 0
    model = args.model or cfg["model"]
    device = pipeline.resolve_device(args.device or cfg["device"])
    compute_type = pipeline.default_compute_type(device, args.compute_type or cfg["compute_type"])
    lib = SpeakerLibrary()
    out_dir = Path(args.out_dir) if args.out_dir else None
    fmts = [f.strip() for f in args.formats.split(",") if f.strip()]
    bad = [f for f in fmts if f not in formats.RENDERERS]
    if bad:
        raise SystemExit(f"unknown format(s): {', '.join(bad)} (choose from md, txt, srt)")

    for src in map(Path, args.files):
        if not src.is_file():
            log(f"skip: {src} not found")
            continue
        dest_dir = out_dir or src.parent
        dest_dir.mkdir(parents=True, exist_ok=True)
        json_path = dest_dir / (src.stem + ".json")
        log(f"== {src}")
        with decoded_wav(src) as wav:
            words, lang = pipeline.transcribe_words(wav, model, args.language, log, device, compute_type)
            turns, embeddings = pipeline.diarize(wav, args.min_speakers, args.max_speakers, log, device)
        labels = sorted({t["speaker"] for t in turns})
        result = {
            "source": src.name, "source_path": str(src.resolve()), "model": model, "device": device, "compute_type": compute_type, "language": lang,
            "speakers": {l: {"name": None, "score": None, "manual": False} for l in labels},
            "embeddings": embeddings,
            "utterances": pipeline.merge(words, turns),
        }
        apply_library(result, lib, args.threshold)
        if json_path.exists():   # re-transcribing would otherwise destroy any naming and edits in the old result
            kept = json_path.with_name(json_path.name + ".previous")
            shutil.copy2(json_path, kept)
            log(f"kept the earlier result as {kept.name}")
        write_outputs(result, json_path, fmts)
        history.record(json_path, src.name, model)
        named = [f"{l}={i['name']}" for l, i in result["speakers"].items() if i["name"]]
        log(f"wrote {json_path} (+{', '.join(fmts)}); recognised: {', '.join(named) or 'nobody'}")
        if args.export_profile:
            from .export import ExportError, default_title, export_result
            try:
                for line in export_result(json_path, args.export_profile, args.title or default_title(src), media=src):
                    log(line)
            except (ExportError, ProfileError, OSError, ValueError) as e:
                log(f"export failed: {e} (the transcript was saved; run `howl export` to retry)")
                export_failures += 1
    return 1 if export_failures else 0


def open_session(path: str) -> Session:
    try:
        return Session(Path(path))
    except (OSError, ValueError) as e:
        raise SystemExit(str(e))


def cmd_tui(args) -> int:
    from .tui import main as tui_main  # imported lazily: Textual isn't needed for plain CLI use

    return tui_main(args.file, args.media)


def cmd_show(args) -> int:
    session = open_session(args.result)
    for label in session.labels():
        s = session.stats(label)
        who = s["name"] or "(unnamed)"
        extra = f" score={s['score']}" if s["score"] else ""
        print(f"{label}: {who}{extra}  {s['talk'] / 60:.1f} min, {s['turns']} sections")
        secs = [x for x in session.sections if x["speaker"] == label]
        for x in sorted(secs, key=lambda x: len(x["text"]), reverse=True)[:2]:
            print(f"    [{formats._ts(x['start'])}] {x['text'][:120]}")
    return 0


def cmd_name(args) -> int:
    session = open_session(args.result)
    if args.label not in session.speakers:
        raise SystemExit(f"no speaker {args.label!r}; have: {', '.join(session.speakers)}")
    if args.no_enroll:
        session.speakers[args.label].update(name=args.name, score=None, manual=True)
        session.save()
        log(f"{args.label} is now {args.name} (not enrolled)")
    else:
        log(session.rename(args.label, args.name))
    return 0


def cmd_merge(args) -> int:
    session = open_session(args.result)
    for label in (args.src, args.dst):
        if label not in session.speakers:
            raise SystemExit(f"no speaker {label!r}; have: {', '.join(session.speakers)}")
    log(session.merge(args.src, args.dst))
    return 0


def cmd_profile(args) -> int:
    from dataclasses import asdict

    from .profiles import ProfileError, get_profile, init_example, load_profiles, profiles_path

    try:
        if args.action == "init":
            print(f"wrote an example profile to {init_example()} (edit it for your vault)")
        elif args.action == "show":
            if not args.name:
                raise SystemExit("usage: howl profile show NAME")
            for k, v in asdict(get_profile(args.name)).items():
                print(f"{k} = {v}")
        else:
            profiles = load_profiles()
            for name, p in profiles.items():
                print(f"{name}  ({p.mode}, {p.root})")
            if not profiles:
                print(f"no profiles yet; run `howl profile init` ({profiles_path()})")
    except ProfileError as e:
        raise SystemExit(str(e))
    return 0


def cmd_export(args) -> int:
    from .export import ExportError, execute, plan_export, recording_time
    from .profiles import ProfileError, get_profile

    try:
        session = Session(Path(args.result), Path(args.media) if args.media else None)
        profile = get_profile(args.profile)
        when = None
        if args.date:  # new date, keeping the recording's time of day
            d = datetime.strptime(args.date, "%Y-%m-%d")
            when = recording_time(session).replace(year=d.year, month=d.month, day=d.day)
        plan = plan_export(session, profile, args.title, when, note=Path(args.note).expanduser() if args.note else None,
                           heading=args.heading, placement=args.placement, audio=args.audio, people=args.people)
        verb = {"create": "create", "inject": "add the transcript to", "replace": "replace the earlier transcript in"}[plan.action]
        print(f"will {verb}: {plan.note}")
        if plan.audio_dst:
            print(f"audio: {plan.audio_dst}" + (" (already exists, will be reused)" if plan.audio_exists else ""))
        if plan.action != "replace" and plan.heading:
            print(f"placement: {plan.placement} of heading {plan.heading!r}")
        if plan.people_added:
            print(f"people: adding {', '.join(plan.people_added)}")
        for w in plan.warnings:
            print(f"warning: {w}")
        shown = plan.block[:10]
        print("--- block" + (f" (first {len(shown)} of {len(plan.block)} lines)" if len(shown) < len(plan.block) else ""))
        print("\n".join(shown))
        if args.dry_run:
            return 0
        if not args.yes and input("write this? [y/N] ").strip().lower() not in ("y", "yes"):
            print("cancelled")
            return 1
        for line in execute(plan):
            print(line)
    except (ProfileError, ExportError, OSError, ValueError) as e:
        raise SystemExit(str(e))
    return 0


def cmd_tidy(args) -> int:
    session = open_session(args.result)
    log(session.join_all_turns() if args.all else session.tidy(args.max_words, args.max_gap))
    return 0


def cmd_setup(args) -> int:
    from .setup_wizard import main as setup_main

    return setup_main(args.yes, args.skip_downloads, args.skip_selftest)


def cmd_doctor(args) -> int:
    from .doctor import main as doctor_main

    return doctor_main(offline=args.offline)


def cmd_update(args) -> int:
    from .update import main as update_main

    return update_main(check=args.check, yes=args.yes)


def cmd_config(args) -> int:
    from .config import ConfigError, config_path, effective, load_config, save_config

    try:
        if args.action == "set":
            if not args.key or args.value is None:
                raise SystemExit("usage: howl config set KEY VALUE")
            save_config({args.key: args.value})
            print(f"{args.key} = {args.value}  ({config_path()})")
        else:
            written = load_config()
            for k, v in effective().items():
                print(f"{k} = {v}" + ("" if k in written else "   (default)"))
    except ConfigError as e:
        raise SystemExit(str(e))
    return 0


def cmd_relabel(args) -> int:
    for p in args.results:
        log(f"{p}: {open_session(p).rematch(args.threshold)}")
    return 0


def cmd_speakers(args) -> int:
    import json

    lib = SpeakerLibrary()
    if args.action == "remove":
        if not args.name:
            raise SystemExit("usage: howl speakers remove NAME")
        print("removed" if lib.remove(args.name) else f"no such speaker: {args.name}")
        return 0
    if args.action == "rename":
        if not args.name or not args.new:
            raise SystemExit("usage: howl speakers rename OLD NEW")
        try:
            n = lib.rename(args.name, args.new)
        except KeyError:
            raise SystemExit(f"no such speaker: {args.name}")
        except ValueError as e:
            raise SystemExit(str(e))
        print(f"{args.name} is now {args.new.strip()} ({n} voice samples). Existing transcripts keep the name they were given.")
        return 0
    if args.action == "export":
        if not args.name:
            raise SystemExit("usage: howl speakers export FILE")
        if not lib.people:
            raise SystemExit("the speaker library is empty, nothing to export")
        Path(args.name).write_text(json.dumps(lib.export_data()))
        n = sum(len(v) for v in lib.people.values())
        print(f"exported {len(lib.people)} people ({n} voice samples) to {args.name}")
        print("note: this file holds voice fingerprints of the people in it; treat it as sensitive and don't share it widely")
        return 0
    if args.action == "import":
        if not args.name:
            raise SystemExit("usage: howl speakers import FILE")
        try:
            people, samples = lib.merge_from(json.loads(Path(args.name).read_text()))
        except (OSError, ValueError) as e:
            raise SystemExit(f"can't import {args.name}: {e}")
        print(f"imported: {people} new people, {samples} new voice samples" if samples else "nothing new in that file")
        return 0
    for n in lib.names() or []:
        print(f"{n}  ({lib.sample_count(n)} samples)")
    if not lib.names():
        print(f"library is empty ({lib.path})")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="howl", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("transcribe", help="transcribe + diarize audio/video files")
    t.add_argument("files", nargs="+")
    t.add_argument("--model", help="whisper model: tiny, base, small, medium, distil-large-v3, large-v3-turbo, large-v3, or parakeet-tdt-0.6b-v3 (Apple GPU only) (default: your setting, else small)")
    t.add_argument("--device", choices=["auto", "cpu", "cuda", "mps"], help="where to run (default: your setting, else auto = GPU if usable)")
    t.add_argument("--compute-type", choices=["auto", "int8", "int8_float16", "float16", "float32"], help="numeric precision (default: auto)")
    t.add_argument("--language", help="force language code, e.g. en (default: auto-detect)")
    t.add_argument("--min-speakers", type=int)
    t.add_argument("--max-speakers", type=int)
    t.add_argument("--out-dir", help="where to write results (default: next to each input)")
    t.add_argument("--formats", default="md,srt", help="comma list of md,txt,srt (json is always written)")
    t.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="min cosine similarity to auto-label")
    t.add_argument("--export-profile", metavar="PROFILE",
                   help="export each transcript into your notes with this profile as soon as it's done (see `howl profile list`)")
    t.add_argument("--title", help="meeting name for that export (one file only; default: from the recording's file name)")
    t.set_defaults(func=cmd_transcribe)

    ui = sub.add_parser("tui", help="interactive terminal UI")
    ui.add_argument("file", nargs="?", help="input file to pre-fill, or a result .json to browse")
    ui.add_argument("--media", help="original recording for playback (if not found automatically)")
    ui.set_defaults(func=cmd_tui)

    s = sub.add_parser("show", help="summarise speakers in a result")
    s.add_argument("result")
    s.set_defaults(func=cmd_show)

    n = sub.add_parser("name", help="name a speaker and enroll their voice")
    n.add_argument("result")
    n.add_argument("label", help="e.g. SPEAKER_01")
    n.add_argument("name")
    n.add_argument("--no-enroll", action="store_true", help="rename only; don't touch the library")
    n.set_defaults(func=cmd_name)

    ex = sub.add_parser("export", help="write the transcript into a note using an export profile")
    ex.add_argument("result")
    ex.add_argument("-p", "--profile", required=True)
    ex.add_argument("-t", "--title", required=True, help="meeting name, used in the note and audio file names")
    ex.add_argument("--date", help="YYYY-MM-DD (default: from the recording)")
    ex.add_argument("--note", help="write into this exact note instead of the profile's path pattern")
    ex.add_argument("--heading", help="heading to place the transcript under (overrides the profile; \"\" = end of note)")
    ex.add_argument("--placement", choices=["start", "end", "before"], help="where, relative to the heading")
    ex.add_argument("--audio", action=argparse.BooleanOptionalAction, default=None, help="extract and embed the audio")
    ex.add_argument("--people", action=argparse.BooleanOptionalAction, default=None,
                    help="add named speakers to the note's people list (default: the profile's people_property)")
    ex.add_argument("--media", help="original recording (if not found automatically)")
    ex.add_argument("--dry-run", action="store_true", help="show what would happen, write nothing")
    ex.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")
    ex.set_defaults(func=cmd_export)

    pr = sub.add_parser("profile", help="list, show or create export profiles")
    pr.add_argument("action", nargs="?", default="list", choices=["list", "show", "init"])
    pr.add_argument("name", nargs="?")
    pr.set_defaults(func=cmd_profile)

    td = sub.add_parser("tidy", help="join consecutive same-speaker sentences into blocks")
    td.add_argument("result")
    td.add_argument("--max-words", type=int, default=80, help="most words in one block (default 80)")
    td.add_argument("--max-gap", type=float, default=2.0, help="longest pause inside a block, in seconds (default 2)")
    td.add_argument("--all", action="store_true", help="join every speaker's whole turn (no word or pause limit)")
    td.set_defaults(func=cmd_tidy)

    su = sub.add_parser("setup", help="guided setup for a new machine")
    su.add_argument("-y", "--yes", action="store_true", help="accept every default without prompting")
    su.add_argument("--skip-downloads", action="store_true", help="don't pre-download models")
    su.add_argument("--skip-selftest", action="store_true", help="don't run the end-to-end self-test")
    su.set_defaults(func=cmd_setup)

    dr = sub.add_parser("doctor", help="check this machine and install; recommend a model and GPU use")
    dr.add_argument("--offline", action="store_true", help="skip the checks that need the network")
    dr.set_defaults(func=cmd_doctor)

    up = sub.add_parser("update", help="get the newest version of Howl")
    up.add_argument("--check", action="store_true", help="only say whether there is a newer version")
    up.add_argument("-y", "--yes", action="store_true", help="don't ask first")
    up.set_defaults(func=cmd_update)

    cf = sub.add_parser("config", help="show or set default model / device / compute type")
    cf.add_argument("action", nargs="?", default="show", choices=["show", "set"])
    cf.add_argument("key", nargs="?")
    cf.add_argument("value", nargs="?")
    cf.set_defaults(func=cmd_config)

    mg = sub.add_parser("merge", help="merge one speaker into another")
    mg.add_argument("result")
    mg.add_argument("src", help="speaker to fold away, e.g. SPEAKER_03")
    mg.add_argument("dst", help="speaker to keep, e.g. SPEAKER_01")
    mg.set_defaults(func=cmd_merge)

    r = sub.add_parser("relabel", help="re-apply the speaker library to existing results")
    r.add_argument("results", nargs="+")
    r.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    r.set_defaults(func=cmd_relabel)

    sp = sub.add_parser("speakers", help="list or remove people in the speaker library")
    sp.add_argument("action", nargs="?", default="list", choices=["list", "remove", "rename", "export", "import"])
    sp.add_argument("name", nargs="?", help="person to remove or rename, or the file for export / import")
    sp.add_argument("new", nargs="?", help="the new name (for rename)")
    sp.set_defaults(func=cmd_speakers)

    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv:
        argv = ["tui"]  # bare `howl` opens the TUI
    # `howl meeting.mp4` is shorthand for `howl transcribe meeting.mp4`
    elif argv[0] not in sub.choices and argv[0] not in ("-h", "--help"):
        argv.insert(0, "transcribe")
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
