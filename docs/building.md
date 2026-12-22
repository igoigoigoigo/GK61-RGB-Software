# Building and development

## Run from source

```bat
py -3 -m pip install -r requirements.txt
py -3 -m turborgb
```

`run.bat` does the same. It finds Python through the `py` launcher, then PATH, then the usual install folders.

## Project layout

```
turborgb/
  __main__.py   python -m turborgb
  ui.py         window, pages and widgets (tkinter)
  gk61.py       GK61 USB protocol: CRC, packets, handshake, lighting effects
  lighting.py   effect presets, live preview worker
  layouts.py    LED numbering and key positions per board
  motion.py     the moving gradient's random paths
  turbo.py      keyboard hook + SendInput turbo engine (Windows)
  devices.py    keyboard list via hidapi
  keystats.py   GK61 layout and key-monitor statistics
  monitor.py    key monitor view
  config.py     settings and log file in %APPDATA%\TurboRGB
  assets/       app icon
tests/          pytest suite with a simulated GK61 (no hardware needed)
docs/           documentation and screenshots
```

## Tests

```bat
py -3 -m pip install -r requirements-dev.txt
py -3 -m pytest -q
```

The tests run against `tests/fakes.py`, a stand-in keyboard that checks every packet's CRC and answers like the GK61. They cover the protocol (CRC, packet framing, effect encoding, handshake), the turbo engine (hold, toggle, Scroll Lock, injected-event filtering), and the live preview, including the automatic fallback to Compatible mode.

GitHub Actions runs the suite on Windows and Linux for every push.

## Build the .exe

```bat
build_exe.bat
```

This uses PyInstaller to make a single `dist\TurboRGB.exe` with the app icon and no console window.

## Notes

- Only one program can open the keyboard's vendor interface at a time, so TurboRGB opens it for each operation and closes it right after.
- All keyboard I/O runs on background threads. The UI thread only reads results from a queue.
- To support another GK6X board, add its model ID to `MODEL_NAMES` in `gk61.py`. The protocol is the same.
