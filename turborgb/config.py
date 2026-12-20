"""Settings (saved as JSON in %APPDATA%\\TurboRGB) and logging."""

import json
import logging
import os
from logging.handlers import RotatingFileHandler

from . import APP_NAME

CONFIG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP_NAME)
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
LOG_PATH = os.path.join(CONFIG_DIR, "gk61.log")

DEFAULT_CONFIG = {
    "turbo_enabled": True,
    "toggle_hotkey": {"vk": 0x91, "scan": 0x46, "ext": False, "name": "Scroll Lock"},
    "keys": [],  # each: {vk, scan, ext, name, rate, mode}
    "rgb_effect": "Solid color",
    "rgb_color": "#00c8ff",
    "rgb_brightness": 100,
    "rgb_speed": 5,
    "rgb_all_layers": True,
    "live_mode": "fast",
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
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
