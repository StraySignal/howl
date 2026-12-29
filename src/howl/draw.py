"""Drawing with characters: a grid of styled cells, block letters, and the waveform. No Textual code."""
from __future__ import annotations

import os
import sys

from rich.text import Text

INK, BONE, PAPER, ASH, DIM, LINE, SMOKE = "#0a0a0a", "#eceae0", "#d6d4ca", "#8d8b83", "#6a6962", "#3b3b36", "#1f1f1d"
VOICE, VOICE_DIM, VOICE_DARK = "#9a8cff", "#473f80", "#26233d"      # the one loud colour: anything running or chosen
HOT, HOT_DIM = "#ff2e6c", "#701330"                                 # something failed, and nothing else
AMBER = "#ffd21f"                                                   # needs a look
SPEAKERS = ["#7fd4e8", "#e6a3d8", "#e8cf7a", "#9fd69a", "#8fb0ff", "#f0a58a", "#b7e0d2", "#d0b8ff"]

# Pixel letters, five rows each: (width, bits row by row)
FONT = {
    "A": (3, 0b010_101_111_101_101), "B": (3, 0b110_101_110_101_110), "C": (3, 0b111_100_100_100_111),
    "D": (3, 0b110_101_101_101_110), "E": (3, 0b111_100_110_100_111), "F": (3, 0b111_100_110_100_100),
    "G": (3, 0b111_100_101_101_111), "H": (3, 0b101_101_111_101_101), "I": (1, 0b1_1_1_1_1),
    "J": (3, 0b001_001_001_101_111), "K": (3, 0b101_101_110_101_101), "L": (3, 0b100_100_100_100_111),
    "M": (5, 0b11011_10101_10101_10001_10001), "N": (4, 0b1001_1101_1011_1001_1001), "O": (3, 0b111_101_101_101_111),
    "P": (3, 0b111_101_111_100_100), "Q": (4, 0b1110_1010_1010_1110_0011), "R": (3, 0b110_101_110_101_101),
    "S": (3, 0b111_100_111_001_111), "T": (3, 0b111_010_010_010_010), "U": (3, 0b101_101_101_101_111),
    "V": (3, 0b101_101_101_101_010), "W": (5, 0b10001_10001_10101_10101_11011), "X": (3, 0b101_101_010_101_101),
    "Y": (3, 0b101_101_111_010_010), "Z": (3, 0b111_001_010_100_111), " ": (1, 0), ":": (1, 0b0_1_0_1_0),
    "%": (5, 0b11001_11010_00100_01011_10011),
    "0": (3, 0b111_101_101_101_111), "1": (2, 0b11_01_01_01_01), "2": (3, 0b111_001_111_100_111),
    "3": (3, 0b111_001_111_001_111), "4": (3, 0b101_101_111_001_001), "5": (3, 0b111_100_111_001_111),
    "6": (3, 0b111_100_111_101_111), "7": (3, 0b111_001_001_001_001), "8": (3, 0b111_101_111_101_111),
    "9": (3, 0b111_101_111_001_111),
}


def has_braille() -> bool:
    """The old Windows console and the bare Linux console have no braille characters; everything else we know of does."""
    if sys.platform == "win32":
        return any(os.environ.get(v) for v in ("WT_SESSION", "TERM_PROGRAM", "ConEmuANSI", "ALACRITTY_WINDOW_ID"))
    return os.environ.get("TERM") != "linux"


class Grid:
    """Cells you can write anywhere on, turned into one Text at the end."""

    def __init__(self, width: int, height: int, background: str = ""):
        self.width, self.height = width, height
        self.cells = [[(" ", background)] * width for _ in range(height)]

    def put(self, x: int, y: int, text: str, style: str) -> int:
        if 0 <= y < self.height:
            for i, ch in enumerate(text):
                if 0 <= x + i < self.width:
                    self.cells[y][x + i] = (ch, style)
        return x + len(text)

    def right(self, x: int, y: int, text: str, style: str) -> None:
        self.put(x - len(text), y, text, style)

    def text(self) -> Text:
        out = Text(no_wrap=True, end="")
        for y, row in enumerate(self.cells):
            if y:
                out.append("\n")
            run, style = "", None
            for ch, st in row:
                if st != style and run:
                    out.append(run, style)
                    run = ""
                run, style = run + ch, st
            out.append(run, style)
        return out


def pixels(word: str) -> list[list[bool]]:
    rows: list[list[bool]] = [[] for _ in range(5)]
    for i, c in enumerate(word.upper()):
        w, bits = FONT.get(c, FONT[" "])
        for y in range(5):
            rows[y] += [False] * (i > 0) + [bool(bits >> ((4 - y) * w + w - 1 - x) & 1) for x in range(w)]
    return rows


def word_width(word: str) -> int:
    return len(pixels(word)[0]) if word else 0


def small_word(grid: Grid, x: int, y: int, word: str, style: str) -> int:
    """A word three rows tall, from half blocks. Returns its width."""
    rows = pixels(word) + [[False] * word_width(word)]
    for j in range(3):
        for i, (a, b) in enumerate(zip(rows[2 * j], rows[2 * j + 1])):
            if a or b:
                grid.put(x + i, y + j, "█" if a and b else "▀" if a else "▄", style)
    return word_width(word)


def huge_word(grid: Grid, x: int, y: int, word: str, style: str, size: int = 1, shown: float = 1.0) -> int:
    """A word 5 * size rows tall. `shown` below 1 leaves blocks out, right side last, so it can break in from the left."""
    rows, width = pixels(word), word_width(word) * 2 * size
    for j, row in enumerate(rows):
        for i, on in enumerate(row):
            noise = (i * 7 + j * 13) % 10 / 10
            if on and (shown >= 1 or i / max(1, len(row)) * 0.6 + noise * 0.4 < shown):
                for k in range(size):
                    grid.put(x + i * 2 * size, y + j * size + k, "██" * size, style)
    return width


def wave(grid: Grid, x: int, y: int, width: int, rows: int, heights: list[float], at: float | None,
         done: str, todo: str, braille: bool = True) -> None:
    """The recording from left to right: `done` up to `at`, `todo` after it, with a marker where they meet.

    `heights` has one value per column (see waveform.buckets); without any it is a plain ruler."""
    if width < 4 or rows < 1:
        return
    here = None if at is None else min(width - 1, int(at * width))
    middle = rows * 2 - 0.5
    for i in range(width):
        style = done if here is None or i < here else todo
        h = heights[i] if i < len(heights) else 0.0
        if here is not None and i == here:
            for j in range(rows):
                grid.put(x + i, y + j, "⣿" if braille else "█", BONE)
        elif braille:
            reach = max(0.5, h * middle)
            for j in range(rows):
                bits = sum(b for k, b in enumerate((1, 2, 4, 64)) if abs(j * 4 + k - middle) <= reach)
                if bits:
                    grid.put(x + i, y + j, chr(0x2800 + bits), style)
        else:
            level = round(h * rows * 2)                     # half rows, growing from the bottom
            for j in range(rows):
                left = level - (rows - 1 - j) * 2
                if left > 0 or j == rows - 1:
                    grid.put(x + i, y + j, "█" if left > 1 else "▄" if left > 0 else "_", style)
