"""The Howl title art for the main menu."""
from __future__ import annotations

from importlib import metadata

from rich.text import Text

# "ANSI Shadow" lettering: H O W L
_LETTERS = {
    "H": ["██╗  ██╗", "██║  ██║", "███████║", "██╔══██║", "██║  ██║", "╚═╝  ╚═╝"],
    "O": [" ██████╗ ", "██╔═══██╗", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    "W": ["██╗    ██╗", "██║    ██║", "██║ █╗ ██║", "██║███╗██║", "╚███╔███╔╝", " ╚══╝╚══╝ "],
    "L": ["██╗     ", "██║     ", "██║     ", "██║     ", "███████╗", "╚══════╝"],
}
WORD = "HOWL"
STARS = "·  ˖   ✦    ·   ☾    ˖   ✧   ·    ˖  ✦   ·"
TAGLINE = "transcribe  ·  tell voices apart  ·  remember them"
# cool-to-warm gradient left to right (moonlight blue -> violet -> magenta)
GRADIENT = ["#5fb4ff", "#6a9cff", "#7f86ff", "#9b6fff", "#b95cf2", "#d44fd0", "#ea4aa8"]


def version() -> str:
    try:
        return metadata.version("howl")
    except metadata.PackageNotFoundError:
        return "dev"


def art_lines() -> list[str]:
    rows = []
    for r in range(6):
        rows.append("".join(_LETTERS[ch][r] + " " for ch in WORD).rstrip())
    return rows


def art_width() -> int:
    return max(len(line) for line in art_lines())


def render_logo(compact: bool = False) -> Text:
    """The title block, coloured with a gradient. `compact` drops the stars and tagline for short terminals."""
    lines = art_lines()
    width = art_width()
    out = Text(justify="center")
    if not compact:
        out.append(STARS + "\n", style="dim #8aa0c8")
    for row in lines:
        padded = row.ljust(width)
        for col, ch in enumerate(padded):
            colour = GRADIENT[min(len(GRADIENT) - 1, col * len(GRADIENT) // width)]
            out.append(ch, style=f"bold {colour}" if ch != " " else None)
        out.append("\n")
    out.append(f"v{version()}", style="dim")
    if not compact:
        out.append("\n" + TAGLINE, style="italic #9fb4d8")
    return out
