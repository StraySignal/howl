"""A footer that wraps its key hints onto more rows instead of cutting them off.

Textual's Footer is one row tall, so on a narrow terminal (or a screen with many keys, like the viewer) the hints
that do not fit are simply not visible. WrapFooter packs the hints into as many rows as it needs, like wrapped text,
and grows taller to match. It rebuilds when the window is resized.
"""
from __future__ import annotations

from textual.containers import HorizontalGroup
from textual.widgets import Footer
from textual.widgets._footer import FooterKey

SLOT_EXTRA = 4   # a FooterKey is " key " + " description " : its two padded labels add this much to the text lengths


def pack_rows(widths: list[int], available: int) -> list[list[int]]:
    """Greedy row packing: item indexes per row, starting a new row when the next item would not fit."""
    rows: list[list[int]] = []
    used = 0
    for i, w in enumerate(widths):
        if not rows or (rows[-1] and used + w > available):
            rows.append([])
            used = 0
        rows[-1].append(i)
        used += w
    return rows


class WrapFooter(Footer):
    """Footer whose hints wrap onto extra rows."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._laid_out_width = -1

    def compose(self):
        keys = [k for k in super().compose() if isinstance(k, FooterKey)]
        width = self.size.width or self.app.size.width or 80
        self._laid_out_width = width
        widths = [len(k.key_display) + len(k.description) + SLOT_EXTRA for k in keys]
        rows = pack_rows(widths, width)
        self.styles.layout = "vertical"
        self.styles.height = max(1, len(rows))
        for row in rows:
            yield HorizontalGroup(*[keys[i] for i in row], classes="wrap-footer-row")

    def on_resize(self, event) -> None:
        if event.size.width != self._laid_out_width and self.is_attached:
            self.call_after_refresh(self.recompose)
