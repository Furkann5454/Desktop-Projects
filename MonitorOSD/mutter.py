"""Linux (GNOME): display configuration through Mutter's org.gnome.Mutter.DisplayConfig D-Bus interface.

The GNOME counterpart of the DisplayConfig / ChangeDisplaySettingsEx calls on Windows. GNOME Settings >
Displays uses the same interface; it works the same in X11 and Wayland sessions. Needs python3-gi (Gio).

For persistent changes GNOME may open its own "Keep changes?" dialog; if not confirmed it goes back to
the old setting after ~20 s (same as in GNOME Settings).
"""

import logging
import threading
import time

log = logging.getLogger("monitorosd")

try:
    from gi.repository import Gio, GLib
except Exception:              # no gi (not GNOME, or package missing): display settings are not shown
    Gio = GLib = None

_NAME = "org.gnome.Mutter.DisplayConfig"
_PATH = "/org/gnome/Mutter/DisplayConfig"
_CACHE_SECONDS = 0.5
_VERIFY, _TEMPORARY, _PERSISTENT = 0, 1, 2

# Monitor property in GetCurrentState -> its name and type in ApplyMonitorsConfig (settings that are not
# changed, e.g. HDR turned on in GNOME, are sent back unchanged on every apply).
_KEEP_PROPS = {"color-mode": ("color-mode", "u"), "is-underscanning": ("underscanning", "b"),
               "rgb-range": ("rgb-range", "u")}

_lock = threading.Lock()
_cache = (0.0, None)
_bus = None


class Mode:
    def __init__(self, raw):
        self.id, self.width, self.height, self.refresh, self.preferred_scale, scales, props = raw
        self.scales = list(scales)
        self.current = bool(props.get("is-current"))
        self.preferred = bool(props.get("is-preferred"))

    @property
    def hz(self):
        return int(round(self.refresh))


class Monitor:
    def __init__(self, raw):
        spec, modes, props = raw
        self.spec = tuple(spec)
        self.connector, self.vendor, self.product, self.serial = spec
        self.modes = [Mode(m) for m in modes]
        self.props = dict(props)
        self.builtin = bool(props.get("is-builtin"))
        self.name = props.get("display-name") or self.product

    @property
    def current(self):
        return next((m for m in self.modes if m.current), None)

    @property
    def preferred(self):
        return next((m for m in self.modes if m.preferred), self.modes[0] if self.modes else None)


class Logical:
    def __init__(self, raw):
        self.x, self.y, self.scale, self.transform, self.primary, specs, _props = raw
        self.connectors = [spec[0] for spec in specs]


class State:
    def __init__(self, raw):
        self.serial, monitors, logical, props = raw
        self.props = dict(props)
        self.monitors = {}
        for item in monitors:
            monitor = Monitor(item)
            self.monitors[monitor.connector] = monitor
        self.logical = [Logical(item) for item in logical]

    def logical_of(self, connector):
        return next((lm for lm in self.logical if connector in lm.connectors), None)

    def active(self, connector):
        return self.logical_of(connector) is not None

    def builtin(self):
        return next((m for m in self.monitors.values() if m.builtin), None)

    def externals(self):
        return [m for m in self.monitors.values() if not m.builtin]

    def logical_size(self, lm, modes=None):
        """Size of the logical monitor on the desktop (scale and orientation included)."""
        modes = modes or {}
        monitor = self.monitors[lm.connectors[0]]
        mode = modes.get(monitor.connector) or monitor.current or monitor.preferred
        width, height = mode.width, mode.height
        if lm.transform % 2:
            width, height = height, width
        if self.props.get("layout-mode", 1) == 1:            # 1 = logical (scaled) layout
            width, height = width / lm.scale, height / lm.scale
        return int(round(width)), int(round(height))


def _connection():
    global _bus
    if _bus is None:
        _bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    return _bus


def _call(method, args=None, timeout=5000):
    if Gio is None:
        return None
    try:
        reply = _connection().call_sync(_NAME, _PATH, _NAME, method, args, None,
                                        Gio.DBusCallFlags.NONE, timeout, None)
        return reply.unpack()
    except Exception as exc:                    # GLib.Error: no Mutter / configuration rejected
        log.info("Mutter %s failed: %s", method, exc)
        return None


def available():
    return state() is not None


def state(fresh=False):
    """The current display configuration (State), or None without GNOME/Mutter. Cached briefly."""
    global _cache
    with _lock:
        stamp, cached = _cache
        if not fresh and cached is not None and time.monotonic() - stamp < _CACHE_SECONDS:
            return cached
        raw = _call("GetCurrentState")
        current = State(raw) if raw else None
        _cache = (time.monotonic(), current)
        return current


def _forget():
    global _cache
    with _lock:
        _cache = (0.0, None)


def _monitor_props(monitor, extra=None):
    props = {}
    for source, (name, kind) in _KEEP_PROPS.items():
        if source in monitor.props:
            props[name] = GLib.Variant(kind, monitor.props[source])
    for name, (kind, value) in (extra or {}).items():
        props[name] = GLib.Variant(kind, value)
    return props


def _pack(layout, old, new, axis):
    """Re-packs a single row (axis 0: side by side, 1: stacked) with the new sizes, without gaps.
    The offset on the other axis (e.g. the laptop 202 px lower than the monitor) is kept, but clamped so it
    overlaps its neighbour by at least 1 pixel (Mutter rejects screens that do not touch).
    False if the old layout is not really a single row."""
    a, b = ("x", "y") if axis == 0 else ("y", "x")
    items = sorted(layout, key=lambda i: i[a])
    for first, second in zip(items, items[1:]):
        if first[a] + old[id(first)][axis] != second[a]:
            return False
    position, previous = items[0][a], None
    for item in items:
        item[a] = position
        position += new[id(item)][axis]
        if previous is not None:
            low = previous[b] - new[id(item)][1 - axis] + 1
            high = previous[b] + new[id(previous)][1 - axis] - 1
            item[b] = min(max(item[b], low), high)
        previous = item
    return True


def _relayout(current, layout, sizes, old_sizes):
    """After screens change size, re-aligns a single-row layout (side by side or stacked) without gaps.
    More complex layouts are left alone (Mutter rejects them if invalid)."""
    if len(layout) < 2:
        return
    if _pack(layout, old_sizes, sizes, 0) or _pack(layout, old_sizes, sizes, 1):
        left, top = min(i["x"] for i in layout), min(i["y"] for i in layout)
        for item in layout:                       # Mutter wants the leftmost/topmost screen at 0
            item["x"] -= left
            item["y"] -= top


def _send(current, layout, method=_PERSISTENT):
    """layout: [{"x","y","scale","transform","primary","monitors": [(connector, mode id, {property})]}]"""
    logical = [(int(i["x"]), int(i["y"]), float(i["scale"]), int(i["transform"]), bool(i["primary"]),
                [(c, mode_id, props) for c, mode_id, props in i["monitors"]]) for i in layout]
    props = {}
    if current.props.get("supports-changing-layout-mode") and "layout-mode" in current.props:
        props["layout-mode"] = GLib.Variant("u", current.props["layout-mode"])
    args = GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (current.serial, method, logical, props))
    return _call("ApplyMonitorsConfig", args) is not None


def apply(layout):
    """Has Mutter verify it first, then applies it persistently if valid. True on success."""
    current = state(fresh=True)
    if current is None:
        return False
    ok = _send(current, layout, _VERIFY) and _send(current, layout, _PERSISTENT)
    _forget()
    return ok


def layout_from(current, modes=None, transforms=None, extra_props=None):
    """Copies the current layout; modes {connector: Mode}, transforms {connector: orientation} and
    extra_props {connector: {name: (type, value)}} replace what they give."""
    modes, transforms, extra_props = modes or {}, transforms or {}, extra_props or {}
    layout, sizes, old_sizes = [], {}, {}
    for lm in current.logical:
        scale, transform = lm.scale, lm.transform
        monitors = []
        for connector in lm.connectors:
            monitor = current.monitors[connector]
            mode = modes.get(connector) or monitor.current or monitor.preferred
            if connector in transforms:
                transform = transforms[connector]
            if not any(abs(s - scale) < 0.01 for s in mode.scales):
                scale = mode.preferred_scale             # the new resolution does not support the old scale
            monitors.append((connector, mode.id, _monitor_props(monitor, extra_props.get(connector))))
        item = {"x": lm.x, "y": lm.y, "scale": scale, "transform": transform, "primary": lm.primary,
                "monitors": monitors}
        probe = Logical((lm.x, lm.y, scale, transform, lm.primary, [(c, "", "", "") for c in lm.connectors], {}))
        sizes[id(item)] = current.logical_size(probe, modes)
        old_sizes[id(item)] = current.logical_size(lm)
        layout.append(item)
    if modes or transforms:
        _relayout(current, layout, sizes, old_sizes)
    return layout
