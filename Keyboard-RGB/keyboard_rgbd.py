#!/usr/bin/python3 -I
"""Keyboard RGB effect service.

Runs as the user (not root). It makes the effects, 30 frames a second, and
sends each frame's color to the outputs:
  - the root gate (keyboard_gate.py, /run/keyboard-rgb-gate.sock): writes the
    color on supported HP Victus laptops and forwards key presses (Linux);
  - OpenRGB (its SDK server on 127.0.0.1:6742), for every keyboard OpenRGB
    supports, when OpenRGB is running.
On Windows there is no gate: key presses come from a low-level keyboard hook
(WinKeys) and the colors go to OpenRGB.
The window and the command line send JSON commands to
$XDG_RUNTIME_DIR/keyboard-rgb.sock (Windows: 127.0.0.1:IPC_PORT); the window
starts this service when it is not running. Settings are in
~/.config/keyboard-rgb/settings.json (Windows: %APPDATA%\\keyboard-rgb).

Effects run only while the window is open: the window sends {"hold": true}
and keeps the connection open. When the window closes (or crashes) the
connection drops and the keyboard returns to the default color.
"""

import array
import colorsys
import json
import math
import os
import random
import select
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

WINDOWS = os.name == "nt"
GATE_PATH = "/run/keyboard-rgb-gate.sock"
IPC_PORT = 47321   # Windows: the service listens on 127.0.0.1 here (no Unix sockets)
if WINDOWS:
    SOCK_PATH = None
    CONFIG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                              "keyboard-rgb")
else:
    SOCK_PATH = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}",
                             "keyboard-rgb.sock")
    CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME")
                              or os.path.expanduser("~/.config"), "keyboard-rgb")
STATE_PATH = os.path.join(CONFIG_DIR, "settings.json")
FPS = 30

# same order as MODES in the window ("next" walks this order)
MODES = ["default", "static", "breathe", "timeofday", "reactive", "wave", "combo", "music",
         "screen", "rainbow", "fire", "candle", "storm", "underwater", "stars", "heartbeat",
         "aurora", "police"]
# window backgrounds and preview layouts (same keys as in the window)
BACKGROUNDS = ("still", "drift", "keyboard", "aurora", "cycle", "ripples")
LAYOUTS = ("tr", "tr-tkl", "us", "us-tkl")

DEFAULT_STATE = {
    "mode": "static",
    "color": [255, 0, 120],
    "color2": [0, 200, 255],
    "speed": 50,        # 0..100
    "brightness": 100,  # 0..100
    "default_color": [10, 40, 200],   # navy
    "background": False,  # the window hides itself and keeps running in the background
    "off": False,  # light fully off while the window is open
    "enabled": True,  # False: the default color is written once, then the keyboard is left alone
    "lang": "",       # "tr" or "en"; empty: the window picks one from the system language
    "backdrop": "still",   # window background (BACKGROUNDS)
    "layout": "",     # preview layout (LAYOUTS); empty: the window guesses it
    "disabled": [],   # ids of the RGB keyboards the user turned off (see Outputs)
}

# Time of day mode: smooth blend between (hour, color) stops
DAY_STOPS = [(0, [5, 10, 70]), (5.5, [20, 10, 90]), (7, [255, 90, 20]),
             (9, [255, 190, 110]), (12, [255, 240, 220]), (16, [255, 200, 120]),
             (18.5, [255, 90, 40]), (20, [200, 40, 150]), (22, [40, 20, 130]),
             (24, [5, 10, 70])]

# Modes that do not change with time: the service wakes once a second for
# them, not 30 times (enough for time of day). A key press always wakes it.
STATIC_MODES = {"static", "default", "timeofday"}
IDLE_TIMEOUT = 1.0

AUDIO_RATE = 8000
COMBO_TIMEOUT = 1.2   # combo mode: after this many seconds without typing the combo fades


def _key_columns():
    """Linux key code -> horizontal position on the keyboard (0 left .. 1 right)."""
    rows = [
        [1, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 87, 88, 110, 111],  # Esc F1..F12 Ins Del
        [41, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14],              # ` 1..0 - = Bksp
        [15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 43],      # Tab q..] \
        [58, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 28],          # Caps a..' Enter
        [42, 86, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54],          # LShift < z../ RShift
        [29, 125, 56, 57, 100, 97, 105, 103, 108, 106],                # Ctrl Win Alt Space AltGr ...
    ]
    cols = {}
    for row in rows:
        for i, code in enumerate(row):
            cols[code] = 0.78 * i / max(1, len(row) - 1)
    for code in (69, 98, 55, 74, 71, 72, 73, 78, 75, 76, 77, 79, 80, 81, 96, 82, 83):
        cols[code] = 0.92   # numpad
    return cols


KEY_COLUMNS = _key_columns()
# a device counts as a keyboard if it has these keys (A, Z, Space, Enter)
KEYBOARD_KEYS = (30, 44, 57, 28)
LONG_BITS = 64 if sys.maxsize > 2 ** 32 else 32


def has_keys(bitmask, codes):
    """Whether the hex KEY bitmask of /proc/bus/input/devices has every code."""
    words = [int(w, 16) for w in bitmask.split()][::-1]   # least significant first
    for code in codes:
        i, bit = divmod(code, LONG_BITS)
        if i >= len(words) or not words[i] >> bit & 1:
            return False
    return True


def find_keyboards():
    """The keyboards plugged into the computer: [(id, name, built in)].

    One physical device shows up as several input devices (keys, media
    keys, ...); they are grouped by bus, vendor and product. Virtual
    keyboards (keyd, remote desktop) and mice whose extra buttons claim
    keyboard keys are left out. The id is "bus:vendor:product" (as in
    /proc/bus/input/devices, lowercase hex), the same id OpenRGB devices
    are matched by.
    """
    try:
        with open("/proc/bus/input/devices") as f:
            text = f.read()
    except OSError:
        return []
    groups = {}   # id -> [names, keyboard, mouse, built in]
    for block in text.split("\n\n"):
        info = {}
        for line in block.splitlines():
            if line[:2] in ("I:", "N:", "S:", "H:") or line.startswith("B: KEY="):
                info[line[:7] if line.startswith("B: KEY=") else line[:2]] = line[3:].strip()
        if "I:" not in info or info.get("S:", "").startswith("Sysfs=/devices/virtual"):
            continue
        ids = dict(part.split("=", 1) for part in info["I:"].split() if "=" in part)
        builtin = ids.get("Bus") == "0011"   # i8042: a laptop's own keyboard
        key = "builtin" if builtin else "%s:%s:%s" % (ids.get("Bus"), ids.get("Vendor"),
                                                      ids.get("Product"))
        g = groups.setdefault(key, [[], False, False, builtin])
        g[0].append(" ".join(info.get("N:", "").split("=", 1)[-1].strip('"').split()))
        handlers = info.get("H:", "").split("=", 1)[-1].split()
        g[1] = g[1] or has_keys(info.get("B: KEY=", "")[4:], KEYBOARD_KEYS)
        g[2] = g[2] or any(h.startswith("mouse") for h in handlers)
    return [(key, "Built-in keyboard" if builtin else min(names, key=len), builtin)
            for key, (names, kbd, mouse, builtin) in groups.items() if kbd and not mouse]


def hid_id(location):
    """"bus:vendor:product" of an OpenRGB location such as "HID: /dev/hidraw3"."""
    if "/dev/hidraw" not in location:
        return None
    node = location.split("/dev/", 1)[1].split()[0]
    try:
        dev = os.path.basename(os.readlink(f"/sys/class/hidraw/{node}/device"))
    except OSError:
        return None
    parts = dev.split(".")[0].split(":")   # 0003:1A2C:8525.0006
    return ":".join(p.lower() for p in parts) if len(parts) == 3 else None


class Gate:
    """Connection to the root gate: sends the color, receives key presses.

    If the gate restarts (for example after install.sh), it tries to
    reconnect every two seconds; the effects keep running meanwhile.
    """

    def __init__(self):
        self.sock = None
        self.buf = b""
        self.default = None
        self.next_try = 0.0
        self.ec = False   # the gate writes the color (supported HP laptop)

    @property
    def files(self):
        return [self.sock] if self.sock else []

    def connect(self):
        if self.sock or time.monotonic() < self.next_try:
            return
        self.next_try = time.monotonic() + 2
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.connect(GATE_PATH)
        except OSError:
            return
        self.sock, self.buf = sock, b""
        if self.default:
            self.send({"default": self.default})

    def send(self, cmd):
        if not self.sock:
            return
        try:
            self.sock.sendall(json.dumps(cmd).encode() + b"\n")
        except OSError:
            self.close()

    def close(self):
        if self.sock:
            self.sock.close()
        self.sock = None
        self.ec = False

    def set_default(self, rgb):
        self.default = rgb
        self.send({"default": rgb})

    def write(self, rgb):
        if self.ec:
            self.send({"rgb": rgb})

    def read_presses(self, ready):
        """Key codes from the gate."""
        if not self.sock or self.sock not in ready:
            return []
        try:
            data = self.sock.recv(65536)
        except OSError:
            data = b""
        if not data:
            self.close()
            return []
        *lines, self.buf = (self.buf + data).split(b"\n")
        codes = []
        for line in lines:
            try:
                msg = json.loads(line)
                codes += msg.get("press", [])
                if "ec" in msg:
                    self.ec = bool(msg["ec"])
            except (ValueError, AttributeError):
                pass
        return codes


class WinKeys:
    """Windows: key presses from a low-level keyboard hook (WH_KEYBOARD_LL,
    no admin rights needed), in the same form as the gate's (Linux key codes).

    The hook runs in its own thread with a message loop and passes each key
    code to the service's select loop through a socket pair.
    """

    # PC scan codes are Linux key codes, except the extended (E0) keys
    EXTENDED = {0x1C: 96, 0x1D: 97, 0x35: 98, 0x37: 99, 0x38: 100, 0x47: 102, 0x48: 103,
                0x49: 104, 0x4B: 105, 0x4D: 106, 0x4F: 107, 0x50: 108, 0x51: 109, 0x52: 110,
                0x53: 111, 0x5B: 125, 0x5C: 126, 0x5D: 127}

    def __init__(self):
        self.ec = False   # the interface of Gate: there is no EC on Windows
        self.rx, self.tx = socket.socketpair()
        self.rx.setblocking(False)
        self.tx.setblocking(False)
        threading.Thread(target=self.hook_loop, daemon=True).start()

    @property
    def files(self):
        return [self.rx]

    def connect(self):
        pass

    def set_default(self, rgb):
        pass

    def write(self, rgb):
        pass

    def read_presses(self, ready):
        if self.rx not in ready:
            return []
        try:
            return list(self.rx.recv(4096))
        except BlockingIOError:
            return []

    def hook_loop(self):
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        LRESULT = ctypes.c_ssize_t

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t)]

        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE,
                                             wintypes.DWORD)
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM,
                                          wintypes.LPARAM)
        user32.CallNextHookEx.restype = LRESULT
        user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        down = set()   # keys held down: Windows repeats key-down while a key is held

        def proc(n, wparam, lparam):
            if n == 0:
                k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                scan = k.scanCode or user32.MapVirtualKeyW(k.vkCode, 0)
                code = self.EXTENDED.get(scan) if k.flags & 1 else (scan if scan <= 88 else 0)
                if wparam in (0x100, 0x104):      # WM_KEYDOWN, WM_SYSKEYDOWN
                    if code and code not in down:
                        down.add(code)
                        try:
                            self.tx.send(bytes([code]))
                        except OSError:
                            pass
                elif wparam in (0x101, 0x105):    # WM_KEYUP, WM_SYSKEYUP
                    down.discard(code)
            return user32.CallNextHookEx(None, n, wparam, lparam)

        self.proc = HOOKPROC(proc)   # keep a reference: the hook calls it
        if not user32.SetWindowsHookExW(13, self.proc, kernel32.GetModuleHandleW(None), 0):
            return   # 13: WH_KEYBOARD_LL
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass


class OpenRGB:
    """Client of the OpenRGB SDK server: paints every keyboard OpenRGB knows.

    Uses SDK protocol version 0, which every OpenRGB release from 0.5 on
    understands. OpenRGB must be running with its SDK server on (for example
    `openrgb --server`). If it is not, a connection is tried every 5 seconds.
    """

    HOST, PORT = "127.0.0.1", 6742
    REQUEST_CONTROLLER_COUNT = 0
    REQUEST_CONTROLLER_DATA = 1
    SET_CLIENT_NAME = 50
    DEVICE_LIST_UPDATED = 100
    UPDATE_LEDS = 1050
    SET_CUSTOM_MODE = 1100
    TYPE_KEYBOARD = 5

    def __init__(self):
        self.sock = None
        self.buf = b""
        self.next_try = 0.0
        self.devices = []   # (index, name, LED count, location) of every keyboard

    @property
    def files(self):
        return [self.sock] if self.sock else []

    def packet(self, dev, pkt, data=b""):
        return b"ORGB" + struct.pack("<III", dev, pkt, len(data)) + data

    def recv_exact(self, n):
        data = b""
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise OSError("OpenRGB closed the connection")
            data += chunk
        return data

    def request(self, dev, pkt, data=b""):
        """Sends a request and waits for its answer (only while connecting)."""
        self.sock.sendall(self.packet(dev, pkt, data))
        while True:
            magic, rdev, rpkt, size = struct.unpack("<4sIII", self.recv_exact(16))
            if magic != b"ORGB":
                raise OSError("not an OpenRGB server")
            body = self.recv_exact(size)
            if rpkt == pkt and rdev == dev:
                return body

    @staticmethod
    def parse_controller(blob):
        """(type, name, LED count, location) from protocol 0 controller data, or None
        if the data does not have the expected shape."""
        o = 0

        def u(fmt):
            nonlocal o
            v = struct.unpack_from("<" + fmt, blob, o)[0]
            o += struct.calcsize(fmt)
            return v

        def text():
            nonlocal o
            n = u("H")
            s = blob[o:o + n].rstrip(b"\0").decode("utf-8", "replace")
            o += n
            return s
        try:
            u("I")   # data size
            typ = u("i")
            name = text()
            for _ in range(3):   # description, version, serial
                text()
            location = text()
            modes = u("H")
            u("i")   # active mode
            for _ in range(modes):
                text()
                o += 9 * 4   # value, flags, speed min/max, colors min/max, speed, direction, color mode
                n = u("H")   # colors (read first: "o += u()" would lose the 2 bytes)
                o += n * 4
            for _ in range(u("H")):   # zones
                text()
                o += 4 * 4   # type, LEDs min/max/count
                n = u("H")   # matrix
                o += n
            for _ in range(u("H")):   # LEDs
                text()
                o += 4
            colors = u("H")
        except struct.error:
            return None
        if o + colors * 4 != len(blob):
            return None
        return typ, name, colors, location

    def connect(self):
        if self.sock or time.monotonic() < self.next_try:
            return
        self.next_try = time.monotonic() + 5
        try:
            self.sock = socket.create_connection((self.HOST, self.PORT), timeout=1)
            self.sock.sendall(self.packet(0, self.SET_CLIENT_NAME, b"Keyboard RGB\0"))
            count = struct.unpack("<I", self.request(0, self.REQUEST_CONTROLLER_COUNT))[0]
            self.devices = []
            for i in range(count):
                info = self.parse_controller(self.request(i, self.REQUEST_CONTROLLER_DATA))
                if info and info[0] == self.TYPE_KEYBOARD and info[2]:
                    self.devices.append((i, info[1], info[2], info[3]))
                    # custom (direct) mode: the colors we send are shown as they are
                    self.sock.sendall(self.packet(i, self.SET_CUSTOM_MODE))
            self.sock.setblocking(False)
            self.buf = b""
        except OSError:
            self.close()

    def close(self):
        if self.sock:
            self.sock.close()
        self.sock = None
        self.devices = []

    def paint(self, device, rgb):
        """Gives every LED of one device (an entry of self.devices) the color."""
        if not self.sock:
            return
        i, _, n, _ = device
        colors = bytes(rgb + [0]) * n
        try:
            self.sock.sendall(self.packet(i, self.UPDATE_LEDS,
                                          struct.pack("<IH", 6 + len(colors), n) + colors))
        except OSError:   # BlockingIOError included: OpenRGB is stuck, reconnect later
            self.close()

    def read(self, ready):
        """Drains what the server sends; when its device list changes
        (a keyboard plugged in or removed) it connects again."""
        if not self.sock or self.sock not in ready:
            return
        try:
            data = self.sock.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self.close()
            return
        self.buf += data
        while len(self.buf) >= 16:
            _, _, pkt, size = struct.unpack_from("<4sIII", self.buf)
            if len(self.buf) < 16 + size:
                break
            self.buf = self.buf[16 + size:]
            if pkt == self.DEVICE_LIST_UPDATED:
                self.close()
                self.next_try = 0.0
                return


class Outputs:
    """Every place the color goes: the gate (HP Victus EC) and OpenRGB.

    Each RGB keyboard has an id ("ec", or "openrgb:" + its name in OpenRGB);
    the user can turn each one off (disabled). A keyboard turned off gets
    the default color once and is then left alone.
    """

    def __init__(self, disabled):
        self.gate = WinKeys() if WINDOWS else Gate()
        self.openrgb = OpenRGB()
        self.last = None
        self.disabled = set(disabled)
        self.keyboards = []   # find_keyboards(), refreshed every few seconds
        self.next_scan = 0.0

    @property
    def files(self):
        return self.gate.files + self.openrgb.files

    def rgb_devices(self):
        """[(id, name, OpenRGB device or None)] of every RGB keyboard."""
        out = [("ec", "HP Victus", None)] if self.gate.ec else []
        seen = set()
        for dev in self.openrgb.devices:
            name = dev[1]
            n = 2
            while name in seen:   # two keyboards of the same model
                name = f"{dev[1]} #{n}"
                n += 1
            seen.add(name)
            out.append(("openrgb:" + name, name, dev))
        return out

    @property
    def names(self):
        """Names of the keyboards that show the color."""
        return [name for oid, name, _ in self.rgb_devices() if oid not in self.disabled]

    def listing(self):
        """Every keyboard for the window: the plugged-in ones, each with the
        RGB output that lights it (if any), plus RGB keyboards OpenRGB knows
        that were not matched to one of them (wireless receivers, laptops)."""
        rgb = self.rgb_devices()
        by_hid = {hid_id(dev[3]): (oid, name) for oid, name, dev in rgb if dev}
        used, rows = set(), []
        for kid, name, builtin in self.keyboards:
            out = None
            if builtin and self.gate.ec:
                out = ("ec", "HP Victus")
            elif kid in by_hid:
                out = by_hid[kid]
            if out:
                used.add(out[0])
            rows.append({"id": out[0] if out else None, "name": name, "builtin": builtin,
                         "via": ("HP" if out[0] == "ec" else "OpenRGB") if out else "",
                         "on": bool(out) and out[0] not in self.disabled})
        for oid, name, _ in rgb:
            if oid not in used:
                rows.append({"id": oid, "name": name, "builtin": oid == "ec",
                             "via": "HP" if oid == "ec" else "OpenRGB",
                             "on": oid not in self.disabled})
        return rows

    def set_enabled(self, oid, on, default):
        if on:
            self.disabled.discard(oid)
        elif oid not in self.disabled:
            self.disabled.add(oid)
            self.paint(oid, [int(c) for c in default])   # leave it in the default color
        self.last = None   # send the current color again

    def connect(self):
        if time.monotonic() >= self.next_scan:   # keyboards plugged in or removed
            self.next_scan = time.monotonic() + 3
            self.keyboards = find_keyboards()
        gate, orgb = self.gate.ec, bool(self.openrgb.sock)
        self.gate.connect()
        self.openrgb.connect()
        if (gate, orgb) != (self.gate.ec, bool(self.openrgb.sock)):
            self.last = None   # a new output: send the current color to it too

    def set_default(self, rgb):
        self.gate.set_default([int(c) for c in rgb])

    def write(self, rgb):
        rgb = [max(0, min(255, int(round(c)))) for c in rgb]
        if rgb == self.last:
            return
        self.last = rgb
        for oid, _, _ in self.rgb_devices():
            if oid not in self.disabled:
                self.paint(oid, rgb)

    def paint(self, oid, rgb):
        for did, _, dev in self.rgb_devices():
            if did == oid:
                if dev:
                    self.openrgb.paint(dev, rgb)
                else:
                    self.gate.write(rgb)

    def read(self, ready):
        """Key presses from the gate; also drains OpenRGB."""
        ec = self.gate.ec
        presses = self.gate.read_presses(ready)
        if self.gate.ec and not ec:   # the gate said it writes the EC
            self.last = None
        self.openrgb.read(ready)
        return presses


def mix(a, b, t):
    return [a[i] + (b[i] - a[i]) * t for i in range(3)]


def scale(c, k):
    return [x * k for x in c]


def hsv(h, s=1.0, v=1.0):
    return [x * 255 for x in colorsys.hsv_to_rgb(h % 1.0, s, v)]


class Audio:
    """Listens to the system's audio output (the speaker monitor).

    Linux: records it with pw-record. Windows: reads the peak meter of the
    default speakers (the one behind Windows' volume bars), so nothing is
    recorded; see WinMeter."""

    def __init__(self):
        self.proc = None
        self.meter = None    # Windows: WinMeter while the music mode is on
        self.level = 0.0
        self.peak = 0.05
        self.beat = 0.0
        self.avg = 0.0

    @property
    def files(self):
        return [self.proc.stdout] if self.proc else []

    @property
    def available(self):
        """False when the audio output cannot be heard (no speakers, no PipeWire)."""
        return bool(self.meter and self.meter.ok) if WINDOWS else True

    def start(self):
        if WINDOWS:
            if not self.meter:
                self.meter = WinMeter()
            return
        if self.proc:
            return
        try:
            self.proc = subprocess.Popen(
                ["pw-record", "-P", "{ stream.capture.sink=true node.name=keyboard-rgb }",
                 "--rate", str(AUDIO_RATE), "--channels", "1", "--format", "s16", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:   # no PipeWire (pw-record): the music mode stays dark
            return
        os.set_blocking(self.proc.stdout.fileno(), False)

    def stop(self):
        if self.meter:
            self.meter.close()
            self.meter = None
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(1)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None
        self.level = 0.0

    def read(self, ready):
        if self.meter:
            self.feed(self.meter.peak())
            return
        if not self.proc or self.proc.stdout not in ready:
            if self.proc and self.proc.poll() is not None:
                self.proc = None   # it exited: it restarts on the next frame
            return
        try:
            data = os.read(self.proc.stdout.fileno(), 65536)
        except BlockingIOError:
            return
        if not data:
            self.stop()
            return
        samples = array.array("h")
        samples.frombytes(data[:len(data) // 2 * 2])
        if not samples:
            return
        self.feed(math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768)

    def feed(self, rms):
        """Turns a loudness (0..1) into the level and beats the music mode shows."""
        # Automatic gain: the peak falls slowly, so quiet audio still shows
        self.peak = max(rms, self.peak * 0.995, 0.01)
        level = min(1.0, rms / self.peak)
        # A sudden rise is a beat
        if level > self.avg * 1.5 and level > 0.5:
            self.beat = 1.0
        self.avg = self.avg * 0.9 + level * 0.1
        self.level = max(level, self.level * 0.85)


class WinMeter:
    """Windows: the peak level of the default speakers, from Windows' own audio
    meter (IAudioMeterInformation, called through its COM table with ctypes).
    The default speakers are looked up again every few seconds, so plugging
    in headphones is followed."""

    REOPEN = 5.0   # seconds between looking up the default speakers

    def __init__(self):
        import ctypes
        self.ctypes = ctypes
        ctypes.windll.ole32.CoInitializeEx(None, 0)   # COINIT_MULTITHREADED
        self.enum = self.device = self.meter = None
        self.opened = 0.0
        self.ok = False
        self.error = None   # why the speakers could not be opened (for the self-test)
        self.open()

    def guid(self, text):
        c = self.ctypes
        g = (c.c_byte * 16)()
        c.oledll.ole32.CLSIDFromString(c.c_wchar_p("{" + text + "}"), c.byref(g))
        return g

    def call(self, obj, index, *args):
        """Calls method number `index` of a COM object; raises OSError when it fails."""
        c = self.ctypes
        table = c.cast(c.cast(obj, c.POINTER(c.c_void_p))[0], c.POINTER(c.c_void_p))
        types = [c.c_void_p] + [type(a) if isinstance(a, c._SimpleCData) else c.c_void_p
                                for a in args]
        return c.WINFUNCTYPE(c.HRESULT, *types)(table[index])(obj, *args)

    def release(self, obj):
        if obj:
            self.call(obj, 2)   # IUnknown::Release

    def open(self):
        c = self.ctypes
        self.close()
        self.opened = time.monotonic()
        try:
            enum = c.c_void_p()
            c.oledll.ole32.CoCreateInstance(
                self.guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 0x17,   # CLSCTX_ALL
                self.guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), c.byref(enum))
            self.enum = enum
            device = c.c_void_p()
            # IMMDeviceEnumerator::GetDefaultAudioEndpoint(eRender, eMultimedia)
            self.call(enum, 4, c.c_int(0), c.c_int(1), c.byref(device))
            self.device = device
            meter = c.c_void_p()
            # IMMDevice::Activate(IID_IAudioMeterInformation, CLSCTX_ALL, NULL)
            self.call(device, 3, c.byref(self.guid("C02216F6-8C67-4B5B-9D00-D008E73E0064")),
                      c.c_uint(0x17), None, c.byref(meter))
            self.meter = meter
            self.ok = True
            self.error = None
        except OSError as exc:   # no speakers (or no audio service): the music mode stays dark
            self.close()
            self.error = f"{exc.winerror & 0xFFFFFFFF:#010x}" if exc.winerror else str(exc)

    def peak(self):
        """The current peak (0..1); 0 when there are no speakers."""
        if time.monotonic() - self.opened > self.REOPEN:
            self.open()
        if not self.meter:
            return 0.0
        value = self.ctypes.c_float()
        try:
            self.call(self.meter, 3, self.ctypes.byref(value))   # GetPeakValue
        except OSError:
            self.close()
            return 0.0
        return value.value

    def close(self):
        for obj in (self.meter, self.device, self.enum):
            try:
                self.release(obj)
            except OSError:
                pass
        self.enum = self.device = self.meter = None
        self.ok = False


class Daemon:
    def __init__(self):
        self.state = dict(DEFAULT_STATE)
        try:
            with open(STATE_PATH) as f:
                self.state.update(json.load(f))
        except (OSError, ValueError):
            pass
        if self.state["mode"] not in MODES:
            self.state["mode"] = "static"
        self.out = Outputs(self.state["disabled"])
        self.out.set_default(self.state["default_color"])
        self.audio = Audio()
        self.clients = []
        self.info = ""
        self.flash = 0.0          # reactive mode: 1 = full flash
        self.ripples = []         # wave mode: (start, position, direction)
        self.key_times = []       # combo mode: times of the last keys
        self.combo = 0.0
        self.last_key = 0.0
        self.pulse = 0.0
        self.stars = []           # stars mode: [brightness, color blend]
        self.fire = [0.5, 0.5]
        self.candle = [0.8, 0.0, 0.9]  # candle: [brightness, next flicker time, target]
        self.lightning = []       # storm: flash start times
        self.next_storm = 0.0
        self.screen = [0, 0, 0]   # screen mode: average color the window sends
        self.screen_shown = [0.0, 0.0, 0.0]

        if WINDOWS:
            self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            # no other program may take over the port while the service runs
            self.server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self.server.bind(("127.0.0.1", IPC_PORT))
        else:
            if os.path.exists(SOCK_PATH):
                os.unlink(SOCK_PATH)
            self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.server.bind(SOCK_PATH)
            os.chmod(SOCK_PATH, 0o600)
        self.server.listen(8)
        self.server.setblocking(False)

    def save(self):
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f)
        os.replace(tmp, STATE_PATH)

    @property
    def active(self):
        """Whether the window is open (at least one 'hold' connection)."""
        return any(entry[2] for entry in self.clients)

    def apply_command(self, cmd, entry):
        changed = False
        if cmd.get("hold"):
            entry[2] = True
        if cmd.get("subscribe"):
            entry[3] = True   # key presses are sent to this connection right away
        if cmd.get("mode") in MODES:
            self.state["mode"] = cmd["mode"]
            changed = True
        for key in ("color", "color2", "default_color"):
            val = cmd.get(key)
            if isinstance(val, list) and len(val) == 3:
                self.state[key] = [max(0, min(255, int(c))) for c in val]
                changed = True
                if key == "default_color":
                    self.out.set_default(self.state[key])   # the gate must know it too
        for key in ("speed", "brightness"):
            if key in cmd:
                self.state[key] = max(0, min(100, int(cmd[key])))
                changed = True
        for key, allowed in (("backdrop", BACKGROUNDS), ("layout", LAYOUTS),
                             ("lang", ("tr", "en"))):
            if cmd.get(key) in allowed:
                self.state[key] = cmd[key]
                changed = True
        for key in ("background", "off", "enabled"):
            if key in cmd:
                self.state[key] = bool(cmd[key])
                changed = True
        # {"keyboard": id, "on": bool}: turn one RGB keyboard on or off
        if isinstance(cmd.get("keyboard"), str) and "on" in cmd:
            self.out.set_enabled(cmd["keyboard"], bool(cmd["on"]),
                                 self.state["default_color"])
            self.state["disabled"] = sorted(self.out.disabled)
            changed = True
        # Live data from the window (not saved)
        if isinstance(cmd.get("screen"), list) and len(cmd["screen"]) == 3:
            self.screen = [max(0, min(255, int(c))) for c in cmd["screen"]]
        if changed:
            self.save()
        return dict(self.state, current=list(self.out.last or [0, 0, 0]),
                    info=self.info, modes=MODES, active=self.active,
                    outputs=self.out.names, keyboards=self.out.listing(),
                    openrgb=bool(self.out.openrgb.sock),
                    sound=self.audio.available,   # music mode: the audio output is heard
                    sound_error=self.audio.meter and self.audio.meter.error)

    def push_presses(self, codes):
        """Sends the key codes to the subscribed windows right away (preview).

        Only key codes, never stored; the socket is open to the user only.
        """
        line = json.dumps({"press": codes}).encode() + b"\n"
        for entry in self.clients:
            if entry[3]:
                try:
                    entry[0].send(line)
                except OSError:
                    pass   # the window fell behind: skip this press

    def handle_clients(self, ready):
        if self.server in ready:
            try:
                conn, _ = self.server.accept()
                conn.setblocking(False)
                self.clients.append([conn, b"", False, False])   # socket, buffer, hold, subscribed
            except OSError:
                pass
        for entry in list(self.clients):
            conn, buf = entry[0], entry[1]
            if conn not in ready:
                continue
            try:
                data = conn.recv(4096)
            except OSError:
                data = b""
            if not data:
                conn.close()
                self.clients.remove(entry)
                continue
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    cmd = json.loads(line or b"{}")
                    if not isinstance(cmd, dict):   # for example a list: not a command
                        raise ValueError("a command must be a JSON object")
                    reply = self.apply_command(cmd, entry)
                except (ValueError, TypeError) as e:
                    reply = {"error": str(e)}
                try:
                    conn.sendall(json.dumps(reply).encode() + b"\n")
                except OSError:
                    pass
            entry[1] = buf

    def frame(self, t, dt, presses):
        """This frame's color."""
        s = self.state
        mode = s["mode"]
        speed = 0.1 + s["speed"] / 100 * 1.4   # 0.1x .. 1.5x (50 = 0.8x)
        c1, c2 = s["color"], s["color2"]
        self.info = ""

        if mode == "music":
            self.audio.start()
        else:
            self.audio.stop()

        if mode == "default":
            return s["default_color"]

        if mode == "static":
            rgb = c1

        elif mode == "breathe":
            k = (math.sin(t * speed * 2) + 1) / 2
            rgb = scale(c1, 0.05 + 0.95 * k)

        elif mode == "rainbow":
            rgb = hsv(t * speed * 0.1)

        elif mode == "reactive":
            # Flashes color2 on every key press, then fades back to color
            if presses:
                self.flash = 1.0
            self.flash = max(0.0, self.flash - dt * speed * 1.5)
            rgb = mix(c1, c2, self.flash)

        elif mode == "wave":
            # A stone dropped in water: every position on the keyboard has a
            # color (left red .. right purple). A wave starts at the pressed
            # key and runs toward the long side of the keyboard; the keyboard
            # takes the color of the position the wave reached. So the color
            # flows from the key's color into its neighbors' colors. (Showing
            # both directions at once mixes the colors into gray.)
            for code in presses:
                x = KEY_COLUMNS.get(code, random.random() * 0.8)
                self.ripples.append((t, x, 1 if x < 0.475 else -1))
            self.ripples = self.ripples[-6:]
            rgb = scale(c1, 0.12)
            alive = []
            for start, x, direction in self.ripples:
                age = (t - start) * speed
                pos = x + direction * age * 0.5
                env = math.exp(-age * 0.8) * (0.7 + 0.3 * math.exp(-age * 6))
                if not 0 <= pos <= 0.95 or env < 0.02:
                    continue
                alive.append((start, x, direction))
                # fade out softly near the edge
                edge = min(1.0, (pos if direction < 0 else 0.95 - pos) / 0.1)
                rgb = [rgb[i] + hsv(pos * 0.85)[i] * env * edge for i in range(3)]
            self.ripples = alive

        elif mode == "combo":
            # Combo counter: typing without pausing raises the combo and the
            # color heats up step by step (main -> 2nd -> yellow -> orange ->
            # red -> white hot); at 200 "fire mode" cycles the rainbow. It
            # fades when you stop.
            now = time.time()
            if presses:
                if now - self.last_key > COMBO_TIMEOUT:
                    self.combo = 0.0
                self.combo += len(presses)
                self.last_key = now
                self.pulse = 1.0
            elif now - self.last_key > COMBO_TIMEOUT:
                self.combo = max(0.0, self.combo - dt * max(15, self.combo))
            self.pulse = max(0.0, self.pulse - dt * 7)
            self.key_times = [k for k in self.key_times if now - k < 5] + [now] * len(presses)

            tiers = [(0, c1), (15, c2), (40, [255, 220, 0]), (70, [255, 110, 0]),
                     (110, [255, 0, 0]), (160, [255, 190, 230])]
            if self.combo >= 200:
                rgb = hsv(t * 0.8)
            else:
                for (a, ca), (b, cb) in zip(tiers, tiers[1:] + [(200, tiers[-1][1])]):
                    if self.combo < b:
                        rgb = mix(ca, cb, (self.combo - a) / (b - a))
                        break
            level = 0.3 + 0.7 * min(1.0, self.combo / 30)
            rgb = mix(scale(rgb, level), [255, 255, 255], self.pulse * 0.25)

            wpm = len(self.key_times) / 5 * 12
            self.info = (("🔥 FIRE MODE · " if self.combo >= 200 else "")
                         + f"Combo x{int(self.combo)} · {wpm:.0f} wpm")

        elif mode == "music":
            a = self.audio
            a.beat = max(0.0, a.beat - dt * 4)
            base = mix(c1, c2, a.level)
            rgb = mix(scale(base, 0.08 + 0.92 * a.level), [255, 255, 255], a.beat * 0.35)
            self.info = ("Volume " + "▮" * round(a.level * 10) if a.available
                         else "No sound output found")

        elif mode == "fire":
            # Flickering flame: random soft changes between red, orange and yellow
            for i in range(2):
                self.fire[i] += (random.random() - self.fire[i]) * min(1.0, dt * speed * 3)
            heat = self.fire[0]
            rgb = scale(mix([255, 20, 0], [255, 150, 10], heat), 0.45 + 0.55 * self.fire[1])

        elif mode == "screen":
            # The screen's average color (the window captures and sends it); smooth blend
            k = min(1.0, dt * (2 + speed * 6))
            self.screen_shown = mix(self.screen_shown, self.screen, k)
            rgb = self.screen_shown

        elif mode == "candle":
            # Warm candle light: mostly calm, now and then a short flicker and dip
            if t >= self.candle[1]:
                self.candle[1] = t + random.uniform(0.05, 0.25) / speed
                dip = random.random() < 0.08
                self.candle[2] = random.uniform(0.25, 0.5) if dip else random.uniform(0.75, 1.0)
            self.candle[0] += (self.candle[2] - self.candle[0]) * min(1.0, dt * 8)
            v = self.candle[0]
            rgb = scale(mix([255, 70, 0], [255, 140, 30], v), v)

        elif mode == "storm":
            # Random lightning on night blue, sometimes a double strike
            if t >= self.next_storm:
                self.lightning.append(t)
                if random.random() < 0.5:
                    self.lightning.append(t + random.uniform(0.12, 0.3))
                self.next_storm = t + random.uniform(2.5, 9) / max(0.3, speed)
            rgb = [4, 8, 40]
            for start in self.lightning:
                age = t - start
                if 0 <= age:
                    k = math.exp(-age * 9)
                    rgb = mix(rgb, [210, 220, 255], k)
            self.lightning = [s0 for s0 in self.lightning if t - s0 < 1.0]

        elif mode == "underwater":
            # Underwater: drifting, shimmering light between blue and turquoise
            x = t * speed * 0.6
            k = (math.sin(x) + math.sin(x * 1.37 + 2.1) + 2) / 4
            shimmer = (math.sin(x * 4.1) * math.sin(x * 2.9 + 1) + 1) / 2
            rgb = scale(mix([0, 40, 200], [0, 200, 190], k), 0.55 + 0.45 * shimmer)

        elif mode == "timeofday":
            lt = time.localtime()
            h = lt.tm_hour + lt.tm_min / 60
            for (a, ca), (b, cb) in zip(DAY_STOPS, DAY_STOPS[1:]):
                if a <= h < b:
                    rgb = mix(ca, cb, (h - a) / (b - a))
                    break
            self.info = time.strftime("%H:%M")

        elif mode == "stars":
            # Random stars that light up and fade over a dim main color
            if random.random() < dt * speed * 1.5:
                self.stars.append([1.0, random.random()])
            rgb = scale(c1, 0.12)
            for star in self.stars:
                star[0] -= dt * speed * 0.9
                col = mix(c2, [255, 255, 255], star[1] * 0.5)
                k = max(0.0, star[0]) ** 2
                rgb = [rgb[i] + col[i] * k for i in range(3)]
            self.stars = [st for st in self.stars if st[0] > 0]

        elif mode == "heartbeat":
            # Heartbeat: double beat (lub-dub); speed sets the pulse
            bpm = 45 + s["speed"] * 0.6
            p = (t * bpm / 60) % 1.0
            k = math.exp(-((p - 0.08) / 0.05) ** 2) + 0.6 * math.exp(-((p - 0.3) / 0.06) ** 2)
            rgb = scale(c1, 0.08 + 0.92 * min(1.0, k))
            self.info = f"{bpm:.0f} bpm"

        elif mode == "aurora":
            # Northern lights: slow flow between two colors
            x = t * speed * 0.15
            k = (math.sin(x) + math.sin(x * 1.7 + 1.3) + 2) / 4
            v = 0.55 + 0.45 * (math.sin(x * 2.3 + 0.7) + 1) / 2
            h1 = colorsys.rgb_to_hsv(*[c / 255 for c in c1])[0]
            shift = 0.06 * math.sin(x * 0.6)
            rgb = scale(mix(hsv(h1 + shift), c2, k), v)

        elif mode == "police":
            # Red / blue double flash
            p = (t * speed * 0.6) % 1.0
            half = p < 0.5
            q = (p % 0.5) / 0.5
            on = q < 0.15 or 0.25 < q < 0.4
            rgb = ([255, 0, 0] if half else [0, 40, 255]) if on else [0, 0, 0]

        else:
            rgb = c1

        b = s["brightness"] / 100
        return [min(255, c) * b for c in rgb]

    def run(self):
        running = True

        def stop(*_):
            nonlocal running
            running = False

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)

        start = last = time.monotonic()
        pending = False   # a change held back by the frame limit: draw it next frame
        while running:
            self.out.connect()
            watch = ([self.server] + [e[0] for e in self.clients]
                     + self.out.files + self.audio.files)
            try:
                animated = (self.active and self.state["enabled"]
                            and not self.state["off"]
                            and self.state["mode"] not in STATIC_MODES)
                timeout = 1 / FPS if animated or pending else IDLE_TIMEOUT
                ready, _, _ = select.select(watch, [], [], timeout)
            except InterruptedError:
                continue
            self.handle_clients(ready)
            self.audio.read(ready)
            presses = self.out.read(ready)
            now = time.monotonic()
            if presses:
                self.push_presses(presses)
            if now - last < 1 / FPS and not presses:
                pending = pending or bool(ready)
                continue
            pending = False
            if not self.state["enabled"]:
                # App off: the default color is written once (the same color
                # is not written again), then the keyboard is left alone
                self.audio.stop()
                self.info = "App off"
                self.out.write(self.state["default_color"])
            elif self.active and self.state["off"]:
                # Light off: no effect, the keyboard is dark
                self.audio.stop()
                self.info = "Light off"
                self.out.write([0, 0, 0])
            elif self.active:
                self.out.write(self.frame(now - start, now - last, presses))
            else:
                # Window closed: no effect, the keyboard is in the default color
                self.audio.stop()
                self.info = "Window closed · default color"
                self.out.write(self.state["default_color"])
            if self.active and not self.out.names:
                self.info = ("No keyboard chosen" if self.out.rgb_devices()
                             else "No RGB keyboard found")
            last = now

        # On the way out (for example at shutdown) leave the keyboard in the default color
        self.out.write(self.state["default_color"])
        self.audio.stop()
        self.server.close()
        if SOCK_PATH:
            os.unlink(SOCK_PATH)


def ipc_socket():
    """A connection to the service: Unix socket on Linux, local TCP on Windows."""
    if WINDOWS:
        return socket.create_connection(("127.0.0.1", IPC_PORT), timeout=2)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(2)
    try:
        s.connect(SOCK_PATH)
    except OSError:
        s.close()
        raise
    return s


def already_running():
    try:
        ipc_socket().close()
        return True
    except OSError:
        return False


def main():
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        sys.exit("keyboard_rgbd must not run as root (the root work is in keyboard_gate.py)")
    if already_running():
        sys.exit(0)
    Daemon().run()


if __name__ == "__main__":
    main()
