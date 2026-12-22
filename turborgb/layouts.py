"""
Where each LED sits. GK61-family boards number their LEDs differently:

  wide      code = row * 22 + column (most GK61 boards)
  shifted   the same, one row further down (older GK61 / SK61)
  compact   keys numbered 0, 1, 2... in reading order (newer SK61)

Effects ask the layout for positions, so they look the same on every board.
"""

from .gk61 import NUM_LOCATIONS, ROW_WIDTH
from .keystats import LAYOUT, WIDTH_UNITS

_WIDE_ROWS = (
    [0, *range(2, 15)],
    [22, *range(24, 37)],
    [44, *range(46, 57), 58],
    [66, *range(68, 78), 80],
    [88, 89, 90, 94, 98, 99, 101, 102],
)
_COMPACT_ROWS = (
    [*range(0, 14)],
    [*range(14, 28)],
    [*range(28, 41)],
    [*range(41, 53)],
    [53, 54, 55, 57, 59, 60, 61, 62],
)
_COMPACT_MODELS = {656801820, 656801884, 656801885}
_SHIFTED_MODELS = {655491085, 655491117}


class Layout:
    """keys: {location: (x, y)} with x and y in 0..1; pos: the same for all 176 locations."""

    def __init__(self, name, rows, numbered_by_row):
        self.name = name
        self.keys = {}
        for r, (codes, keys) in enumerate(zip(rows, LAYOUT)):
            x = 0.0
            for code, (_, _, _, width) in zip(codes, keys):
                self.keys[code] = ((x + width / 2 - 0.5) / (WIDTH_UNITS - 1), r / 4)
                x += width
        first_row = min(self.keys) // ROW_WIDTH
        self.pos = []
        for loc in range(NUM_LOCATIONS):
            if loc in self.keys:
                self.pos.append(self.keys[loc])
            elif numbered_by_row:         # side and top light strips: close enough for an effect
                r, c = divmod(loc, ROW_WIDTH)
                self.pos.append((min(c, 14) / 14, min(max(r - first_row, 0), 4) / 4))
            else:
                self.pos.append((1.0, 1.0))


WIDE = Layout("wide", _WIDE_ROWS, True)
SHIFTED = Layout("shifted", [[c + ROW_WIDTH for c in r] for r in _WIDE_ROWS], True)
COMPACT = Layout("compact", _COMPACT_ROWS, False)


def layout_for(model_id):
    if model_id in _COMPACT_MODELS:
        return COMPACT
    if model_id in _SHIFTED_MODELS:
        return SHIFTED
    return WIDE
