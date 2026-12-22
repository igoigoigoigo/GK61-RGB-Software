"""TurboRGB window: turbo keys, GK61 lighting and device list."""

import ctypes
import os
import queue
import random
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox

from . import APP_NAME, __version__, gk61
from .config import CONFIG_DIR, load_config, save_config, setup_logging
from .devices import detect_keyboards
from .lighting import (COLOR_EFFECTS, EFFECT_USES_COLOR, EFFECT_USES_COLOR2, EFFECT_USES_SMOOTH, EFFECT_USES_SPEED,
                       MOVING, PROFILE_LAYERS, PROFILE_NAMES, RAINBOW_EFFECTS, LivePreview, PcPlayer, effect_for,
                       hex_to_rgb, hsv_hex, keyboard_job, preview_colors, set_model)
from .keystats import KeyStats
from .monitor import KeyboardView, MiniKeyboard
from .motion import drift_rate
from .turbo import IS_WINDOWS, TurboEngine, is_admin, key_name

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
PAL_W, PAL_H = 330, 150
SHORT_NAMES = {"Two-color fade (beta)": "A ↔ B fade (beta)", "Color cycle": "Cycle",
               "Rainbow wave": "Wave →", "Rainbow wave (reverse)": "Wave ←",
               "Rainbow vertical": "Vertical", "Rainbow diagonal": "Diagonal", "Rainbow sparkle": "Sparkle"}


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
        self.engine.monitor = self.cfg["monitor"]
        self.preview = LivePreview(self.events)
        self.player = PcPlayer(self.events)
        self._play_job = None          # countdown until unconfirmed PC playback stops
        self._travel = 0.0
        set_model(self.cfg["model_id"])
        if self.cfg["refresh_method"] in gk61.GK61.REFRESH_METHODS:
            gk61.GK61.refresh_method = self.cfg["refresh_method"]
        self.busy = False
        self.dragging = False
        self.active_toggles = set()
        self.stats = KeyStats()
        self._mon_anim = False
        self._mon_dirty = False
        self.kb_connected = False
        self._status_job = None

        root.title(APP_NAME)
        root.geometry("1160x860")
        root.minsize(1120, 840)
        root.configure(bg=BG)
        self._window_chrome()
        self._ttk_style()
        self._build()
        self.engine.start()
        self._refresh_devices()
        self._check_keyboard()
        root.after(40, self._poll)
        root.after(250, self._mon_tick_stats)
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
        for key, text in (("turbo", "⚡   Turbo keys"), ("lighting", "◐   Lighting"),
                          ("monitor", "◉   Key monitor"), ("devices", "⌨   Devices")):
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
        self.pages["monitor"] = self._monitor_page(self.content)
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
                         "Each on-board profile has its own effect. Effects are saved inside the keyboard.")

        # profile picker
        pr = tk.Frame(page, bg=BG)
        pr.pack(fill="x", pady=(0, 14))
        tk.Label(pr, text="PROFILE", font=F_SMALL, bg=BG, fg=MUTED).pack(side="left", padx=(0, 10))
        self.profile_var = tk.IntVar(value=self.cfg["profile"])
        self.profile_seg = Segmented(pr, list(enumerate(PROFILE_NAMES)), self.profile_var,
                                     command=self._profile_changed, bg=BG)
        self.profile_seg.pack(side="left")
        tk.Label(pr, text="Switch profiles on the keyboard with its Fn profile keys.", font=F_SMALL,
                 bg=BG, fg=FAINT).pack(side="left", padx=14)

        grid = tk.Frame(page, bg=BG)
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=0, minsize=300)

        # effects + colors
        co, ci = card(grid, "Effect")
        co.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.effect_var = tk.StringVar()
        field_label(ci, "COLOR EFFECTS · use your colors").pack(anchor="w", pady=(10, 4))
        self.effect_segs = [Segmented(ci, [(e, SHORT_NAMES.get(e, e)) for e in COLOR_EFFECTS], self.effect_var,
                                      command=self._effect_changed, columns=4)]
        self.effect_segs[0].pack(anchor="w")
        field_label(ci, "RAINBOW EFFECTS").pack(anchor="w", pady=(6, 4))
        self.effect_segs.append(Segmented(ci, [(e, SHORT_NAMES.get(e, e)) for e in RAINBOW_EFFECTS],
                                          self.effect_var, command=self._effect_changed, columns=4))
        self.effect_segs[1].pack(anchor="w")

        self.color_box = tk.Frame(ci, bg=CARD)
        self.color_hint = field_label(self.color_box, "")
        self.color_hint.pack(anchor="w")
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

        side = tk.Frame(pick, bg=CARD)
        side.pack(side="left", padx=(12, 0), fill="y")
        self.target_var = tk.StringVar(value="color")
        self.swatches = {}
        for key, label in (("color", "A"), ("color2", "B")):
            box = tk.Frame(side, bg=CARD)
            box.pack(side="left", padx=(0, 8), anchor="n")
            sw = tk.Label(box, width=5, height=3, cursor="hand2", highlightthickness=3,
                          highlightbackground=CARD, highlightcolor=CARD)
            sw.pack()
            sw.bind("<Button-1>", lambda e, k=key: self._select_target(k))
            hx = tk.Label(box, text="", font=F_SMALL, bg=CARD, fg=FG)
            hx.pack(pady=(4, 0))
            ed = tk.Label(box, text=f"edit {label}…", font=F_SMALL, bg=CARD, fg=ACCENT, cursor="hand2")
            ed.pack()
            ed.bind("<Button-1>", lambda e, k=key: self._pick_color(k))
            self.swatches[key] = (box, sw, hx)

        prs = tk.Frame(self.color_box, bg=CARD)
        prs.pack(anchor="w", pady=(12, 0))
        for c in PRESETS:
            b = tk.Label(prs, bg=c, width=4, height=1, cursor="hand2")
            b.pack(side="left", padx=(0, 6))
            b.bind("<Button-1>", lambda e, c=c: self._pick_and_send(c))

        # settings
        so, si = card(grid, "Settings")
        so.grid(row=0, column=1, sticky="nsew")
        field_label(si, "BRIGHTNESS").pack(anchor="w", pady=(12, 0))
        br = tk.Frame(si, bg=CARD)
        br.pack(fill="x", pady=(4, 12))
        self.bright_var = tk.IntVar(value=100)
        self.bright_slider = Slider(br, self.bright_var, 5, 100, length=210, command=lambda v: self._on_bright(),
                                    on_press=self._start_drag, on_release=self._live_release)
        self.bright_slider.pack(side="left")
        self.bright_lbl = tk.Label(br, text="", width=5, font=F_BOLD, bg=CARD, fg=FG, anchor="e")
        self.bright_lbl.pack(side="left", padx=(8, 0))

        self.speed_box = tk.Frame(si, bg=CARD)
        field_label(self.speed_box, "SPEED").pack(anchor="w")
        spf = tk.Frame(self.speed_box, bg=CARD)
        spf.pack(fill="x", pady=(4, 12))
        self.speed_var = tk.IntVar(value=5)
        self.speed_slider = Slider(spf, self.speed_var, 1, 10, length=210, command=lambda v: self._on_speed(),
                                   on_press=self._start_drag, on_release=self._live_release)
        self.speed_slider.pack(side="left")
        self.speed_lbl = tk.Label(spf, text="", width=5, font=F_BOLD, bg=CARD, fg=FG, anchor="e")
        self.speed_lbl.pack(side="left", padx=(8, 0))

        self.smooth_box = tk.Frame(si, bg=CARD)
        field_label(self.smooth_box, "SMOOTHNESS").pack(anchor="w")
        smf = tk.Frame(self.smooth_box, bg=CARD)
        smf.pack(fill="x", pady=(4, 10))
        self.smooth_var = tk.IntVar(value=10)
        self.smooth_slider = Slider(smf, self.smooth_var, 1, 10, length=210, command=lambda v: self._on_smooth(),
                                    on_press=self._start_drag, on_release=self._live_release)
        self.smooth_slider.pack(side="left")
        self.smooth_lbl = tk.Label(smf, text="", width=5, font=F_BOLD, bg=CARD, fg=FG, anchor="e")
        self.smooth_lbl.pack(side="left", padx=(8, 0))
        self.mini = MiniKeyboard(self.smooth_box)
        self.mini.pack(anchor="w", pady=(0, 10))

        self.moving_box = tk.Frame(si, bg=CARD)
        self.motion_var = tk.StringVar(value="patches")
        self.motion_seg = Segmented(self.moving_box, [("patches", "Random patches"), ("together", "All keys together")],
                                    self.motion_var, command=self._motion_changed)
        self.motion_seg.pack(anchor="w", pady=(0, 8))
        self.path_btn = Button(self.moving_box, "New random path", self._new_path)
        self.play_btn = Button(self.moving_box, "Play from this PC", self._play_clicked)
        self.play_btn.pack(fill="x")
        self.stop_btn = Button(self.moving_box, "Stop", self._play_stop, "danger")
        self.play_hint = tk.Label(self.moving_box, font=F_SMALL, bg=CARD, fg=FAINT, justify="left", wraplength=260)
        self.play_hint.pack(anchor="w", pady=(6, 0))

        self.settings_anchor = tk.Frame(si, bg=CARD)
        self.settings_anchor.pack(fill="x")
        tk.Frame(self.settings_anchor, bg=CARD, height=1).pack()     # lets the frame shrink when live_box is hidden
        self.live_box = tk.Frame(self.settings_anchor, bg=CARD)
        field_label(self.live_box, "LIVE PREVIEW").pack(anchor="w")
        self.live_var = tk.StringVar(value=self.cfg["live_mode"])
        self.live_seg = Segmented(self.live_box, [("fast", "Fast"), ("compatible", "Compatible")],
                                  self.live_var,
                                  command=lambda: (self.cfg.update(live_mode=self.live_var.get()),
                                                   save_config(self.cfg)))
        self.live_seg.pack(anchor="w", pady=(4, 2))
        tk.Label(self.live_box, text="Compatible works on every GK61 but updates\nabout 5 times a second.",
                 font=F_SMALL, bg=CARD, fg=FAINT, justify="left").pack(anchor="w")

        btns = tk.Frame(si, bg=CARD)
        btns.pack(side="bottom", fill="x", pady=(16, 0))
        self.apply_btn = Button(btns, "Save", self._apply_rgb, "primary")
        self.apply_btn.pack(fill="x")
        more = tk.Frame(btns, bg=CARD)
        more.pack(fill="x", pady=(8, 0))
        self.apply_all_btn = Button(more, "Save all 4", self._apply_all)
        self.apply_all_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))
        Button(more, "Lights off", lambda: self._apply_rgb(off=True)).pack(side="left", fill="x", expand=True)

        self._set_play_state("idle")
        self._load_profile()
        self.root.after(100, self._animate_mini)
        return page

    # ---- moving gradient ----
    def _on_smooth(self):
        v = int(self.smooth_var.get())
        self.smooth_lbl.config(text=str(v))
        self._prof()["smooth"] = v
        if self.dragging:
            self._live_push()

    def _motion_changed(self):
        self._prof()["motion"] = self.motion_var.get()
        save_config(self.cfg)
        self._show_motion()
        self.player.update(self._prof())

    def _show_motion(self):
        self.motion_var.set(self._prof()["motion"])
        self.motion_seg._paint()
        if self.motion_var.get() == "patches":
            self.path_btn.pack(fill="x", pady=(0, 8), before=self.play_btn)
        else:
            self.path_btn.pack_forget()

    def _new_path(self):
        self._prof()["seed"] = random.randrange(1, 1_000_000)
        save_config(self.cfg)
        self.player.update(self._prof())

    def _animate_mini(self):
        """On-screen preview of the gradient effects, at the chosen speed and smoothness."""
        p = self._prof()
        if self.current == "lighting" and p["effect"] in EFFECT_USES_SMOOTH:
            self._travel += 0.066 * drift_rate(p["speed"])
            self.mini.show(preview_colors(p, self._travel))
        self.root.after(66, self._animate_mini)

    def _set_play_state(self, state, seconds=0):
        """idle, trial (stops by itself unless confirmed) or playing."""
        self.play_state = state
        if state == "idle":
            self.play_btn.config(text="Play from this PC")
            self.stop_btn.pack_forget()
            self.play_hint.config(text="Save stores a short loop in the keyboard. Playing from this PC can go "
                                       "slower and smoother, but needs TurboRGB open.")
            return
        self.play_btn.config(text=f"It works, keep playing ({seconds})" if state == "trial" else "Playing")
        self.stop_btn.pack(fill="x", pady=(8, 0), after=self.play_btn)
        self.play_hint.config(text="Check that the colors move and the keys still type. It stops by itself if "
                                   "you do nothing." if state == "trial" else "Sliders and colors apply right away.")

    def _play_clicked(self):
        if self.play_state == "trial":
            self._cancel_countdown()
            self._set_play_state("playing")
        elif self.play_state == "idle" and not self.busy and not self.preview.running:
            self.player.start(self._prof(), self._layer())
            self._countdown(15)

    def _countdown(self, left):
        if left <= 0:
            self._play_stop()
            return
        self._set_play_state("trial", left)
        self._play_job = self.root.after(1000, lambda: self._countdown(left - 1))

    def _cancel_countdown(self):
        if self._play_job:
            self.root.after_cancel(self._play_job)
            self._play_job = None

    def _play_stop(self):
        self._cancel_countdown()
        self.player.stop()
        self._set_play_state("idle")

    # ---- profile state ----
    def _prof(self):
        return self.cfg["profiles"][self.profile_var.get()]

    def _layer(self):
        return PROFILE_LAYERS[self.profile_var.get()]

    def _profile_name(self):
        return PROFILE_NAMES[self.profile_var.get()]

    def _profile_changed(self):
        self._play_stop()
        self.cfg["profile"] = self.profile_var.get()
        save_config(self.cfg)
        self._load_profile()

    def _load_profile(self):
        p = self._prof()
        self.effect_var.set(p["effect"] if p["effect"] in EFFECT_USES_COLOR | set(RAINBOW_EFFECTS) else "Solid color")
        self.bright_var.set(p["brightness"])
        self.speed_var.set(p["speed"])
        self.bright_slider.draw()
        self.speed_slider.draw()
        self.bright_lbl.config(text=f"{p['brightness']}%")
        self.speed_lbl.config(text=str(p["speed"]))
        self.smooth_var.set(p["smooth"])
        self.smooth_slider.draw()
        self.smooth_lbl.config(text=str(p["smooth"]))
        self._show_motion()
        self.apply_btn.config(text=f"Save to {self._profile_name()}")
        self.profile_seg._paint()
        self.target_var.set("color")
        self._update_swatches()
        self._effect_changed(save=False)

    def _effect_changed(self, save=True):
        p = self._prof()
        e = self.effect_var.get()
        p["effect"] = e
        if save:
            save_config(self.cfg)
        if e != MOVING:
            self._play_stop()
        for seg in self.effect_segs:
            seg._paint()
        if e in EFFECT_USES_COLOR:
            self.color_box.pack(fill="x", pady=(12, 0))
        else:
            self.color_box.pack_forget()
        two = e in EFFECT_USES_COLOR2
        box_b = self.swatches["color2"][0]
        if two:
            box_b.pack(side="left", padx=(0, 8), anchor="n")
            self.color_hint.config(text="COLORS · pick swatch A or B, then click or drag on the palette")
        else:
            box_b.pack_forget()
            self.color_hint.config(text="COLOR · click or drag, the keys follow live")
            if self.target_var.get() == "color2":
                self._select_target("color")
        if e in EFFECT_USES_SPEED:
            self.speed_box.pack(fill="x", before=self.settings_anchor)
        else:
            self.speed_box.pack_forget()
        if e in EFFECT_USES_SMOOTH:
            self.smooth_box.pack(fill="x", before=self.settings_anchor)
        else:
            self.smooth_box.pack_forget()
        if e == MOVING:
            self.color_hint.config(text="COLORS · pick swatch A or B, set the look, then Save or Play")
            self.live_box.pack_forget()
            self.moving_box.pack(fill="x", before=self.settings_anchor)
        else:
            self.moving_box.pack_forget()
            self.live_box.pack(fill="x")

    def _update_swatches(self):
        p = self._prof()
        for key, (box, sw, hx) in self.swatches.items():
            sel = key == self.target_var.get()
            sw.config(bg=p[key], highlightbackground=ACCENT if sel else CARD, highlightcolor=ACCENT if sel else CARD)
            hx.config(text=p[key].upper())
        self._place_marker(p[self.target_var.get()])

    def _select_target(self, key):
        self.target_var.set(key)
        self._update_swatches()

    def _on_bright(self):
        v = int(self.bright_var.get())
        self.bright_lbl.config(text=f"{v}%")
        self._prof()["brightness"] = v
        if self.dragging:
            self._live_push()

    def _on_speed(self):
        v = int(self.speed_var.get())
        self.speed_lbl.config(text=str(v))
        self._prof()["speed"] = v
        if self.dragging:
            self._live_push()

    def _set_color(self, c):
        self._prof()[self.target_var.get()] = c
        self._update_swatches()

    def _place_marker(self, c):
        x, y = hex_to_palette_xy(c)
        self._move_marker(x, y)

    def _move_marker(self, x, y):
        self.palette.coords(self.marker_o, x - 8, y - 8, x + 8, y + 8)
        self.palette.coords(self.marker, x - 7, y - 7, x + 7, y + 7)

    def _pick_color(self, key):
        self._select_target(key)
        c = colorchooser.askcolor(self._prof()[key], title=f"Color {'A' if key == 'color' else 'B'}")[1]
        if c:
            self._pick_and_send(c)

    def _pick_and_send(self, c):
        self._set_color(c)
        self._start_drag()
        self._live_push()
        self._live_release()

    # ---- live preview ----
    def _start_drag(self):
        if not self.busy:
            self.dragging = True

    def _palette_drag(self, e):
        x = min(max(e.x, 0), PAL_W - 1)
        y = min(max(e.y, 0), PAL_H - 1)
        self._prof()[self.target_var.get()] = palette_xy_to_hex(x, y)
        self._update_swatches()
        self._move_marker(x, y)
        if not self.dragging:
            self._start_drag()
        self._live_push()

    def _live_push(self):
        if not self.dragging:
            return
        p = self._prof()
        if p["effect"] == MOVING:          # about 6 seconds to store, so only on Save
            self.player.update(p)
            return
        self.preview.push(preview_colors(p), effect_for(p), self._layer(), self.live_var.get())

    def _live_release(self):
        if not self.dragging:
            return
        self.dragging = False
        save_config(self.cfg)
        if self._prof()["effect"] == MOVING:
            return
        if not self.preview.finish(effect_for(self._prof()), self._layer()):
            self._apply_rgb()

    # ---- saving ----
    def _apply_rgb(self, off=False):
        if self.preview.running:
            return
        if off:
            self.effect_var.set("Off")
            self._effect_changed()
        p, layer, name = self._prof(), self._layer(), self._profile_name()
        save_config(self.cfg)
        effects = effect_for(p)
        slow = " This one takes a few seconds." if p["effect"] == MOVING else ""
        self.flash(f"Saving {name}…{slow}", MUTED, 15000)

        def done(_, err):
            if err:
                self._keyboard_error(err)
            else:
                self.flash(f"Saved to {name}: {p['effect']}", OK)

        self._run_job(lambda kb: kb.set_lighting(effects, (layer,)), done)

    def _apply_all(self):
        if self.preview.running:
            return
        save_config(self.cfg)
        items = [(effect_for(p), layer) for p, layer in zip(self.cfg["profiles"], PROFILE_LAYERS)]
        show = self._layer()
        self.flash("Saving all 4 profiles…", MUTED)

        def done(_, err):
            if err:
                self._keyboard_error(err)
            else:
                self.flash("Saved all 4 profiles: " +
                           ", ".join(f"{n}: {p['effect']}" for n, p in zip(PROFILE_NAMES, self.cfg["profiles"])), OK,
                           8000)

        self._run_job(lambda kb: kb.set_lighting_many(items, show), done)

    def _keyboard_error(self, err):
        self._set_kb_state(False)
        self.flash("Couldn't reach the keyboard", BAD)
        messagebox.showerror(APP_NAME, f"Couldn't update the keyboard.\n\n{err}\n\n"
                             "Make sure the GK61 is plugged in by USB and Skyloong's GK6X software is closed.")

    # ---- keyboard jobs ----
    def _run_job(self, fn, done):
        if self.busy or self.preview.running:
            return
        if self.player.running:
            self._play_stop()
        self.busy = True
        self.apply_btn.set_enabled(False)
        self.apply_all_btn.set_enabled(False)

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
                set_model(info[2])
                self.mini.rebuild()
                if self.cfg["model_id"] != info[2]:
                    self.cfg["model_id"] = info[2]
                    save_config(self.cfg)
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
    # Key monitor page
    # =======================================================================
    def _monitor_page(self, parent):
        page = tk.Frame(parent, bg=BG)
        h = self.page_header(page, "Key monitor",
                             "See every key you press, live. Kept in memory only, nothing is saved to disk.")
        self.mon_var = tk.BooleanVar(value=self.cfg["monitor"])
        sw = tk.Frame(h, bg=BG)
        sw.place(relx=1, rely=0, anchor="ne")
        tk.Label(sw, text="Monitoring", font=F_BOLD, bg=BG, fg=FG).pack(side="left", padx=(0, 8))
        Toggle(sw, self.mon_var, bg=BG, command=self._monitor_toggled).pack(side="left")

        tiles = tk.Frame(page, bg=BG)
        tiles.pack(fill="x", pady=(0, 14))
        self.mon_tiles = {}
        for i, (key, label) in enumerate((("total", "KEY PRESSES"), ("kps", "KEYS / SECOND"),
                                           ("peak", "PEAK KEYS / SECOND"), ("turbo", "TURBO PRESSES"))):
            tiles.columnconfigure(i, weight=1, uniform="t")
            o, inner = card(tiles)
            o.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 10, 0))
            field_label(inner, label).pack(anchor="w")
            v = tk.Label(inner, text="0", font=F_BIG, bg=CARD, fg=ACCENT if key == "turbo" else FG)
            v.pack(anchor="w")
            self.mon_tiles[key] = v

        ko, ki = card(page)
        ko.pack(fill="x")
        bar = tk.Frame(ki, bg=CARD)
        bar.pack(fill="x", pady=(0, 10))
        self.mon_mode = tk.StringVar(value="live")
        Segmented(bar, [("live", "Live"), ("heat", "Heatmap")], self.mon_mode,
                  command=lambda: self.kbview.set_mode(self.mon_mode.get())).pack(side="left")
        Button(bar, "Clear", self._monitor_clear, "ghost").pack(side="right")
        self.mon_other = tk.Label(bar, text="", font=F_SMALL, bg=CARD, fg=MUTED)
        self.mon_other.pack(side="right", padx=12)
        self.kbview = KeyboardView(ki)
        self.kbview.pack()

        low = tk.Frame(page, bg=BG)
        low.pack(fill="both", expand=True, pady=(14, 0))
        low.columnconfigure(0, weight=3, uniform="l")
        low.columnconfigure(1, weight=2, uniform="l")
        ro, ri = card(low, "Recent keys")
        ro.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.mon_recent = tk.Frame(ri, bg=CARD)
        self.mon_recent.pack(fill="x", pady=(10, 0))
        to, ti = card(low, "Most pressed")
        to.grid(row=0, column=1, sticky="nsew")
        self.mon_top = tk.Frame(ti, bg=CARD)
        self.mon_top.pack(fill="x", pady=(10, 0))
        self.mon_top.columnconfigure(1, weight=1)
        self._monitor_refresh()
        return page

    def _monitor_toggled(self):
        on = self.mon_var.get()
        self.engine.monitor = on
        self.cfg["monitor"] = on
        save_config(self.cfg)
        self.flash("Key monitor on" if on else "Key monitor off", OK if on else MUTED, 2500)

    def _monitor_clear(self):
        self.stats.clear()
        self.kbview.set_heat({})
        self._monitor_refresh()

    def _on_key(self, data):
        vk, scan, ext, down, source = data
        key_id = (scan, 1 if ext else 0)
        name = key_name(scan, ext, vk)
        if self.stats.feed(key_id, name, down, source):
            self.kbview.press(key_id)
            if not self.kbview.has(key_id):
                self.mon_other.config(text=f"{name} (not on the 60% layout)")
            self._mon_dirty = True
        elif source == "turbo" and down:
            self.kbview.press(key_id, turbo=True)
            self._mon_dirty = True
        self._mon_animate()

    def _mon_animate(self):
        if not self._mon_anim:
            self._mon_anim = True
            self.root.after(33, self._mon_frame)

    def _mon_frame(self):
        busy = self.kbview.tick(self.stats.down)
        if self._mon_dirty:
            self._mon_dirty = False
            self._monitor_refresh()
        self._mon_anim = False
        if busy:
            self._mon_animate()

    def _monitor_refresh(self):
        s = self.stats
        self.mon_tiles["total"].config(text=f"{s.total:,}")
        self.mon_tiles["kps"].config(text=str(s.kps()))
        self.mon_tiles["peak"].config(text=str(s.peak))
        self.mon_tiles["turbo"].config(text=f"{s.turbo:,}")
        self.kbview.set_heat(dict(s.counts))
        for w in self.mon_recent.winfo_children():
            w.destroy()
        if not s.recent:
            tk.Label(self.mon_recent, text="Press any key…", font=F_BODY, bg=CARD, fg=FAINT).pack(anchor="w")
        row = None
        for i, (name, source) in enumerate(s.recent):
            if i % 12 == 0:
                row = tk.Frame(self.mon_recent, bg=CARD)
                row.pack(anchor="w", pady=(0, 6))
            tk.Label(row, text=name, font=F_SMALL, padx=8, pady=3, bg=CARD_HI,
                     fg=WARN if source == "injected" else FG).pack(side="left", padx=(0, 5))
        for w in self.mon_top.winfo_children():
            w.destroy()
        top = s.top(6)
        best = top[0][1] if top else 1
        for r, (n, c) in enumerate(top):
            tk.Label(self.mon_top, text=n, font=F_BODY, bg=CARD, fg=FG, anchor="w", width=8).grid(row=r, column=0,
                                                                                                sticky="w")
            bar = tk.Frame(self.mon_top, bg=CARD, height=8)
            bar.grid(row=r, column=1, sticky="ew", padx=8)
            tk.Frame(bar, bg=ACCENT, height=8, width=max(4, int(150 * c / best))).pack(side="left")
            tk.Label(self.mon_top, text=f"{c:,}", font=F_BOLD, bg=CARD, fg=FG, anchor="e").grid(row=r, column=2,
                                                                                                sticky="e")
        if not top:
            tk.Label(self.mon_top, text="—", font=F_BODY, bg=CARD, fg=FAINT).grid(row=0, column=0, sticky="w")

    def _mon_tick_stats(self):
        """Keys/second drops back to 0 even when no keys arrive."""
        if self.stats.times:
            self.mon_tiles["kps"].config(text=str(self.stats.kps()))
        self.root.after(250, self._mon_tick_stats)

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

        ro, ri = card(page, "Lighting refresh",
                      "How TurboRGB makes the keyboard start playing a newly saved effect. Firmware versions "
                      "differ: if new lighting only shows after you press Fn + ], pick another method and press Test.")
        ro.pack(fill="x", pady=(14, 0))
        rr = tk.Frame(ri, bg=CARD)
        rr.pack(fill="x", pady=(10, 0))
        self.refresh_var = tk.StringVar(value=gk61.GK61.refresh_method)
        Segmented(rr, [("driver", "Driver mode"), ("driver_reset", "Driver mode + clear"),
                       ("profile", "Profile hop")], self.refresh_var, command=self._refresh_changed).pack(side="left")
        Button(rr, "Test", self._test_refresh, "primary").pack(side="right")

        so, si = card(page, "Shortcuts",
                      "Adds TurboRGB with its icon to the desktop and the Start menu. To pin it, right-click "
                      "the Start menu entry and choose Pin to taskbar.")
        so.pack(fill="x", pady=(14, 0))
        Button(si, "Create shortcuts", self._create_shortcuts).pack(anchor="w", pady=(10, 0))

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

    def _refresh_changed(self):
        gk61.GK61.refresh_method = self.refresh_var.get()
        self.cfg["refresh_method"] = self.refresh_var.get()
        save_config(self.cfg)

    def _test_refresh(self):
        """Save the profile being edited again, using the selected refresh method."""
        self._apply_rgb()
        self.flash(f"Sent {self._profile_name()} with '{self.refresh_var.get()}'. Did the keys change?", MUTED, 8000)

    def _create_shortcuts(self):
        if not IS_WINDOWS:
            self.flash("Shortcuts can only be created on Windows.", WARN)
            return
        if getattr(sys, "frozen", False):
            target, args, workdir = sys.executable, "", os.path.dirname(sys.executable)
        else:
            exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
            target = exe if os.path.exists(exe) else sys.executable
            workdir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            args = "-m turborgb"
        places = [os.path.join(os.path.expanduser("~"), "Desktop"),
                  os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs")]
        script = "$s = New-Object -ComObject WScript.Shell; "
        for folder in places:
            lnk = os.path.join(folder, "TurboRGB.lnk").replace("'", "''")
            script += (f"$l = $s.CreateShortcut('{lnk}'); $l.TargetPath = '{target}'; $l.Arguments = '{args}'; "
                       f"$l.WorkingDirectory = '{workdir}'; $l.IconLocation = '{asset('icon.ico')},0'; "
                       "$l.Description = 'Turbo keys and lighting for the GK61'; $l.Save(); ")
        try:
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], check=True,
                           creationflags=0x08000000, timeout=20)  # CREATE_NO_WINDOW
            self.flash("Shortcuts created on the desktop and in the Start menu.", OK, 8000)
        except Exception as e:
            self.flash(f"Couldn't create shortcuts: {e}", BAD, 8000)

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
                if kind == "key":
                    self._on_key(data)
                elif kind == "captured":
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
                    self.apply_all_btn.set_enabled(True)
                    done(result, err)
                elif kind == "preview_fallback":
                    self.live_var.set("compatible")
                    self.cfg["live_mode"] = "compatible"
                    save_config(self.cfg)
                    self.live_seg._paint()
                    self.flash("Fast preview isn't supported by this keyboard. Switched to Compatible.", WARN, 8000)
                elif kind == "playback_done":
                    self._cancel_countdown()
                    self._set_play_state("idle")
                    if data:
                        self.flash(f"Playback stopped: {data}", BAD, 8000)
                elif kind == "preview_done":
                    if data:
                        self._keyboard_error(data)
                    else:
                        if hasattr(self, "kb_info"):
                            self._set_kb_state(True)
                        self.flash(f"Saved to {self._profile_name()}: {self._prof()['effect']}", OK)
                    if self.dragging:
                        self._live_push()
                elif kind == "error":
                    self.flash(data, BAD, 8000)
        except queue.Empty:
            pass
        self.root.after(30, self._poll)

    def _close(self, waited=0):
        if (self.busy or self.preview.running) and waited < 100:     # don't cut a save in half
            self.flash("Finishing the save, then closing…", WARN)
            self.root.after(100, lambda: self._close(waited + 1))
            return
        self.player.stop()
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
