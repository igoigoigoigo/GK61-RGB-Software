import queue
import struct
import time

import pytest

from turborgb import gk61, layouts, lighting
from turborgb.motion import Motion, Together, sharpen
from tests.fakes import patch_open

SK61 = 656801884


@pytest.fixture(autouse=True)
def default_layout():
    yield
    lighting.set_model(None)


def profile(**kw):
    p = {"effect": lighting.MOVING, "color": "#ff7a00", "color2": "#8a2be2", "brightness": 100,
         "speed": 5, "smooth": 10, "seed": 3}
    p.update(kw)
    return p


# ---- layouts
@pytest.mark.parametrize("layout", [layouts.WIDE, layouts.SHIFTED, layouts.COMPACT])
def test_layouts_have_61_keys_inside_the_board(layout):
    assert len(layout.keys) == 61
    assert all(0 <= x <= 1 and 0 <= y <= 1 for x, y in layout.pos)
    assert max(layout.keys) < gk61.RT_LEDS


def test_sk61_uses_its_own_numbering():
    assert layouts.layout_for(SK61) is layouts.COMPACT
    keys = layouts.COMPACT.keys
    esc, tab, caps, fn = keys[0], keys[14], keys[28], keys[62]
    assert esc[1] < tab[1] < caps[1] < fn[1] and tab[0] < 0.1 and fn[0] > 0.9


def test_gradient_follows_key_positions_on_sk61():
    lighting.set_model(SK61)
    (e,) = lighting.effect_for(profile(effect="Gradient", color="#ff0000", color2="#0000ff"))
    color = {loc: p.rgb for p in e.params for loc in p.locations}
    assert color[0][0] > 240 and color[28][0] > 200          # Esc and Caps: color A side
    assert color[13][2] > 230 and color[40][2] > 230         # Backspace and Enter: color B side


# ---- motion
@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("speed, smooth", [(1, 1), (5, 10), (10, 5)])
def test_every_color_stays_between_a_and_b(seed, speed, smooth):
    a, b = (255, 122, 0), (138, 43, 226)
    (anim,) = lighting.effect_for(profile(speed=speed, smooth=smooth, seed=seed))
    for frame in anim.colors:
        for rgb in frame.values():
            t = (rgb[2] - a[2]) / (b[2] - a[2])
            assert all(abs(c - (x + (y - x) * t)) <= 1.5 for c, x, y in zip(rgb, a, b))


def test_speed_smoothness_and_seed_change_the_motion():
    pos = list(layouts.COMPACT.keys.values())

    def change(speed, smooth=10, seed=1):       # average change between stored frames
        m = Motion(seed, speed, smooth)
        f = [m.loop(pos, i / 28) for i in range(29)]
        assert f[0] == pytest.approx(f[28])     # closed loop: no jump
        return sum(abs(x - y) for p, q in zip(f, f[1:]) for x, y in zip(p, q))

    def contrast(smooth):                       # difference between neighboring keys
        return sum(sum(abs(x - y) for x, y in zip(f, f[1:]))
                   for s in range(6) for f in [Motion(s, 5, smooth).at(pos, 0)])

    assert change(1) < change(5) < change(10)
    assert contrast(10) < contrast(5) < contrast(1)
    assert Motion(1, 5, 5).at(pos, 0) != Motion(2, 5, 5).at(pos, 0)


def test_sharpen_keeps_ends_and_middle():
    assert [sharpen(t, 10) for t in (0, 0.25, 1)] == [0, 0.25, 1]
    assert sharpen(0, 1) == 0 and sharpen(0.5, 1) == 0.5 and sharpen(1, 1) == 1


@pytest.mark.parametrize("speed", [1, 5, 10])
@pytest.mark.parametrize("smooth", [1, 10])
def test_together_moves_every_key_from_a_to_b(speed, smooth):
    (anim,) = lighting.effect_for(profile(motion="together", speed=speed, smooth=smooth))
    colors = []
    for frame in anim.colors:
        assert len(frame) == 61 and len(set(frame.values())) == 1     # one color on the whole keyboard
        colors.append(next(iter(frame.values())))
    assert colors[0] == (255, 122, 0)
    assert min(abs(r - 138) + abs(g - 43) + abs(b - 226) for r, g, b in colors) < 20     # reaches color B


def test_together_loops_without_a_jump():
    for speed in range(1, 11):
        m = Together(speed, 10)
        assert m.loop([(0, 0)], 1.0) == pytest.approx(m.loop([(0, 0)], 0.0))


# ---- stored animation
def test_animation_records():
    lighting.set_model(SK61)
    data = gk61.encode_effects(lighting.effect_for(profile()))
    d1, frames, d2, params = struct.unpack_from("<iiii", data, 0)
    assert (d1, frames, d2, params) == (512, 28, 0, 0)
    for i in range(frames):
        assert struct.unpack_from("<HH", data, d1 + i * 708) == (0, 704)
        assert data[d1 + i * 708 + 4 + 3] == 0xFF            # Esc has a color
    assert len(data) == 512 + 28 * 708 < 20966               # the largest official effect


# ---- playing from the PC
def test_pc_player_streams_and_returns_to_the_profile(monkeypatch):
    fakes = patch_open(monkeypatch, ignore_ops={gk61.OP_DRIVER_REALTIME})     # the SK61 never answers these
    events = queue.Queue()
    player = lighting.PcPlayer(events)
    player.start(profile(), gk61.LAYER_1)
    time.sleep(0.6)
    player.stop()
    assert events.get(timeout=1) == ("playback_done", None)
    (fake,) = fakes
    updates = [p for p in fake.sent if p[0] == 0x1A and p[1] == 1]
    assert len(updates) >= 30 and len(updates) % 10 == 0
    assert all(p[5] == 56 for p in updates)
    assert fake.layer == gk61.LAYER_1
    assert not [p for p in fake.sent if p[0] == 0x27], "nothing is saved"


def test_pc_player_returns_to_the_profile_after_an_error(monkeypatch):
    fakes = patch_open(monkeypatch)
    monkeypatch.setattr(gk61.GK61, "stream_colors", lambda self, c: 1 / 0)
    events = queue.Queue()
    lighting.PcPlayer(events).start(profile(), gk61.LAYER_BASE)
    kind, err = events.get(timeout=2)
    assert kind == "playback_done" and err
    assert fakes[0].layer == gk61.LAYER_BASE
