"""
Turbo keys for Windows.

A low-level keyboard hook (WH_KEYBOARD_LL) swallows the physical key and re-sends it
as hardware scancodes (SendInput + KEYEVENTF_SCANCODE), either while the key is held
or on/off with a tap. Events we inject are tagged and ignored by the hook.
"""

import ctypes
import queue
import sys
import threading

IS_WINDOWS = sys.platform == "win32"


# --------------------------------------------------------------------------
# Win32 plumbing (hook + SendInput)
# --------------------------------------------------------------------------
if IS_WINDOWS:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    WH_KEYBOARD_LL = 13
    WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
    WM_QUIT = 0x0012
    LLKHF_EXTENDED, LLKHF_INJECTED = 0x01, 0x10
    INPUT_KEYBOARD = 1
    KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x1, 0x2, 0x8
    MAGIC = 0x7B0B0  # tags our own injected input

    ULONG_PTR = ctypes.c_size_t
    LRESULT = ctypes.c_ssize_t

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                    ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ULONG_PTR)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
                    ("wParamH", wintypes.WORD)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = LRESULT
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.GetKeyNameTextW.argtypes = [wintypes.LONG, wintypes.LPWSTR, ctypes.c_int]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    def send_key(scan, ext, up):
        flags = KEYEVENTF_SCANCODE | (KEYEVENTF_EXTENDEDKEY if ext else 0) | (KEYEVENTF_KEYUP if up else 0)
        inp = INPUT(type=INPUT_KEYBOARD)
        inp.u.ki = KEYBDINPUT(0, scan, flags, 0, MAGIC)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def key_name(scan, ext, vk):
        buf = ctypes.create_unicode_buffer(64)
        if user32.GetKeyNameTextW((scan << 16) | ((1 if ext else 0) << 24), buf, 64):
            return buf.value
        return f"VK 0x{vk:02X}"

    def is_admin():
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
else:  # lets the file be imported / tested off Windows
    def send_key(scan, ext, up):
        pass

    def key_name(scan, ext, vk):
        return f"VK 0x{vk:02X}"

    def is_admin():
        return False


# --------------------------------------------------------------------------
# Turbo engine
# --------------------------------------------------------------------------
class TurboKey:
    """Fires press/release pairs in its own thread while active."""

    def __init__(self, scan, ext, rate):
        self.scan, self.ext = scan, ext
        self.rate = max(1, min(40, rate))
        self._stop = threading.Event()
        self._thread = None

    @property
    def active(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.active:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        period = 1.0 / self.rate
        down_time = min(0.04, period / 2)  # long enough for games to see a frame
        while not self._stop.is_set():
            send_key(self.scan, self.ext, False)
            if self._stop.wait(down_time):
                send_key(self.scan, self.ext, True)
                break
            send_key(self.scan, self.ext, True)
            self._stop.wait(period - down_time)


class TurboEngine:
    """Owns the keyboard hook thread. Decides per event: pass, swallow, or turbo."""

    def __init__(self, events: queue.Queue):
        self.events = events            # messages for the GUI
        self.enabled = True
        self.toggle_vk = 0x91
        self.bindings = {}              # vk -> dict(scan, ext, rate, mode)
        self.runners = {}               # vk -> TurboKey
        self.held = set()
        self.capture = False
        self.monitor = False            # send every key event to the GUI (kept in memory only)
        self._lock = threading.Lock()
        self._thread_id = None
        self._hook = None
        self._proc = None

    # ---- public API (GUI thread) ----
    def set_bindings(self, keys):
        with self._lock:
            self._stop_all()
            self.bindings = {k["vk"]: dict(k) for k in keys}

    def set_enabled(self, value):
        with self._lock:
            self.enabled = value
            if not value:
                self._stop_all()
        self.events.put(("enabled", value))

    def start(self):
        if not IS_WINDOWS:
            return
        threading.Thread(target=self._hook_thread, daemon=True).start()

    def shutdown(self):
        with self._lock:
            self._stop_all()
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)

    # ---- core decision (also unit-testable) ----
    def handle(self, vk, scan, ext, down, injected, ours=False):
        """Return True to swallow the event. `ours` marks presses sent by our own turbo."""
        if self.monitor:
            source = "turbo" if ours else "injected" if injected else "key"
            self.events.put(("key", (vk, scan, ext, down, source)))
        if injected:
            return False
        if self.capture and down:
            self.capture = False
            self.events.put(("captured", {"vk": vk, "scan": scan, "ext": ext,
                                          "name": key_name(scan, ext, vk)}))
            return True
        if self.capture:
            return True
        if vk == self.toggle_vk and down and vk not in self.held:
            self.held.add(vk)
            self.set_enabled(not self.enabled)
            return False
        if vk == self.toggle_vk and not down:
            self.held.discard(vk)
            return False

        with self._lock:
            b = self.bindings.get(vk)
            if not self.enabled or b is None:
                return False
            repeat = down and vk in self.held
            if down:
                self.held.add(vk)
            else:
                self.held.discard(vk)

            if b["mode"] == "hold":
                if down and not repeat:
                    self._runner(vk, b).start()
                elif not down:
                    r = self.runners.pop(vk, None)
                    if r:
                        r.stop()
            else:  # toggle
                if down and not repeat:
                    r = self.runners.get(vk)
                    if r and r.active:
                        r.stop()
                        self.runners.pop(vk, None)
                        self.events.put(("toggle_key", (vk, False)))
                    else:
                        self._runner(vk, b).start()
                        self.events.put(("toggle_key", (vk, True)))
            return True

    # ---- internals ----
    def _runner(self, vk, b):
        r = TurboKey(b["scan"], b["ext"], b["rate"])
        self.runners[vk] = r
        return r

    def _stop_all(self):
        for r in self.runners.values():
            r.stop()
        self.runners.clear()
        self.held.clear()

    def _hook_thread(self):
        self._thread_id = kernel32.GetCurrentThreadId()

        def proc(n_code, w_param, l_param):
            if n_code == 0:
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                injected = bool(kb.flags & LLKHF_INJECTED)
                ours = injected and kb.dwExtraInfo == MAGIC
                try:
                    if self.handle(kb.vkCode, kb.scanCode, bool(kb.flags & LLKHF_EXTENDED), down, injected, ours):
                        return 1
                except Exception as e:  # never break the user's keyboard
                    self.events.put(("error", repr(e)))
            return user32.CallNextHookEx(None, n_code, w_param, l_param)

        self._proc = HOOKPROC(proc)  # keep a reference
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
        if not self._hook:
            self.events.put(("error", "Could not install the keyboard hook."))
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        user32.UnhookWindowsHookEx(self._hook)
