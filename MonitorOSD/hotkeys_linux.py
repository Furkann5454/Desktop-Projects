"""Linux (GNOME) counterpart of hotkeys.py.

On Wayland an app cannot register global hotkeys by itself. So the hotkeys in config.json are written
into GNOME's custom shortcuts (Settings > Keyboard > Keyboard Shortcuts > Custom Shortcuts); when the key
is pressed GNOME runs linux/osdctl.py, which tells the running MonitorOSD over a local socket. It works
the same way in an X11 session. The shortcuts are synced with config.json every time the app starts;
shortcuts MonitorOSD did not add itself are never touched.
"""

import os
import shlex
import sys
import threading

import config
from i18n import t

try:
    from gi.repository import Gio
except Exception:
    Gio = None

MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM = MEDIA_KEYS + ".custom-keybinding"
BASE = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
PREFIX = BASE + "monitorosd-"
# GNOME shortcut schemas that may use the same key (for the clash check)
OTHER_SCHEMAS = ("org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings",
                 "org.gnome.mutter.keybindings", "org.gnome.mutter.wayland.keybindings", MEDIA_KEYS)

LABELS = {"brightness_up": t("brightness +"), "brightness_down": t("brightness -"),
          "next_profile": t("next profile"), "keep_input": t("keep new input")}

_MODS = {"ctrl": "<Control>", "control": "<Control>", "alt": "<Alt>", "shift": "<Shift>", "win": "<Super>",
         "super": "<Super>"}
_KEYS = {"up": "Up", "down": "Down", "left": "Left", "right": "Right", "pageup": "Page_Up",
         "pagedown": "Page_Down", "home": "Home", "end": "End", "space": "space", "plus": "plus",
         "minus": "minus", "enter": "Return"}
_KEYS.update({"f%d" % n: "F%d" % n for n in range(1, 13)})
_ALIASES = {"<ctrl>": "control", "<control>": "control", "<primary>": "control", "<alt>": "alt",
            "<mod1>": "alt", "<shift>": "shift", "<super>": "super", "<mod4>": "super"}


SYMBOLS = {"up": "↑", "down": "↓", "left": "←", "right": "→"}


def pretty(combo):
    """'ctrl+alt+up' -> 'Ctrl+Alt+↑' (same as hotkeys.py)"""
    return "+".join(SYMBOLS.get(p, p.capitalize()) for p in combo.lower().replace(" ", "").split("+"))


def accel(combo):
    """'ctrl+alt+up' -> '<Control><Alt>Up', or None if invalid."""
    mods, key = [], None
    for part in combo.lower().replace(" ", "").split("+"):
        if part in _MODS:
            mods.append(_MODS[part])
        elif part in _KEYS:
            key = _KEYS[part]
        elif len(part) == 1 and part.isascii() and part.isalnum():
            key = part
        else:
            return None
    return "".join(mods) + key if key else None


def _normal(text):
    """Makes a GTK accelerator comparable: (modifiers, key)."""
    mods, rest = set(), text.strip()
    while rest.startswith("<") and ">" in rest:
        token, rest = rest[:rest.index(">") + 1], rest[rest.index(">") + 1:]
        mods.add(_ALIASES.get(token.lower(), token.lower()))
    return frozenset(mods), rest.lower()


def _schema(name):
    if Gio is None:
        return None
    source = Gio.SettingsSchemaSource.get_default()
    return source.lookup(name, True) if source else None


def _conflicts(wanted):
    """{name: the other GNOME shortcut} — when one of GNOME's own shortcuts uses the same key."""
    found = {}
    for schema_name in OTHER_SCHEMAS:
        schema = _schema(schema_name)
        if schema is None:
            continue
        settings = Gio.Settings.new(schema_name)
        for key in schema.list_keys():
            kind = schema.get_key(key).get_value_type().dup_string()
            if kind == "as":
                values = settings.get_strv(key)
            elif kind == "s":
                values = [settings.get_string(key)]
            else:
                continue
            taken = {_normal(v) for v in values if v}
            for name, value in wanted.items():
                if _normal(value) in taken:
                    found.setdefault(name, "%s %s" % (schema_name.rsplit(".", 1)[-1], key))
    return found


def command(name):
    tool = os.path.join(config.app_dir(), "linux", "osdctl.py")
    return "%s -S %s hotkey %s" % (shlex.quote(sys.executable), shlex.quote(tool), name)


def sync(bindings):
    """Writes the hotkeys in config.json into GNOME. Returns (not registered, note)."""
    if _schema(MEDIA_KEYS) is None or _schema(CUSTOM) is None:
        return [c for c in bindings.values() if c], t("GNOME shortcut settings not found")
    wanted, failed = {}, []
    for name, combo in bindings.items():
        if not combo:
            continue
        value = accel(combo) if isinstance(combo, str) else None
        if value:
            wanted[name] = value
        else:
            failed.append(str(combo))
    media = Gio.Settings.new(MEDIA_KEYS)
    paths = list(media.get_strv("custom-keybindings"))
    ours = [p for p in paths if p.startswith(PREFIX)]
    keep = [p for p in paths if not p.startswith(PREFIX)]
    new = []
    for name, value in wanted.items():
        path = PREFIX + name.replace("_", "-") + "/"
        entry = Gio.Settings.new_with_path(CUSTOM, path)
        for key, text in (("name", "MonitorOSD: " + LABELS.get(name, name)), ("command", command(name)),
                          ("binding", value)):
            if entry.get_string(key) != text:
                entry.set_string(key, text)
        new.append(path)
    for path in ours:
        if path not in new:                              # hotkey removed from config.json
            entry = Gio.Settings.new_with_path(CUSTOM, path)
            for key in ("name", "command", "binding"):
                entry.reset(key)
    if keep + new != paths:
        media.set_strv("custom-keybindings", keep + new)
    Gio.Settings.sync()
    clash = _conflicts(wanted)
    failed += [b for n, b in bindings.items() if n in clash]
    note = None
    if clash:
        note = t("Clashes with a GNOME shortcut: ") + ", ".join(
            "%s (%s)" % (pretty(bindings[n]), clash[n]) for n in clash)
    return failed, note


def remove_all():
    """Deletes every GNOME shortcut MonitorOSD added (used by the uninstall script)."""
    if _schema(MEDIA_KEYS) is None or _schema(CUSTOM) is None:
        return
    media = Gio.Settings.new(MEDIA_KEYS)
    paths = list(media.get_strv("custom-keybindings"))
    for path in paths:
        if path.startswith(PREFIX):
            entry = Gio.Settings.new_with_path(CUSTOM, path)
            for key in ("name", "command", "binding"):
                entry.reset(key)
    media.set_strv("custom-keybindings", [p for p in paths if not p.startswith(PREFIX)])
    Gio.Settings.sync()


class Hotkeys(threading.Thread):
    """Same interface as Hotkeys on Windows. Key presses do not arrive here but at monitorosd.pyw over the
    socket (osdctl.py); this class only registers them with GNOME."""

    def __init__(self, bindings, callback):
        super().__init__(name="hotkeys", daemon=True)
        self._bindings = bindings
        self._callback = callback
        self.ready = threading.Event()
        self.failed = []
        self.note = None

    def run(self):
        try:
            self.failed, self.note = sync(self._bindings)
        except Exception as exc:                          # GNOME settings in an unexpected state
            self.failed, self.note = [c for c in self._bindings.values() if c], str(exc)
        self.ready.set()

    def stop(self):
        self.ready.wait(2)
