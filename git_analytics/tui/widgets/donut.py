"""Braille donut/pie widget.

``donut_cells`` is pure geometry so it can be tested without Textual: it turns
a list of sector values into braille characters tagged with a sector index.
"""

import math
from typing import Dict, List, Sequence, Tuple

from textual.widgets import Static

from git_analytics.tui.data import BOOTSTRAP_COLORS

# Braille dot masks by (row % 4, column % 2): dots 1-8.
BRAILLE_BITS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))
BLANK = (" ", -1)


def donut_cells(
    values: Sequence[float],
    width: int,
    height: int,
    inner_ratio: float = 0.55,
) -> List[List[Tuple[str, int]]]:
    """Render sectors as braille cells.

    Returns ``height`` rows of ``width`` ``(char, sector)`` pairs; ``sector`` is
    ``-1`` for empty cells. The dot grid is ``2*width x 4*height`` so the ring
    looks round in a terminal, with the first sector starting at 12 o'clock
    and running clockwise.
    """
    rows: List[List[Tuple[str, int]]] = [[BLANK for _ in range(width)] for _ in range(height)]
    total = float(sum(values))
    if width <= 0 or height <= 0 or total <= 0:
        return rows

    bounds: List[float] = []
    cumulative = 0.0
    for value in values:
        cumulative += value / total
        bounds.append(cumulative)

    cx, cy = float(width), float(2 * height)
    outer = min(width, 2 * height) * 0.9
    inner = outer * inner_ratio
    two_pi = 2 * math.pi

    for row in range(height):
        for col in range(width):
            mask = 0
            tally: Dict[int, int] = {}
            for dy in range(4):
                for dx in range(2):
                    x = col * 2 + dx
                    y = row * 4 + dy
                    distance = math.hypot(x - cx, y - cy)
                    if distance < inner or distance > outer:
                        continue
                    angle = (math.atan2(y - cy, x - cx) + two_pi / 4) % two_pi
                    sector = 0
                    fraction = angle / two_pi
                    while sector < len(bounds) - 1 and fraction >= bounds[sector]:
                        sector += 1
                    mask |= BRAILLE_BITS[dy][dx]
                    tally[sector] = tally.get(sector, 0) + 1
            if mask:
                sector = max(tally.items(), key=lambda item: item[1])[0]
                rows[row][col] = (chr(0x2800 + mask), sector)
    return rows


class BrailleDonut(Static):
    """Static that draws the current values as a braille ring or pie.

    The last ``render_values`` arguments are cached and repainted on
    resize: values are often rendered while the widget still has the
    8x4 fallback size (hidden accordion bodies), and ``Static`` content
    is a snapshot that nothing re-renders when the real size arrives.
    """

    _values: Sequence[float] = ()
    _colors: Sequence[str] = BOOTSTRAP_COLORS
    _inner_ratio: float = 0.55
    _has_values = False

    def render_values(
        self,
        values: Sequence[float],
        colors: Sequence[str] = BOOTSTRAP_COLORS,
        inner_ratio: float = 0.55,
    ) -> None:
        self._values = tuple(values)
        self._colors = tuple(colors) or BOOTSTRAP_COLORS
        self._inner_ratio = inner_ratio
        self._has_values = True
        self._paint()

    def on_resize(self, event) -> None:
        if self._has_values:
            self._paint()

    def _paint(self) -> None:
        width = max(self.size.width, 8)
        height = max(self.size.height, 4)
        rows = donut_cells(self._values, width, height, self._inner_ratio)

        lines: List[str] = []
        for row in rows:
            line = "".join(
                " " if sector < 0 else f"[{self._colors[sector % len(self._colors)]}]{char}[/]"
                for char, sector in row
            )
            lines.append(line.rstrip())
        # No outer strip(): it eats the top arc's leading indent.
        rendered = "\n".join(lines)
        self.update(rendered if rendered.strip() else "no data")
