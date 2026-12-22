"""
The moving gradient: soft blobs of color A and color B drifting over the keys along random paths.

Every key is always a blend on the straight line between A and B, so it never goes dark and never
shows a color outside the two. The seed picks the paths.
"""

import math
import random

WAVES = 5
LOOP_FRAMES = 28          # what fits in the keyboard (see gk61.FrameAnimation)


class Motion:
    frames = LOOP_FRAMES

    def __init__(self, seed, speed, smooth):
        rnd = random.Random(seed)
        s = (smooth - 1) / 9                          # 0 = sharp patches .. 1 = one wide, soft blend
        cycles = 0.62 - 0.40 * s                      # color changes per 5 keys
        self.gain = 1.7 - 0.95 * s                    # contrast between the two colors
        self.waves = []
        for _ in range(WAVES):
            angle = rnd.uniform(0, 2 * math.pi)
            k = 2 * math.pi * cycles * rnd.uniform(0.7, 1.3)
            self.waves.append((k * math.cos(angle) * 3, k * math.sin(angle), rnd.uniform(0, 2 * math.pi),
                               rnd.uniform(0.5, 1.5) * rnd.choice((-1, 1)), rnd.uniform(0, 2 * math.pi)))
        self.reach = 0.7 + 0.3 * (speed - 1)          # how far the paths wander in one stored loop

    def _blend(self, x, y, shifts):
        v = sum(math.sin(kx * x + ky * y + p + d) for (kx, ky, p, _, _), d in zip(self.waves, shifts))
        return min(1.0, max(0.0, 0.5 + self.gain * v / math.sqrt(WAVES / 2) / 2))

    def at(self, positions, travel):
        """Blend (0 = A, 1 = B) per position after drifting `travel` radians; never repeats."""
        shifts = [w * travel for *_, w, _ in self.waves]
        return [self._blend(x, y, shifts) for x, y in positions]

    def loop(self, positions, phase):
        """The same kind of motion on closed paths: phase 0 and phase 1 are identical."""
        shifts = [self.reach * w * math.sin(2 * math.pi * phase + q) for *_, w, q in self.waves]
        return [self._blend(x, y, shifts) for x, y in positions]


class Together:
    """Every key shows the same color, fading A -> B -> A. Smoothness 1 holds each color, then switches."""

    frames = 24           # divides evenly into 1-4 fades, so each one reaches both colors

    def __init__(self, speed, smooth):
        self.smooth = smooth
        self.fades = 1 if speed <= 4 else 2 if speed <= 7 else 3 if speed <= 9 else 4   # whole fades per stored loop

    def at(self, positions, travel):
        return [sharpen((1 - math.cos(travel)) / 2, self.smooth)] * len(positions)

    def loop(self, positions, phase):
        return self.at(positions, 2 * math.pi * phase * self.fades)


def make_motion(p):
    """The motion for a profile's settings."""
    if p.get("motion") == "together":
        return Together(p["speed"], p.get("smooth", 10))
    return Motion(p.get("seed", 1), p["speed"], p.get("smooth", 10))


def drift_rate(speed):
    """Radians per second for free playback. Add it up over time so speed changes don't jump."""
    return 0.2 * 1.38 ** (speed - 1)


def sharpen(t, smooth):
    """Smoothness for the fixed gradients: 10 = even blend, 1 = almost a hard edge."""
    return min(1.0, max(0.0, 0.5 + (t - 0.5) * (1 + (10 - smooth) * 0.7)))
