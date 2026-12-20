"""TurboRGB window: turbo keys, GK61 lighting and device list."""

import ctypes
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox

from . import APP_NAME, __version__, gk61
from .config import CONFIG_DIR, load_config, save_config, setup_logging
from .devices import detect_keyboards
from .lighting import (ALL_LAYERS, EFFECT_USES_COLOR, EFFECT_USES_SPEED, EFFECTS, LivePreview,
                       effect_for, hex_to_rgb, hsv_hex, keyboard_job, scale_rgb)
from .turbo import IS_WINDOWS, TurboEngine, is_admin

# ---------------------------------------------------------------------------
# Theme
# ---------------------------------------------------------------------------
BG = "#0f1115"
SIDEBAR = "#14171d"
CARD = "#1b1f27"
CARD_HI = "#232835"
BORDER = "#2a2f3b"
FG = "#e9ecf2"
MUTED = "#8a90a2"
FAINT = "#5d6375"
ACCENT = "#5b8cff"
ACCENT_HI = "#7aa2ff"
OK = "#3ecf8e"
WARN = "#f5b041"
BAD = "#ff5f6d"

FONT = "Segoe UI"
F_BODY = (FONT, 10)
F_SMALL = (FONT, 9)
F_BOLD = (FONT, 10, "bold")
F_TITLE = (FONT, 16, "bold")
F_H2 = (FONT, 12, "bold")
F_BIG = (FONT, 22, "bold")

PRESETS = ("#ff2d55", "#ff9500", "#ffd60a", "#3ecf8e", "#00c8ff", "#5b8cff", "#bf5af2", "#ffffff")
PAL_W, PAL_H = 380, 150


def asset(name):
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, "turborgb", "assets", name)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", name)


# ---------------------------------------------------------------------------
# Palette maths
# ---------------------------------------------------------------------------
def palette_xy_to_hex(x, y):
    """Hue across, saturation down (full color at the top, white at the bottom)."""
    x = min(max(x, 0), PAL_W - 1)
    y = min(max(y, 0), PAL_H - 1)
    return hsv_hex(x / PAL_W, 1 - y / (PAL_H - 1))


def palette_rows():
    return " ".join("{" + " ".join(palette_xy_to_hex(x, y) for x in range(PAL_W)) + "}"
                    for y in range(PAL_H))


def hex_to_palette_xy(h):
    import colorsys
    r, g, b = (c / 255 for c in hex_to_rgb(h))
    hh, ss, _ = colorsys.rgb_to_hsv(r, g, b)
    return hh * PAL_W, (1 - ss) * (PAL_H - 1)


# ---------------------------------------------------------------------------
# Small widgets
# ---------------------------------------------------------------------------
class Button(tk.Label):
    """Flat button with hover and disabled states."""

    STYLES = {
        "primary": (ACCENT, ACCENT_HI, "white"),
        "secondary": (CARD_HI, "#2c3344", FG),
        "ghost": (CARD, CARD_HI, FG),
        "danger": (CARD_HI, "#3a2430", BAD),
    }

    def __init__(self, parent, text, command, kind="secondary", **kw):
        self.base, self.hover, fg = self.STYLES[kind]
        super().__init__(parent, text=text, bg=self.base, fg=fg, font=F_BOLD, padx=16, pady=7,
                         cursor="hand2", **kw)
        self.fg = fg
        self.command = command
        self.enabled = True
        self.bind("<Enter>", lambda e: self.enabled and self.config(bg=self.hover))
        self.bind("<Leave>", lambda e: self.config(bg=self.base))
        self.bind("<Button-1>", lambda e: self.enabled and self.command())

    def set_enabled(self, on):
        self.enabled = on
        self.config(fg=self.fg if on else FAINT, cursor="hand2" if on else "arrow")


class Segmented(tk.Frame):
    """A row (or grid) of mutually exclusive options."""

    def __init__(self, parent, options, variable, command=None, bg=CARD, columns=None):
        super().__init__(parent, bg=bg)
        self.var, self.command, self.items = variable, command, {}
        for i, (value, text) in enumerate(options):
            lbl = tk.Label(self, text=text, font=F_BODY, padx=12, pady=6, cursor="hand2")
            if columns:
                lbl.grid(row=i // columns, column=i % columns, padx=(0, 6), pady=(0, 6), sticky="ew")
            else:
                lbl.pack(side="left", padx=(0, 6))
            lbl.bind("<Button-1>", lambda e, v=value: self.select(v))
            lbl.bind("<Enter>", lambda e, v=value: self._paint(hover=v))
            lbl.bind("<Leave>", lambda e: self._paint())
            self.items[value] = lbl
        self._paint()

    def select(self, value):
        self.var.set(value)
        self._paint()
        if self.command:
            self.command()

    def _paint(self, hover=None):
        for v, lbl in self.items.items():
            if v == self.var.get():
                lbl.config(bg=ACCENT, fg="white")
            else:
                lbl.config(bg="#2c3344" if v == hover else CARD_HI, fg=FG)


class Toggle(tk.Canvas):
    """iOS-style switch bound to a BooleanVar."""

    def __init__(self, parent, variable, command=None, bg=CARD):
        super().__init__(parent, width=40, height=22, bg=bg, highlightthickness=0, cursor="hand2")
        self.var, self.command = variable, command
        self.bind("<Button-1>", self._flip)
        self.draw()

    def _flip(self, _=None):
        self.var.set(not self.var.get())
        self.draw()
        if self.command:
            self.command()

    def draw(self):
        self.delete("all")
        on = self.var.get()
        col = ACCENT if on else "#3a4050"
        self.create_oval(1, 1, 21, 21, fill=col, outline=col)
        self.create_oval(19, 1, 39, 21, fill=col, outline=col)
        self.create_rectangle(11, 1, 29, 21, fill=col, outline=col)
        x = 21 if on else 3
        self.create_oval(x, 3, x + 16, 19, fill="white", outline="white")


class Slider(tk.Canvas):
    """Flat slider: filled track and a round knob. Calls command(value) while dragging."""

    def __init__(self, parent, variable, from_, to, length=220, command=None,
                 on_press=None, on_release=None, bg=CARD):
        super().__init__(parent, width=length, height=22, bg=bg, highlightthickness=0, cursor="hand2")
        self.var, self.lo, self.hi, self.length = variable, from_, to, length
        self.command, self.on_press, self.on_release = command, on_press, on_release
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Configure>", lambda e: self._resize(e.width))
        self.draw()

    def _resize(self, w):
        self.length = w
        self.draw()

    def _value_at(self, x):
        t = min(max((x - 9) / max(self.length - 18, 1), 0), 1)
        return round(self.lo + t * (self.hi - self.lo))

    def _press(self, e):
        if self.on_press:
            self.on_press()
        self._drag(e)

    def _drag(self, e):
        v = self._value_at(e.x)
        if v != self.var.get():
            self.var.set(v)
            self.draw()
            if self.command:
                self.command(v)

    def _release(self, e):
        if self.on_release:
            self.on_release()

    def draw(self):
        self.delete("all")
        t = (self.var.get() - self.lo) / ((self.hi - self.lo) or 1)
        x = 9 + t * (self.length - 18)
        self.create_line(9, 11, self.length - 9, 11, fill="#2b3140", width=6, capstyle="round")
        self.create_line(9, 11, x, 11, fill=ACCENT, width=6, capstyle="round")
        self.create_oval(x - 8, 3, x + 8, 19, fill="white", outline=ACCENT, width=2)


class Pill(tk.Label):
    def __init__(self, parent, **kw):
        kw.setdefault("bg", CARD_HI)
        kw.setdefault("padx", 10)
        super().__init__(parent, font=F_SMALL, pady=3, fg=MUTED, **kw)

    def set(self, text, color):
        self.config(text=f"●  {text}", fg=color)


def card(parent, title=None, subtitle=None):
    outer = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
    inner = tk.Frame(outer, bg=CARD, padx=18, pady=16)
    inner.pack(fill="both", expand=True)
    if title:
        tk.Label(inner, text=title, font=F_H2, bg=CARD, fg=FG).pack(anchor="w")
    if subtitle:
        tk.Label(inner, text=subtitle, font=F_SMALL, bg=CARD, fg=MUTED, justify="left",
                 wraplength=620).pack(anchor="w", pady=(2, 0))
    return outer, inner


def field_label(parent, text, bg=CARD):
    return tk.Label(parent, text=text, font=F_SMALL, bg=bg, fg=MUTED)


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------
class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config()
        self.events = queue.Queue()
        self.engine = TurboEngine(self.events)
        self.engine.enabled = self.cfg["turbo_enabled"]
        self.engine.toggle_vk = self.cfg["toggle_hotkey"]["vk"]
        self.engine.set_bindings(self.cfg["keys"])
        self.preview = LivePreview(self.events)
        self.busy = False
        self.dragging = False
        self.active_toggles = set()
        self.kb_connected = False
        self._status_job = None

        root.title(APP_NAME)
        root.geometry("1140x760")
        root.minsize(1100, 720)
        root.configure(bg=BG)
        self._window_chrome()
        self._ttk_style()
        self._build()
        self.engine.start()
        self._refresh_devices()
        self._check_keyboard()
        root.after(40, self._poll)
        root.protocol("WM_DELETE_WINDOW", self._close)

    # ---- window ----
    def _window_chrome(self):
        try:
            self.root.iconbitmap(default=asset("icon.ico"))
        except tk.TclError:
            pass
        try:
            self._icon_img = tk.PhotoImage(file=asset("icon.png"))
            self.root.iconphoto(True, self._icon_img)
        except tk.TclError:
            pass
        if IS_WINDOWS:  # dark title bar on Windows 10 20H1+ / 11
            try:
                self.root.update_idletasks()
                hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
                val = ctypes.c_int(1)
                for attr in (20, 19):
                    if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), 4) == 0:
                        break
            except Exception:
                pass

    def _ttk_style(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=FG, rowheight=34,
                    borderwidth=0, font=F_BODY)
        s.configure("Treeview.Heading", background=CARD, foreground=MUTED, borderwidth=0,
                    font=F_SMALL, relief="flat", padding=(6, 6))
        s.map("Treeview.Heading", background=[("active", CARD)])
        s.map("Treeview", background=[("selected", "#26324d")], foreground=[("selected", FG)])
        s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    def _build(self):
        # sidebar
        side = tk.Frame(self.root, bg=SIDEBAR, width=210)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        brand = tk.Frame(side, bg=SIDEBAR, padx=18, pady=20)
        brand.pack(fill="x")
        try:
            self._logo = tk.PhotoImage(file=asset("icon-40.png"))
            tk.Label(brand, image=self._logo, bg=SIDEBAR).pack(side="left")
        except tk.TclError:
            pass
        tb = tk.Frame(brand, bg=SIDEBAR)
        tb.pack(side="left", padx=10)
        tk.Label(tb, text=APP_NAME, font=(FONT, 14, "bold"), bg=SIDEBAR, fg=FG).pack(anchor="w")
        tk.Label(tb, text="for Skyloong GK61", font=F_SMALL, bg=SIDEBAR, fg=MUTED).pack(anchor="w")

        self.nav = {}
        self.pages = {}
        for key, text in (("turbo", "⚡   Turbo keys"), ("lighting", "◐   Lighting"), ("devices", "⌨   Devices")):
            lbl = tk.Label(side, text=text, font=F_BODY, anchor="w", padx=22, pady=10, cursor="hand2",
                           bg=SIDEBAR, fg=MUTED)
            lbl.pack(fill="x", padx=10, pady=1)
            lbl.bind("<Button-1>", lambda e, k=key: self.show(k))
            lbl.bind("<Enter>", lambda e, k=key: self._nav_paint(hover=k))
            lbl.bind("<Leave>", lambda e: self._nav_paint())
            self.nav[key] = lbl

        foot = tk.Frame(side, bg=SIDEBAR, padx=20, pady=16)
        foot.pack(side="bottom", fill="x")
        self.kb_pill = Pill(foot, bg=SIDEBAR, padx=0)
        self.kb_pill.pack(anchor="w")
        self.turbo_pill = Pill(foot, bg=SIDEBAR, padx=0)
        self.turbo_pill.pack(anchor="w", pady=(4, 0))
        tk.Label(foot, text=f"v{__version__}" + ("  ·  administrator" if is_admin() else ""),
                 font=F_SMALL, bg=SIDEBAR, fg=FAINT).pack(anchor="w", pady=(10, 0))

        # main area
        main = tk.Frame(self.root, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        self.status = tk.Label(main, text="", font=F_SMALL, bg=BG, fg=MUTED, anchor="w", padx=28, pady=8)
        self.status.pack(side="bottom", fill="x")
        self.content = tk.Frame(main, bg=BG, padx=28, pady=22)
        self.content.pack(fill="both", expand=True)

        self.pages["turbo"] = self._turbo_page(self.content)
        self.pages["lighting"] = self._lighting_page(self.content)
        self.pages["devices"] = self._devices_page(self.content)
        self.current = None
        self.show("lighting")
        self._update_turbo_state()
        self._set_kb_state(None)

    def show(self, key):
        if self.current:
            self.pages[self.current].pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        self.current = key
        self._nav_paint()

    def _nav_paint(self, hover=None):
        for k, lbl in self.nav.items():
            if k == self.current:
                lbl.config(bg="#1f2533", fg=FG)
            else:
                lbl.config(bg="#1a1e26" if k == hover else SIDEBAR, fg=FG if k == hover else MUTED)

    def page_header(self, parent, title, subtitle):
        h = tk.Frame(parent, bg=BG)
        h.pack(fill="x", pady=(0, 16))
        tk.Label(h, text=title, font=F_TITLE, bg=BG, fg=FG).pack(anchor="w")
        tk.Label(h, text=subtitle, font=F_BODY, bg=BG, fg=MUTED).pack(anchor="w", pady=(2, 0))
        return h

    def flash(self, text, color=MUTED, ms=5000):
        self.status.config(text=text, fg=color)
        if self._status_job:
            self.root.after_cancel(self._status_job)
        self._status_job = self.root.after(ms, lambda: self.status.config(text=""))

    # =======================================================================
    # Turbo page
    # =======================================================================
    def _turbo_page(self, parent):
        page = tk.Frame(parent, bg=BG)
        h = self.page_header(page, "Turbo keys",
                             "Hold a key to fire it repeatedly, or tap to start and stop. "
                             f"{self.cfg['toggle_hotkey']['name']} switches all turbo keys on or off.")
        self.turbo_switch_var = tk.BooleanVar(value=self.engine.enabled)
        sw = tk.Frame(h, bg=BG)
        sw.place(relx=1, rely=0, anchor="ne")
        tk.Label(sw, text="Turbo", font=F_BOLD, bg=BG, fg=FG).pack(side="left", padx=(0, 8))
        self.turbo_toggle = Toggle(sw, self.turbo_switch_var, bg=BG,
                                   command=lambda: self.engine.set_enabled(self.turbo_switch_var.get()))
        self.turbo_toggle.pack(side="left")

        row = tk.Frame(page, bg=BG)
        row.pack(fill="both", expand=True)
        row.columnconfigure(0, weight=3, uniform="c")
        row.columnconfigure(1, weight=2, uniform="c")
        row.rowconfigure(0, weight=1)

        # key list
        lo, li = card(row, "Your turbo keys")
        lo.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        bar = tk.Frame(li, bg=CARD)
        bar.pack(fill="x", pady=(12, 8))
        self.add_btn = Button(bar, "+  Add key", self._add_key, "primary")
        self.add_btn.pack(side="left")
        self.capture_lbl = tk.Label(bar, text="", font=F_BODY, bg=CARD, fg=ACCENT)
        self.capture_lbl.pack(side="left", padx=12)

        holder = tk.Frame(li, bg=CARD)
        holder.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(holder, columns=("key", "rate", "mode", "state"), show="headings",
                                 selectmode="browse")
        for c, t, w in (("key", "KEY", 130), ("rate", "SPEED", 90), ("mode", "MODE", 150), ("state", "", 80)):
            self.tree.heading(c, text=t, anchor="w")
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._load_editor())
        self.empty = tk.Label(holder, bg=CARD, fg=MUTED, font=F_BODY, justify="center",
                              text="No turbo keys yet\n\nClick  “+ Add key”  and press any key on your keyboard.")

        # editor
        eo, ei = card(row, "Selected key")
        eo.grid(row=0, column=1, sticky="nsew")
        self.ed_name = tk.Label(ei, text="—", font=F_BIG, bg=CARD, fg=FG)
        self.ed_name.pack(anchor="w", pady=(10, 14))
        field_label(ei, "SPEED").pack(anchor="w")
        sp = tk.Frame(ei, bg=CARD)
        sp.pack(fill="x", pady=(4, 14))
        self.rate_var = tk.IntVar(value=15)
        self.rate_slider = Slider(sp, self.rate_var, 1, 40, command=lambda v: self._edit_selected())
        self.rate_slider.pack(side="left", fill="x", expand=True)
        self.rate_lbl = tk.Label(sp, text="15 / s", width=6, font=F_BOLD, bg=CARD, fg=FG, anchor="e")
        self.rate_lbl.pack(side="left", padx=(10, 0))
        field_label(ei, "MODE").pack(anchor="w")
        self.mode_var = tk.StringVar(value="hold")
        self.mode_seg = Segmented(ei, [("hold", "Hold to repeat"), ("toggle", "Tap on / off")], self.mode_var,
                                  command=self._edit_selected)
        self.mode_seg.pack(anchor="w", pady=(4, 14))
        self.remove_btn = Button(ei, "Remove key", self._remove_key, "danger")
        self.remove_btn.pack(anchor="w", pady=(4, 0))
        tk.Label(ei, text="If a game ignores turbo, run TurboRGB as administrator. Games with anti-cheat "
                          "may not allow auto-press tools.",
                 font=F_SMALL, bg=CARD, fg=FAINT, wraplength=300, justify="left").pack(side="bottom", anchor="w")
        self._fill_tree()
        return page

    def _fill_tree(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for k in self.cfg["keys"]:
            mode = "Hold to repeat" if k["mode"] == "hold" else "Tap on / off"
            state = "● running" if k["vk"] in self.active_toggles else ""
            self.tree.insert("", "end", iid=str(k["vk"]), values=(k["name"], f"{k['rate']} / s", mode, state))
        if self.cfg["keys"]:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.45, anchor="center")
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel)
        elif self.cfg["keys"] and not self.tree.selection():
            self.tree.selection_set(str(self.cfg["keys"][0]["vk"]))
        self._load_editor()

    def _add_key(self):
        self.engine.capture = True
        self.capture_lbl.config(text="Press the key you want to turbo…")

    def _remove_key(self):
        k = self._selected_key()
        if not k:
            return
        self.cfg["keys"] = [x for x in self.cfg["keys"] if x["vk"] != k["vk"]]
        self.tree.selection_set(())
        self._commit()
        self.flash(f"Removed {k['name']}")

    def _selected_key(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return next((k for k in self.cfg["keys"] if k["vk"] == int(sel[0])), None)

    def _load_editor(self):
        k = self._selected_key()
        self.remove_btn.set_enabled(k is not None)
        if k:
            self.ed_name.config(text=k["name"], fg=FG, font=F_BIG)
            self.rate_var.set(k["rate"])
            self.rate_slider.draw()
            self.mode_var.set(k["mode"])
            self.mode_seg._paint()
            self.rate_lbl.config(text=f"{k['rate']} / s")
        else:
            self.ed_name.config(text="Settings for the next key you add", fg=MUTED, font=F_H2)

    def _edit_selected(self):
        rate = int(round(self.rate_var.get()))
        self.rate_lbl.config(text=f"{rate} / s")
        k = self._selected_key()
        if k and (k["rate"] != rate or k["mode"] != self.mode_var.get()):
            k["rate"], k["mode"] = rate, self.mode_var.get()
            self._commit()

    def _commit(self):
        self.active_toggles.clear()
        self.engine.set_bindings(self.cfg["keys"])
        save_config(self.cfg)
        self._fill_tree()

    def _on_captured(self, k):
        self.capture_lbl.config(text="")
        if k["vk"] == self.engine.toggle_vk:
            self.flash("That key is the turbo on/off switch. Pick another one.", WARN)
            return
        if any(x["vk"] == k["vk"] for x in self.cfg["keys"]):
            self.flash(f"{k['name']} is already a turbo key.", WARN)
            self.tree.selection_set(str(k["vk"]))
            return
        k.update(rate=int(round(self.rate_var.get())), mode=self.mode_var.get())
        self.cfg["keys"].append(k)
        self._commit()
        self.tree.selection_set(str(k["vk"]))
        self.flash(f"Added {k['name']}", OK)

    def _update_turbo_state(self):
        on = self.engine.enabled
        self.turbo_switch_var.set(on)
        self.turbo_toggle.draw()
        self.turbo_pill.set("Turbo on" if on else "Turbo off", OK if on else FAINT)

    # =======================================================================
    # Lighting page
    # =======================================================================
    def _lighting_page(self, parent):
        page = tk.Frame(parent, bg=BG)
        self.page_header(page, "Lighting",
                         "Effects are saved inside the keyboard, so they stay after you close the app.")
        grid = tk.Frame(page, bg=BG)
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=0, minsize=320)

        # effect + color
        co, ci = card(grid, "Effect")
        co.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.effect_var = tk.StringVar(value=self.cfg["rgb_effect"])
        Segmented(ci, [(e, e.replace(" (reverse)", " ⟲")) for e in EFFECTS], self.effect_var,
                  command=self._effect_changed, columns=3).pack(anchor="w", pady=(12, 6))

        self.color_box = tk.Frame(ci, bg=CARD)
        self.color_box.pack(fill="x", pady=(8, 0))
        field_label(self.color_box, "COLOR · click or drag, the keys follow live").pack(anchor="w")
        pick = tk.Frame(self.color_box, bg=CARD)
        pick.pack(anchor="w", pady=(6, 0))
        self.palette = tk.Canvas(pick, width=PAL_W, height=PAL_H, highlightthickness=0, cursor="crosshair", bg=CARD)
        self.palette.pack(side="left")
        self._pal_img = tk.PhotoImage(width=PAL_W, height=PAL_H)
        self._pal_img.put(palette_rows())
        self.palette.create_image(0, 0, image=self._pal_img, anchor="nw")
        self.marker_o = self.palette.create_oval(0, 0, 0, 0, outline="black", width=1)
        self.marker = self.palette.create_oval(0, 0, 0, 0, outline="white", width=2)
        self.palette.bind("<Button-1>", self._palette_drag)
        self.palette.bind("<B1-Motion>", self._palette_drag)
        self.palette.bind("<ButtonRelease-1>", lambda e: self._live_release())

        sw = tk.Frame(pick, bg=CARD)
        sw.pack(side="left", padx=(16, 0), fill="y")
        self.swatch = tk.Label(sw, bg=self.cfg["rgb_color"], width=9, height=4, cursor="hand2")
        self.swatch.pack()
        self.swatch.bind("<Button-1>", lambda e: self._pick_color())
        self.hex_lbl = tk.Label(sw, text=self.cfg["rgb_color"].upper(), font=F_BOLD, bg=CARD, fg=FG)
        self.hex_lbl.pack(pady=(6, 0))
        tk.Label(sw, text="click to edit", font=F_SMALL, bg=CARD, fg=FAINT).pack()

        pr = tk.Frame(self.color_box, bg=CARD)
        pr.pack(anchor="w", pady=(12, 0))
        for c in PRESETS:
            b = tk.Label(pr, bg=c, width=4, height=1, cursor="hand2")
            b.pack(side="left", padx=(0, 6))
            b.bind("<Button-1>", lambda e, c=c: self._pick_and_send(c))
        self._place_marker(self.cfg["rgb_color"])

        # settings
        so, si = card(grid, "Settings")
        so.grid(row=0, column=1, sticky="nsew")
        si.config(width=300)
        field_label(si, "BRIGHTNESS").pack(anchor="w", pady=(12, 0))
        br = tk.Frame(si, bg=CARD)
        br.pack(fill="x", pady=(4, 12))
        self.bright_var = tk.IntVar(value=self.cfg["rgb_brightness"])
        Slider(br, self.bright_var, 5, 100, length=210, command=lambda v: self._on_bright(),
               on_press=self._start_drag, on_release=self._live_release).pack(side="left")
        self.bright_lbl = tk.Label(br, text="", width=5, font=F_BOLD, bg=CARD, fg=FG, anchor="e")
        self.bright_lbl.pack(side="left", padx=(8, 0))

        self.speed_box = tk.Frame(si, bg=CARD)
        self.speed_box.pack(fill="x")
        field_label(self.speed_box, "SPEED").pack(anchor="w")
        spf = tk.Frame(self.speed_box, bg=CARD)
        spf.pack(fill="x", pady=(4, 12))
        self.speed_var = tk.IntVar(value=self.cfg["rgb_speed"])
        Slider(spf, self.speed_var, 1, 10, length=210,
               command=lambda v: self.speed_lbl.config(text=str(v))).pack(side="left")
        self.speed_lbl = tk.Label(spf, text=str(self.cfg["rgb_speed"]), width=5, font=F_BOLD, bg=CARD, fg=FG,
                                  anchor="e")
        self.speed_lbl.pack(side="left", padx=(8, 0))

        self.settings_anchor = tk.Frame(si, bg=CARD)
        self.settings_anchor.pack(fill="x")
        prof = tk.Frame(self.settings_anchor, bg=CARD)
        prof.pack(fill="x", pady=(4, 2))
        self.layers_var = tk.BooleanVar(value=self.cfg["rgb_all_layers"])
        Toggle(prof, self.layers_var).pack(side="left")
        tk.Label(prof, text="All 4 on-board profiles", font=F_BODY, bg=CARD, fg=FG).pack(side="left", padx=8)
        tk.Label(self.settings_anchor, text="Off: only the base profile changes.", font=F_SMALL, bg=CARD,
                 fg=FAINT).pack(anchor="w", pady=(0, 12))

        field_label(self.settings_anchor, "LIVE PREVIEW").pack(anchor="w")
        self.live_var = tk.StringVar(value=self.cfg["live_mode"])
        self.live_seg = Segmented(self.settings_anchor, [("fast", "Fast"), ("compatible", "Compatible")],
                                  self.live_var,
                                  command=lambda: (self.cfg.update(live_mode=self.live_var.get()),
                                                   save_config(self.cfg)))
        self.live_seg.pack(anchor="w", pady=(4, 2))
        tk.Label(self.settings_anchor, text="Compatible works on every GK61 but updates\nabout 5 times a second.",
                 font=F_SMALL, bg=CARD, fg=FAINT, justify="left").pack(anchor="w")

        btns = tk.Frame(si, bg=CARD)
        btns.pack(side="bottom", fill="x", pady=(16, 0))
        self.apply_btn = Button(btns, "Apply to keyboard", self._apply_rgb, "primary")
        self.apply_btn.pack(fill="x")
        Button(btns, "Lights off", lambda: self._apply_rgb(off=True)).pack(fill="x", pady=(8, 0))

        self._on_bright(update_only=True)
        self._effect_changed()
        return page

    def _on_bright(self, update_only=False):
        self.bright_lbl.config(text=f"{int(self.bright_var.get())}%")
        if not update_only and self.dragging:
            self._live_push()

    def _effect_changed(self):
        e = self.effect_var.get()
        if e in EFFECT_USES_COLOR:
            self.color_box.pack(fill="x", pady=(8, 0))
        else:
            self.color_box.pack_forget()
        if e in EFFECT_USES_SPEED:
            self.speed_box.pack(fill="x", before=self.settings_anchor)
        else:
            self.speed_box.pack_forget()

    def _set_color(self, c):
        self.cfg["rgb_color"] = c
        self.swatch.config(bg=c)
        self.hex_lbl.config(text=c.upper())

    def _place_marker(self, c):
        x, y = hex_to_palette_xy(c)
        self._move_marker(x, y)

    def _move_marker(self, x, y):
        self.palette.coords(self.marker_o, x - 8, y - 8, x + 8, y + 8)
        self.palette.coords(self.marker, x - 7, y - 7, x + 7, y + 7)

    def _pick_color(self):
        c = colorchooser.askcolor(self.cfg["rgb_color"], title="Keyboard color")[1]
        if c:
            self._pick_and_send(c)

    def _pick_and_send(self, c):
        self._set_color(c)
        self._place_marker(c)
        self._start_drag()
        self._live_push()
        self._live_release()

    # ---- live preview ----
    def _start_drag(self):
        if self.effect_var.get() in EFFECT_USES_COLOR and not self.busy:
            self.dragging = True

    def _palette_drag(self, e):
        x = min(max(e.x, 0), PAL_W - 1)
        y = min(max(e.y, 0), PAL_H - 1)
        self._move_marker(x, y)
        self._set_color(palette_xy_to_hex(x, y))
        if not self.dragging:
            self._start_drag()
        self._live_push()

    def _live_push(self):
        if not self.dragging:
            return
        rgb = scale_rgb(hex_to_rgb(self.cfg["rgb_color"]), int(self.bright_var.get()))
        self.preview.push(rgb, self.live_var.get())

    def _live_release(self):
        if not self.dragging:
            return
        self.dragging = False
        effects, layers = self._current_effect()
        if not self.preview.finish(effects, layers):
            self._apply_rgb()

    def _current_effect(self, off=False):
        name = "Off" if off else self.effect_var.get()
        bright = int(self.bright_var.get())
        speed = int(round(self.speed_var.get()))
        layers = ALL_LAYERS if self.layers_var.get() else (gk61.LAYER_BASE,)
        self.cfg.update(rgb_effect=self.effect_var.get(), rgb_brightness=bright,
                        rgb_speed=speed, rgb_all_layers=self.layers_var.get())
        save_config(self.cfg)
        return effect_for(name, self.cfg["rgb_color"], bright, speed), layers

    def _apply_rgb(self, off=False):
        if self.preview.running:
            return
        name = "Off" if off else self.effect_var.get()
        effects, layers = self._current_effect(off)
        self.flash("Sending to the keyboard…", MUTED)

        def done(_, err):
            if err:
                self._keyboard_error(err)
            else:
                self.flash(f"Saved to keyboard: {name}", OK)

        self._run_job(lambda kb: kb.set_lighting(effects, layers), done)

    def _keyboard_error(self, err):
        self._set_kb_state(False)
        self.flash("Couldn't reach the keyboard", BAD)
        messagebox.showerror(APP_NAME, f"Couldn't update the keyboard.\n\n{err}\n\n"
                             "Make sure the GK61 is plugged in by USB and Skyloong's GK6X software is closed.")

    # ---- keyboard jobs ----
    def _run_job(self, fn, done):
        if self.busy or self.preview.running:
            return
        self.busy = True
        self.apply_btn.set_enabled(False)

        def work():
            result, err = keyboard_job(fn)
            self.events.put(("job_done", (done, result, err)))

        threading.Thread(target=work, daemon=True).start()

    def _check_keyboard(self):
        def done(info, err):
            if err:
                self._set_kb_state(False)
            else:
                self.kb_info = info
                self._set_kb_state(True)

        self._run_job(lambda kb: (kb.model_name, kb.firmware_version, kb.model_id), done)

    def _set_kb_state(self, ok):
        self.kb_connected = bool(ok)
        if ok is None:
            self.kb_pill.set("Looking for GK61…", MUTED)
        elif ok:
            name, fw, _ = self.kb_info
            self.kb_pill.set(f"{name} connected", OK)
            if hasattr(self, "dev_info"):
                self.dev_info.config(text=f"{name}  ·  firmware {fw}  ·  model id {self.kb_info[2]}", fg=FG)
        else:
            self.kb_pill.set("GK61 not found", BAD)
            if hasattr(self, "dev_info"):
                self.dev_info.config(text="Not connected. Plug the GK61 in by USB and close the GK6X software.",
                                     fg=MUTED)

    # =======================================================================
    # Devices page
    # =======================================================================
    def _devices_page(self, parent):
        page = tk.Frame(parent, bg=BG)
        self.page_header(page, "Devices", "Your GK61 and every keyboard interface Windows can see.")
        ko, ki = card(page, "GK61")
        ko.pack(fill="x")
        row = tk.Frame(ki, bg=CARD)
        row.pack(fill="x", pady=(10, 0))
        self.dev_info = tk.Label(row, text="Looking for the keyboard…", font=F_BODY, bg=CARD, fg=MUTED)
        self.dev_info.pack(side="left")
        Button(row, "Reconnect", self._check_keyboard).pack(side="right")

        lo, li = card(page, "Keyboard interfaces")
        lo.pack(fill="both", expand=True, pady=(14, 0))
        bar = tk.Frame(li, bg=CARD)
        bar.pack(fill="x", pady=(10, 8))
        Button(bar, "Rescan", self._refresh_devices).pack(side="left")
        Button(bar, "Open log folder", self._open_logs, "ghost").pack(side="left", padx=8)
        self.dev_tree = ttk.Treeview(li, columns=("id", "name", "kind"), show="headings")
        for c, t, w in (("id", "VID:PID", 110), ("name", "DEVICE", 470), ("kind", "TYPE", 100)):
            self.dev_tree.heading(c, text=t, anchor="w")
            self.dev_tree.column(c, width=w, anchor="w")
        self.dev_tree.pack(fill="both", expand=True)
        return page

    def _refresh_devices(self):
        kbs = detect_keyboards()
        self.dev_tree.delete(*self.dev_tree.get_children())
        if kbs is None:
            self.flash("Install the 'hidapi' package (pip install hidapi) to list devices.", WARN)
            return
        for k in kbs:
            self.dev_tree.insert("", "end", values=(f"{k['vid']:04X}:{k['pid']:04X}", k["label"] or k["name"],
                                                    k["kind"]))

    def _open_logs(self):
        os.makedirs(CONFIG_DIR, exist_ok=True)
        if IS_WINDOWS:
            os.startfile(CONFIG_DIR)
        else:
            subprocess.Popen(["xdg-open", CONFIG_DIR])

    # =======================================================================
    # Events
    # =======================================================================
    def _poll(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "captured":
                    self._on_captured(data)
                elif kind == "enabled":
                    self.cfg["turbo_enabled"] = data
                    save_config(self.cfg)
                    self.active_toggles.clear()
                    self._fill_tree()
                    self._update_turbo_state()
                    self.flash("Turbo on" if data else "Turbo off", OK if data else MUTED, 2500)
                elif kind == "toggle_key":
                    vk, on = data
                    (self.active_toggles.add if on else self.active_toggles.discard)(vk)
                    self._fill_tree()
                elif kind == "job_done":
                    done, result, err = data
                    self.busy = False
                    self.apply_btn.set_enabled(True)
                    done(result, err)
                elif kind == "preview_fallback":
                    self.live_var.set("compatible")
                    self.cfg["live_mode"] = "compatible"
                    save_config(self.cfg)
                    self.live_seg._paint()
                    self.flash("Fast preview isn't supported by this keyboard. Switched to Compatible.", WARN, 8000)
                elif kind == "preview_done":
                    if data:
                        self._keyboard_error(data)
                    else:
                        if hasattr(self, "kb_info"):
                            self._set_kb_state(True)
                        self.flash(f"Saved to keyboard: {self.effect_var.get()}  {self.cfg['rgb_color'].upper()}", OK)
                    if self.dragging:
                        self._live_push()
                elif kind == "error":
                    self.flash(data, BAD, 8000)
        except queue.Empty:
            pass
        self.root.after(30, self._poll)

    def _close(self):
        self.engine.shutdown()
        self.root.destroy()


def main():
    setup_logging()
    if IS_WINDOWS:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TurboRGB.GK61")  # own taskbar icon
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()
