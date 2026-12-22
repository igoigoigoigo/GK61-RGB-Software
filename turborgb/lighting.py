"""
Lighting effects for the GK61, per-profile settings and the live preview.

The keyboard plays effects made of two parts (see docs/protocol.md):
  frames  - which LEDs are lit, frame by frame (an animation mask)
  params  - how a group of LEDs is colored: a fixed color, a hue cycle, or breathing
Every effect below is built from those parts, so it runs on the keyboard by itself.

LED numbering differs between boards: effects use positions from layouts.py (see set_model).
"""

import colorsys
import random
import threading
import time

from . import gk61, layouts
from .motion import LOOP_FRAMES, Motion, drift_rate, sharpen

COLS = 15                     # key columns on a 60% board
ALL = range(gk61.NUM_LOCATIONS)
MAX_FRAME_RECORDS = 96        # keeps every upload small (each frame record is 26 bytes)

layout = layouts.WIDE


def set_model(model_id):
    """Use the LED numbering of the connected keyboard."""
    global layout
    layout = layouts.layout_for(model_id)


# name -> (colors used, uses speed, group)
EFFECT_INFO = {
    "Solid color":            (1, False, "color"),
    "Breathing":              (1, True,  "color"),
    "Gradient":               (2, False, "color"),
    "Gradient breathing":     (2, True,  "color"),
    "Moving gradient":        (2, True,  "color"),
    "Color fade":             (1, True,  "color"),
    "Scanner":                (1, True,  "color"),
    "Sparkle":                (1, True,  "color"),
    "Two-color fade (beta)":  (2, True,  "color"),
    "Color cycle":            (0, True,  "rainbow"),
    "Rainbow wave":           (0, True,  "rainbow"),
    "Rainbow wave (reverse)": (0, True,  "rainbow"),
    "Rainbow vertical":       (0, True,  "rainbow"),
    "Rainbow diagonal":       (0, True,  "rainbow"),
    "Rainbow sparkle":        (0, True,  "rainbow"),
    "Off":                    (0, False, "rainbow"),
}
EFFECTS = list(EFFECT_INFO)
COLOR_EFFECTS = [e for e, (_, _, g) in EFFECT_INFO.items() if g == "color"]
RAINBOW_EFFECTS = [e for e, (_, _, g) in EFFECT_INFO.items() if g == "rainbow"]
EFFECT_USES_COLOR = {e for e, (n, _, _) in EFFECT_INFO.items() if n >= 1}
EFFECT_USES_COLOR2 = {e for e, (n, _, _) in EFFECT_INFO.items() if n >= 2}
EFFECT_USES_SPEED = {e for e, (_, s, _) in EFFECT_INFO.items() if s}
EFFECT_USES_SMOOTH = {"Gradient", "Gradient breathing", "Moving gradient"}
MOVING = "Moving gradient"

PROFILE_NAMES = ["Base", "Profile 1", "Profile 2", "Profile 3"]
PROFILE_LAYERS = (gk61.LAYER_BASE, gk61.LAYER_1, gk61.LAYER_2, gk61.LAYER_3)
ALL_LAYERS = PROFILE_LAYERS


# --------------------------------------------------------------------------
# Color helpers
# --------------------------------------------------------------------------
def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def scale_rgb(rgb, pct):
    return tuple(round(c * pct / 100) for c in rgb)


def hsv_hex(h, s, v=1.0):
    return rgb_to_hex(round(c * 255) for c in colorsys.hsv_to_rgb(h, s, v))


def hue_rgb(h):
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(h % 1.0, 1, 1))


def lerp_rgb(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def column_groups():
    """(t, locations) per key column, t = 0 at the left edge and 1 at the right."""
    groups = [[] for _ in range(COLS)]
    for loc, (x, _) in enumerate(layout.pos):
        groups[round(x * (COLS - 1))].append(loc)
    return [(c / (COLS - 1), locs) for c, locs in enumerate(groups)]


# --------------------------------------------------------------------------
# Speed mapping (1 = slow, 10 = fast)
# --------------------------------------------------------------------------
def hue_period(speed):
    return max(4, 200 - speed * 19)          # param "count" for hue cycles (official files use 20-100)


def breath_period(speed):
    return max(2, 44 - speed * 4)            # param "count" for breathing (official files use 20)


def frame_hold(speed):
    return 3 if speed <= 3 else 2 if speed <= 7 else 1   # how many ticks each animation frame stays


# --------------------------------------------------------------------------
# Effects
# --------------------------------------------------------------------------
P, E = gk61.Param, gk61.Effect


def solid(a):
    return gk61.solid(a)


def breathing(a, speed):
    return gk61.breathing(a, speed)


def gradient(a, b, smooth=10):
    params = [P(gk61.COLOR_MONO, lerp_rgb(a, b, sharpen(t, smooth)), locs) for t, locs in column_groups()]
    return [E([(1, ALL)], params)]


def gradient_breathing(a, b, speed, smooth=10):
    n = breath_period(speed)
    params = [P(gk61.COLOR_BREATHING, lerp_rgb(a, b, sharpen(t, smooth)), locs, count=n, stay=5)
              for t, locs in column_groups()]
    return [E([(1, ALL)], params)]


def moving_gradient(a, b, speed, smooth, seed):
    """A loop of full-color frames, stored in the keyboard."""
    m = Motion(seed, speed, smooth)
    locs, positions = list(layout.keys), list(layout.keys.values())
    return [gk61.FrameAnimation([
        {loc: lerp_rgb(a, b, t) for loc, t in zip(locs, m.loop(positions, i / LOOP_FRAMES))}
        for i in range(LOOP_FRAMES)])]


def two_color_fade(a, b, speed):
    """
    Beta: color A held on every key, color B breathing on the same keys.
    If the firmware blends overlapping color rules, keys fade A -> B -> A without going dark.
    """
    return [E([(1, ALL)], [P(gk61.COLOR_MONO, a), P(gk61.COLOR_BREATHING, b, count=breath_period(speed), stay=5)])]


def color_fade(a, speed):
    """All keys drift through the spectrum, starting from the chosen color."""
    return [E([(50, ALL)], [P(gk61.COLOR_RGB, a, count=hue_period(speed))])]


def scanner(a, speed, width=3):
    """A bar of light sweeps left and right across the keys."""
    hold = frame_hold(speed)
    path = list(range(COLS)) + list(range(COLS - 2, 0, -1))
    frames = []
    for pos in path:
        lit = [loc for loc, (x, _) in enumerate(layout.pos) if abs(x * (COLS - 1) - pos) < width / 2 + 0.01]
        frames.append((hold, lit))
    return [E(frames, [P(gk61.COLOR_MONO, a)])]


def _sparkle_frames(speed, seed=61):
    rnd = random.Random(seed)
    keys = sorted(layout.keys)
    hold = frame_hold(speed)
    count = min(24, MAX_FRAME_RECORDS // hold)
    return [(hold, rnd.sample(keys, len(keys) // 4)) for _ in range(count)]


def sparkle(a, speed):
    return [E(_sparkle_frames(speed), [P(gk61.COLOR_MONO, a)])]


def rainbow_sparkle(speed):
    params = [P(gk61.COLOR_RGB, hue_rgb(t * 0.85), locs, count=hue_period(speed)) for t, locs in column_groups()]
    return [E(_sparkle_frames(speed), params)]


def color_cycle(speed):
    return [E([(50, ALL)], [P(gk61.COLOR_RGB, (255, 0, 0), count=hue_period(speed))])]


def rainbow(direction, speed):
    """Hue cycle with a different starting hue per column, row or diagonal, so the rainbow moves."""
    n = hue_period(speed)
    groups = {}
    for loc in ALL:
        t, y = layout.pos[loc]
        if direction == "vertical":
            key = y
        elif direction == "diagonal":
            key = (t + y) / 2
        elif direction == "reverse":
            key = 1 - t
        else:
            key = t
        groups.setdefault(round(key * (COLS - 1)) / (COLS - 1), []).append(loc)   # at most 15 groups
    params = [P(gk61.COLOR_RGB, hue_rgb(k * 0.85), locs, count=n) for k, locs in sorted(groups.items())]
    return [E([(50, ALL)], params)]


def build_effect(name, a, b, speed, smooth=10, seed=1):
    builders = {
        "Solid color": lambda: solid(a),
        "Breathing": lambda: breathing(a, speed),
        "Gradient": lambda: gradient(a, b, smooth),
        "Gradient breathing": lambda: gradient_breathing(a, b, speed, smooth),
        MOVING: lambda: moving_gradient(a, b, speed, smooth, seed),
        "Color fade": lambda: color_fade(a, speed),
        "Two-color fade (beta)": lambda: two_color_fade(a, b, speed),
        "Scanner": lambda: scanner(a, speed),
        "Sparkle": lambda: sparkle(a, speed),
        "Color cycle": lambda: color_cycle(speed),
        "Rainbow wave": lambda: rainbow("horizontal", speed),
        "Rainbow wave (reverse)": lambda: rainbow("reverse", speed),
        "Rainbow vertical": lambda: rainbow("vertical", speed),
        "Rainbow diagonal": lambda: rainbow("diagonal", speed),
        "Rainbow sparkle": lambda: rainbow_sparkle(speed),
    }
    return builders.get(name, gk61.off)()


def effect_for(p):
    """Effects for a profile's settings dict, with brightness applied to every color."""
    bright = p["brightness"]
    a, b = hex_to_rgb(p["color"]), hex_to_rgb(p["color2"])
    if p["effect"] == MOVING:
        a, b = scale_rgb(a, bright), scale_rgb(b, bright)
    effects = build_effect(p["effect"], a, b, p["speed"], p.get("smooth", 10), p.get("seed", 1))
    for e in effects:
        for prm in e.params:
            prm.rgb = scale_rgb(prm.rgb, bright)
    return effects


def preview_colors(p, travel=0.0):
    """One color per LED (location code) approximating the effect, for previews and PC playback."""
    name, bright = p["effect"], p["brightness"]
    a = scale_rgb(hex_to_rgb(p["color"]), bright)
    b = scale_rgb(hex_to_rgb(p["color2"]), bright)
    pos = layout.pos[:gk61.RT_LEDS]
    if name == "Off":
        return [(0, 0, 0)] * len(pos)
    if name == MOVING:
        blend = Motion(p.get("seed", 1), p["speed"], p.get("smooth", 10)).at(pos, travel)
        return [lerp_rgb(a, b, t) for t in blend]
    if name in EFFECT_USES_COLOR2:
        smooth = p.get("smooth", 10) if name in EFFECT_USES_SMOOTH else 10
        return [lerp_rgb(a, b, sharpen(x, smooth)) for x, _ in pos]
    if name in EFFECT_USES_COLOR:
        return [a] * len(pos)
    return [scale_rgb(hue_rgb((y if name == "Rainbow vertical" else x) * 0.85), bright) for x, y in pos]


# --------------------------------------------------------------------------
# Keyboard access
# --------------------------------------------------------------------------
def keyboard_job(fn):
    """Open the GK61, run fn(kb), close. Returns (result, error_text)."""
    try:
        kb = gk61.GK61.open()
    except ImportError:
        return None, "Missing package. Run:  pip install hidapi"
    except Exception as e:
        return None, str(e)
    try:
        return fn(kb), None
    except Exception as e:
        return None, str(e)
    finally:
        kb.close()


class LivePreview:
    """
    While the user drags a color or slider: keep the GK61 open and show the newest state.
      fast       -> real-time frames in the keyboard's driver layer (nothing saved, ~30 fps)
      compatible -> saves the effect to the profile being edited, at most ~5 times a second
    On release, the final effect is saved once and that profile is shown.
    """

    def __init__(self, events):
        self.events = events
        self.cv = threading.Condition()
        self.state = None          # (preview_colors, effects, layer)
        self.version = 0
        self.final = None          # (effects, layer) once the drag ends
        self.running = False
        self.mode = "fast"

    def push(self, colors, effects, layer, mode):
        with self.cv:
            self.state = (colors, effects, layer)
            self.version += 1
            if not self.running:
                self.running, self.final, self.mode = True, None, mode
                threading.Thread(target=self._run, daemon=True).start()
            self.cv.notify()

    def finish(self, effects, layer):
        with self.cv:
            if not self.running:
                return False
            self.final = (effects, layer)
            self.cv.notify()
            return True

    def _fallback(self, kb, err, layer):
        """Fast mode failed: get the keyboard back to normal and continue in compatible mode."""
        gk61.log.warning("fast preview failed (%s); switching to compatible", err)
        try:
            kb.close()
        except Exception:
            pass
        kb = gk61.GK61.open()
        kb.set_layer(layer)
        self.mode = "compatible"
        self.events.put(("preview_fallback", str(err)))
        return kb

    def _run(self):
        err = None
        kb = None
        layer = gk61.LAYER_BASE
        try:
            kb = gk61.GK61.open()
            if self.mode == "fast":
                try:
                    kb.set_layer(gk61.LAYER_DRIVER)
                except gk61.GK61Error as e:
                    kb = self._fallback(kb, e, self.state[2])
            sent = -1
            while True:
                with self.cv:
                    if self.version == sent and self.final is None:
                        self.cv.wait(0.2 if self.mode == "fast" else 0.5)  # also a keep-alive tick
                    version, (colors, effects, layer), final = self.version, self.state, self.final
                if final is not None:
                    break
                if self.mode == "fast":
                    try:
                        kb.realtime_colors(colors)
                    except gk61.GK61Error as e:
                        kb = self._fallback(kb, e, layer)
                        sent = -1
                        continue
                elif version != sent:
                    kb.set_lighting(effects, (layer,))
                    time.sleep(0.2)                   # throttle saves
                sent = version
            effects, layer = final
            kb.set_lighting(effects, (layer,))        # saves and shows that profile
        except ImportError:
            err = "Missing package. Run:  pip install hidapi"
        except Exception as e:
            err = str(e)
            if kb is not None:
                try:
                    kb.set_layer(layer)               # never leave the keyboard in driver mode
                except Exception:
                    pass
        finally:
            if kb is not None:
                kb.close()
            with self.cv:
                self.running = False
            self.events.put(("preview_done", err))


class PcPlayer:
    """
    Plays an effect from the PC: streams colors to the keyboard's driver layer, saving nothing.
    The keyboard always goes back to its profile when playback stops, for whatever reason.
    """

    FPS = 20

    def __init__(self, events):
        self.events = events
        self.profile = None
        self.layer = gk61.LAYER_BASE
        self._stop = threading.Event()
        self._thread = None

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, profile, layer):
        self.stop()
        self.profile, self.layer = dict(profile), layer
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def update(self, profile):
        self.profile = dict(profile)

    def stop(self):
        self._stop.set()
        if self.running:
            self._thread.join(3)

    def _run(self):
        err = kb = None
        try:
            kb = gk61.GK61.open()
            kb.set_layer(gk61.LAYER_DRIVER)
            travel, last, frames, began = 0.0, time.monotonic(), 0, time.monotonic()
            while not self._stop.is_set():
                kb.stream_colors(preview_colors(self.profile, travel))
                frames += 1
                now = time.monotonic()
                self._stop.wait(max(0.0, 1 / self.FPS - (now - last)))
                now = time.monotonic()
                travel += (now - last) * drift_rate(self.profile["speed"])
                last = now
            gk61.log.debug("pc playback: %d frames in %.1f s", frames, time.monotonic() - began)
        except Exception as e:
            gk61.log.warning("pc playback failed: %s", e)
            err = str(e)
        finally:
            if kb is not None:
                try:
                    kb.set_layer(self.layer)
                except Exception as e:
                    err = err or str(e)
                kb.close()
            self.events.put(("playback_done", err))
