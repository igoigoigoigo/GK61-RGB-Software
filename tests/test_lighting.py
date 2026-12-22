import json
import queue
import time

import pytest

from turborgb import config, gk61, lighting
from tests.fakes import FakeGK61, patch_open


def profile(**kw):
    p = {"effect": "Solid color", "color": "#ff0000", "color2": "#0000ff", "brightness": 100, "speed": 5}
    p.update(kw)
    return p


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


def drag(preview, colors, mode, layer=gk61.LAYER_BASE):
    for c in colors:
        p = profile(color=lighting.rgb_to_hex(c))
        preview.push(lighting.preview_colors(p), lighting.effect_for(p), layer, mode)
        time.sleep(0.03)
    preview.finish(lighting.effect_for(p), layer)


# ---- effects -------------------------------------------------------------
@pytest.mark.parametrize("name", [e for e in lighting.EFFECTS if e != lighting.MOVING])
@pytest.mark.parametrize("speed", [1, 5, 10])
def test_every_effect_encodes_and_stays_small(name, speed):
    effects = lighting.effect_for(profile(effect=name, speed=speed))
    data = gk61.encode_effects(effects)
    assert len(data) < 3000, "uploads are kept close to the size of the official effects"
    for e in effects:
        assert sum(c for c, _ in e.frames) <= 100
        assert 1 <= len(e.params) <= 22


def test_gradient_runs_from_color_a_to_color_b():
    (e,) = lighting.effect_for(profile(effect="Gradient", color="#ff0000", color2="#0000ff"))
    first, last_key = e.params[0], e.params[lighting.COLS - 1]
    assert first.rgb == (255, 0, 0)
    assert last_key.rgb == (0, 0, 255)
    assert all(p.color_type == gk61.COLOR_MONO for p in e.params)


def test_gradient_breathing_breathes():
    (e,) = lighting.effect_for(profile(effect="Gradient breathing"))
    assert all(p.color_type == gk61.COLOR_BREATHING for p in e.params)


def test_scanner_sweeps_both_ways():
    (e,) = lighting.scanner((255, 255, 255), speed=10)
    lit_cols = [min({loc % gk61.ROW_WIDTH for loc in locs if loc < 22}) for _, locs in e.frames]
    assert lit_cols[0] == 0 and max(lit_cols) >= lighting.COLS - 3 and lit_cols[-1] <= 1


def test_rainbow_directions_use_different_groupings():
    sizes = {d: len(lighting.rainbow(d, 5)[0].params) for d in ("horizontal", "vertical", "diagonal")}
    assert sizes["vertical"] == 5
    assert sizes["horizontal"] == lighting.COLS
    assert sizes["diagonal"] <= 16


def test_brightness_scales_every_color():
    (e,) = lighting.effect_for(profile(effect="Rainbow wave", brightness=50))
    assert max(max(p.rgb) for p in e.params) <= 128
    (s,) = lighting.effect_for(profile(effect="Solid color", color="#ff8000", brightness=50))
    assert s.params[0].rgb == (128, 64, 0)


def test_preview_colors_match_gradient_ends():
    cols = lighting.preview_colors(profile(effect="Gradient"))
    assert len(cols) == gk61.RT_LEDS
    assert cols[0] == (255, 0, 0) and cols[14][2] > 240 and cols[14][0] < 15


# ---- profiles ------------------------------------------------------------
def test_each_profile_is_written_with_its_own_effect():
    fake = FakeGK61()
    kb = gk61.GK61(fake)
    items = [(lighting.effect_for(profile(effect=e)), layer)
             for e, layer in zip(["Solid color", "Gradient", "Scanner", "Off"], lighting.PROFILE_LAYERS)]
    kb.set_lighting_many(items, show_layer=gk61.LAYER_2)
    written = sorted({p[1] for p in fake.sent if p[0] == gk61.OP_LAYER_SET_LIGHT_VALUES})
    assert written == [1, 2, 3, 4]
    sizes = {}
    for p in fake.sent:
        if p[0] == gk61.OP_LAYER_SET_LIGHT_VALUES:
            sizes[p[1]] = sizes.get(p[1], 0) + 1
    assert len(set(sizes.values())) > 1, "profiles got different effects"
    assert fake.layer == gk61.LAYER_2


def test_old_config_moves_to_base_profile(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"rgb_effect": "Breathing", "rgb_color": "#123456", "rgb_brightness": 40,
                                "rgb_all_layers": True, "keys": []}))
    monkeypatch.setattr(config, "CONFIG_PATH", str(path))
    cfg = config.load_config()
    assert cfg["profiles"][0]["effect"] == "Breathing"
    assert cfg["profiles"][0]["color"] == "#123456"
    assert cfg["profiles"][0]["brightness"] == 40
    assert len(cfg["profiles"]) == 4 and "rgb_effect" not in cfg


# ---- live preview --------------------------------------------------------
def test_fast_preview_streams_then_saves_once(monkeypatch):
    fakes = patch_open(monkeypatch)
    events = queue.Queue()
    drag(lighting.LivePreview(events), [(i * 20, 0, 255) for i in range(10)], "fast", gk61.LAYER_1)
    seen = wait_done(events)
    assert seen[-1] == ("preview_done", None)
    (fake,) = fakes
    ops = fake.ops()
    assert (gk61.OP_SET_LAYER, gk61.LAYER_DRIVER) in ops
    assert (gk61.OP_DRIVER_REALTIME, gk61.RT_UPDATE) in ops
    assert {op for op in ops if op[0] == 0x27} == {(0x27, gk61.LAYER_1)}   # saved to the edited profile only
    assert fake.layer == gk61.LAYER_1                                      # and that profile is shown


def test_fast_preview_falls_back_when_keyboard_ignores_it(monkeypatch):
    fakes = patch_open(monkeypatch, ignore_ops={gk61.OP_DRIVER_REALTIME})
    events = queue.Queue()
    drag(lighting.LivePreview(events), [(255, 0, i * 20) for i in range(10)], "fast", gk61.LAYER_3)
    seen = wait_done(events, timeout=10)
    assert "preview_fallback" in [k for k, _ in seen]
    assert seen[-1] == ("preview_done", None)
    assert fakes[-1].layer == gk61.LAYER_3
