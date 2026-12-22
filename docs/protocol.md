# GK61 USB protocol

TurboRGB talks to the keyboard over raw HID, using the protocol of SEMITEK's GK6X firmware.
It's based on the reverse-engineering done by the [GK6X project](https://github.com/pixeltris/GK6X).
Everything below is implemented in [`turborgb/gk61.py`](../turborgb/gk61.py) and covered by [`tests/test_gk61.py`](../tests/test_gk61.py).

## Device

| | |
|---|---|
| USB ID | `1EA7:0907` (VID registered to Sharkoon, used by SEMITEK firmware) |
| Interface | the vendor-defined HID collection; keyboard and mouse collections are skipped |
| Reports | 64 bytes plus report ID `0x00` (65 bytes written) |

Every command gets a reply that starts with the same opcode. The keyboard can also send packets on its own, for example when you switch layers. Those are skipped while waiting for a reply.

## Packet layout (64 bytes)

| Offset | Size | Meaning |
|---|---|---|
| 0 | 1 | opcode |
| 1 | 1 | sub-opcode, usually the layer |
| 2–3 | 2 | data offset (multi-packet commands), or the data type for `0x21` |
| 4 or 5 | 1 | number of data bytes in this packet. It's at offset 5 for opcodes `0x16`, `0x1A` and `0x27`, which use a 3-byte offset, and at 4 otherwise. |
| 6–7 | 2 | CRC-16, little-endian |
| 8–63 | 56 | data |

Data longer than 56 bytes is split across packets (`len // 56 + 1` of them).
The **CRC** is CRC-16/CCITT-FALSE (polynomial `0x1021`, initial value `0xFFFF`, not reflected). It's computed over the whole 64-byte packet with bytes 6–7 set to zero.

## Commands used

| Opcode | Name | Use |
|---|---|---|
| `01 09` | info: buffer sizes | handshake step 1 |
| `01 01` | info: firmware | handshake step 2 (`uint32 id, byte minor, byte major`) |
| `01 08` | info: model | handshake step 3 (`uint32 model, uint16, uint16 crc of the first 6 bytes`) |
| `0B xx` | set layer | `1` base, `2`–`4` profiles 1–3, `5` driver mode. The keyboard reloads a profile's lighting only when it *switches* to it; asking for the profile it's already on does nothing. So after saving, TurboRGB hops to another profile and straight back (`show_layer`). |
| `0C 00` | ping | keep-alive |
| `1A 01` / `1A 02` | real-time lighting | 132 × RGBA, then "complete". Only shown in driver mode (`0B 05`). On at least one GK61 firmware (`0x90219022`, reported as SK61 RGB), the keyboard accepts `0B 05` but never answers `1A 01`, probably because it needs an undocumented `17 01` driver config first. |
| `21 xx` | reset data type | type `6` = lighting, for layer `xx` |
| `27 xx` | set lighting | lighting effect table for layer `xx` |

## Lighting effect table (`27 xx`)

The header has 32 slots of 16 bytes: `int32 frames_offset, int32 frame_count, int32 params_offset, int32 param_count`. Unused slots are `-1, -1, -1, -1`.

The keyboard remembers which slot is active, and **Fn + ]** steps to the next one. If the active slot is empty, the lights stay off. TurboRGB therefore points **all 32 slots** at the same effect data. The new lighting shows immediately whichever slot is active, and the data is stored only once.

**Frames** (one record per frame tick):

```
uint16 type = 3   (dynamic)
uint16 22
byte[22]          bit set of lit LEDs (176 bits)
```

**Params** (32 bytes each), which decide how the lit LEDs are colored:

```
byte   color_type   0 = monochrome, 1 = RGB cycle, 2 = breathing
byte   32
byte[22] LEDs this param applies to
uint32 color        R | G << 8 | B << 16
uint16 v1           360 / count (RGB cycle) or 100 / count (breathing)
uint16 v2           0, or "stay" time for breathing
```

**How TurboRGB builds its effects** (see `turborgb/lighting.py`). Each effect combines these two parts:

| Effect | Frames | Params |
|---|---|---|
| Solid, Breathing, Color fade, Cycle | one frame, all LEDs | one param for all LEDs (mono / breathing / RGB) |
| Gradient, Gradient breathing | one frame, all LEDs | one mono or breathing param per key column, colors blended from A to B |
| Wave, Vertical, Diagonal | 50 frames, all LEDs | one RGB-cycle param per column, row or diagonal, each starting at a different hue |
| Scanner | one frame per bar position, there and back | one mono param |
| Sparkle, Rainbow sparkle | 24 frames, a random quarter of the keys each | one mono param, or one RGB-cycle param per column |

Speed sets each param's period and how many ticks each frame is held. Every effect is kept under about 2.5 KB per profile, close to the size of the official effects.

**Color rules (params) and time.** A rule colors a fixed set of LEDs. It can hold a color, breathe it (fade to black), or cycle the hue around the whole wheel, but it can't move between two chosen colors. Frames only switch LEDs on and off. That's why a two-color fade isn't one of the documented building blocks. The beta *A ↔ B fade* tests whether overlapping rules (color A held, color B breathing) get blended by the firmware.

**Profiles.** Each profile (`21`/`27` with layer 1–4) has its own table, so *Save all 4* writes four different tables and then shows the profile being edited.

**Full-color frames (type 0).** A frame record can also be `uint16 0, uint16 704, 176 × (R, G, B, 0xFF)`, a color for every LED, with no params (offset and count 0). The official software stores a single one. The *Moving gradient* stores 24 to 28 in a row (about 20 KB, the size of the largest official effect). Whether a given firmware plays them as an animation is unconfirmed.

**LED numbering.** The *location code* of an LED depends on the board, chosen by model ID in `turborgb/layouts.py`:

| Layout | Codes | Models |
|---|---|---|
| wide | `row × 22 + column` | most GK61 boards |
| shifted | the same, one row further down | 655491085, 655491117 |
| compact | keys numbered 0–62 in reading order | 656801820, 656801884, 656801885 (SK61) |

Whole-keyboard effects set all 176 bits, so they work on every layout. Effects that depend on position ask the layout for each LED's x and y.

## What TurboRGB sends

**Saving an effect**, for each selected layer:

```
27 <layer> <table…>      effect table, in 56-byte chunks (all 32 slots point at the effect)
```

Then the keyboard has to be told to start playing the new table. It keeps playing the effect it already loaded, and asking for the profile it's already on does nothing. TurboRGB offers three refresh methods (`GK61.refresh_method`):

| Method | Sends | Notes |
|---|---|---|
| `driver` (default) | `0B 05`, `0B <layer>` | enter driver mode and leave it, so the keyboard restarts its stored lighting |
| `driver_reset` | `21 <layer> 06` before the write, then as `driver` | clears the table first |
| `profile` | `0B <other>`, `0B <layer>` | hop to another profile and back |

On firmware `0x90219022` (SK61 RGB), a `21` reset alone stops the playing effect and leaves the keys dark until Fn + ], and a profile hop doesn't restart the effect. The method can be changed under Devices → Lighting refresh.

**Live preview (Fast mode):**

```
0B 05                    driver mode
1A 01 <528 bytes>        colors (repeated while dragging, also acts as keep-alive)
1A 02                    complete
…
27 <layer>               save the final effect
0B <other>, 0B <layer>   back to that profile
```

If `0B 05` or `1A` isn't answered, the app goes back to the base layer and continues in Compatible mode, which writes `27` to the profile being edited and is throttled to about 5 saves per second.
