"""Interface: a desktop version of the monitor's OSD menu + the hotkey notification (toast).

Layout: on the left the pages in the order of the monitor's menu (Gaming, Picture, Display, ...), on the
right the selected page's settings, one per row inside a card. Only settings known to work on the
monitor are drawn as controls.

Look: Tk's canvas does no anti-aliasing, so round shapes (slider, buttons, cards, icons) are drawn
4 times larger with Pillow, scaled down and cached.
"""

import ctypes
import sys
import tkinter as tk
from ctypes import wintypes
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageFilter, ImageTk

import i18n
from i18n import t

# ---- palette -----------------------------------------------------------------
CHROME = "#0F1013"        # title bar + sidebar
BG = "#17181C"            # content area
SURFACE = "#1F2126"       # settings card
SURFACE_HI = "#2A2D33"    # button on a card
HOVER = "#353940"
LINE = "#2B2E34"          # divider inside a card
NAV_ACTIVE = "#1F2126"
NAV_HOVER = "#191A1E"
TEXT = "#F2F2EF"
CHIP_TEXT = "#CDCFD3"
MUTED = "#999DA5"
FAINT = "#62666E"
TRACK = "#34373E"
AMBER = "#FFA53B"
AMBER_HOT = "#FF7A2E"
AMBER_DEEP = "#3B2A15"
ON_AMBER = "#1C1207"
GREEN = "#3FD38A"
RED = "#F0555A"
ERR_BG = "#2C1719"
ERR_TEXT = "#FFB8B8"
INFO_BG = "#2A2114"
INFO_TEXT = "#FFC780"
MISSING_BG = "#1B1C20"
CLOSE_HOVER = "#C42B1C"

# slider fill: (left colour, right colour) — gradient along the track
SLIDER_COLORS = {
    "brightness": (AMBER_HOT, "#FFBE55"),
    "contrast": ("#7E838C", "#EDEDE9"),
    "neutral": ("#7E838C", "#EDEDE9"),
    "red": ("#B5323A", "#FF6E6E"),
    "green": ("#1E9A5A", "#5FE49D"),
    "blue": ("#2E6BDB", "#82B6FF"),
}

# page key -> icon
PAGE_ICONS = {
    "quick": "bolt", "gaming": "gamepad", "picture": "image", "display": "display",
    "game_assist": "crosshair", "system": "sliders", "language": "globe", "reset": "reset",
}

SS = 4          # supersampling factor (anti-aliasing)

AUDIO_KEYS = {"volume", "mute"}


def spaced(text):
    """Letter spacing for small capital labels (Tk has no letter-spacing)."""
    return " ".join(text)


_KEEP_UPPER = {"OSD", "HDR", "DDC/CI", "RGB", "VRR", "LED", "AI", "OFF", "ON"}


def nice_label(text, english=False):
    """'INPUT SOURCE' -> 'Input source'; with english=False the Turkish rules for dotted and dotless i
    are used ('GİRİŞ KAYNAĞI' -> 'Giriş kaynağı'). Abbreviations are kept."""
    words = []
    for index, word in enumerate(text.split(" ")):
        if word in _KEEP_UPPER:
            words.append(word)
            continue
        low = word.lower() if english else word.replace("I", "ı").replace("İ", "i").lower()
        if index == 0 and low:
            head = low[0]
            head = head.upper() if english else {"i": "İ", "ı": "I"}.get(head, head.upper())
            low = head + low[1:]
        words.append(low)
    return " ".join(words)


def make_fonts(root):
    have = set(tkfont.families(root))
    if sys.platform != "win32":
        return _linux_fonts(have)

    def pick(*names):
        return next((n for n in names if n in have), "Segoe UI")

    display = pick("Segoe UI Variable Display Semib", "Segoe UI Semibold")
    text = pick("Segoe UI Variable Text", "Segoe UI")
    text_bold = pick("Segoe UI Variable Text Semibold", "Segoe UI Semibold")
    small = pick("Segoe UI Variable Small", "Segoe UI")
    small_bold = pick("Segoe UI Variable Small Semibol", "Segoe UI Semibold")
    digits = pick("Bahnschrift SemiBold", "Segoe UI Semibold")
    return {
        "title": (display, 12),
        "h1": (display, 21),
        "caps": (small_bold, 8),
        "label": (text, 10),
        "menu": (text_bold, 10),
        "readout": (digits, 22),
        "value": (digits, 14),
        "chip": (text, 9),
        "foot": (small, 8),
        "glyph": (text, 11),
    }


def _linux_fonts(have):
    """Same scale with Ubuntu's fonts. Tk has no semibold: the 'Medium' family if there is one, else bold."""
    base = next((n for n in ("Ubuntu Sans", "Ubuntu", "Cantarell", "Noto Sans", "DejaVu Sans") if n in have),
                "TkDefaultFont")
    medium = next((n for n in ("Ubuntu Sans Medium", "Ubuntu Medium", "Cantarell Medium") if n in have), None)

    def semi(size):
        return (medium, size) if medium else (base, size, "bold")

    return {
        "title": semi(12),
        "h1": semi(20),
        "caps": semi(8),
        "label": (base, 10),
        "menu": semi(10),
        "readout": semi(21),
        "value": semi(14),
        "chip": (base, 9),
        "foot": (base, 8),
        "glyph": (base, 11),
    }


_font_cache = {}


def _font(spec):
    if spec not in _font_cache:
        _font_cache[spec] = tkfont.Font(font=spec)
    return _font_cache[spec]


# ---- drawing with Pillow ----------------------------------------------------------
def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _hgrad(width, height, left, right):
    """Yatay degrade (RGB)."""
    a, b = _rgb(left), _rgb(right)
    strip = Image.new("RGB", (max(1, width), 1))
    span = max(1, width - 1)
    strip.putdata([tuple(round(a[c] + (b[c] - a[c]) * x / span) for c in range(3)) for x in range(width)])
    return strip.resize((max(1, width), max(1, height)))


_image_cache = {}


def _cached(key, build):
    image = _image_cache.get(key)
    if image is None:
        image = _image_cache[key] = ImageTk.PhotoImage(build())
    return image


def pill(width, height, radius, fill, bg, outline=None, line=1.0, gradient=None):
    """Anti-aliased rounded rectangle (PhotoImage, cached)."""
    width, height = max(1, int(width)), max(1, int(height))

    def build():
        big = Image.new("RGB", (width * SS, height * SS), _rgb(bg))
        box = [0, 0, width * SS - 1, height * SS - 1]
        r = min(radius, height / 2, width / 2) * SS
        if gradient:
            mask = Image.new("L", big.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle(box, radius=r, fill=255)
            big.paste(_hgrad(big.width, big.height, *gradient), mask=mask)
        else:
            ImageDraw.Draw(big).rounded_rectangle(box, radius=r, fill=_rgb(fill))
        if outline:
            inset = line * SS / 2
            ImageDraw.Draw(big).rounded_rectangle(
                [inset, inset, box[2] - inset, box[3] - inset], radius=max(0, r - inset),
                outline=_rgb(outline), width=max(1, round(line * SS)))
        return big.resize((width, height), Image.LANCZOS)

    return _cached(("pill", width, height, radius, fill, bg, outline, line, gradient), build)


def cap(width, radius, fill, bg, top):
    """The round top or bottom edge of a card (for fixed-width cards)."""
    width, radius = int(width), max(2, int(radius))

    def build():
        big = Image.new("RGB", (width * SS, radius * 2 * SS + SS), _rgb(bg))
        ImageDraw.Draw(big).rounded_rectangle([0, 0, width * SS - 1, big.height - 1], radius=radius * SS,
                                              fill=_rgb(fill))
        part = big.crop((0, 0, big.width, radius * SS)) if top else \
            big.crop((0, big.height - radius * SS, big.width, big.height))
        return part.resize((width, radius), Image.LANCZOS)

    return _cached(("cap", width, radius, fill, bg, top), build)


def corner(radius, outer, inner):
    """The round top-left corner of the content area."""
    radius = max(2, int(radius))

    def build():
        big = Image.new("RGB", (radius * SS, radius * SS), _rgb(outer))
        ImageDraw.Draw(big).ellipse([0, 0, radius * 2 * SS, radius * 2 * SS], fill=_rgb(inner))
        return big.resize((radius, radius), Image.LANCZOS)

    return _cached(("corner", radius, outer, inner), build)


def _draw_icon(draw, name, n, w, color):
    """n: canvas side (supersampled), w: stroke width. The icons are designed on a 24 grid."""
    u = n / 24.0

    def p(*xy):
        return [v * u for v in xy]

    def line(*xy):
        draw.line(p(*xy), fill=color, width=w, joint="curve")
        for x, y in ((xy[0], xy[1]), (xy[-2], xy[-1])):          # round caps
            r = w / 2
            draw.ellipse([x * u - r, y * u - r, x * u + r, y * u + r], fill=color)

    def rect(x0, y0, x1, y1, radius=3):
        draw.rounded_rectangle(p(x0, y0, x1, y1), radius=radius * u, outline=color, width=w)

    def circle(cx, cy, r, filled=False):
        box = p(cx - r, cy - r, cx + r, cy + r)
        if filled:
            draw.ellipse(box, fill=color)
        else:
            draw.ellipse(box, outline=color, width=w)

    if name == "bolt":
        draw.polygon(p(13.5, 2.5, 4.5, 13.5, 11, 13.5, 10, 21.5, 19.5, 10, 13, 10), fill=color)
    elif name == "gamepad":
        rect(2.5, 6.5, 21.5, 17.5, 5.5)
        line(7, 10, 7, 14)
        line(5, 12, 9, 12)
        circle(15.5, 10.8, 1.25, True)
        circle(18, 13.2, 1.25, True)
    elif name == "image":
        rect(3, 4.5, 21, 19.5, 3)
        line(3.5, 17, 9, 11.5, 13, 15.5, 15.5, 13, 20.5, 18)
        circle(16, 8.8, 1.6, True)
    elif name == "display":
        rect(2.5, 4, 21.5, 16, 2.5)
        line(12, 16, 12, 20)
        line(8, 20.5, 16, 20.5)
    elif name == "crosshair":
        circle(12, 12, 7.5)
        line(12, 2, 12, 7)
        line(12, 17, 12, 22)
        line(2, 12, 7, 12)
        line(17, 12, 22, 12)
        circle(12, 12, 1.4, True)
    elif name == "sliders":
        line(4, 7, 20, 7)
        line(4, 12, 20, 12)
        line(4, 17, 20, 17)
        for cx, cy in ((15, 7), (8, 12), (13, 17)):
            circle(cx, cy, 2.6, True)
    elif name == "globe":
        circle(12, 12, 9)
        draw.ellipse(p(8, 3, 16, 21), outline=color, width=w)
        line(3.5, 12, 20.5, 12)
    elif name == "reset":
        draw.arc(p(4, 4, 20, 20), start=200, end=500, fill=color, width=w)
        draw.polygon(p(2.2, 6.2, 8.8, 6.6, 5.6, 12.2), fill=color)
    elif name == "sun":
        circle(12, 12, 4.2, True)
        for dx, dy in ((0, -1), (0.7, -0.7), (1, 0), (0.7, 0.7), (0, 1), (-0.7, 0.7), (-1, 0), (-0.7, -0.7)):
            line(12 + dx * 7.5, 12 + dy * 7.5, 12 + dx * 9.8, 12 + dy * 9.8)
    elif name == "layers":
        draw.polygon(p(12, 3, 22, 8.5, 12, 14, 2, 8.5), outline=color, width=w)
        line(2.5, 13, 12, 18.5, 21.5, 13)
    elif name == "alert":
        circle(12, 12, 9)
        line(12, 7.5, 12, 12.8)
        circle(12, 16.3, 1.3, True)
    elif name == "close":
        line(6, 6, 18, 18)
        line(18, 6, 6, 18)
    elif name == "minimize":
        line(6, 12, 18, 12)
    elif name == "chev_left":
        line(14.5, 6, 8.5, 12, 14.5, 18)
    elif name == "chev_right":
        line(9.5, 6, 15.5, 12, 9.5, 18)
    elif name == "refresh":
        draw.arc(p(5, 5, 19, 19), start=-40, end=260, fill=color, width=w)
        draw.polygon(p(20.5, 3.5, 20.5, 10, 14.2, 8.2), fill=color)


def icon(name, size, color, bg, stroke=1.7):
    """Square icon of size pixels; stroke: stroke width on the 24 grid."""
    size = max(8, int(size))

    def build():
        n = size * SS
        big = Image.new("RGB", (n, n), _rgb(bg))
        _draw_icon(ImageDraw.Draw(big), name, n, max(1, round(stroke * n / 24)), _rgb(color))
        return big.resize((size, size), Image.LANCZOS)

    return _cached(("icon", name, size, color, bg, stroke), build)


_glyph = icon      # because Panel's "icon" parameter shadows this name




# ---- Win32 helpers -------------------------------------------------------------
if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    _user32.GetAncestor.restype = wintypes.HWND
    _user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    _user32.MonitorFromPoint.restype = wintypes.HMONITOR
    _user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    _user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    _user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsIconic.restype = wintypes.BOOL
    _user32.LoadImageW.argtypes = [
        wintypes.HANDLE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT
    ]
    _user32.LoadImageW.restype = wintypes.HANDLE
    _user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


    class _MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]


    _user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
    _user32.GetMonitorInfoW.restype = wintypes.BOOL


    def _hwnd(window):
        window.update_idletasks()
        return _user32.GetAncestor(window.winfo_id(), 2)   # GA_ROOT


    def _round_corners(window, border=0x00383430):
        """Windows 11: round corners + thin border. Silently skipped on older versions."""
        try:
            dwm = ctypes.WinDLL("dwmapi")
            hwnd = _hwnd(window)
            corner_pref = ctypes.c_int(2)            # DWMWCP_ROUND
            dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(corner_pref), 4)
            color = ctypes.c_int(border)             # COLORREF 0x00BBGGRR
            dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 34, ctypes.byref(color), 4)
        except OSError:
            pass


    def _no_activate(window):
        """Do not steal focus when the window is shown (for the toast)."""
        hwnd = _hwnd(window)
        style = _user32.GetWindowLongPtrW(hwnd, -20)                      # GWL_EXSTYLE
        _user32.SetWindowLongPtrW(hwnd, -20, style | 0x08000000 | 0x80)   # NOACTIVATE | TOOLWINDOW


    def _app_window(window):
        """Show the borderless window on the taskbar too (so it can be minimised)."""
        hwnd = _hwnd(window)
        style = _user32.GetWindowLongPtrW(hwnd, -20)                          # GWL_EXSTYLE
        _user32.SetWindowLongPtrW(hwnd, -20, (style & ~0x80) | 0x00040000)    # -TOOLWINDOW +APPWINDOW


    def _set_icon(window, path):
        """Icon of the taskbar button (from the .ico file)."""
        hwnd = _hwnd(window)
        for which, size in ((0, 16), (1, 32)):                               # ICON_SMALL, ICON_BIG
            handle = _user32.LoadImageW(None, path, 1, size, size, 0x10)     # IMAGE_ICON, LR_LOADFROMFILE
            if handle:
                _user32.SendMessageW(hwnd, 0x80, which, handle)              # WM_SETICON


    def work_area(x, y):
        """(left, top, right, bottom): work area (without the taskbar) of the screen containing point (x, y)."""
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        monitor = _user32.MonitorFromPoint(wintypes.POINT(x, y), 2)       # MONITOR_DEFAULTTONEAREST
        _user32.GetMonitorInfoW(monitor, ctypes.byref(info))
        r = info.rcWork
        return r.left, r.top, r.right, r.bottom

    def _is_minimized(window):
        return bool(_user32.IsIconic(_hwnd(window)))

    def _minimize(window):
        _user32.ShowWindow(_hwnd(window), 6)       # SW_MINIMIZE

    def _restore(window):
        _user32.ShowWindow(_hwnd(window), 9)       # SW_RESTORE

else:
    # ---- Linux (X11 / XWayland) counterparts -------------------------------------------------
    # The window manager cannot minimise a borderless (overrideredirect) window; minimise = hide
    # (the tray or the app icon opens it again). Round corners / taskbar style are Windows-only.
    def _round_corners(window, border=0):
        pass

    def _no_activate(window):
        pass

    def _app_window(window):
        pass

    def _set_icon(window, path):
        """Window icon (from the .ico / .png file, through Pillow)."""
        try:
            image = ImageTk.PhotoImage(Image.open(path).convert("RGBA").resize((64, 64)))
        except OSError:
            return
        window._icon_photo = image                 # keep it from the garbage collector
        window.iconphoto(False, image)

    def _is_minimized(window):
        return False

    def _minimize(window):
        window.withdraw()

    def _restore(window):
        window.deiconify()

    def work_area(x, y):
        """(left, top, right, bottom): the screen containing point (x, y) (from Mutter on GNOME; else the whole screen)."""
        root = tk._default_root
        whole = (0, 0, root.winfo_screenwidth(), root.winfo_screenheight()) if root else (0, 0, 1920, 1080)
        try:
            import mutter
            current = mutter.state()
        except Exception:
            current = None
        if not current or not current.logical:
            return whole
        rects = []
        for lm in current.logical:
            width, height = current.logical_size(lm)
            rects.append((lm.x, lm.y, lm.x + width, lm.y + height, lm.primary))
        # (0, 0) is always the primary screen's corner on Windows; here it also means the primary screen.
        inside = [r for r in rects if r[4]] if (x, y) == (0, 0) else \
            [r for r in rects if r[0] <= x < r[2] and r[1] <= y < r[3]]
        left, top, right, bottom, _ = (inside or [r for r in rects if r[4]] or rects)[0]
        return left, top + round(32 * root.winfo_fpixels("1i") / 96.0 if root else 32), right, bottom   # top bar


# ---- widgets -------------------------------------------------------------------
class Slider(tk.Canvas):
    """Horizontal slider: round track, gradient fill, round handle with a shadow.
    Drag, mouse wheel, arrow keys."""

    def __init__(self, master, scale, width, color, minimum=0, maximum=100, command=None, bg=BG):
        self._s = scale
        self._sw = int(width)
        self._sh = round(30 * scale)
        super().__init__(master, width=self._sw, height=self._sh, bg=bg, bd=0, highlightthickness=0,
                         takefocus=1 if command else 0)
        self._bg = bg
        self._colors = color if isinstance(color, tuple) else (color, color)
        self._minimum, self._maximum = minimum, maximum
        self._command = command
        self._value = minimum
        self._enabled = True
        self._hover = self._focused = False
        self._photo = None
        self.dragging = False
        self._pad = round(12 * scale)
        if command:
            wheel = max(1, (maximum - minimum) // 50)
            self.bind("<Button-1>", self._press)
            self.bind("<B1-Motion>", self._drag)
            self.bind("<ButtonRelease-1>", self._release)
            self.bind("<MouseWheel>", lambda e: self._user_set(self._value + (wheel if e.delta > 0 else -wheel)))
            if sys.platform != "win32":            # X11: wheel = buttons 4 / 5
                self.bind("<Button-4>", lambda e: self._user_set(self._value + wheel))
                self.bind("<Button-5>", lambda e: self._user_set(self._value - wheel))
            for key, delta in (("<Left>", -1), ("<Down>", -1), ("<Right>", 1), ("<Up>", 1),
                               ("<Prior>", 10), ("<Next>", -10)):
                self.bind(key, lambda e, d=delta: self._user_set(self._value + d))
            self.bind("<Enter>", lambda e: self._flag("_hover", True))
            self.bind("<Leave>", lambda e: self._flag("_hover", False))
            self.bind("<FocusIn>", lambda e: self._flag("_focused", True))
            self.bind("<FocusOut>", lambda e: self._flag("_focused", False))
            self.configure(cursor="hand2")
        self._draw()

    def set(self, value):
        value = max(self._minimum, min(self._maximum, int(value)))
        if value != self._value:
            self._value = value
            self._draw()

    def enable(self, enabled):
        if enabled != self._enabled:
            self._enabled = enabled
            self.configure(cursor="hand2" if enabled and self._command else "")
            self._draw()

    def _flag(self, name, value):
        setattr(self, name, value)
        self._draw()

    def _press(self, event):
        if self._enabled:
            self.focus_set()
            self.dragging = True
            self._drag(event)
            self._draw()

    def _release(self, event):
        self.dragging = False
        self._draw()

    def _drag(self, event):
        if self.dragging:
            span = self._sw - 2 * self._pad
            fraction = min(1.0, max(0.0, (event.x - self._pad) / span))
            self._user_set(self._minimum + round(fraction * (self._maximum - self._minimum)))

    def _user_set(self, value):
        value = max(self._minimum, min(self._maximum, value))
        if self._enabled and value != self._value:
            self._value = value
            self._draw()
            self._command(value)

    def _draw(self):
        s, k = self._s, 3                                   # 3x sampling: stays fast while dragging
        width, height = self._sw, self._sh
        big = Image.new("RGBA", (width * k, height * k), _rgb(self._bg) + (255,))
        draw = ImageDraw.Draw(big)
        pad, mid = self._pad, height / 2
        span = max(1, self._maximum - self._minimum)
        x = pad + (width - 2 * pad) * (self._value - self._minimum) / span
        thick = max(3.0, 6 * s)
        top, bottom = (mid - thick / 2) * k, (mid + thick / 2) * k
        draw.rounded_rectangle([pad * k, top, (width - pad) * k, bottom], radius=thick / 2 * k,
                               fill=_rgb(TRACK))
        if x - pad > 0.5:
            mask = Image.new("L", big.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle([pad * k, top, max(pad * k + thick * k, x * k), bottom],
                                                   radius=thick / 2 * k, fill=255)
            fill = _hgrad(big.width, big.height, *self._colors) if self._enabled else \
                Image.new("RGB", big.size, _rgb(FAINT))
            big.paste(fill, mask=mask)
        if self._enabled:
            active = self._hover or self.dragging
            radius = (8.5 if active else 7.5) * s
            if self._focused or self.dragging:              # focus ring: half-transparent in the fill colour
                ring = Image.new("RGBA", big.size, (0, 0, 0, 0))
                r2 = radius + 4.5 * s
                ImageDraw.Draw(ring).ellipse([(x - r2) * k, (mid - r2) * k, (x + r2) * k, (mid + r2) * k],
                                             fill=_rgb(self._colors[1]) + (70,))
                big = Image.alpha_composite(big, ring)
            shadow = Image.new("RGBA", big.size, (0, 0, 0, 0))
            off = 1.2 * s
            ImageDraw.Draw(shadow).ellipse(
                [(x - radius) * k, (mid - radius + off) * k, (x + radius) * k, (mid + radius + off) * k],
                fill=(0, 0, 0, 150))
            big = Image.alpha_composite(big, shadow.filter(ImageFilter.GaussianBlur(2.2 * s * k)))
            ImageDraw.Draw(big).ellipse([(x - radius) * k, (mid - radius) * k, (x + radius) * k,
                                         (mid + radius) * k], fill=_rgb(TEXT))
        self._photo = ImageTk.PhotoImage(big.convert("RGB").resize((width, height), Image.LANCZOS))
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self._photo)


class Chip(tk.Label):
    """Round choice button. The active one fills with an amber gradient; one waiting for confirmation has an amber outline."""

    def __init__(self, master, text, font, scale, command, padx=14, pady=7, bg=SURFACE):
        super().__init__(master, bd=0, padx=0, pady=0, compound="center", bg=bg, takefocus=1,
                         highlightthickness=0, font=font)
        self.text = text
        self.active = False
        self.armed = False
        self.enabled = True
        self.unavailable = False       # clickable but not usable right now (e.g. a limit of the connection): dimmed
        self._hover = False
        self._focused = False
        self._painted = None
        self._command = command
        self._bg = bg
        self._fontspec = font
        self._padx = round(padx * scale)
        self._height = _font(font).metrics("linespace") + 2 * round(pady * scale)
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", lambda e: self._set("_hover", True))
        self.bind("<Leave>", lambda e: self._set("_hover", False))
        self.bind("<FocusIn>", lambda e: self._set("_focused", True))
        self.bind("<FocusOut>", lambda e: self._set("_focused", False))
        self.bind("<Return>", self._click)
        self.bind("<space>", self._click)
        self.paint()

    def _click(self, event):
        if self.enabled:
            self._command()

    def _set(self, name, value):
        setattr(self, name, value)
        self.paint()

    def paint(self):
        state = (self.enabled, self.armed, self.active, self._hover, self._focused, self.text, self.unavailable)
        if state == self._painted:
            return
        self._painted = state
        text, outline, gradient = self.text, None, None
        if not self.enabled:
            fill, fg = SURFACE_HI, FAINT
        elif self.unavailable and not self.active:
            fill, fg = (SURFACE_HI if self._hover else SURFACE), (MUTED if self._hover else FAINT)
            outline = LINE
        elif self.armed:
            fill, fg, outline, text = AMBER_DEEP, AMBER, AMBER, "Onayla"
        elif self.active:
            fill, fg, gradient = AMBER, ON_AMBER, (AMBER_HOT, "#FFB547")
        else:
            fill, fg = (HOVER if self._hover else SURFACE_HI), (TEXT if self._hover else CHIP_TEXT)
        if self._focused and self.enabled and not self.armed:
            outline = AMBER if not self.active else "#FFD9A8"
        width = _font(self._fontspec).measure(text) + 2 * self._padx
        image = pill(width, self._height, self._height / 2, fill, self._bg, outline, 1.5, gradient)
        cursor = "hand2" if self.enabled else ""
        self.configure(image=image, text=text, fg=fg, cursor=cursor)


# ---- screen layout pictures (PC screen only / Duplicate / Extend / Second screen only) ----------
def _gnome_wallpapers():
    """Paths of GNOME's background picture (picture-uri-dark first in a dark theme). .xml slideshows are skipped."""
    try:
        from gi.repository import Gio
        source = Gio.SettingsSchemaSource.get_default()
        if source is None or source.lookup("org.gnome.desktop.background", True) is None:
            return []
        background = Gio.Settings.new("org.gnome.desktop.background")
        keys = ["picture-uri", "picture-uri-dark"]
        if source.lookup("org.gnome.desktop.interface", True) is not None:
            if Gio.Settings.new("org.gnome.desktop.interface").get_string("color-scheme") == "prefer-dark":
                keys.reverse()
        paths = []
        for key in keys:
            if key not in background.list_keys():
                continue
            uri = background.get_string(key)
            path = Gio.File.new_for_uri(uri).get_path() if "://" in uri else uri
            if path and not path.lower().endswith(".xml"):
                paths.append(path)
        return paths
    except Exception:
        return []


def _wallpaper():
    """The desktop's current background picture (PIL, RGB) or None. Windows' own copy is tried first."""
    import os
    if sys.platform == "win32":
        import winreg
        paths = [os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Themes\TranscodedWallpaper")]
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
                paths.append(winreg.QueryValueEx(key, "WallPaper")[0])
        except OSError:
            pass
    else:
        paths = _gnome_wallpapers()
    for path in paths:
        try:
            if path and os.path.isfile(path):
                stamp = os.path.getmtime(path)
                cached = _image_cache.get(("wall", path))
                if cached and cached[0] == stamp:
                    return cached[1]
                with Image.open(path) as image:
                    image = image.convert("RGB")
                    image.thumbnail((640, 640))
                _image_cache[("wall", path)] = (stamp, image)
                return image
        except OSError:
            continue
    return None


def _cover(image, width, height):
    """Crops and scales the picture to fill the (width, height) box without distorting it."""
    width, height = max(1, int(width)), max(1, int(height))
    if image is None:                                  # no wallpaper: a warm gradient
        return _hgrad(width, height, "#2B3A55", "#B5653A")
    scale = max(width / image.width, height / image.height)
    resized = image.resize((max(width, round(image.width * scale)), max(height, round(image.height * scale))),
                           Image.LANCZOS)
    left, top = (resized.width - width) // 2, (resized.height - height) // 2
    return resized.crop((left, top, left + width, top + height))


def projection_art(kind, width, height):
    """The user's desk: laptop on a stand on the left, monitor on the right (RGBA, transparent background).
    kind: internal (PC screen only) | clone (duplicate) | extend | external (second screen only)."""
    wall = _wallpaper()
    k = SS
    W, H = int(width) * k, int(height) * k
    art = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(art)
    frame, bezel = _rgb("#4A4F58"), max(2, round(0.02 * W))
    riser_color = _rgb("#9AA0AA")                         # silver aluminium stand
    # monitor on the right (16:9) + foot
    mw = round(W * 0.56)
    mh = round(mw * 9 / 16)
    mx, my = W - mw - round(W * 0.03), round(H * 0.06)
    floor = my + mh + round(H * 0.15)                    # desk surface (the line the foot stands on)
    # laptop on the left: screen + keyboard body, on the stand
    lw = round(W * 0.29)
    lh = round(lw * 9 / 16)
    lx = round(W * 0.05)
    # folding laptop stand (front view, slight perspective): keyboard high at the back, low at the front on
    # a tilted tray; below it, Z-shaped arms down to the desk on both sides, open underneath (for airflow).
    hinge = floor - round(H * 0.30)                      # back edge of the keyboard = screen hinge
    depth = round(H * 0.13)                              # visible depth of the keyboard towards the front
    front = hinge + depth
    spread = round(W * 0.025)                            # perspective: the front edge is wider than the back
    ly = hinge - bezel - lh
    screens = {"monitor": (mx, my, mw, mh), "laptop": (lx, ly, lw, lh)}

    def screen(name, content):
        x, y, w, h = screens[name]
        draw.rounded_rectangle([x - bezel, y - bezel, x + w + bezel, y + h + bezel], radius=bezel * 2, fill=frame)
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=bezel, fill=255)
        art.paste(content, (x, y), mask)

    # foot and keyboard (drawn before the screens)
    neck = max(2, round(W * 0.018))
    draw.rectangle([mx + mw // 2 - neck, my + mh, mx + mw // 2 + neck, my + mh + round(H * 0.12)], fill=frame)
    draw.rounded_rectangle([mx + mw // 2 - round(mw * 0.2), my + mh + round(H * 0.11),
                            mx + mw // 2 + round(mw * 0.2), my + mh + round(H * 0.15)], radius=neck, fill=frame)
    leg = max(2, round(W * 0.012))

    def bar(points):
        draw.line(points, fill=riser_color, width=leg, joint="curve")
        for x, y in (points[0], points[-1]):
            draw.ellipse([x - leg / 2, y - leg / 2, x + leg / 2, y + leg / 2], fill=riser_color)

    # stand arms (the parts behind the keyboard are drawn first)
    for side in (-1, 1):
        xs = lx + lw / 2 + side * lw * 0.40              # where the arm sits under the keyboard
        knee = (xs + side * W * 0.035, floor - H * 0.13)
        foot = (xs + side * W * 0.010, floor - leg / 2)
        bar([(xs, hinge + leg), knee, foot])             # back support: from under the hinge, via the knee, to the desk (Z)
        bar([(xs - side * W * 0.02, front + leg), knee])  # from the front holder arm to the knee
        bar([(foot[0] - W * 0.035, foot[1]), (foot[0] + W * 0.035, foot[1])])   # masadaki ayak
    # keyboard body: back at the hinge, front lower and wider; the key area inside
    body = [(lx - bezel, hinge), (lx + lw + bezel, hinge),
            (lx + lw + bezel + spread, front), (lx - bezel - spread, front)]
    draw.polygon(body, fill=_rgb("#5C626C"))
    inset = bezel * 1.2
    draw.polygon([(lx + inset, hinge + inset * 0.6), (lx + lw - inset, hinge + inset * 0.6),
                  (lx + lw - inset + spread * 0.6, front - depth * 0.35),
                  (lx + inset - spread * 0.6, front - depth * 0.35)], fill=_rgb("#2B2E34"))
    # front holder lip
    draw.rounded_rectangle([lx - bezel - spread, front, lx + lw + bezel + spread, front + leg],
                           radius=leg / 2, fill=riser_color)

    def dark(w, h):
        return Image.new("RGB", (w, h), (9, 10, 12))

    if kind == "extend":                                # one desktop spread from left (laptop) to right (monitor)
        wide = _cover(wall, lw + mw, mh)
        screen("laptop", wide.crop((0, 0, lw, mh)).resize((lw, lh), Image.LANCZOS))
        screen("monitor", wide.crop((lw, 0, lw + mw, mh)))
    elif kind == "clone":                               # the same picture on both screens
        screen("laptop", _cover(wall, lw, lh))
        screen("monitor", _cover(wall, mw, mh))
    elif kind == "internal":                            # PC screen only: monitor off
        screen("laptop", _cover(wall, lw, lh))
        screen("monitor", dark(mw, mh))
    else:                                               # second screen only: laptop off
        screen("laptop", dark(lw, lh))
        screen("monitor", _cover(wall, mw, mh))
    return art.resize((int(width), int(height)), Image.LANCZOS)


class ProjectionCard(tk.Canvas):
    """Screen layout option: a small picture drawn with the wallpaper + its name. Same interface as Chip
    (text, active, armed, enabled, write/read, _command, paint) — the panel treats both the same."""

    def __init__(self, master, text, kind, font, scale, command, width, bg=SURFACE):
        self._s = scale
        self._cw = int(width)
        self._art_h = round(self._cw * 0.6)
        self._ch = self._art_h + 2 * _font(font).metrics("linespace") + round(16 * scale)   # the name fits on 2 lines
        super().__init__(master, width=self._cw, height=self._ch, bg=bg, bd=0, highlightthickness=0,
                         takefocus=1, cursor="hand2")
        self.text = text
        self.kind = kind
        self.active = self.armed = False
        self.enabled = True
        self._hover = self._focused = False
        self._painted = None
        self._command = command
        self._bg = bg
        self._fontspec = font
        self._art = ImageTk.PhotoImage(projection_art(kind, self._cw - round(16 * scale), self._art_h - round(8 * scale)))
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", lambda e: self._set("_hover", True))
        self.bind("<Leave>", lambda e: self._set("_hover", False))
        self.bind("<FocusIn>", lambda e: self._set("_focused", True))
        self.bind("<FocusOut>", lambda e: self._set("_focused", False))
        self.bind("<Return>", self._click)
        self.bind("<space>", self._click)
        self.paint()

    def _click(self, event):
        if self.enabled:
            self._command()

    def _set(self, name, value):
        setattr(self, name, value)
        self.paint()

    def paint(self):
        state = (self.enabled, self.active, self.armed, self._hover, self._focused)
        if state == self._painted:
            return
        self._painted = state
        s = self._s
        if self.armed:                                   # onay bekliyor: kehribar zemin
            fill, outline, fg = AMBER_DEEP, AMBER, AMBER
        elif self.active:
            fill, outline, fg = SURFACE_HI, AMBER, AMBER
        elif self._hover and self.enabled:
            fill, outline, fg = HOVER, (AMBER if self._focused else None), TEXT
        else:
            fill, outline, fg = SURFACE_HI, (AMBER if self._focused else None), CHIP_TEXT if self.enabled else FAINT
        self.delete("all")
        self._images = [pill(self._cw, self._ch, 10 * s, fill, self._bg, outline, 2 if self.active else 1.5)]
        self.create_image(0, 0, anchor="nw", image=self._images[0])
        self.create_image(self._cw / 2, round(10 * s), anchor="n", image=self._art)
        text_top = round(10 * s) + self._art_h
        self.create_text(self._cw / 2, (text_top + self._ch) / 2 - round(3 * s),
                         text="Onayla" if self.armed else self.text, font=self._fontspec,
                         fill=fg, width=self._cw - round(12 * s), justify="center")
        self.configure(cursor="hand2" if self.enabled else "")


class Stepper(tk.Canvas):
    """One-line picker for a setting with many options:  ‹ value ›  (arrows, wheel or left/right keys)."""

    def __init__(self, master, options, font, scale, command, bg=SURFACE):
        """options: (label, value to write, value read back); command(option)"""
        f = _font(font)
        self._s = scale
        self._arrow_w = round(36 * scale)
        text_w = max([f.measure(option[0]) for option in options] + [f.measure("Bilinmiyor")])
        self._cw = text_w + 2 * self._arrow_w + round(12 * scale)
        self._ch = f.metrics("linespace") + 2 * round(7 * scale)
        super().__init__(master, width=self._cw, height=self._ch, bg=bg, bd=0, highlightthickness=0, takefocus=1)
        self._bg = bg
        self._fontspec = font
        self._choices = options
        self._command = command
        self._index = None
        self._enabled = True
        self._text = "–"
        self._zone = None             # which arrow the mouse is over: -1 / 1 / 0 (middle) / None
        self._focused = False
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._set_zone(None))
        self.bind("<MouseWheel>", lambda e: self._step(-1 if e.delta > 0 else 1))
        if sys.platform != "win32":                # X11: wheel = buttons 4 / 5
            self.bind("<Button-4>", lambda e: self._step(-1))
            self.bind("<Button-5>", lambda e: self._step(1))
        self.bind("<FocusIn>", lambda e: self._set_focus(True))
        self.bind("<FocusOut>", lambda e: self._set_focus(False))
        for key, delta in (("<Left>", -1), ("<Up>", -1), ("<Right>", 1), ("<Down>", 1)):
            self.bind(key, lambda e, d=delta: self._step(d))
        self._draw()

    def show(self, current, enabled):
        """current: the value read from the monitor. If it is not in the list, the raw value is shown with a question mark."""
        self._enabled = enabled
        self._index = next((i for i, option in enumerate(self._choices) if option[2] == current), None)
        if not enabled:
            self._text = "–"
        elif self._index is None:
            self._text = "Bilinmiyor"
        else:
            self._text = self._choices[self._index][0]
        self.configure(cursor="hand2" if enabled else "")
        self._draw()

    def _zone_at(self, x):
        if x < self._arrow_w:
            return -1
        if x > self._cw - self._arrow_w:
            return 1
        return 0

    def _motion(self, event):
        self._set_zone(self._zone_at(event.x))

    def _set_zone(self, zone):
        if zone != self._zone:
            self._zone = zone
            self._draw()

    def _set_focus(self, focused):
        self._focused = focused
        self._draw()

    def _click(self, event):
        zone = self._zone_at(event.x)
        self._step(-1 if zone == -1 else 1)

    def _draw(self):
        self.delete("all")
        enabled = self._enabled
        hovered = enabled and self._zone is not None
        outline = AMBER if self._focused and enabled else None
        self._images = [pill(self._cw, self._ch, self._ch / 2, HOVER if hovered else SURFACE_HI, self._bg,
                             outline, 1.5)]
        self.create_image(0, 0, anchor="nw", image=self._images[0])
        size = round(16 * self._s)
        fill = HOVER if hovered else SURFACE_HI
        for zone, name, cx in ((-1, "chev_left", self._arrow_w / 2 + 2 * self._s),
                               (1, "chev_right", self._cw - self._arrow_w / 2 - 2 * self._s)):
            color = FAINT if not enabled else (AMBER if self._zone == zone else CHIP_TEXT)
            image = icon(name, size, color, fill, stroke=2.2)
            self._images.append(image)
            self.create_image(cx, self._ch / 2, image=image)
        self.create_text(self._cw / 2, self._ch / 2, text=self._text, font=self._fontspec,
                         fill=TEXT if enabled else FAINT)

    def _step(self, delta):
        if not self._enabled:
            return
        self.focus_set()
        index = 0 if self._index is None else (self._index + delta) % len(self._choices)
        self._command(self._choices[index])


class _MenuItem(tk.Canvas):
    """Page entry in the sidebar: icon + name + its name in the monitor's menu.
    When selected: round background, an amber marker on the left and an amber icon."""

    def __init__(self, master, key, name, osd, fonts, scale, command, width):
        self._s = scale
        self._cw = int(width)
        self._ch = round(50 * scale)
        super().__init__(master, width=self._cw, height=self._ch, bg=CHROME, bd=0, highlightthickness=0,
                         cursor="hand2", takefocus=1)
        self.active = False
        self._hover = False
        self._focused = False
        self._caption_text = name
        self._osd = osd
        self._fonts = fonts
        self._icon = PAGE_ICONS.get(key, "sliders")
        self._painted = None
        self.bind("<Button-1>", lambda e: command())
        self.bind("<Enter>", lambda e: self._set("_hover", True))
        self.bind("<Leave>", lambda e: self._set("_hover", False))
        self.bind("<FocusIn>", lambda e: self._set("_focused", True))
        self.bind("<FocusOut>", lambda e: self._set("_focused", False))
        self.bind("<Return>", lambda e: command())
        self.bind("<space>", lambda e: command())

    def _set(self, name, value):
        setattr(self, name, value)
        self.paint()

    def paint(self):
        state = (self.active, self._hover, self._focused)
        if state == self._painted:
            return
        self._painted = state
        s = self._s
        self.delete("all")
        fill = NAV_ACTIVE if self.active else (NAV_HOVER if self._hover else CHROME)
        outline = AMBER if self._focused and not self.active else None
        self._images = [pill(self._cw, self._ch, 10 * s, fill, CHROME, outline, 1.2)]
        self.create_image(0, 0, anchor="nw", image=self._images[0])
        if self.active:
            bar_h = round(20 * s)
            bar = pill(round(4 * s), bar_h, 2 * s, AMBER, fill)
            self._images.append(bar)
            self.create_image(round(3 * s), self._ch / 2, anchor="w", image=bar)
        glyph = icon(self._icon, round(20 * s), AMBER if self.active else (CHIP_TEXT if self._hover else MUTED),
                     fill)
        self._images.append(glyph)
        self.create_image(round(17 * s), self._ch / 2, anchor="w", image=glyph)
        x = round(50 * s)
        self.create_text(x, self._ch / 2 - round(8 * s), text=self._caption_text, anchor="w", font=self._fonts["menu"],
                         fill=TEXT if self.active or self._hover else CHIP_TEXT)
        self.create_text(x, self._ch / 2 + round(9 * s), text=self._osd, anchor="w", font=self._fonts["foot"],
                         fill=MUTED if self.active else FAINT)


class _GlyphButton(tk.Label):
    """Minimise / close button in the title bar (Windows 11 sizes)."""

    def __init__(self, master, name, scale, command, hover_bg):
        self._caption_text = name
        self._size = round(16 * scale)
        self._hover_bg = hover_bg
        super().__init__(master, bg=CHROME, bd=0, cursor="hand2", width=round(46 * scale),
                         height=round(40 * scale), highlightthickness=0)
        self._paint(False)
        self.bind("<Button-1>", lambda e: command())
        self.bind("<Enter>", lambda e: self._paint(True))
        self.bind("<Leave>", lambda e: self._paint(False))

    def _paint(self, hover):
        bg = self._hover_bg if hover else CHROME
        self.configure(bg=bg, image=icon(self._caption_text, self._size, TEXT if hover else MUTED, bg, stroke=1.6))


class _StatusPills(tk.Canvas):
    """Status in the title: ● Connected · DDC/CI   [HDR]"""

    def __init__(self, master, fonts, scale):
        self._s = scale
        self._fontspec = fonts["caps"]
        self._ch = round(24 * scale)
        super().__init__(master, width=1, height=self._ch, bg=CHROME, bd=0, highlightthickness=0)
        self._state = None

    def set(self, connected, hdr_on, status=None):
        if (connected, hdr_on, status) == self._state:
            return
        self._state = (connected, hdr_on, status)
        s, f = self._s, _font(self._fontspec)
        self.delete("all")
        self._images = []
        text = status or (t("Connected") if connected else t("Not connected"))
        dot_x, pad = round(12 * s), round(11 * s)
        width = dot_x + round(10 * s) + f.measure(text) + pad
        self._images.append(pill(width, self._ch, self._ch / 2, SURFACE, CHROME))
        self.create_image(0, 0, anchor="nw", image=self._images[-1])
        dot = round(7 * s)
        dim = status == t("Screen off")           # e.g. the laptop screen is off: not an error
        self._images.append(pill(dot, dot, dot / 2, MUTED if dim else (GREEN if connected else RED), SURFACE))
        self.create_image(dot_x, self._ch / 2, image=self._images[-1])
        self.create_text(dot_x + round(10 * s), self._ch / 2, text=text, anchor="w", font=self._fontspec,
                         fill=CHIP_TEXT)
        total = width
        if hdr_on:
            x = width + round(6 * s)
            hdr_w = f.measure("HDR") + 2 * round(10 * s)
            self._images.append(pill(hdr_w, self._ch, self._ch / 2, AMBER_DEEP, CHROME))
            self.create_image(x, 0, anchor="nw", image=self._images[-1])
            self.create_text(x + hdr_w / 2, self._ch / 2, text="HDR", font=self._fontspec, fill=AMBER)
            total = x + hdr_w
        self.configure(width=total)


class _Switcher(tk.Canvas):
    """Screen switcher in the title: [ G27Q20 | Laptop ]. The selected one is filled, the others dimmed."""

    def __init__(self, master, items, current, fonts, scale, command):
        self._s = scale
        self._items = items                  # [(key, label)]
        self._current = current
        self._command = command
        self._hover = None
        self._fontspec = fonts["title"]
        f = _font(self._fontspec)
        self._pad = round(14 * scale)
        self._inner = round(3 * scale)
        self._seg = [f.measure(label) + 2 * self._pad for key, label in items]
        self._ch = round(34 * scale)
        width = sum(self._seg) + 2 * self._inner
        super().__init__(master, width=width, height=self._ch, bg=CHROME, bd=0, highlightthickness=0,
                         cursor="hand2")
        self._cw = width
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", lambda e: self._set_hover(self._at(e.x)))
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self._draw()

    def _at(self, x):
        edge = self._inner
        for (key, label), width in zip(self._items, self._seg):
            edge += width
            if x < edge:
                return key
        return self._items[-1][0]

    def _set_hover(self, key):
        if key != self._hover:
            self._hover = key
            self._draw()

    def _click(self, event):
        key = self._at(event.x)
        if key != self._current:
            self._command(key)

    def _draw(self):
        self.delete("all")
        self._images = [pill(self._cw, self._ch, self._ch / 2, SURFACE, CHROME)]
        self.create_image(0, 0, anchor="nw", image=self._images[0])
        x, h = self._inner, self._ch - 2 * self._inner
        for (key, label), width in zip(self._items, self._seg):
            if key == self._current:
                seg = pill(width, h, h / 2, AMBER, SURFACE, gradient=(AMBER_HOT, "#FFB547"))
            elif key == self._hover:
                seg = pill(width, h, h / 2, SURFACE_HI, SURFACE)
            else:
                seg = None
            if seg:
                self._images.append(seg)
                self.create_image(x, self._inner, anchor="nw", image=seg)
            color = ON_AMBER if key == self._current else (TEXT if key == self._hover else MUTED)
            self.create_text(x + width / 2, self._ch / 2, text=label, font=self._fontspec, fill=color)
            x += width


class Panel(tk.Toplevel):
    """Main window: borderless, dragged by the title bar, can be minimised to the taskbar."""

    def __init__(self, root, cfg, pages, fonts, scale, actions, hint, warning=None, icon=None,
                 monitors=None, current=None, refresh=None, profiles=True, title=None, hdr_control=None,
                 info=None, unavailable_rates=None):
        """pages: controls.pages(cfg)
        actions: set_feature(key, value), set_choice(key, write, read), apply_profile(index), retry(),
                 switch_monitor(anahtar)
        monitors: [(key, label)] — with more than one, a screen switcher appears in the title; current: the selected one
        refresh: controls.refresh_control(...) or None; profiles: whether to show the profile row
        title: the title (if not given, the name from config / the monitor's name)
        """
        self._fixed_title = title
        self._show_profiles = profiles
        self._refresh_control = refresh
        self._unavailable_rates = set(unavailable_rates or ())
        self._hdr_control = hdr_control    # controls.HDR_SWITCH or None
        self._hdr_hint = None
        self._info = info                  # panel info under the display mode row
        super().__init__(root, bg=CHROME)
        # Pages without a working setting are not shown ("Quick" always stays first: the profiles are there).
        pages = [page for index, page in enumerate(pages) if index == 0 or page.controls]
        self.withdraw()
        self.title("MonitorOSD")
        self.overrideredirect(True)
        self._cfg = cfg
        self._fonts = fonts
        self._scale = scale
        self._actions = actions
        self._hint = hint
        self._warning = warning
        self._armed = None
        self._arm_timer = None
        self._position = None          # last position if the user dragged it
        self._grab = (0, 0)
        self._margin = round(12 * scale)
        self._page = 0
        self._bars = {}                # key -> [(Slider, value label)]
        self._chips = {}               # key -> [Chip]  (chip.read / chip.write carry the values)
        self._steppers = {}            # key -> [Stepper]
        self._profiles = []
        self._resolution = self._refresh_rate = None
        self._audio_pages = set()      # pages with only sound settings (hidden if no sound comes out of the monitor)
        self._audio = True
        px = self._px
        self._content_w = px(620)      # card width
        self._inset = px(20)           # card inner padding
        self._inner_w = self._content_w - 2 * self._inset
        self._label_w = px(168)
        self._control_w = self._inner_w - self._label_w
        self._radius = px(12)

        # ---- title bar -------------------------------------------------------------
        bar = tk.Frame(self, bg=CHROME)
        bar.pack(fill="x")
        self._dragables = [bar]
        logo = tk.Label(bar, bg=CHROME, bd=0, image=self._logo(px(28)))
        logo.pack(side="left", padx=(px(16), px(10)), pady=px(10))
        self._title = tk.Label(bar, font=fonts["title"], bg=CHROME, fg=TEXT)
        if monitors and len(monitors) > 1:
            _Switcher(bar, monitors, current, fonts, scale, actions.switch_monitor).pack(side="left")
        else:
            self._title.pack(side="left")
        self._pills = _StatusPills(bar, fonts, scale)
        self._pills.pack(side="left", padx=(px(12), 0))
        self._dragables += [logo, self._title, self._pills]
        _GlyphButton(bar, "close", scale, self.hide, CLOSE_HOVER).pack(side="right", anchor="n")
        _GlyphButton(bar, "minimize", scale, self.minimize, SURFACE).pack(side="right", anchor="n")

        # ---- body: sidebar + content ------------------------------------------------
        body = tk.Frame(self, bg=CHROME)
        body.pack(fill="both", expand=True)
        side_w = px(212)
        side = tk.Frame(body, bg=CHROME, width=side_w)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self._dragables.append(side)
        self._menu = []
        nav = tk.Frame(side, bg=CHROME)
        nav.pack(fill="x", padx=px(10), pady=(px(4), 0))
        for index, page in enumerate(pages):
            item = _MenuItem(nav, page.key, page.name, _subtitle(page), fonts, scale,
                             lambda i=index: self.show_page(i), side_w - px(20))
            item.pack(fill="x", pady=(0, px(2)))
            self._menu.append(item)
        # The hotkey list is not shown in the sidebar (user's wish); the hotkeys keep working.

        main = tk.Frame(body, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        content = tk.Frame(main, bg=BG)
        content.pack(fill="both", expand=True, padx=px(26), pady=(px(22), px(18)))
        tk.Label(main, image=corner(px(14), CHROME, BG), bd=0, bg=BG).place(x=0, y=0)

        head = tk.Frame(content, bg=BG)
        head.pack(fill="x")
        self._h1 = tk.Label(head, font=fonts["h1"], bg=BG, fg=TEXT, anchor="w")
        self._h1.pack(side="left")
        self._h2 = tk.Label(head, font=fonts["label"], bg=BG, fg=MUTED, anchor="w")
        self._h2.pack(side="left", padx=(px(12), 0), pady=(px(8), 0))
        self._rule = tk.Frame(content, bg=BG, height=px(14), width=self._content_w)
        self._rule.pack(fill="x")

        # connection error banner (only while not connected)
        self._banner, banner = self._tile(content, ERR_BG)
        top = tk.Frame(banner, bg=ERR_BG)
        top.pack(fill="x", padx=self._inset, pady=(px(4), 0))
        tk.Label(top, image=_glyph("alert", px(18), ERR_TEXT, ERR_BG), bg=ERR_BG, bd=0).pack(
            side="left", anchor="n", pady=(px(1), 0))
        self._banner_text = tk.Label(top, font=fonts["chip"], bg=ERR_BG, fg=ERR_TEXT, justify="left",
                                     anchor="w", wraplength=self._inner_w - px(30))
        self._banner_text.pack(side="left", fill="x", padx=(px(10), 0))
        Chip(banner, t("Retry"), fonts["chip"], scale, actions.retry, bg=ERR_BG).pack(
            anchor="w", padx=(self._inset + px(28), 0), pady=(px(10), px(4)))

        # pages stacked in the same cell; the selected one is raised (the window size stays the same)
        self._host = tk.Frame(content, bg=BG)
        self._host.pack(fill="both", expand=True)
        self._host.grid_columnconfigure(0, weight=1)
        self._host.grid_rowconfigure(0, weight=1)
        self._pages = []
        self._page_info = pages
        for index, page in enumerate(pages):
            frame = tk.Frame(self._host, bg=BG)
            frame.grid(row=0, column=0, sticky="nsew")
            if index == 0:
                self._mode_row(frame)
            if page.controls and all(c.key in AUDIO_KEYS for c in page.controls):
                self._audio_pages.add(index)
            if page.controls:
                outer, card = self._tile(frame)
                outer.pack(fill="x")
                for number, control in enumerate(page.controls):
                    if number:
                        tk.Frame(card, bg=LINE, height=1).pack(fill="x", padx=self._inset)
                    self._row(card, control)
            if index == 0:
                self._profile_row(frame)
            self._pages.append(frame)

        # footer: confirmation requests, warnings
        self._footer = tk.Label(content, font=fonts["foot"], bg=BG, fg=MUTED, justify="left", anchor="w",
                                wraplength=self._content_w)
        self._footer.pack(fill="x", side="bottom", pady=(px(12), 0))
        self._set_footer()

        for widget in self._dragables:
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
        self.bind("<Escape>", lambda e: self.hide())
        self.show_page(0)
        _round_corners(self)
        _app_window(self)
        if icon:
            _set_icon(self, icon)

    def _px(self, value):
        return round(value * self._scale)

    def _logo(self, size):
        def build():
            n = size * SS
            big = Image.new("RGB", (n, n), _rgb(CHROME))
            mask = Image.new("L", (n, n), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, n - 1, n - 1], radius=n * 0.3, fill=255)
            big.paste(_hgrad(n, n, AMBER_HOT, "#FFBE55"), mask=mask)
            glyph = Image.new("RGB", (n, n), (0, 0, 0))
            gmask = Image.new("L", (n, n), 0)
            inner = round(n * 0.62)
            sub = Image.new("L", (inner, inner), 0)
            _draw_icon(ImageDraw.Draw(sub), "display", inner, max(1, round(2.2 * inner / 24)), 255)
            gmask.paste(sub, ((n - inner) // 2, (n - inner) // 2 + round(n * 0.01)))
            big.paste(Image.new("RGB", (n, n), _rgb(ON_AMBER)), mask=gmask)
            del glyph
            return big.resize((size, size), Image.LANCZOS)

        return _cached(("logo", size), build)

    # ---- card --------------------------------------------------------------------
    def _tile(self, parent, fill=SURFACE):
        """Card with round corners: (outer frame, content frame). The caller places the outer frame."""
        outer = tk.Frame(parent, bg=BG)
        tk.Label(outer, image=cap(self._content_w, self._radius, fill, BG, True), bd=0, bg=BG).pack(fill="x")
        body = tk.Frame(outer, bg=fill)
        body.pack(fill="x")
        tk.Label(outer, image=cap(self._content_w, self._radius, fill, BG, False), bd=0, bg=BG).pack(fill="x")
        return outer, body

    # ---- row builders ------------------------------------------------------------
    def _text(self, parent, text, color, pady, width=None, bg=BG):
        label = tk.Label(parent, text=text, font=self._fonts["foot"], bg=bg, fg=color, justify="left",
                         anchor="w", wraplength=width or self._content_w)
        label.pack(fill="x", pady=pady)
        return label

    def _row(self, parent, control):
        """One setting row: name on the left, control on the right; the note (if any) below."""
        px = self._px
        row = tk.Frame(parent, bg=SURFACE)
        row.pack(fill="x", padx=self._inset)
        row.grid_columnconfigure(0, minsize=self._label_w)
        row.grid_columnconfigure(1, weight=1)
        label = nice_label(control.label, english=i18n.LANGUAGE == "en" or control.key.startswith("vcp_"))
        tk.Label(row, text=label, font=self._fonts["label"], bg=SURFACE, fg=TEXT, anchor="w").grid(
            row=0, column=0, sticky="w", pady=px(14))
        if control.key in ("projection", "refresh") and (control.key == "projection" or len(control.options) > 5):
            # picture cards / many rates: full width under the name
            self._chips_for(row, control, self._inner_w).grid(row=1, column=0, columnspan=2, sticky="w",
                                                             pady=(0, px(10)))
            if control.note:
                tk.Label(row, text=control.note, font=self._fonts["foot"], bg=SURFACE, fg=MUTED, justify="left",
                         anchor="w", wraplength=self._inner_w).grid(row=2, column=0, columnspan=2, sticky="w",
                                                                    pady=(0, px(12)))
            return row
        if control.kind == "range":
            widget = self._range(row, control)
        elif len(control.options) > 6 or sum(len(o[0]) for o in control.options) > 44:
            widget = Stepper(row, control.options, self._fonts["chip"], self._scale,
                             lambda option, key=control.key: self._actions.set_choice(key, option[1], option[2]))
            self._steppers.setdefault(control.key, []).append(widget)
        else:
            widget = self._chips_for(row, control)
        widget.grid(row=0, column=1, sticky="w" if control.kind != "range" else "ew")
        if control.note:
            tk.Label(row, text=control.note, font=self._fonts["foot"], bg=SURFACE, fg=MUTED, justify="left",
                     anchor="w", wraplength=self._control_w).grid(row=1, column=1, sticky="w", pady=(0, px(12)))
        return row

    def _range(self, row, control):
        box = tk.Frame(row, bg=SURFACE)
        readout = tk.Label(box, font=self._fonts["value"], bg=SURFACE, fg=TEXT, width=4, anchor="e")
        readout.pack(side="right")
        slider = Slider(box, self._scale, self._control_w - self._px(52), SLIDER_COLORS[control.style],
                        control.minimum, control.maximum,
                        command=lambda value, key=control.key: self._on_bar(key, value), bg=SURFACE)
        slider.pack(side="left")
        self._bars.setdefault(control.key, []).append((slider, readout))
        return box

    def _chips_for(self, row, control, width=None):
        box = tk.Frame(row, bg=SURFACE)
        gap = self._px(8)
        card_w = ((width or self._control_w) - gap * (len(control.options) - 1)) // max(1, len(control.options))
        for index, (label, write, read) in enumerate(control.options):
            if control.key == "projection":           # screen layout: pictures drawn with the wallpaper
                chip = ProjectionCard(box, label, write, self._fonts["chip"], self._scale, lambda: None, card_w)
                chip.write, chip.read = write, read
                chip._command = lambda c=chip, ctl=control: self._on_choice(ctl, c)
                chip.pack(side="left", padx=(0 if index == 0 else gap, 0))
                self._chips.setdefault(control.key, []).append(chip)
                continue
            chip = Chip(box, label, self._fonts["chip"], self._scale, lambda: None)
            if control.key == "refresh" and write in self._unavailable_rates:
                chip.unavailable = True               # the monitor supports it, the OS does not offer it on this connection
                chip.paint()
            chip.write, chip.read = write, read
            chip._command = lambda c=chip, ctl=control: self._on_choice(ctl, c)
            chip.pack(side="left", padx=(0 if index == 0 else self._px(6), 0))
            self._chips.setdefault(control.key, []).append(chip)
        return box

    def _profile_row(self, parent):
        if not self._cfg["profiles"] or not self._show_profiles:
            return
        px = self._px
        outer, card = self._tile(parent)
        outer.pack(fill="x", pady=(px(12), 0))
        row = tk.Frame(card, bg=SURFACE)
        row.pack(fill="x", padx=self._inset)
        row.grid_columnconfigure(0, minsize=self._label_w)
        head = tk.Frame(row, bg=SURFACE)
        head.grid(row=0, column=0, sticky="w", pady=px(14))
        tk.Label(head, image=_glyph("layers", px(18), AMBER, SURFACE), bg=SURFACE, bd=0).pack(side="left")
        tk.Label(head, text=t("Profile"), font=self._fonts["label"], bg=SURFACE, fg=TEXT, anchor="w").pack(
            side="left", padx=(px(8), 0))
        box = tk.Frame(row, bg=SURFACE)
        box.grid(row=0, column=1, sticky="w")
        for index, item in enumerate(self._cfg["profiles"]):
            chip = Chip(box, item["name"], self._fonts["chip"], self._scale,
                        lambda i=index: self._actions.apply_profile(i))
            chip.pack(side="left", padx=(0 if index == 0 else px(6), 0))
            self._profiles.append(chip)

    def _mode_row(self, parent):
        """Top of the first page: the screen's current resolution and refresh rate."""
        px = self._px
        outer, card = self._tile(parent)
        outer.pack(fill="x", pady=(0, px(12)))
        row = tk.Frame(card, bg=SURFACE)
        row.pack(fill="x", padx=self._inset)
        row.grid_columnconfigure(0, minsize=self._label_w)
        head = tk.Frame(row, bg=SURFACE)
        head.grid(row=0, column=0, sticky="w", pady=px(12))
        tk.Label(head, image=_glyph("display", px(18), AMBER, SURFACE), bg=SURFACE, bd=0).pack(side="left")
        tk.Label(head, text=t("Display mode"), font=self._fonts["label"], bg=SURFACE, fg=TEXT, anchor="w").pack(
            side="left", padx=(px(8), 0))
        box = tk.Frame(row, bg=SURFACE)
        box.grid(row=0, column=1, sticky="w")
        self._resolution = tk.Label(box, text="–", font=self._fonts["value"], bg=SURFACE, fg=TEXT)
        self._resolution.pack(side="left")
        self._refresh_rate = tk.Label(box, text="", font=self._fonts["value"], bg=SURFACE, fg=AMBER)
        self._refresh_rate.pack(side="left", padx=(px(18), 0))
        self._mode_note = tk.Label(box, text="", font=self._fonts["chip"], bg=SURFACE, fg=MUTED)
        self._mode_note.pack(side="left", padx=(px(14), 0))
        if self._info:
            tk.Label(row, text=self._info, font=self._fonts["foot"], bg=SURFACE, fg=MUTED, anchor="w",
                     justify="left", wraplength=self._control_w).grid(row=1, column=1, sticky="w", pady=(0, px(12)))
        if self._refresh_control:
            tk.Frame(card, bg=LINE, height=1).pack(fill="x", padx=self._inset)
            self._row(card, self._refresh_control)
        if self._hdr_control:
            tk.Frame(card, bg=LINE, height=1).pack(fill="x", padx=self._inset)
            hdr_row = self._row(card, self._hdr_control)
            self._hdr_hint = tk.Label(hdr_row, text="", font=self._fonts["chip"], bg=SURFACE, fg=MUTED)
            self._hdr_hint.grid(row=0, column=2, sticky="e")

    def set_mode(self, mode, note=None, off_text="–"):
        """mode: (width, height, hz) or None. note: e.g. 'screen off' — the values are shown dimmed."""
        if self._resolution is None:
            return
        if mode:
            width, height, hz = mode
            self._resolution.configure(text="%d × %d" % (width, height), fg=MUTED if note else TEXT)
            self._refresh_rate.configure(text="%d Hz" % hz if hz > 1 else "", fg=MUTED if note else AMBER)
        else:
            self._resolution.configure(text=off_text, fg=MUTED)
            self._refresh_rate.configure(text="")
        self._mode_note.configure(text=note or "")

    def set_hdr_hint(self, text):
        """The hint right of the HDR row (e.g. 'Full HDR not supported')."""
        if self._hdr_hint is not None:
            self._hdr_hint.configure(text=text or "")

    def set_audio(self, available):
        """Pages with only sound settings are hidden if no sound comes out of the monitor."""
        if available == self._audio:
            return
        self._audio = available
        for item in self._menu:
            item.pack_forget()
        for index, item in enumerate(self._menu):
            if available or index not in self._audio_pages:
                item.pack(fill="x", pady=(0, self._px(2)))
        if not available and self._page in self._audio_pages:
            self.show_page(0)

    # ---- window: dragging, pages ------------------------------------------------
    def _drag_start(self, event):
        self._grab = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _drag_move(self, event):
        self._position = (event.x_root - self._grab[0], event.y_root - self._grab[1])
        self.geometry("+%d+%d" % self._position)

    def show_page(self, index):
        self._disarm()
        self._page = index
        self._pages[index].tkraise()
        page = self._page_info[index]
        self._h1.configure(text=page.name)
        self._h2.configure(text=_subtitle(page))
        for i, item in enumerate(self._menu):
            item.active = i == index
            item.paint()

    def minimize(self):
        _minimize(self)

    # ---- state ---------------------------------------------------------------
    def render(self, connected, name, values, error, status=None):
        """values: {key: value read from the monitor}; status: text of the status label (default Connected/Not connected)"""
        self._title.configure(text=self._fixed_title or self._cfg["display_name"] or name or t("Monitor"))
        hdr_on = connected and values.get("hdr") == 1
        self._pills.set(connected, hdr_on, status)
        if connected:
            self._banner.pack_forget()
        else:
            self._banner_text.configure(text=error or t("Connecting to the monitor…"))
            if not self._banner.winfo_manager():
                self._banner.pack(fill="x", pady=(0, self._margin), after=self._rule)
        for key, pairs in self._bars.items():
            available = connected and key in values
            usable = available
            for slider, readout in pairs:
                slider.enable(usable)
                if available and not slider.dragging:
                    slider.set(values[key])
                readout.configure(text=str(values[key]) if available else "–",
                                  fg=TEXT if usable else FAINT)
        for key, chips in self._chips.items():
            current = values.get(key) if connected else None
            for chip in chips:
                chip.enabled = connected and key in values
                chip.active = chip.read == current
                chip.paint()
        for key, steppers in self._steppers.items():
            for stepper in steppers:
                stepper.show(values.get(key), connected and key in values)
        for chip, profile in zip(self._profiles, self._cfg["profiles"]):
            chip.enabled = connected
            chip.active = connected and profile_matches(profile, values)
            chip.paint()

    def _on_bar(self, key, value):
        for slider, readout in self._bars[key]:
            readout.configure(text=str(value))
            if not slider.dragging:
                slider.set(value)
        self._actions.set_feature(key, value)

    def _on_choice(self, control, chip):
        if chip.active:
            return
        # confirm: one text (every option asks) or {value to write: text} (only those options)
        confirm = control.confirm.get(chip.write) if isinstance(control.confirm, dict) else control.confirm
        if not confirm or self._armed is chip:              # no confirmation needed, or the second click
            self._disarm()
            self._actions.set_choice(control.key, chip.write, chip.read)
            return
        self._disarm()
        self._armed = chip
        chip.armed = True
        chip.paint()
        self._set_footer(confirm % chip.text, AMBER)
        self._arm_timer = self.after(4000, self._disarm)

    def _disarm(self):
        if self._arm_timer:
            self.after_cancel(self._arm_timer)
            self._arm_timer = None
        if self._armed:
            self._armed.armed = False
            self._armed.paint()
            self._armed = None
            self._set_footer()

    def notice(self, text):
        """Error notice from the app (in the footer, stays until the next confirmation request)."""
        self._disarm()
        self._set_footer(text, ERR_TEXT)

    def _set_footer(self, text=None, color=None):
        if text is None:
            text, color = (self._warning, ERR_TEXT) if self._warning else ("", MUTED)
        self._footer.configure(text=text, fg=color)

    # ---- show / hide -----------------------------------------------------------
    def toggle(self):
        """Returns True if it was shown."""
        if self.winfo_viewable() and not _is_minimized(self):
            self.hide()
            return False
        self.show()
        return True

    def show(self):
        """Opens where the user last moved it, otherwise centred on the screen under the pointer."""
        if _is_minimized(self):
            _restore(self)
        elif self._position is None:
            width, height = self.winfo_reqwidth(), self.winfo_reqheight()
            left, top, right, bottom = work_area(*self.winfo_pointerxy())
            x = left + max(0, (right - left - width) // 2)
            y = top + max(0, (bottom - top - height) // 2)
            self.geometry("+%d+%d" % (x, y))
        self.deiconify()
        self.lift()
        self.focus_force()

    def hide(self):
        self._disarm()
        self.withdraw()


class Toast(tk.Toplevel):
    """Notification shown briefly at the bottom centre of the screen when a hotkey is used."""

    _ICONS = {t("PROFILE"): "layers", t("MONITOR"): "alert", t("INPUT"): "alert"}

    def __init__(self, root, fonts, scale):
        super().__init__(root, bg=SURFACE)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self._timer = None
        self._scale = scale
        self._offset = round(64 * scale)
        gap = round(14 * scale)
        body = tk.Frame(self, bg=SURFACE)
        body.pack(padx=(round(18 * scale), round(22 * scale)), pady=round(14 * scale))
        self._icon = tk.Label(body, bg=SURFACE, bd=0)
        self._icon.pack(side="left", padx=(0, round(12 * scale)))
        self._caption = tk.Label(body, font=fonts["caps"], bg=SURFACE, fg=MUTED)
        self._caption.pack(side="left", padx=(0, gap))
        self._bar = Slider(body, scale, round(240 * scale), SLIDER_COLORS["brightness"], bg=SURFACE)
        self._value = tk.Label(body, font=fonts["readout"], bg=SURFACE, fg=TEXT, width=3, anchor="e")
        self._text = tk.Label(body, font=fonts["title"], bg=SURFACE, fg=TEXT)
        self._gap = gap
        _round_corners(self, border=0x00403A35)
        _no_activate(self)

    def _set_icon(self, name, color):
        self._icon.configure(image=icon(name, round(22 * self._scale), color, SURFACE))

    def show_level(self, caption, value):
        self._text.pack_forget()
        self._set_icon("sun", AMBER)
        self._bar.set(value)
        self._bar.pack(side="left")
        self._value.configure(text=str(value))
        self._value.pack(side="left", padx=(self._gap // 2, 0))
        self._show(caption)

    def show_text(self, caption, text):
        self._bar.pack_forget()
        self._value.pack_forget()
        name = self._ICONS.get(caption, "display")
        self._set_icon(name, RED if name == "alert" else AMBER)
        self._text.configure(text=text)
        self._text.pack(side="left")
        self._show(caption)

    def _show(self, caption):
        self._caption.configure(text=spaced(caption))
        self.update_idletasks()
        width, height = self.winfo_reqwidth(), self.winfo_reqheight()
        left, top, right, bottom = work_area(0, 0)      # primary screen
        self.geometry("+%d+%d" % ((left + right - width) // 2, bottom - height - self._offset))
        self.deiconify()
        self.lift()
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(1600, self._expire)

    def _expire(self):
        self._timer = None
        self.withdraw()


def _subtitle(page):
    """Second line of a page name: the monitor menu's (English) name, left out when it is the same."""
    return "" if page.osd == page.name else page.osd


def profile_matches(profile, values):
    keys = [k for k in ("brightness", "contrast") if k in profile]
    return bool(keys) and all(values.get(k) == profile[k] for k in keys)
