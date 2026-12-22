"""
Key monitor view: a live GK61 layout that lights up the keys you press.

Everything stays in memory: nothing is written to disk, and the data is gone when the
app closes or you press Clear.
"""

import colorsys
import tkinter as tk

from . import lighting
from .keystats import LAYOUT, WIDTH_UNITS

KEY_BG = (0x23, 0x28, 0x35)
KEY_FG = "#c9cede"


def hex_rgb(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(c))) for c in rgb)


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def heat_color(t):
    """0..1 -> dark blue, purple, orange, yellow."""
    stops = [(0, KEY_BG), (0.25, (0x3b, 0x2f, 0x8f)), (0.55, (0xc0, 0x3a, 0x8a)),
             (0.8, (0xff, 0x8a, 0x00)), (1, (0xff, 0xe0, 0x40))]
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            return mix(c0, c1, (t - t0) / ((t1 - t0) or 1))
    return stops[-1][1]


class KeyboardView(tk.Canvas):
    """Draws the 60% layout; keys glow in rainbow colors when pressed and fade out."""

    def __init__(self, parent, unit=46, gap=5, bg="#1b1f27"):
        w = int(WIDTH_UNITS * unit + gap)
        h = int(len(LAYOUT) * unit + gap)
        super().__init__(parent, width=w, height=h, bg=bg, highlightthickness=0)
        self.unit, self.gap = unit, gap
        self.keys = {}        # (scan, ext) -> (rect id, text id, rainbow color)
        self.glow = {}        # (scan, ext) -> intensity 0..1
        self.turbo_glow = {}
        self.heat = {}
        self.mode = "live"
        for r, row in enumerate(LAYOUT):
            x = 0.0
            for label, scan, ext, width in row:
                x0, y0 = x * unit + gap, r * unit + gap
                x1, y1 = (x + width) * unit, (r + 1) * unit
                hue = ((x + width / 2) / WIDTH_UNITS) * 0.83
                color = tuple(c * 255 for c in colorsys.hsv_to_rgb(hue, 0.85, 1))
                rect = self.create_rectangle(x0, y0, x1, y1, fill=hex_rgb(KEY_BG), width=0)
                if scan is None:  # Fn: never sent to Windows, drawn as an RGB legend
                    txt = self.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=label, fill="#b78cff",
                                           font=("Segoe UI", 10, "bold"))
                else:
                    txt = self.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=label, fill=KEY_FG,
                                           font=("Segoe UI", 9))
                    self.keys[(scan, ext)] = (rect, txt, color)
                x += width

    def has(self, key_id):
        return key_id in self.keys

    def press(self, key_id, turbo=False):
        if key_id in self.keys:
            (self.turbo_glow if turbo else self.glow)[key_id] = 1.0
            self._paint(key_id)

    def hold(self, key_id, held):
        """Keep a held key fully lit; it starts fading once released."""
        if key_id in self.keys and held:
            self.glow[key_id] = 1.0

    def set_heat(self, counts):
        self.heat = counts
        if self.mode == "heat":
            for k in self.keys:
                self._paint(k)

    def set_mode(self, mode):
        self.mode = mode
        for k in self.keys:
            self._paint(k)

    def tick(self, held):
        """Fade released keys. Returns True while anything is still glowing."""
        busy = False
        for store, rate in ((self.glow, 0.86), (self.turbo_glow, 0.7)):
            for k in list(store):
                if store is self.glow and k in held:
                    busy = True
                    continue
                store[k] *= rate
                if store[k] < 0.03:
                    del store[k]
                busy = True
                self._paint(k)
        return busy

    def _paint(self, key_id):
        rect, txt, color = self.keys[key_id]
        if self.mode == "heat":
            mx = max(self.heat.values(), default=0)
            t = (self.heat.get(key_id, 0) / mx) if mx else 0
            fill = heat_color(t)
            self.itemconfig(rect, fill=hex_rgb(fill))
            self.itemconfig(txt, fill="#111111" if t > 0.75 else KEY_FG)
            return
        g = self.glow.get(key_id, 0)
        tg = self.turbo_glow.get(key_id, 0)
        fill = mix(KEY_BG, color, g)
        fill = mix(fill, (255, 255, 255), tg * 0.8)
        self.itemconfig(rect, fill=hex_rgb(fill))
        self.itemconfig(txt, fill="#111111" if max(g, tg) > 0.6 else KEY_FG)


class MiniKeyboard(tk.Canvas):
    """Small on-screen copy of the keyboard showing the colors of an effect."""

    def __init__(self, parent, unit=17, gap=2, bg="#1b1f27"):
        super().__init__(parent, width=WIDTH_UNITS * unit + gap, height=len(LAYOUT) * unit + gap, bg=bg,
                         highlightthickness=0)
        self.unit, self.gap = unit, gap
        self.rebuild()

    def rebuild(self):
        """Match the LED numbering of the connected keyboard."""
        self.delete("all")
        self.rects = {}
        codes = iter(lighting.layout.keys)
        for r, row in enumerate(LAYOUT):
            x = 0.0
            for *_, width in row:
                self.rects[next(codes)] = self.create_rectangle(
                    x * self.unit + self.gap, r * self.unit + self.gap, (x + width) * self.unit, (r + 1) * self.unit,
                    fill=hex_rgb(KEY_BG), width=0)
                x += width

    def show(self, colors):
        for loc, rect in self.rects.items():
            self.itemconfig(rect, fill=hex_rgb(colors[loc]))
