<p align="center">
  <img src="docs/images/icon.png" width="128" alt="TurboRGB icon">
</p>

<h1 align="center">GK61 - RGB Software</h1>

<p align="center">
  <b>TurboRGB</b>: turbo keys and lighting control for the <b>Skyloong GK61</b> on Windows.<br>
  A lightweight, open-source alternative to the official GK6X software.
</p>

<p align="center">
  <img src="docs/images/lighting.png" width="760" alt="Lighting page">
</p>

## Features

- **Four profiles, each with its own lighting.** Set up Base and Profiles 1–3 separately, then switch between them on the keyboard with its Fn profile keys. Save one profile, or all four at once.
- **Live color palette.** Click or drag and the keys follow your mouse. The color is saved to the keyboard when you let go.
- **16 effects, stored inside the keyboard,** so they keep working after you close the app and on any PC:
  - *Color effects* use your own colors: solid, breathing, two-color gradient, gradient breathing, moving gradient (random paths, adjustable speed and smoothness), color fade, scanner, and sparkle.
  - *Rainbow effects:* color cycle, rainbow wave in both directions, vertical, diagonal, and rainbow sparkle.
- **Brightness and speed** for every profile.
- **Turbo keys** for any key, at 1–40 presses per second:
  - *Hold to repeat*: fires while you hold the key.
  - *Tap on / off*: one tap starts it, another tap stops it.
  - **Scroll Lock** switches all turbo keys on or off from anywhere.
  - Keys are sent as hardware scancodes, so most games pick them up.
- **Key monitor.** A live GK61 layout that lights up the keys you press, plus a heatmap, keys per second, turbo-press count, and your most-pressed keys. It's kept in memory only and never saved to disk.
- **Device view** with the keyboard's model, firmware version and connection status, plus one-click desktop and Start menu shortcuts with the app icon, ready to pin to the taskbar.
- No official software or data files needed. The app talks to the keyboard directly over USB.

| Turbo keys | Key monitor |
|---|---|
| <img src="docs/images/turbo.png" alt="Turbo keys page"> | <img src="docs/images/monitor.png" alt="Key monitor page"> |

## Supported keyboards

Built and tested with the **Skyloong GK61** (USB ID `1EA7:0907`, GK6X firmware).
Other boards running the same GK6X firmware (GK61X, GK61S, SK61, GK64 and similar) use the same protocol and will likely work, but they haven't been tested.

The newer **GK61 Pro** runs QMK/VIA firmware and is **not** supported. Use VIA for that one.

## Quick start

1. Install **Python 3.10+** from [python.org](https://www.python.org/downloads/) and tick **Add python.exe to PATH**.
2. Download this repository (**Code → Download ZIP**) and unzip it.
3. **Close Skyloong's GK6X software** if it's running, since only one program can talk to the keyboard at a time.
4. Double-click **`run.bat`**. The first run installs one small package (`hidapi`), then opens the app.

Prefer a single `.exe`? Run **`build_exe.bat`** and use `dist\TurboRGB.exe`.

## Documentation

- [Using TurboRGB](docs/usage.md): every option explained, plus troubleshooting
- [GK61 USB protocol](docs/protocol.md): how the app talks to the keyboard
- [Building and development](docs/building.md): running from source, tests and building the `.exe`

## Good to know

- Online games with anti-cheat may not allow auto-press tools. Check a game's rules before using turbo there.
- If turbo doesn't reach a game, run TurboRGB as administrator. Windows doesn't let normal apps send keys to programs running as admin.
- Settings are saved in `%APPDATA%\TurboRGB\config.json`, and a log is written to `%APPDATA%\TurboRGB\gk61.log`.

## Credits and license

The GK61 USB protocol is based on the reverse-engineering work of the
[GK6X project by pixeltris](https://github.com/pixeltris/GK6X) (MIT). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

This project is released under the [MIT License](LICENSE). It isn't affiliated with Skyloong or SEMITEK.
