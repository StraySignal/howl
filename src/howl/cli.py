"""howl command line interface.

  howl                               open the interactive TUI
  howl tui [FILE]                    same, optionally with an input file pre-filled
  howl FILE...                       shorthand for `howl transcribe FILE...`
  howl transcribe FILE...            transcribe + diarize + auto-label known speakers
  howl show RESULT.json              who is who (talk time + sample lines)
  howl name RESULT.json LABEL NAME   name a speaker; enrolls their voice for next time
  howl relabel RESULT.json...        re-run library matching (after enrolling new people)
  howl speakers [list|remove NAME]   manage the speaker library
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import formats
from .library import DEFAULT_THRESHOLD, SpeakerLibrary


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def write_outputs(result: dict, json_path: Path, fmts: list[str]) -> None:
    json_path.write_text(json.dumps(result, indent=1))
    for f in fmts:
        json_path.with_suffix("." + f).write_text(formats.RENDERERS[f](result))


def apply_library(result: dict, lib: SpeakerLibrary, threshold: float) -> None:
    """Fill in names for speakers the library recognises. Never overwrites names set by hand."""
    matches = lib.match(result["embeddings"], threshold)
    for label, info in result["speakers"].items():
        if info.get("manual"):
            continue
        hit = matches.get(label)
        info["name"], info["score"] = (hit[0], round(hit[1], 3)) if hit else (None, None)


def cmd_transcribe(args) -> int:
    from . import pipeline
    from .audio import decoded_wav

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
            words, lang = pipeline.transcribe_words(wav, args.model, args.language, log)
            turns, embeddings = pipeline.diarize(wav, args.min_speakers, args.max_speakers, log)
        labels = sorted({t["speaker"] for t in turns})
        result = {
            "source": src.name, "model": args.model, "language": lang,
            "speakers": {l: {"name": None, "score": None, "manual": False} for l in labels},
            "embeddings": embeddings,
            "utterances": pipeline.merge(words, turns),
        }
        apply_library(result, lib, args.threshold)
        write_outputs(result, json_path, fmts)
        named = [f"{l}={i['name']}" for l, i in result["speakers"].items() if i["name"]]
        log(f"wrote {json_path} (+{', '.join(fmts)}); recognised: {', '.join(named) or 'nobody'}")
    return 0


def load_result(path: str) -> tuple[Path, dict]:
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"{p} not found")
    return p, json.loads(p.read_text())


def existing_formats(json_path: Path) -> list[str]:
    return [f for f in formats.RENDERERS if json_path.with_suffix("." + f).exists()]


def cmd_tui(args) -> int:
    from .tui import main as tui_main  # imported lazily: Textual isn't needed for plain CLI use

    return tui_main(args.file)


def cmd_show(args) -> int:
    _, result = load_result(args.result)
    for label, info in result["speakers"].items():
        utts = [u for u in result["utterances"] if u["speaker"] == label]
        talk = sum(u["end"] - u["start"] for u in utts)
        who = info["name"] or "(unnamed)"
        extra = f" score={info['score']}" if info.get("score") else ""
        print(f"{label}: {who}{extra}  {talk / 60:.1f} min, {len(utts)} turns")
        for u in sorted(utts, key=lambda u: len(u["text"]), reverse=True)[:2]:
            print(f"    [{formats._ts(u['start'])}] {u['text'][:120]}")
    return 0


def cmd_name(args) -> int:
    path, result = load_result(args.result)
    if args.label not in result["speakers"]:
        raise SystemExit(f"no speaker {args.label!r}; have: {', '.join(result['speakers'])}")
    result["speakers"][args.label].update(name=args.name, score=None, manual=True)
    if not args.no_enroll:
        emb = result["embeddings"].get(args.label)
        if emb is None:
            log("warning: no usable voice embedding for this speaker (too little speech); not enrolled")
        else:
            n = SpeakerLibrary().enroll(args.name, emb)
            log(f"enrolled {args.name} ({n} sample{'s' if n != 1 else ''})")
    write_outputs(result, path, existing_formats(path) or ["md"])
    return 0


def cmd_relabel(args) -> int:
    lib = SpeakerLibrary()
    for p in args.results:
        path, result = load_result(p)
        apply_library(result, lib, args.threshold)
        write_outputs(result, path, existing_formats(path) or ["md"])
        named = [f"{l}={i['name']}" for l, i in result["speakers"].items() if i["name"]]
        log(f"{path}: {', '.join(named) or 'nobody recognised'}")
    return 0


def cmd_speakers(args) -> int:
    lib = SpeakerLibrary()
    if args.action == "remove":
        if not args.name:
            raise SystemExit("usage: howl speakers remove NAME")
        print("removed" if lib.remove(args.name) else f"no such speaker: {args.name}")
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
    t.add_argument("--model", default="small", help="whisper model: tiny, base, small, medium, distil-large-v3, large-v3 (default small)")
    t.add_argument("--language", help="force language code, e.g. en (default: auto-detect)")
    t.add_argument("--min-speakers", type=int)
    t.add_argument("--max-speakers", type=int)
    t.add_argument("--out-dir", help="where to write results (default: next to each input)")
    t.add_argument("--formats", default="md,srt", help="comma list of md,txt,srt (json is always written)")
    t.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="min cosine similarity to auto-label")
    t.set_defaults(func=cmd_transcribe)

    ui = sub.add_parser("tui", help="interactive terminal UI")
    ui.add_argument("file", nargs="?", help="input file to pre-fill")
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

    r = sub.add_parser("relabel", help="re-apply the speaker library to existing results")
    r.add_argument("results", nargs="+")
    r.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    r.set_defaults(func=cmd_relabel)

    sp = sub.add_parser("speakers", help="list or remove people in the speaker library")
    sp.add_argument("action", nargs="?", default="list", choices=["list", "remove"])
    sp.add_argument("name", nargs="?")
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
