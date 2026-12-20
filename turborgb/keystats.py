"""Key monitor data: the GK61 60% layout and press statistics (no GUI, testable)."""

import collections
import time

# (label, scan code, extended, width in key units); None scan = not reported to Windows (Fn)
LAYOUT = [
    [("Esc", 0x01, 0, 1), ("1", 0x02, 0, 1), ("2", 0x03, 0, 1), ("3", 0x04, 0, 1), ("4", 0x05, 0, 1),
     ("5", 0x06, 0, 1), ("6", 0x07, 0, 1), ("7", 0x08, 0, 1), ("8", 0x09, 0, 1), ("9", 0x0A, 0, 1),
     ("0", 0x0B, 0, 1), ("-", 0x0C, 0, 1), ("=", 0x0D, 0, 1), ("Backspace", 0x0E, 0, 2)],
    [("Tab", 0x0F, 0, 1.5), ("Q", 0x10, 0, 1), ("W", 0x11, 0, 1), ("E", 0x12, 0, 1), ("R", 0x13, 0, 1),
     ("T", 0x14, 0, 1), ("Y", 0x15, 0, 1), ("U", 0x16, 0, 1), ("I", 0x17, 0, 1), ("O", 0x18, 0, 1),
     ("P", 0x19, 0, 1), ("[", 0x1A, 0, 1), ("]", 0x1B, 0, 1), ("\\", 0x2B, 0, 1.5)],
    [("Caps", 0x3A, 0, 1.75), ("A", 0x1E, 0, 1), ("S", 0x1F, 0, 1), ("D", 0x20, 0, 1), ("F", 0x21, 0, 1),
     ("G", 0x22, 0, 1), ("H", 0x23, 0, 1), ("J", 0x24, 0, 1), ("K", 0x25, 0, 1), ("L", 0x26, 0, 1),
     (";", 0x27, 0, 1), ("'", 0x28, 0, 1), ("Enter", 0x1C, 0, 2.25)],
    [("Shift", 0x2A, 0, 2.25), ("Z", 0x2C, 0, 1), ("X", 0x2D, 0, 1), ("C", 0x2E, 0, 1), ("V", 0x2F, 0, 1),
     ("B", 0x30, 0, 1), ("N", 0x31, 0, 1), ("M", 0x32, 0, 1), (",", 0x33, 0, 1), (".", 0x34, 0, 1),
     ("/", 0x35, 0, 1), ("Shift", 0x36, 0, 2.75)],
    [("Ctrl", 0x1D, 0, 1.25), ("Win", 0x5B, 1, 1.25), ("Alt", 0x38, 0, 1.25), ("", 0x39, 0, 6.25),
     ("Alt", 0x38, 1, 1.25), ("Fn", None, 0, 1.25), ("Menu", 0x5D, 1, 1.25), ("Ctrl", 0x1D, 1, 1.25)],
]
WIDTH_UNITS = 15


class KeyStats:
    """Counting logic, kept apart from drawing so it can be tested."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.counts = collections.Counter()
        self.names = {}
        self.total = 0
        self.turbo = 0
        self.peak = 0
        self.down = set()
        self.recent = collections.deque(maxlen=24)
        self.times = collections.deque()

    def feed(self, key_id, name, down, source, now=None):
        """Returns True for a new press (not auto-repeat, not a release)."""
        now = time.monotonic() if now is None else now
        if source == "turbo":
            if down:
                self.turbo += 1
            return False
        if not down:
            self.down.discard(key_id)
            return False
        if key_id in self.down:
            return False  # auto-repeat
        self.down.add(key_id)
        self.counts[key_id] += 1
        self.names[key_id] = name
        self.total += 1
        self.recent.appendleft((name, source))
        self.times.append(now)
        self.peak = max(self.peak, self.kps(now))
        return True

    def kps(self, now=None):
        now = time.monotonic() if now is None else now
        while self.times and now - self.times[0] > 1.0:
            self.times.popleft()
        return len(self.times)

    def top(self, n=5):
        return [(self.names[k], c) for k, c in self.counts.most_common(n)]
