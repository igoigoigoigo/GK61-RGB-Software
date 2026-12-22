# Using TurboRGB

TurboRGB has four pages in the sidebar: **Turbo keys**, **Lighting**, **Key monitor** and **Devices**.
At the bottom of the sidebar you'll see whether the GK61 is connected and whether turbo is on.

## Lighting

<img src="images/lighting.png" width="720" alt="Lighting page">

### Profiles

The GK61 stores four lighting profiles: **Base** and **Profiles 1–3**. You switch between them on the keyboard with its Fn profile keys. Pick a profile at the top of the page and everything below it (effect, colors, brightness, speed) belongs to that profile only.

- **Save to <profile>** writes the profile you're editing and shows it on the keyboard.
- **Save all 4** writes every profile with its own settings in one go.
- **Lights off** sets the profile you're editing to *Off*.

### Effects

**Color effects** use the colors you pick:

| Effect | What it does | Colors | Speed |
|---|---|:-:|:-:|
| Solid color | Every key in one color | A | |
| Breathing | The color fades in and out | A | ✓ |
| Gradient | Color A on the left fading to color B on the right | A, B | |
| Gradient breathing | The gradient, breathing | A, B | ✓ |
| Moving gradient | Patches of A and B drift over the keys along random paths, or all keys fade from A to B together | A, B | ✓ |
| Color fade | All keys drift through the spectrum, starting from your color | A | ✓ |
| Scanner | A bar of light sweeps left and right | A | ✓ |
| Sparkle | Random keys twinkle in your color | A | ✓ |
| A ↔ B fade (beta) | Meant to fade every key from A to B and back without going dark. It's experimental, see below. | A, B | ✓ |

**Smoothness** (Gradient, Gradient breathing and Moving gradient) sets how softly A blends into B: 10 is a wide, even blend, 1 is close to a hard edge. The small keyboard under the slider previews the result.

**Moving gradient.** Every key always stays on the blend between A and B, so nothing goes dark or shows another color. It has two modes:

- **Random patches**: patches of A and B wander over the keys. **New random path** picks a different motion.
- **All keys together**: the whole keyboard is one color, fading from A to B and back. Smoothness 10 changes evenly all the time; 1 holds each color and then switches.

There are two ways to run it:

- **Save** stores a short loop (24 to 28 frames) in the keyboard, so it runs without the app. For *All keys together* the slowest stored fade is one per loop, so speeds 1 to 4 are the same; play from the PC for slower fades. Saving takes about 6 seconds, so it only happens when you click Save, not while you drag. This is experimental: it relies on the keyboard playing several full-color frames in a row, which the official software never does.
- **Play from this PC** streams the colors while TurboRGB is open. Random patches never repeat, sliders apply right away and nothing is saved. It stops after 15 seconds unless you click **It works, keep playing**, in case your firmware doesn't support it. If the keys don't type while it plays, click **Stop** or just wait.

**About the A ↔ B fade.** The GK61 has no built-in "fade between two colors" effect. Its color rules can only hold a color, breathe it (fade to black and back), or cycle through the whole rainbow. This beta puts color A and a breathing color B on the same keys. It only fades cleanly if the firmware blends overlapping color rules. If you see the keys going dark or staying one color, your firmware doesn't blend them; use **Gradient** for a static A-to-B blend instead.

**Rainbow effects:**

| Effect | What it does |
|---|---|
| Cycle | All keys move through the rainbow together |
| Wave → / Wave ← | A rainbow moves across the keyboard |
| Vertical | The rainbow moves from top to bottom |
| Diagonal | The rainbow moves corner to corner |
| Sparkle | Random keys twinkle in rainbow colors |
| Off | No lighting |

### Choosing colors

- **Click or drag on the palette.** Hue runs from left to right, and the color gets paler toward the bottom. The keys change while you drag, and the color is saved when you let go.
- For two-color effects, click swatch **A** or **B** first to choose which color the palette edits. **edit A…** / **edit B…** let you type an exact color.
- **Preset swatches** apply to the selected color right away.
- **Brightness** and **speed** also update the keyboard while you drag them.

### Live preview

- **Fast** uses the keyboard's real-time lighting mode. Nothing is saved until you let go of the mouse.
- **Compatible** saves the effect to the profile you're editing about 5 times a second while you drag. It works on every GK61.

Not every firmware version supports Fast. If the keyboard doesn't answer it, TurboRGB switches to Compatible automatically and remembers that.

Saving lighting only changes lighting. Key mappings and macros stored on the keyboard aren't touched.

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

## Key monitor

<img src="images/monitor.png" width="720" alt="Key monitor page">

- **Live** draws a GK61 layout. Each key lights up in its rainbow color while you press it, then fades. Turbo presses flash white.
- **Heatmap** colors each key by how often you've pressed it, from blue (rarely) to yellow (most).
- The tiles show total key presses, keys per second right now, the session's peak, and how many presses turbo generated.
- **Recent keys** lists the last 24 keys. Keys sent by other programs (macro tools, for example) are shown in orange.
- **Most pressed** ranks your top keys.
- Fn never reaches Windows, so it can't be counted. Keys outside the 60% layout (arrows via Fn, F1–F12…) still appear in the lists.

Everything stays in memory. Nothing is written to disk, and **Clear** or closing the app erases it. The **Monitoring** switch turns it off completely.

## Devices

<img src="images/devices.png" width="720" alt="Devices page">

- **GK61** shows the model, firmware version and model ID the keyboard reports. **Reconnect** checks again.
- **Keyboard interfaces** lists every keyboard Windows sees. Some programs add *virtual* keyboards; Logitech G HUB, for example, adds one for macros.
- **Lighting refresh** sets how TurboRGB makes the keyboard start playing a newly saved effect. GK61 firmware versions differ, so there are three methods to choose from (see Troubleshooting).
- **Shortcuts** creates TurboRGB shortcuts with the app icon on your desktop and in the Start menu. To keep it on the taskbar, right-click the Start menu entry and choose **Pin to taskbar**.
- **Open log folder** opens `%APPDATA%\TurboRGB`, which holds `config.json` and `gk61.log`.

## Troubleshooting

| Problem | Fix |
|---|---|
| "GK61 not found" | Plug the keyboard in with a USB cable and fully close Skyloong's GK6X software, including its tray icon. Then click **Reconnect** on the Devices page. |
| "Windows can't find pythonw" | Python isn't installed or isn't on PATH. Install it from python.org with **Add python.exe to PATH** ticked. |
| Keys don't change while dragging | Set **Live preview** to **Compatible**. |
| New lighting only shows after Fn + ] (keys go dark, or keep the old effect) | On the **Devices** page, under **Lighting refresh**, pick another method and press **Test**: *Driver mode* (default), *Driver mode + clear*, or *Profile hop*. Keep the one that changes the keys right away. If the keys are dark now, press Fn + ] once first. |
| Keys behave oddly after an error | Unplug the keyboard and plug it back in, or click any preset color. This takes the keyboard out of its real-time mode. |
| Turbo doesn't work in a game | Run TurboRGB as administrator. Some anti-cheat systems block injected keys entirely. |
| Something else | Send `%APPDATA%\TurboRGB\gk61.log` with your bug report. It records every command sent to the keyboard and which one failed. |

To go back to the factory lighting, use Skyloong's GK6X software.
