# Using TurboRGB

TurboRGB has three pages in the sidebar: **Turbo keys**, **Lighting** and **Devices**.
At the bottom of the sidebar you'll see whether the GK61 is connected and whether turbo is on.

## Lighting

<img src="images/lighting.png" width="720" alt="Lighting page">

### Effects

| Effect | What it does | Uses color | Uses speed |
|---|---|:-:|:-:|
| Solid color | Every key in one color | ✓ | |
| Breathing | The color fades in and out | ✓ | ✓ |
| Color cycle | All keys move through the rainbow together | | ✓ |
| Rainbow wave | A rainbow moves across the keyboard, left to right | | ✓ |
| Rainbow wave ⟲ | The same wave, right to left | | ✓ |
| Off | Turns the lighting off | | |

The color palette appears only for effects that use a color, and the speed slider only for effects that move.

### Choosing a color

- **Click or drag on the palette.** Hue runs from left to right, and the color gets paler toward the bottom. The keys change while you drag, and the color is saved to the keyboard when you let go.
- **Preset swatches** below the palette apply right away.
- **Click the big swatch** to type an exact color.
- **Brightness** also updates the keys live while you drag it.

### Settings

- **All 4 on-board profiles.** The GK61 has a base profile and three more that you switch between with the keyboard's Fn shortcuts. When this is on, the effect is written to all four. When it's off, only the base profile changes.
- **Live preview:**
  - **Fast** uses the keyboard's real-time lighting mode. Nothing is saved until you let go of the mouse.
  - **Compatible** saves the color to the base profile about 5 times a second while you drag. It works on every GK61.

  Not every firmware version supports Fast. If the keyboard doesn't answer it, TurboRGB switches to Compatible automatically and remembers that.
- **Apply to keyboard** saves the selected effect. **Lights off** turns the lighting off.

Applying lighting only changes lighting. Key mappings and macros stored on the keyboard aren't touched.

## Turbo keys

<img src="images/turbo.png" width="720" alt="Turbo keys page">

1. Click **+ Add key**, then press the key you want to turbo.
2. Select it in the list and set:
   - **Speed**: 1 to 40 presses per second.
   - **Mode**:
     - *Hold to repeat* fires only while you hold the key.
     - *Tap on / off* starts firing on one tap and stops on the next. A running key shows **● running** in the list.
3. **Remove key** deletes the selected one.

The **Turbo** switch at the top right, or the **Scroll Lock** key from anywhere, turns all turbo keys on or off. Scroll Lock's light shows the current state.

### How turbo works

TurboRGB watches the keyboard with a Windows low-level keyboard hook. When you press a turbo key, the app swallows the real key press and sends quick press/release pairs as hardware scancodes instead. The keys it sends are tagged, so they're never treated as new key presses. Turbo works with any keyboard, not just the GK61.

## Devices

<img src="images/devices.png" width="720" alt="Devices page">

- **GK61** shows the model, firmware version and model ID the keyboard reports. **Reconnect** checks again.
- **Keyboard interfaces** lists every keyboard Windows sees. Some programs add *virtual* keyboards; Logitech G HUB, for example, adds one for macros.
- **Open log folder** opens `%APPDATA%\TurboRGB`, which holds `config.json` and `gk61.log`.

## Troubleshooting

| Problem | Fix |
|---|---|
| "GK61 not found" | Plug the keyboard in with a USB cable and fully close Skyloong's GK6X software, including its tray icon. Then click **Reconnect** on the Devices page. |
| "Windows can't find pythonw" | Python isn't installed or isn't on PATH. Install it from python.org with **Add python.exe to PATH** ticked. |
| Keys don't change while dragging | Set **Live preview** to **Compatible**. |
| Lights stay off until you press Fn + ] | Update to the latest version, which fills every effect slot on the keyboard. Then click **Apply to keyboard** once. |
| Keys behave oddly after an error | Unplug the keyboard and plug it back in, or click any preset color. This takes the keyboard out of its real-time mode. |
| Turbo doesn't work in a game | Run TurboRGB as administrator. Some anti-cheat systems block injected keys entirely. |
| Something else | Send `%APPDATA%\TurboRGB\gk61.log` with your bug report. It records every command sent to the keyboard and which one failed. |

To go back to the factory lighting, use Skyloong's GK6X software.
