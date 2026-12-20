import struct

import pytest

from turborgb import gk61
from tests.fakes import FakeGK61, MODEL_ID


def test_crc_is_ccitt_false():
    # standard check value for CRC-16/CCITT-FALSE
    assert gk61.crc16(b"123456789") == 0x29B1


def test_single_report_layout():
    (p,) = gk61.build_reports(0x01, 0x09)
    assert len(p) == 64
    assert p[:2] == b"\x01\x09"
    assert gk61.valid_crc(p)


def test_reset_puts_data_type_in_byte_2():
    (p,) = gk61.build_reports(gk61.OP_LAYER_RESET_DATA_TYPE, gk61.LAYER_2, None, gk61.DATA_TYPE_LIGHTING)
    assert p[0] == 0x21 and p[1] == gk61.LAYER_2 and p[2] == gk61.DATA_TYPE_LIGHTING


def test_multi_report_offsets_and_lengths():
    data = bytes(range(256)) * 3  # 768 bytes
    reports = gk61.build_reports(gk61.OP_LAYER_SET_LIGHT_VALUES, 1, data)
    assert len(reports) == len(data) // gk61.CHUNK + 1
    rebuilt = b""
    for i, p in enumerate(reports):
        offset = p[2] | p[3] << 8
        length = p[5]                       # long-offset opcodes keep the length in byte 5
        assert offset == i * gk61.CHUNK
        assert gk61.valid_crc(p)
        rebuilt += p[8:8 + length]
    assert rebuilt == data


def test_effect_header_and_records():
    data = gk61.encode_effects(gk61.breathing((255, 0, 0), speed=5))
    d1, frames, d2, params = struct.unpack_from("<iiii", data, 0)
    assert (d1, frames, params) == (512, 1, 1)
    # every slot points at the same effect, so it shows whichever slot the keyboard has active
    for slot in range(gk61.MAX_EFFECTS):
        assert struct.unpack_from("<iiii", data, slot * 16) == (d1, frames, d2, params)
    assert len(data) == 512 + 26 + 32          # the effect itself is stored once
    assert struct.unpack_from("<HH", data, d1) == (gk61.EFFECT_DYNAMIC, 22)
    ctype, size = data[d2], data[d2 + 1]
    assert (ctype, size) == (gk61.COLOR_BREATHING, 32)
    color = struct.unpack_from("<I", data, d2 + 24)[0]
    assert color == 0x0000FF        # red in the low byte


def test_rainbow_wave_has_a_param_per_column():
    (effect,) = gk61.rainbow_wave(5)
    assert len(effect.params) == gk61.ROW_WIDTH


def test_handshake_reads_model_and_firmware():
    kb = gk61.GK61(FakeGK61())
    assert kb.handshake() == MODEL_ID
    assert kb.model_name == "GK61 RGB"
    assert kb.firmware_version == "1.2"   # minor byte first, then major


def test_set_lighting_writes_each_layer_without_reset():
    fake = FakeGK61()
    kb = gk61.GK61(fake)
    kb.set_lighting(gk61.solid((0, 200, 255)))
    ops = fake.ops()
    assert not [op for op in ops if op[0] == 0x21], "no reset: it would stop the active effect slot"
    assert {op for op in ops if op[0] == 0x27} == {(0x27, l) for l in (1, 2, 3, 4)}
    # through driver mode and back, so the keyboard restarts the lighting it plays
    assert ops[-2:] == [(gk61.OP_SET_LAYER, gk61.LAYER_DRIVER), (gk61.OP_SET_LAYER, gk61.LAYER_BASE)]
    assert fake.layer == gk61.LAYER_BASE


@pytest.mark.parametrize("method, first", [("driver", gk61.LAYER_DRIVER), ("driver_reset", gk61.LAYER_DRIVER),
                                           ("profile", gk61.LAYER_BASE)])
def test_refresh_methods(method, first):
    fake = FakeGK61()
    kb = gk61.GK61(fake)
    kb.refresh_method = method
    kb.set_lighting(gk61.solid((1, 2, 3)), (gk61.LAYER_2,))
    ops = fake.ops()
    assert ops[-2:] == [(gk61.OP_SET_LAYER, first), (gk61.OP_SET_LAYER, gk61.LAYER_2)]
    resets = [op for op in ops if op[0] == gk61.OP_LAYER_RESET_DATA_TYPE]
    assert resets == ([(0x21, gk61.LAYER_2)] if method == "driver_reset" else [])


def test_unsolicited_packets_are_skipped():
    fake = FakeGK61()
    kb = gk61.GK61(fake)
    real_write = fake.write

    def write_with_noise(data):
        fake.pending.append(b"\x18" + bytes(63))   # a key callback the keyboard sends on its own
        real_write(data)

    fake.write = write_with_noise
    assert kb.handshake() == MODEL_ID


def test_no_answer_raises():
    kb = gk61.GK61(FakeGK61(ignore_ops={gk61.OP_SET_LAYER}))
    with pytest.raises(gk61.GK61Error):
        kb.set_layer(gk61.LAYER_BASE)


def test_empty_slots_without_fill():
    data = gk61.encode_effects(gk61.solid((1, 2, 3)), fill_slots=False)
    assert struct.unpack_from("<iiii", data, 16) == (-1, -1, -1, -1)
