"""Settings (saved as JSON in %APPDATA%\\TurboRGB) and logging."""

import json
import logging
import os
from logging.handlers import RotatingFileHandler

from . import APP_NAME

CONFIG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP_NAME)
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
LOG_PATH = os.path.join(CONFIG_DIR, "gk61.log")

PROFILE_DEFAULTS = [
    {"effect": "Solid color", "color": "#00c8ff", "color2": "#bf5af2", "brightness": 100, "speed": 5},
    {"effect": "Rainbow wave", "color": "#ff2d55", "color2": "#ffd60a", "brightness": 100, "speed": 5},
    {"effect": "Gradient", "color": "#ff2d9b", "color2": "#5b8cff", "brightness": 100, "speed": 5},
    {"effect": "Breathing", "color": "#3ecf8e", "color2": "#00c8ff", "brightness": 100, "speed": 5},
]

for _i, _p in enumerate(PROFILE_DEFAULTS):
    _p.update(smooth=10, seed=_i + 1, motion="patches")   # motion: patches or together

DEFAULT_CONFIG = {
    "turbo_enabled": True,
    "toggle_hotkey": {"vk": 0x91, "scan": 0x46, "ext": False, "name": "Scroll Lock"},
    "keys": [],  # each: {vk, scan, ext, name, rate, mode}
    "profiles": PROFILE_DEFAULTS,  # Base, Profile 1, Profile 2, Profile 3
    "profile": 0,                  # the one being edited
    "model_id": None,              # last keyboard seen; decides the LED numbering
    "live_mode": "fast",
    "refresh_method": "driver",    # see gk61.GK61.REFRESH_METHODS
    "monitor": True,               # key monitor page (in memory only)
}

_OLD_KEYS = {"rgb_effect": "effect", "rgb_color": "color", "rgb_brightness": "brightness", "rgb_speed": "speed"}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    # settings from before per-profile lighting become the Base profile
    for old, new in _OLD_KEYS.items():
        if old in saved:
            cfg["profiles"][0][new] = saved.pop(old)
    saved.pop("rgb_all_layers", None)
    profiles = saved.pop("profiles", None)
    cfg.update(saved)
    if isinstance(profiles, list):
        for i, p in enumerate(profiles[:4]):
            cfg["profiles"][i].update(p)
    return cfg


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG_PATH)


def setup_logging():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    lg = logging.getLogger("gk61")
    if lg.handlers:
        return
    h = RotatingFileHandler(LOG_PATH, maxBytes=200_000, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    lg.setLevel(logging.DEBUG)
    lg.addHandler(h)
