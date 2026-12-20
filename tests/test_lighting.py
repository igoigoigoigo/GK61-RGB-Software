import queue
import time

from turborgb import gk61, lighting
from tests.fakes import patch_open


def wait_done(events, timeout=5):
    end = time.time() + timeout
    seen = []
    while time.time() < end:
        try:
            kind, data = events.get(timeout=0.1)
        except queue.Empty:
            continue
        seen.append((kind, data))
        if kind == "preview_done":
            return seen
    raise AssertionError(f"preview never finished: {seen}")


def drag(preview, colors, mode):
    for c in colors:
        preview.push(c, mode)
        time.sleep(0.03)
    preview.finish(gk61.solid(colors[-1]), lighting.ALL_LAYERS)


def test_fast_preview_streams_then_saves_once(monkeypatch):
    fakes = patch_open(monkeypatch)
    events = queue.Queue()
    drag(lighting.LivePreview(events), [(i * 20, 0, 255) for i in range(10)], "fast")
    seen = wait_done(events)
    assert seen[-1] == ("preview_done", None)
    (fake,) = fakes
    ops = fake.ops()
    assert ops[ops.index((gk61.OP_SET_LAYER, gk61.LAYER_DRIVER))] == (0x0B, 5)
    assert any(op == (gk61.OP_DRIVER_REALTIME, gk61.RT_UPDATE) for op in ops)
    assert sum(1 for op in ops if op[0] == 0x21) == 4         # saved once, to 4 profiles
    assert fake.layer == gk61.LAYER_BASE                       # back out of driver mode


def test_fast_preview_falls_back_when_keyboard_ignores_it(monkeypatch):
    fakes = patch_open(monkeypatch, ignore_ops={gk61.OP_DRIVER_REALTIME})
    events = queue.Queue()
    drag(lighting.LivePreview(events), [(255, 0, i * 20) for i in range(10)], "fast")
    seen = wait_done(events, timeout=10)
    kinds = [k for k, _ in seen]
    assert "preview_fallback" in kinds
    assert seen[-1] == ("preview_done", None)
    assert fakes[-1].layer == gk61.LAYER_BASE


def test_effect_for_applies_brightness():
    (solid,) = lighting.effect_for("Solid color", "#ff8000", 50, 5)
    assert solid.params[0].rgb == (128, 64, 0)
    (wave,) = lighting.effect_for("Rainbow wave", "#ffffff", 50, 5)
    assert max(max(p.rgb) for p in wave.params) <= 128
