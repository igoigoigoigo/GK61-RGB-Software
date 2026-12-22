"""
GK61 / GK6X keyboard driver (SEMITEK firmware, USB 1EA7:0907).

Ported from the protocol documented by the open-source GK6X project
(github.com/pixeltris/GK6X, MIT). Only the protocol is used here; no
proprietary data files are needed.

Lighting effects are stored on the keyboard itself (on-board layers), so they
stay after this program closes and on other PCs.
"""

import colorsys
import logging
import struct
import threading

log = logging.getLogger("gk61")

VID, PID = 0x1EA7, 0x0907

# opcodes
OP_INFO = 0x01
OP_SET_LAYER = 0x0B
OP_PING = 0x0C
OP_DRIVER_REALTIME = 0x1A        # live per-LED colors, only shown in the "driver" layer
RT_UPDATE, RT_COMPLETE = 1, 2
RT_LEDS = 132
LAYER_DRIVER = 5
OP_LAYER_RESET_DATA_TYPE = 0x21
OP_LAYER_SET_LIGHT_VALUES = 0x27

INFO_FIRMWARE = 0x01
INFO_MODEL = 0x08
INFO_BUFFERS = 0x09

LAYER_BASE, LAYER_1, LAYER_2, LAYER_3 = 1, 2, 3, 4
DATA_TYPE_LIGHTING = 6

EFFECT_STATIC, EFFECT_DYNAMIC = 0, 3
COLOR_MONO, COLOR_RGB, COLOR_BREATHING = 0, 1, 2

MAX_EFFECTS = 32
NUM_LOCATIONS = 176          # 22 bytes of bits
ROW_WIDTH = 22               # location code = row * 22 + column
CHUNK = 0x38                 # payload bytes per report

# Known GK61-family model ids (as reported by the keyboard)
MODEL_NAMES = {
    655491085: "GK61 RGB", 656801968: "GK61 RGB", 656801967: "GK61S RGB",
    655491238: "GK61S RGB", 656801798: "GK61S RGB", 655491246: "GK61 RGB V2",
    656801923: "GK61 RGB V2", 656801972: "GK61X RGB", 656801922: "GK61X RGB",
    656801837: "GK61X RGB", 656801971: "GK61XS RGB", 656801921: "GK61XS RGB",
    656801835: "GK61XS RGB", 655491117: "SK61 RGB", 656801820: "SK61 RGB",
    656801878: "SK61 RGB", 656801884: "SK61 RGB", 656801885: "SK61S RGB",
}


# --------------------------------------------------------------------------
# CRC16 (CCITT, poly 0x1021, init 0xFFFF, no reflection)
# --------------------------------------------------------------------------
def _make_table():
    table = []
    for i in range(256):
        c = i << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) if c & 0x8000 else (c << 1)
        table.append(c & 0xFFFF)
    return table


CRC_TABLE = _make_table()


def crc16(data, iv=0xFFFF):
    crc = iv
    for b in data:
        crc = (CRC_TABLE[(b ^ (crc >> 8)) & 0xFF] ^ (crc << 8)) & 0xFFFF
    return crc


def insert_crc(payload):
    """payload: 64-byte bytearray; CRC goes in bytes 6-7."""
    payload[6] = payload[7] = 0
    c = crc16(payload)
    payload[6], payload[7] = c & 0xFF, c >> 8


def valid_crc(payload):
    p = bytearray(payload[:64])
    want = p[6] | (p[7] << 8)
    p[6] = p[7] = 0
    return crc16(p) == want


# --------------------------------------------------------------------------
# Packet framing
# --------------------------------------------------------------------------
LONG_OFFSET_OPS = {0x16, 0x1A, OP_LAYER_SET_LIGHT_VALUES}


def build_reports(op1, op2, data=None, op3=0):
    """Split a command into 64-byte payloads (without the HID report id)."""
    reports = []
    n = 1 if data is None else len(data) // CHUNK + 1
    long_off = op1 in LONG_OFFSET_OPS
    length_at = 5 if long_off else 4
    offset = 0
    for _ in range(n):
        p = bytearray(64)
        p[0], p[1] = op1, op2
        if op3:
            p[2] = op3
        if data is not None:
            chunk = data[offset:offset + CHUNK]
            p[8:8 + len(chunk)] = chunk
            if n > 1:
                p[2] = offset & 0xFF
                p[3] = (offset >> 8) & 0xFF
                if long_off:
                    p[5] = (offset >> 16) & 0xFF
                p[length_at] = len(chunk)
        insert_crc(p)
        reports.append(bytes(p))
        offset += CHUNK
    return reports


# --------------------------------------------------------------------------
# Lighting effect encoding
# --------------------------------------------------------------------------
def _bits(locations):
    b = bytearray(22)
    for loc in locations:
        if 0 <= loc < NUM_LOCATIONS:
            b[loc // 8] |= 1 << (loc % 8)
    return bytes(b)


def _color(rgb):
    r, g, b = rgb
    return r | (g << 8) | (b << 16)


ALL = range(NUM_LOCATIONS)


class Param:
    def __init__(self, color_type, rgb, locations=ALL, count=1, stay=0):
        self.color_type, self.rgb, self.locations = color_type, rgb, locations
        self.count, self.stay = count, stay

    def encode(self):
        if self.color_type == COLOR_BREATHING:
            v1, v2 = (100 // self.count if self.count else 0), self.stay
        else:
            v1, v2 = (360 // self.count if self.count else 0), 0
        return (struct.pack("<BB", self.color_type, 32) + _bits(self.locations)
                + struct.pack("<IHH", _color(self.rgb), v1, v2))


class Effect:
    """A dynamic effect: frames (which LEDs are lit) + params (how they're colored)."""

    def __init__(self, frames, params):
        self.frames = frames    # list of (count, locations)
        self.params = params

    def total_frames(self):
        return sum(c for c, _ in self.frames)

    def encode_frames(self):
        return b"".join((struct.pack("<HH", EFFECT_DYNAMIC, 22) + _bits(locs)) * count for count, locs in self.frames)


class FrameAnimation:
    """
    A color for every key in every frame, using the format's per-key RGB records (type 0).
    The official software stores one such record; playing several in a row is experimental.
    """

    MAX_FRAMES = 28                       # about 20 KB, the size of the largest official effect

    def __init__(self, frames):
        self.colors = frames[:self.MAX_FRAMES]     # each frame: {location: (r, g, b)}
        self.params = []

    def total_frames(self):
        return len(self.colors)

    def encode_frames(self):
        out = bytearray()
        for frame in self.colors:
            rec = bytearray(NUM_LOCATIONS * 4)
            for loc, (r, g, b) in frame.items():
                rec[loc * 4:loc * 4 + 4] = bytes((r, g, b, 0xFF))
            out += struct.pack("<HH", EFFECT_STATIC, len(rec)) + rec
        return bytes(out)


def encode_effects(effects, fill_slots=True):
    """
    Data block for OP_LAYER_SET_LIGHT_VALUES (header of 32 slots + bodies).

    The keyboard remembers which of the 32 slots is active (Fn+] steps through them).
    With fill_slots, every slot points at our effects, so the lighting shows up
    immediately whichever slot is active, without storing the data more than once.
    """
    body = bytearray(MAX_EFFECTS * 16)
    header = []
    for e in effects[:MAX_EFFECTS]:
        d1 = len(body)
        body += e.encode_frames()
        d2 = len(body) if e.params else 0
        for p in e.params:
            body += p.encode()
        header.append((d1, e.total_frames(), d2, len(e.params)))
    for i in range(MAX_EFFECTS):
        if i < len(header):
            vals = header[i]
        elif fill_slots and header:
            vals = header[i % len(header)]
        else:
            vals = (-1, -1, -1, -1)
        struct.pack_into("<iiii", body, i * 16, *vals)
    return bytes(body)


# ---- ready-made effects (no per-model key map needed) ----
def solid(rgb):
    return [Effect([(1, ALL)], [Param(COLOR_MONO, rgb, count=1)])]


def breathing(rgb, speed=5):
    """speed 1 (slow) .. 10 (fast)"""
    count = max(2, 44 - speed * 4)          # official files use 20
    return [Effect([(1, ALL)], [Param(COLOR_BREATHING, rgb, count=count, stay=5)])]


def spectrum(speed=5):
    count = max(4, 200 - speed * 19)         # official files use 100
    return [Effect([(50, ALL)], [Param(COLOR_RGB, (255, 0, 0), count=count)])]


def rainbow_wave(speed=5, reverse=False):
    count = max(4, 200 - speed * 19)
    params = []
    for col in range(ROW_WIDTH):
        h = (col / ROW_WIDTH) if not reverse else 1 - col / ROW_WIDTH
        rgb = tuple(round(c * 255) for c in colorsys.hsv_to_rgb(h, 1, 1))
        locs = [r * ROW_WIDTH + col for r in range(NUM_LOCATIONS // ROW_WIDTH)]
        params.append(Param(COLOR_RGB, rgb, locations=locs, count=count))
    return [Effect([(50, ALL)], params)]


def off():
    return solid((0, 0, 0))


# --------------------------------------------------------------------------
# Device
# --------------------------------------------------------------------------
class GK61Error(Exception):
    pass


class GK61:
    def __init__(self, transport):
        """transport: object with write(bytes65) and read(timeout_ms) -> bytes|None"""
        self.t = transport
        self.lock = threading.Lock()
        self.model_id = self.firmware_id = None
        self.firmware_version = None

    # ---- discovery ----
    @staticmethod
    def candidates():
        import hid
        out = []
        for d in hid.enumerate(VID, PID):
            if d.get("usage_page") == 0x01 and d.get("usage") in (0x02, 0x06):
                continue  # keyboard / mouse collections can't take commands
            out.append(d)
        # vendor-defined pages first
        out.sort(key=lambda d: 0 if d.get("usage_page", 0) >= 0xFF00 else 1)
        return out

    @classmethod
    def open(cls):
        import hid
        errors = []
        for d in cls.candidates():
            dev = hid.device()
            try:
                dev.open_path(d["path"])
            except OSError as e:
                errors.append(str(e))
                continue
            kb = cls(HidTransport(dev))
            try:
                kb.handshake()
                return kb
            except GK61Error as e:
                errors.append(str(e))
                dev.close()
        raise GK61Error("GK61 not found or not answering." + (f" ({errors[-1]})" if errors else ""))

    def close(self):
        self.t.close()

    # ---- protocol ----
    def _transact(self, payload, op1):
        self.t.write(b"\x00" + payload)
        for _ in range(40):                       # skip unsolicited packets
            r = self.t.read(1000)
            if r is None:
                raise GK61Error("keyboard didn't answer")
            r = bytes(r)
            if len(r) == 65 and r[0] == 0:
                r = r[1:]
            if len(r) < 64:
                continue
            if r[0] == op1:
                if not valid_crc(r):
                    raise GK61Error("bad checksum from keyboard")
                return r
        raise GK61Error("no matching reply")

    def command(self, op1, op2, data=None, op3=0):
        with self.lock:
            reply = None
            reports = build_reports(op1, op2, data, op3)
            for i, p in enumerate(reports):
                try:
                    reply = self._transact(p, op1)
                except GK61Error as e:
                    log.warning("op %02X/%02X packet %d/%d failed: %s", op1, op2, i + 1, len(reports), e)
                    raise
            if op1 not in (OP_DRIVER_REALTIME, OP_PING):
                log.debug("op %02X/%02X ok (%d packets) reply=%s", op1, op2, len(reports), bytes(reply[:12]).hex())
            return reply

    def _info(self, sub):
        r = self.command(OP_INFO, sub)
        if r[2] != 1:
            raise GK61Error(f"info {sub} refused")
        return r[8:]

    def handshake(self):
        b = self._info(INFO_BUFFERS)
        if b[0] == 0 or b[1] == 0:
            raise GK61Error("bad buffer size")
        f = self._info(INFO_FIRMWARE)
        self.firmware_id = struct.unpack_from("<I", f)[0]
        self.firmware_version = f"{f[5]}.{f[4]}"
        m = self._info(INFO_MODEL)
        self.model_id = struct.unpack_from("<I", m)[0]
        if crc16(m[:6]) != struct.unpack_from("<H", m, 6)[0]:
            raise GK61Error("bad model checksum")
        return self.model_id

    @property
    def model_name(self):
        return MODEL_NAMES.get(self.model_id, f"GK6X keyboard (model {self.model_id})")

    def ping(self):
        self.command(OP_PING, 0)

    def set_layer(self, layer):
        self.command(OP_SET_LAYER, layer)

    # How to make the keyboard start playing a newly saved effect (firmware versions differ):
    #   "driver"        enter driver mode and leave it again; the keyboard restarts its stored lighting
    #   "driver_reset"  as "driver", but clear the lighting table before writing it
    #   "profile"       hop to another profile and back
    REFRESH_METHODS = ("driver", "driver_reset", "profile")
    refresh_method = "driver"

    def show_layer(self, layer):
        """Switch to `layer` and make the keyboard reload the lighting it plays."""
        if self.refresh_method.startswith("driver"):
            self.set_layer(LAYER_DRIVER)
        else:
            self.set_layer(LAYER_1 if layer == LAYER_BASE else LAYER_BASE)
        self.set_layer(layer)

    def realtime_colors(self, colors):
        """Show one color per LED right now (driver layer, nothing saved). colors: RT_LEDS (r, g, b)."""
        data = b"".join(bytes((r, g, b, 0xFF)) for r, g, b in colors[:RT_LEDS])
        data += bytes(4) * (RT_LEDS - min(len(colors), RT_LEDS))
        self.command(OP_DRIVER_REALTIME, RT_UPDATE, data)
        self.command(OP_DRIVER_REALTIME, RT_COMPLETE)

    def stream_colors(self, colors):
        """
        Like realtime_colors, but doesn't wait for replies: the SK61 never answers these packets.
        The data is padded to whole packets, as the official software does.
        """
        data = b"".join(bytes((r, g, b, 0xFF)) for r, g, b in colors[:RT_LEDS])
        data = data.ljust(-(-RT_LEDS * 4 // CHUNK) * CHUNK, b"\0")
        with self.lock:
            for p in build_reports(OP_DRIVER_REALTIME, RT_UPDATE, data)[:len(data) // CHUNK]:
                self.t.write(b"\x00" + p)
            self.t.write(b"\x00" + build_reports(OP_DRIVER_REALTIME, RT_COMPLETE)[0])
            for _ in range(20):                       # drop whatever the keyboard did send
                if self.t.read(1) is None:
                    break

    def realtime_frame(self, rgb):
        """Show one color on every LED right now."""
        self.realtime_colors([rgb] * RT_LEDS)

    def set_lighting(self, effects, layers=(LAYER_BASE, LAYER_1, LAYER_2, LAYER_3)):
        data = encode_effects(effects)
        for layer in layers:
            self._write_lighting(layer, data)
        self.show_layer(layers[0])

    def set_lighting_many(self, items, show_layer):
        """Different effects per profile: items = [(effects, layer), ...]; then show show_layer."""
        for effects, layer in items:
            self._write_lighting(layer, encode_effects(effects))
        self.show_layer(show_layer)

    # "Reset lighting" (21 xx 06) before a write also stops the effect that is playing, which
    # can leave the keys dark until Fn+]. The write replaces the whole effect table anyway
    # (all 32 slots point at our effect), so it is only sent for the "driver_reset" method.
    def _write_lighting(self, layer, data):
        if self.refresh_method == "driver_reset":
            self.command(OP_LAYER_RESET_DATA_TYPE, layer, None, DATA_TYPE_LIGHTING)
        self.command(OP_LAYER_SET_LIGHT_VALUES, layer, data)


class HidTransport:
    def __init__(self, dev):
        self.dev = dev

    def write(self, data):
        if self.dev.write(list(data)) < 0:
            raise GK61Error("write failed")

    def read(self, timeout_ms):
        r = self.dev.read(65, timeout_ms)
        return bytes(r) if r else None

    def close(self):
        try:
            self.dev.close()
        except Exception:
            pass
