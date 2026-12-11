"""Linux (GNOME) counterpart of sysinfo.py: same functions, same return formats.

Display modes and the screen layout come from Mutter's D-Bus interface (mutter.py), the screen-off
delay from a GNOME setting (org.gnome.desktop.session idle-delay), the audio output from
PulseAudio/PipeWire (pactl). "device" is Mutter's connector name (e.g. "DP-1", "HDMI-1", "eDP-1") instead
of Windows' \\\\.\\DISPLAYn. Windows-only settings (HDR video streaming) do not exist on Linux: reading
returns None, writing False.
"""

import glob
import os
import subprocess

import mutter

try:
    from gi.repository import Gio
except Exception:
    Gio = None


def _monitor(device):
    current = mutter.state()
    if current is None or not device:
        return None, None, None
    monitor = current.monitors.get(device)
    return current, monitor, current.logical_of(device) if monitor else None


def current_mode(device):
    """Connector -> (width, height, hz) or None. In portrait, width and height are swapped (as on Windows)."""
    current, monitor, lm = _monitor(device)
    mode = monitor.current if monitor else None
    if not mode or not lm:
        return None
    width, height = mode.width, mode.height
    if lm.transform % 2:
        width, height = height, width
    return width, height, mode.hz


def refresh_rates(device):
    """Refresh rates supported at the current resolution (ascending)."""
    current, monitor, lm = _monitor(device)
    mode = monitor.current if monitor else None
    if not mode or not lm:
        return []
    return sorted({m.hz for m in monitor.modes if (m.width, m.height) == (mode.width, mode.height) and m.hz > 1})


def _pick(monitor, width, height, hz=None):
    """The mode closest to the wanted rate at the given resolution (landscape or portrait)."""
    want = (max(width, height), min(width, height))
    modes = [m for m in monitor.modes if (max(m.width, m.height), min(m.width, m.height)) == want]
    if not modes:
        return None
    if hz is None:
        hz = monitor.current.hz if monitor.current else max(m.hz for m in modes)
    exact = [m for m in modes if m.hz == int(hz)]
    if exact:
        return next((m for m in exact if m.current), exact[0])
    return min(modes, key=lambda m: (abs(m.hz - int(hz)), -m.hz))


def set_refresh(device, hz):
    current, monitor, lm = _monitor(device)
    if not monitor or not lm or not monitor.current:
        return False
    mode = _pick(monitor, monitor.current.width, monitor.current.height, hz)
    if mode is None or mode.hz != int(hz):
        return False
    return mutter.apply(mutter.layout_from(current, modes={device: mode}))


def resolutions(device):
    """Supported resolutions, largest first: [(width, height)] (in landscape)."""
    current, monitor, lm = _monitor(device)
    if not monitor or not lm:
        return []
    found = {(max(m.width, m.height), min(m.width, m.height)) for m in monitor.modes}
    return sorted((r for r in found if r[0] >= 1280), key=lambda r: r[0] * r[1], reverse=True)


def orientation(device):
    """0 landscape, 1 portrait, 2 landscape (flipped), 3 portrait (flipped), or None."""
    current, monitor, lm = _monitor(device)
    return lm.transform % 4 if lm else None


def set_mode(device, width=None, height=None, hz=None, orient=None):
    """Resolution / refresh rate / orientation; anything not given is kept. Resolution is given in landscape."""
    current, monitor, lm = _monitor(device)
    if not monitor or not lm or not monitor.current:
        return False
    if width is None:
        width, height = monitor.current.width, monitor.current.height
    mode = _pick(monitor, width, height, hz)
    if mode is None:
        return False
    transforms = {} if orient is None else {device: int(orient)}
    return mutter.apply(mutter.layout_from(current, modes={device: mode}, transforms=transforms))


# ---- screens on the desktop and the screen layout --------------------------------------
def device_of(model):
    """The connector name (e.g. 'eDP-1') if the laptop's own screen is on the desktop, else None."""
    current = mutter.state()
    builtin = current.builtin() if current and model else None
    return builtin.connector if builtin and current.active(builtin.connector) else None


def projection(internal_model):
    """Screen layout: 'external' | 'extend' | 'clone' | 'internal', or None if unreadable."""
    current = mutter.state()
    if current is None:
        return None
    builtin = current.builtin()
    internal = builtin.connector if builtin and current.active(builtin.connector) else None
    external = [m.connector for m in current.externals() if current.active(m.connector)]
    if not internal:
        return "external"
    if not external:
        return "internal"
    together = current.logical_of(internal)
    return "clone" if any(c in together.connectors for c in external) else "extend"


def native_mode(model):
    """The laptop panel's own (native) resolution and refresh rate; readable while the screen is off too."""
    current = mutter.state()
    builtin = current.builtin() if current else None
    if builtin and builtin.preferred:
        return builtin.preferred.width, builtin.preferred.height, builtin.preferred.hz
    for path in glob.glob("/sys/class/drm/card*-eDP-*/edid") + glob.glob("/sys/class/drm/card*-LVDS-*/edid"):
        try:
            with open(path, "rb") as fh:
                edid = fh.read()
        except OSError:
            continue
        mode = edid_native_mode(edid)
        if mode:
            return mode
    return None


def edid_native_mode(edid):
    if len(edid) < 128:
        return None
    d = edid[54:72]                                   # first detailed timing = preferred mode
    clock = (d[0] | d[1] << 8) * 10000
    width, blank_w = d[2] | (d[4] & 0xF0) << 4, d[3] | (d[4] & 0x0F) << 8
    height, blank_h = d[5] | (d[7] & 0xF0) << 4, d[6] | (d[7] & 0x0F) << 8
    if clock and width and height:
        return width, height, round(clock / ((width + blank_w) * (height + blank_h)))
    return None


def set_projection(kind, laptop_side="left"):
    """Counterpart of Win+P on Windows: internal | clone | extend | external.
    laptop_side: for "Extend", the laptop screen goes left ("left") or right ("right") of the monitor."""
    current = mutter.state(fresh=True)
    if current is None:
        return False
    builtin = current.builtin()
    externals = current.externals()
    if not builtin or not externals:
        return False
    external = next((m for m in externals if current.active(m.connector)), externals[0])

    def mode_of(monitor):
        return monitor.current or monitor.preferred

    def single(monitor):
        mode = mode_of(monitor)
        lm = current.logical_of(monitor.connector)
        scale = lm.scale if lm else mode.preferred_scale
        return {"x": 0, "y": 0, "scale": scale, "transform": lm.transform if lm else 0, "primary": True,
                "monitors": [(monitor.connector, mode.id, mutter._monitor_props(monitor))]}

    if kind == "internal":
        layout = [single(builtin)]
    elif kind == "external":
        layout = [single(external)]
    elif kind == "extend":
        # Laptop and monitor side by side (config.json "laptop_side"); the monitor is primary.
        laptop, screen = single(builtin), single(external)
        laptop["primary"] = False
        left, right = (laptop, screen) if laptop_side == "left" else (screen, laptop)
        first = builtin if left is laptop else external
        probe = mutter.Logical((0, 0, left["scale"], left["transform"], False,
                                [(first.connector, "", "", "")], {}))
        right["x"] = current.logical_size(probe, {first.connector: mode_of(first)})[0]
        layout = [left, right]
    elif kind == "clone":
        # Duplicate: both screens as one logical screen at the same resolution (largest common one).
        sizes = {(m.width, m.height) for m in builtin.modes} & {(m.width, m.height) for m in external.modes}
        if not sizes:
            return False
        width, height = max(sizes, key=lambda s: s[0] * s[1])
        picks = [(monitor, max((m for m in monitor.modes if (m.width, m.height) == (width, height)),
                               key=lambda m: m.refresh)) for monitor in (builtin, external)]
        scales = set.intersection(*[{round(s, 2) for s in mode.scales} for _, mode in picks])
        layout = [{"x": 0, "y": 0, "scale": 1.0 if 1.0 in scales or not scales else min(scales),
                   "transform": 0, "primary": True,
                   "monitors": [(m.connector, mode.id, mutter._monitor_props(m)) for m, mode in picks]}]
    else:
        return False
    return mutter.apply(layout)


# ---- HDR video streaming: Windows only ----------------------------------------------------
def hdr_video():
    return None


def set_hdr_video(on):
    return False


# ---- screen-off delay (GNOME: Settings > Power > Screen Blank) ------------------------------
_SESSION = "org.gnome.desktop.session"


def _session_settings():
    if Gio is None:
        return None
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(_SESSION, True) is None:
        return None
    return Gio.Settings.new(_SESSION)


def screen_timeout():
    """Idle time before the screen turns off (seconds, 0 = never); None if unreadable."""
    settings = _session_settings()
    return settings.get_uint("idle-delay") if settings else None


def set_screen_timeout(seconds):
    settings = _session_settings()
    if settings is None:
        return False
    ok = settings.set_uint("idle-delay", int(seconds))
    Gio.Settings.sync()
    return bool(ok)


# ---- default audio output -------------------------------------------------------------------
def _pactl(*args):
    result = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=3,
                            env=dict(os.environ, LC_ALL="C"))
    return result.stdout if result.returncode == 0 else ""


def _eld_names(card_pci):
    """Names (ELD) of the monitors on HDMI/DP audio devices, e.g. ['G27Q20']."""
    names = []
    for eld in glob.glob("/proc/asound/card*/eld#*"):
        card = eld.split("/")[3]                         # "card1"
        try:
            device = os.path.realpath("/sys/class/sound/%s/device" % card)
            with open(eld, encoding="ascii", errors="replace") as fh:
                info = dict(line.split(None, 1) for line in fh.read().splitlines() if len(line.split(None, 1)) == 2)
        except OSError:
            continue
        if card_pci and card_pci not in device:
            continue
        if info.get("monitor_present", "").strip() == "1" and info.get("monitor_name"):
            names.append(info["monitor_name"].strip())
    return names


def default_audio_output():
    """Name of the default audio output (with the connected monitor's name for HDMI/DP) or None."""
    try:
        sink = _pactl("get-default-sink").strip()
        if not sink:
            return None
        description = sink
        block = None
        for line in _pactl("list", "sinks").splitlines():
            text = line.strip()
            if text.startswith("Name:"):
                block = text.split(":", 1)[1].strip()
            elif block == sink and text.startswith("Description:"):
                description = text.split(":", 1)[1].strip()
                break
    except (OSError, subprocess.SubprocessError):
        return None
    low = sink.lower()
    if "hdmi" in low or "displayport" in low:
        # alsa_output.pci-0000_01_00.1.hdmi-stereo -> 0000:01:00.1
        pci = None
        if ".pci-" in low:
            raw = low.split(".pci-", 1)[1].split(".", 1)[0]
            parts = raw.split("_")
            if len(parts) == 3:
                pci = "%s:%s:%s" % tuple(parts)
        names = _eld_names(pci)
        if names:
            description += " (" + ", ".join(names) + ")"
    return description
