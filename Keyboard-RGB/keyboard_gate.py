"""Keyboard RGB gate: the only part of the app that runs as root.

It does only two things:
  1. Forwards key presses (key codes only, never text) from the keyboards to
     its clients, for the reactive effects and the live preview.
  2. On supported HP Victus laptops (EC_MODELS), writes the color the client
     sends to the embedded controller (EC). On any other computer it never
     touches the EC: the same EC address means something else there.
When the last client leaves, or the gate stops, it writes the default color
the client sent (EC laptops only).

This file is not run from the user's folder: install.sh embeds it in the
systemd unit (/etc/systemd/system/keyboard-rgb-gate.service, owned by root).
Changing the file here has no effect until install.sh runs again.

Protocol (/run/keyboard-rgb-gate.sock, one JSON object per line):
  client -> gate: {"rgb": [r, g, b]}  {"default": [r, g, b]}
  gate -> client: {"ec": true|false} once on connect, then {"press": [key codes]}
"""

import json
import os
import select
import signal
import socket
import struct
import subprocess
import sys
import time

# Laptop models whose keyboard color is at EC addresses 0x08-0x0A (R, G, B),
# as /sys/class/dmi/id/product_name names them. Only models tested on real
# hardware belong here: on other models these addresses control other things.
EC_MODELS = {"Victus by HP Gaming Laptop 16-s0xxx"}
EC_PATH = "/sys/kernel/debug/ec/ec0/io"
EC_OFFSET = 0x08
SOCK_PATH = "/run/keyboard-rgb-gate.sock"
MAX_LINE = 256   # a client that sends longer lines is dropped
MAX_KEYBOARDS = 8

EVENT_FMT = "llHHi"
EVENT_SIZE = struct.calcsize(EVENT_FMT)
EV_KEY = 1
# a device counts as a keyboard if it has these keys (A, Z, Space, Enter)
KEYBOARD_KEYS = (30, 44, 57, 28)
LONG_BITS = 64 if sys.maxsize > 2 ** 32 else 32


def product_name():
    try:
        with open("/sys/class/dmi/id/product_name") as f:
            return f.read().strip()
    except OSError:
        return ""


class EC:
    """Keyboard color in the EC of a supported HP Victus laptop."""

    def __init__(self):
        # ec_sys must be loaded with write support to change the EC
        subprocess.run(["/sbin/modprobe", "-r", "ec_sys"], stderr=subprocess.DEVNULL)
        subprocess.run(["/sbin/modprobe", "ec_sys", "write_support=1"], check=True)
        self.f = open(EC_PATH, "r+b", buffering=0)
        self.last = None
        self.resync = 0.0

    def write(self, rgb):
        if rgb == self.last:
            return
        # Every byte is a separate EC transaction (~3 ms): only the changed
        # channels are written. Once a second all three are written, in case
        # the EC reset the color itself (for example after sleep).
        lo, hi = 0, 2
        now = time.monotonic()
        if self.last and now < self.resync:
            while rgb[lo] == self.last[lo]:
                lo += 1
            while rgb[hi] == self.last[hi]:
                hi -= 1
        else:
            self.resync = now + 1.0
        self.f.seek(EC_OFFSET + lo)
        self.f.write(bytes(rgb[lo:hi + 1]))
        self.last = rgb


def has_keys(bitmask, codes):
    """Whether the hex KEY bitmask of /proc/bus/input/devices has every code."""
    words = [int(w, 16) for w in bitmask.split()][::-1]   # least significant first
    for code in codes:
        i, bit = divmod(code, LONG_BITS)
        if i >= len(words) or not words[i] >> bit & 1:
            return False
    return True


class Keyboards:
    """Listens to key presses (press events only) of every keyboard."""

    def __init__(self):
        self.files = []
        self.next_scan = 0.0

    def scan(self):
        """Every 10 seconds: picks up keyboards plugged in or removed."""
        if time.monotonic() < self.next_scan:
            return
        self.next_scan = time.monotonic() + 10
        try:
            with open("/proc/bus/input/devices") as f:
                text = f.read()
        except OSError:
            return
        wanted = []
        for block in text.split("\n\n"):
            handlers, keys = [], ""
            for line in block.splitlines():
                if line.startswith("H: Handlers="):
                    handlers = line[12:].split()
                elif line.startswith("B: KEY="):
                    keys = line[7:]
            ev = [h for h in handlers if h.startswith("event")]
            if ev and keys and has_keys(keys, KEYBOARD_KEYS):
                wanted.append("/dev/input/" + ev[0])
        wanted = wanted[:MAX_KEYBOARDS]
        if sorted(f.name for f in self.files) == sorted(wanted):
            return
        for f in self.files:
            f.close()
        self.files = []
        for path in wanted:
            try:
                self.files.append(open(path, "rb", buffering=0))
            except OSError:
                pass

    def read_presses(self, ready):
        codes = []
        for f in list(self.files):
            if f not in ready:
                continue
            try:
                data = os.read(f.fileno(), EVENT_SIZE * 64)
            except OSError:
                data = b""
            if not data:   # keyboard unplugged
                self.files.remove(f)
                f.close()
                self.next_scan = 0.0
                continue
            for i in range(0, len(data) - EVENT_SIZE + 1, EVENT_SIZE):
                _, _, typ, code, value = struct.unpack_from(EVENT_FMT, data, i)
                if typ == EV_KEY and value == 1:
                    codes.append(code)
        return codes


def color(val):
    """A tuple if val is a valid [r, g, b], otherwise None."""
    if (isinstance(val, list) and len(val) == 3
            and all(isinstance(c, int) and 0 <= c <= 255 for c in val)):
        return tuple(val)
    return None


def main():
    ec = EC() if product_name() in EC_MODELS else None
    kbd = Keyboards()
    default = (10, 40, 200)
    clients = {}   # socket -> unread buffer
    hello = json.dumps({"ec": ec is not None}).encode() + b"\n"

    if os.path.exists(SOCK_PATH):
        os.unlink(SOCK_PATH)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(SOCK_PATH)
    # Only root and the group of the user who installed the app may connect
    os.chmod(SOCK_PATH, 0o660)
    os.chown(SOCK_PATH, 0, int(os.environ["KEYBOARD_RGB_GID"]))
    server.listen(4)
    server.setblocking(False)

    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    while running:
        kbd.scan()
        try:
            ready, _, _ = select.select([server] + list(clients) + kbd.files, [], [], 10)
        except InterruptedError:
            continue
        if server in ready:
            try:
                conn, _ = server.accept()
                conn.setblocking(False)
                conn.send(hello)
                clients[conn] = b""
            except OSError:
                pass
        for conn in [c for c in clients if c in ready]:
            try:
                data = conn.recv(4096)
            except OSError:
                data = b""
            buf = clients.get(conn, b"") + data
            if not data or len(buf) > MAX_LINE * 16:
                conn.close()
                del clients[conn]
                if not clients and ec:
                    ec.write(default)   # the app closed: default color
                continue
            *lines, buf = buf.split(b"\n")
            clients[conn] = buf
            for line in lines:
                if len(line) > MAX_LINE:
                    continue
                try:
                    cmd = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(cmd, dict):
                    continue
                if color(cmd.get("default")):
                    default = color(cmd["default"])
                if ec and color(cmd.get("rgb")):
                    ec.write(color(cmd["rgb"]))
        presses = kbd.read_presses(ready)
        if presses and clients:
            msg = json.dumps({"press": presses}).encode() + b"\n"
            for conn in list(clients):
                try:
                    conn.send(msg)
                except OSError:
                    pass   # full or gone: a gone client is dropped on its next read

    # On the way out (for example at shutdown) leave the keyboard in the default color
    if ec:
        ec.write(default)
    server.close()
    os.unlink(SOCK_PATH)


main()
