import queue

from turborgb import turbo
from turborgb.keystats import LAYOUT, KeyStats, WIDTH_UNITS


def test_layout_rows_are_60_percent_wide():
    for row in LAYOUT:
        assert sum(w for *_, w in row) == WIDTH_UNITS


def test_repeat_and_release_are_not_counted():
    s = KeyStats()
    a = (0x1E, 0)
    assert s.feed(a, "A", True, "key", now=0.0) is True
    assert s.feed(a, "A", True, "key", now=0.1) is False      # auto-repeat while held
    assert s.feed(a, "A", False, "key", now=0.2) is False     # release
    assert s.feed(a, "A", True, "key", now=0.3) is True
    assert s.total == 2 and s.counts[a] == 2
    assert [n for n, _ in s.recent] == ["A", "A"]


def test_turbo_presses_are_counted_separately():
    s = KeyStats()
    for i in range(5):
        s.feed((0x21, 0), "F", True, "turbo", now=i * 0.05)
        s.feed((0x21, 0), "F", False, "turbo", now=i * 0.05 + 0.02)
    assert s.turbo == 5 and s.total == 0


def test_keys_per_second_and_peak():
    s = KeyStats()
    for i in range(8):
        k = (0x10 + i, 0)
        s.feed(k, str(i), True, "key", now=i * 0.1)
        s.feed(k, str(i), False, "key", now=i * 0.1 + 0.05)
    assert s.kps(now=0.75) == 8 and s.peak == 8
    assert s.kps(now=5.0) == 0 and s.peak == 8


def test_top_keys():
    s = KeyStats()
    for name, n in (("W", 5), ("A", 3), ("D", 1)):
        for i in range(n):
            s.feed((ord(name), 0), name, True, "key")
            s.feed((ord(name), 0), name, False, "key")
    assert s.top(2) == [("W", 5), ("A", 3)]


def test_engine_reports_keys_only_when_monitoring(monkeypatch):
    monkeypatch.setattr(turbo, "send_key", lambda *a: None)
    eng = turbo.TurboEngine(queue.Queue())
    eng.handle(0x41, 0x1E, False, True, False)
    assert eng.events.empty()
    eng.monitor = True
    eng.handle(0x41, 0x1E, False, True, False)
    eng.handle(0x41, 0x1E, False, True, True, ours=True)
    eng.handle(0x41, 0x1E, False, True, True)
    got = [eng.events.get_nowait() for _ in range(3)]
    assert [d[4] for _, d in got] == ["key", "turbo", "injected"]
