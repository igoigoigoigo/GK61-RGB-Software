"""A software stand-in for the GK61, used by the tests (no hardware needed)."""

import struct
import time

from turborgb import gk61

MODEL_ID = 656801968        # "GK61 RGB"
FIRMWARE_ID = 0x95219010


class FakeGK61:
    """Answers like the keyboard: echoes the opcode, status 1, valid CRC. Records what it was sent."""

    def __init__(self, ignore_ops=(), latency=0.0):
        self.sent = []
        self.pending = []
        self.layer = gk61.LAYER_BASE
        self.ignore_ops = set(ignore_ops)
        self.latency = latency

    # transport interface used by gk61.GK61
    def write(self, data):
        assert len(data) == 65 and data[0] == 0, "reports are 64 bytes plus report id 0"
        p = bytearray(data[1:])
        assert gk61.valid_crc(p), "host sent a bad checksum"
        self.sent.append(bytes(p))
        if p[0] in self.ignore_ops:
            return
        if p[0] == gk61.OP_SET_LAYER:
            self.layer = p[1]
        r = bytearray(64)
        r[0], r[1], r[2] = p[0], p[1], 1
        if p[:2] == b"\x01\x09":
            r[8:10] = b"\x10\x10"
        elif p[:2] == b"\x01\x01":
            r[8:14] = struct.pack("<IBB", FIRMWARE_ID, 2, 1)
        elif p[:2] == b"\x01\x08":
            m = struct.pack("<IH", MODEL_ID, 0xFFFF)
            r[8:14] = m
            r[14:16] = struct.pack("<H", gk61.crc16(m))
        gk61.insert_crc(r)
        self.pending.append(bytes(r))
        if self.latency:
            time.sleep(self.latency)

    def read(self, timeout_ms):
        if self.pending:
            return self.pending.pop(0)
        time.sleep(min(timeout_ms, 50) / 1000)
        return None

    def close(self):
        pass

    # helpers for assertions
    def ops(self):
        return [(p[0], p[1]) for p in self.sent]


def patch_open(monkeypatch_or_module, **kw):
    """Make gk61.GK61.open() return a handshaken keyboard backed by a FakeGK61."""
    fakes = []

    def fake_open():
        f = FakeGK61(**kw)
        fakes.append(f)
        kb = gk61.GK61(f)
        kb.handshake()
        return kb

    if hasattr(monkeypatch_or_module, "setattr") and not isinstance(monkeypatch_or_module, type):
        monkeypatch_or_module.setattr(gk61.GK61, "open", staticmethod(fake_open))
    else:
        gk61.GK61.open = staticmethod(fake_open)
    return fakes
