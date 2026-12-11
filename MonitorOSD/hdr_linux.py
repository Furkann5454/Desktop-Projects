"""Linux (GNOME) counterpart of hdr.py.

GNOME 48 and later turn HDR on and off with Mutter's "color-mode" monitor property (0 = SDR,
1 = BT.2100 / HDR); that is the HDR switch in GNOME Settings > Displays. Older GNOME does not have the
property: find() returns None and the panel does not show the HDR switch.

Windows' "SDR content brightness" call has no Linux counterpart. On monitors that lock their backlight
in HDR (models.py "hdr_locks_brightness") the brightness slider cannot work while HDR is on; the panel
says so (SDR_CONTROL). Auto colour management (ACM) is Windows-only.
"""

import mutter

SDR_CONTROL = False        # can SDR content brightness be set while HDR is on


def _monitor(target):
    current = mutter.state()
    monitor = current.monitors.get(target) if current and target else None
    return current, monitor


def available():
    """Does this GNOME know HDR (does Mutter report "supported-color-modes" on monitors)?
    If not (GNOME 47 and earlier, X11 session), the panel does not draw the HDR row at all."""
    current = mutter.state()
    return bool(current) and any("supported-color-modes" in m.props for m in current.monitors.values())


def find(device):
    """Connector name (on a GNOME that reports HDR) or None."""
    current, monitor = _monitor(device)
    if monitor is None or "supported-color-modes" not in monitor.props:
        return None
    return device


def supported(target):
    current, monitor = _monitor(target)
    return bool(monitor) and 1 in list(monitor.props.get("supported-color-modes", ()))


def is_on(target):
    current, monitor = _monitor(target)
    return bool(monitor) and monitor.props.get("color-mode") == 1


def set_on(target, on):
    current = mutter.state(fresh=True)
    if current is None or target not in current.monitors or not current.active(target):
        return False
    layout = mutter.layout_from(current, extra_props={target: {"color-mode": ("u", 1 if on else 0)}})
    return mutter.apply(layout)


def acm_supported(target):
    return False


def acm_on(target):
    return False


def set_acm(target, on):
    return False


def get_sdr(target):
    return None


def set_sdr(target, value):
    return False
