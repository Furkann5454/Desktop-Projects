"""Global hotkeys on Windows: RegisterHotKey + its own message loop (plain ctypes)."""

import ctypes
import threading
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.PeekMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT
]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_NOREPEAT = 0x4000
MODIFIERS = {"alt": 0x1, "ctrl": 0x2, "control": 0x2, "shift": 0x4, "win": 0x8}
KEYS = {
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "pageup": 0x21, "pagedown": 0x22, "home": 0x24, "end": 0x23,
    "space": 0x20, "plus": 0xBB, "minus": 0xBD, "enter": 0x0D,
}
KEYS.update({"f%d" % n: 0x6F + n for n in range(1, 13)})
SYMBOLS = {"up": "↑", "down": "↓", "left": "←", "right": "→"}


def parse(combo):
    """'ctrl+alt+up' -> (modifiers, virtual_key), or None if invalid."""
    mods, key = 0, None
    for part in combo.lower().replace(" ", "").split("+"):
        if part in MODIFIERS:
            mods |= MODIFIERS[part]
        elif part in KEYS:
            key = KEYS[part]
        elif len(part) == 1 and part.isascii() and part.isalnum():
            key = ord(part.upper())
        else:
            return None
    return (mods, key) if key else None


def pretty(combo):
    """'ctrl+alt+up' -> 'Ctrl+Alt+↑'"""
    return "+".join(SYMBOLS.get(p, p.capitalize()) for p in combo.lower().replace(" ", "").split("+"))


class Hotkeys(threading.Thread):
    def __init__(self, bindings, callback):
        """bindings: {name: 'ctrl+alt+up'}; callback(name) is called from the hotkey thread."""
        super().__init__(name="hotkeys", daemon=True)
        self._bindings = bindings
        self._callback = callback
        self._thread_id = None
        self.ready = threading.Event()
        self.failed = []      # combinations that could not be registered (used by another program / invalid)

    def run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)   # create the message queue
        ids = {}
        for number, (name, combo) in enumerate(self._bindings.items(), start=1):
            if not combo:
                continue
            parsed = parse(combo) if isinstance(combo, str) else None
            if parsed and user32.RegisterHotKey(None, number, parsed[0] | MOD_NOREPEAT, parsed[1]):
                ids[number] = name
            else:
                self.failed.append(str(combo))
        self.ready.set()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam in ids:
                self._callback(ids[msg.wParam])
        for number in ids:
            user32.UnregisterHotKey(None, number)

    def stop(self):
        if self.ready.wait(2):
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self.join(1)
