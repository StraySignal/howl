"""Render a result dict (see cli.build_result) to md / srt / txt."""
from __future__ import annotations


def display_name(result: dict, label: str) -> str:
    return result["speakers"].get(label, {}).get("name") or label


def _ts(sec: float, srt: bool = False) -> str:
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    if srt:
        return f"{h:02d}:{m:02d}:{s:02d},{int((sec % 1) * 1000):03d}"
    return f"{h:02d}:{m:02d}:{s:02d}"


def to_markdown(result: dict) -> str:
    lines = [f"# {result['source']}", ""]
    for u in result["utterances"]:
        lines.append(f"**{display_name(result, u['speaker'])}** [{_ts(u['start'])}]: {u['text']}")
        lines.append("")
    return "\n".join(lines)


def to_txt(result: dict) -> str:
    return "\n".join(
        f"[{_ts(u['start'])}] {display_name(result, u['speaker'])}: {u['text']}"
        for u in result["utterances"]
    ) + "\n"


def to_srt(result: dict) -> str:
    out = []
    for i, u in enumerate(result["utterances"], 1):
        out.append(f"{i}\n{_ts(u['start'], True)} --> {_ts(u['end'], True)}\n"
                   f"{display_name(result, u['speaker'])}: {u['text']}\n")
    return "\n".join(out)


RENDERERS = {"md": to_markdown, "txt": to_txt, "srt": to_srt}
