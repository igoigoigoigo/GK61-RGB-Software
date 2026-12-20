import queue
import time

import pytest

from turborgb import turbo

A = {"vk": 0x41, "scan": 0x1E, "ext": False, "name": "A", "rate": 20, "mode": "hold"}
B = {"vk": 0x42, "scan": 0x30, "ext": False, "name": "B", "rate": 10, "mode": "toggle"}


@pytest.fixture
def engine(monkeypatch):
    sent = []
    monkeypatch.setattr(turbo, "send_key", lambda scan, ext, up: sent.append((scan, up)))
    monkeypatch.setattr(turbo, "key_name", lambda scan, ext, vk: f"VK 0x{vk:02X}")  # same on every OS
    eng = turbo.TurboEngine(queue.Queue())
    eng.set_bindings([A, B])
    eng.sent = sent
    yield eng
    eng.shutdown()


def presses(sent, scan):
    downs = sum(1 for s, up in sent if s == scan and not up)
    ups = sum(1 for s, up in sent if s == scan and up)
    return downs, ups


def test_other_keys_pass_through(engine):
    assert engine.handle(0x43, 0x2E, False, True, False) is False


def test_hold_mode_repeats_until_release(engine):
    assert engine.handle(0x41, 0x1E, False, True, False) is True
    time.sleep(0.32)
    assert engine.handle(0x41, 0x1E, False, True, False) is True    # auto-repeat swallowed
    assert engine.handle(0x41, 0x1E, False, False, False) is True
    time.sleep(0.1)
    downs, ups = presses(engine.sent, 0x1E)
    assert 4 <= downs <= 9 and downs == ups   # 20/s for ~0.32 s, with timer slack


def test_toggle_mode_starts_and_stops(engine):
    for _ in range(2):
        engine.handle(0x42, 0x30, False, True, False)
        engine.handle(0x42, 0x30, False, False, False)
        time.sleep(0.3)
    n = len(engine.sent)
    time.sleep(0.25)
    assert len(engine.sent) == n, "still firing after the second tap"
    downs, ups = presses(engine.sent, 0x30)
    assert downs >= 2 and downs == ups


def test_injected_events_are_ignored(engine):
    assert engine.handle(0x41, 0x1E, False, True, True) is False


def test_scroll_lock_switches_turbo_off(engine):
    engine.handle(0x91, 0x46, False, True, False)
    engine.handle(0x91, 0x46, False, False, False)
    assert engine.enabled is False
    assert engine.handle(0x41, 0x1E, False, True, False) is False


def test_capture_reports_the_next_key(engine):
    engine.capture = True
    assert engine.handle(0x44, 0x20, False, True, False) is True
    kinds = []
    while not engine.events.empty():
        kinds.append(engine.events.get_nowait())
    assert ("captured", {"vk": 0x44, "scan": 0x20, "ext": False, "name": "VK 0x44"}) in kinds
