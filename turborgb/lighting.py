"""Lighting effects for the GK61 and the live preview used while dragging the color palette."""

import colorsys
import threading
import time

from . import gk61

EFFECTS = ["Solid color", "Breathing", "Color cycle", "Rainbow wave", "Rainbow wave (reverse)", "Off"]
EFFECT_USES_COLOR = {"Solid color", "Breathing"}
EFFECT_USES_SPEED = {"Breathing", "Color cycle", "Rainbow wave", "Rainbow wave (reverse)"}


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def scale_rgb(rgb, pct):
    return tuple(round(c * pct / 100) for c in rgb)


def hsv_hex(h, s, v=1.0):
    return rgb_to_hex(round(c * 255) for c in colorsys.hsv_to_rgb(h, s, v))


# --------------------------------------------------------------------------
# GK61 lighting
# --------------------------------------------------------------------------
def build_effect(name, rgb, speed):
    if name == "Solid color":
        return gk61.solid(rgb)
    if name == "Breathing":
        return gk61.breathing(rgb, speed)
    if name == "Color cycle":
        return gk61.spectrum(speed)
    if name == "Rainbow wave":
        return gk61.rainbow_wave(speed)
    if name == "Rainbow wave (reverse)":
        return gk61.rainbow_wave(speed, reverse=True)
    return gk61.off()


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
    While the user drags the palette: keep the GK61 open and show the newest color.
      fast       -> real-time frames in the keyboard's driver layer (nothing saved, ~30 fps)
      compatible -> saves a solid color to the base profile, at most ~5 times a second
    On release, the final effect is saved once and the keyboard returns to its base profile.
    """

    def __init__(self, events):
        self.events = events
        self.cv = threading.Condition()
        self.color = None
        self.final = None          # (effects, layers) once the drag ends
        self.running = False
        self.mode = "fast"

    def push(self, rgb, mode):
        with self.cv:
            self.color = rgb
            if not self.running:
                self.running, self.final, self.mode = True, None, mode
                threading.Thread(target=self._run, daemon=True).start()
            self.cv.notify()

    def finish(self, effects, layers):
        with self.cv:
            if not self.running:
                return False
            self.final = (effects, layers)
            self.cv.notify()
            return True

    def _fallback(self, kb, err):
        """Fast mode failed: get the keyboard back to normal and continue in compatible mode."""
        gk61.log.warning("fast preview failed (%s); switching to compatible", err)
        try:
            kb.close()
        except Exception:
            pass
        kb = gk61.GK61.open()
        kb.set_layer(gk61.LAYER_BASE)
        self.mode = "compatible"
        self.events.put(("preview_fallback", str(err)))
        return kb

    def _run(self):
        err = None
        kb = None
        try:
            kb = gk61.GK61.open()
            if self.mode == "fast":
                try:
                    kb.set_layer(gk61.LAYER_DRIVER)
                except gk61.GK61Error as e:
                    kb = self._fallback(kb, e)
            sent = None
            while True:
                with self.cv:
                    if self.color == sent and self.final is None:
                        # wait for a new color; wake up regularly to keep the session alive
                        self.cv.wait(0.2 if self.mode == "fast" else 0.5)
                    color, final = self.color, self.final
                if final is not None:
                    break
                if self.mode == "fast":
                    try:
                        kb.realtime_frame(color)      # also acts as a keep-alive
                    except gk61.GK61Error as e:
                        kb = self._fallback(kb, e)
                        sent = None
                        continue
                elif color != sent:
                    kb.set_lighting(gk61.solid(color), (gk61.LAYER_BASE,))
                    time.sleep(0.2)                   # throttle saves
                sent = color
            effects, layers = final
            kb.set_lighting(effects, layers)          # saves and switches back to a normal profile
        except ImportError:
            err = "Missing package. Run:  pip install hidapi"
        except Exception as e:
            err = str(e)
            if kb is not None:
                try:
                    kb.set_layer(gk61.LAYER_BASE)     # never leave the keyboard in driver mode
                except Exception:
                    pass
        finally:
            if kb is not None:
                kb.close()
            with self.cv:
                self.running = False
            self.events.put(("preview_done", err))


def effect_for(name, color_hex, brightness, speed):
    """The effect list for a UI selection, with brightness applied to every color."""
    rgb = scale_rgb(hex_to_rgb(color_hex), brightness)
    effects = build_effect(name, rgb, speed)
    if name not in EFFECT_USES_COLOR and name != "Off":
        for e in effects:
            for p in e.params:
                p.rgb = scale_rgb(p.rgb, brightness)
    return effects


ALL_LAYERS = (gk61.LAYER_BASE, gk61.LAYER_1, gk61.LAYER_2, gk61.LAYER_3)
