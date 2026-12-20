"""Lists the keyboard interfaces Windows sees, with friendly names for known ones."""

# (vid, pid) -> (label, kind)
KNOWN_DEVICES = {
    (0x1EA7, 0x0907): ("Skyloong GK61 (GK6X firmware)", "keyboard"),
    (0x046D, 0xC232): ("Logitech G HUB Virtual Keyboard (software, not a real keyboard)", "virtual"),
}


# --------------------------------------------------------------------------
# Keyboard detection
# --------------------------------------------------------------------------
def detect_keyboards():
    """List HID keyboard collections (usage page 1, usage 6) via hidapi."""
    try:
        import hid
    except ImportError:
        return None
    seen, out = set(), []
    for d in hid.enumerate():
        if d.get("usage_page") != 0x01 or d.get("usage") != 0x06:
            continue
        key = (d["vendor_id"], d["product_id"])
        if key in seen:
            continue
        seen.add(key)
        label, kind = KNOWN_DEVICES.get(key, (None, "keyboard"))
        name = " ".join(s for s in (d.get("manufacturer_string"), d.get("product_string")) if s)
        out.append({"vid": key[0], "pid": key[1], "name": name or label or "Unknown keyboard",
                    "label": label, "kind": kind})
    order = {"keyboard": 0, "unknown": 1, "mouse": 2, "virtual": 3}
    out.sort(key=lambda x: order.get(x["kind"], 9))
    return out
