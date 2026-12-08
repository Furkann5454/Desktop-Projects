"""Open Bar panel colors and the GNOME background: save, apply, restore."""
import json
import os

from gi.repository import Gio, GLib

OPENBAR_SCHEMAS = os.path.expanduser(
    "~/.local/share/gnome-shell/extensions/openbar@neuromorph/schemas")
OPENBAR_ID = "org.gnome.shell.extensions.openbar"

# Colors shown in the quick settings panel (Open Bar key -> label)
COLOR_KEYS = {
    "mscolor": "Accent color (active buttons, sliders)",
    "mbgcolor": "Panel background",
    "smbgcolor": "Button background",
    "mfgcolor": "Text and icon color",
    "mhcolor": "On hover",
    "mbcolor": "Border",
}
ALPHA_KEY = "mbgalpha"

# Reload triggers and counters: neither saved nor restored.
SKIP_KEYS = {"trigger-reload", "reloadstyle", "pause-reload", "import-export",
             "removestyle"}
BG_KEYS = ("picture-uri", "picture-uri-dark", "picture-options")


class Theme:
    def __init__(self):
        self.bg = Gio.Settings.new("org.gnome.desktop.background")
        self.ob = None
        if os.path.isdir(OPENBAR_SCHEMAS):
            source = Gio.SettingsSchemaSource.new_from_directory(
                OPENBAR_SCHEMAS, Gio.SettingsSchemaSource.get_default(), False)
            schema = source.lookup(OPENBAR_ID, False)
            if schema:
                self.ob = Gio.Settings.new_full(schema, None, None)
                self.ob_keys = [k for k in schema.list_keys()
                                if k not in SKIP_KEYS
                                and not k.startswith("count")]

    # ---- snapshot ------------------------------------------------------

    def snapshot(self):
        data = {"background": {k: self.bg.get_string(k) for k in BG_KEYS},
                "openbar": {}}
        if self.ob:
            for k in self.ob_keys:
                data["openbar"][k] = self.ob.get_value(k).print_(True)
        return data

    def save_snapshot(self, path):
        with open(path, "w") as f:
            json.dump(self.snapshot(), f, indent=1)

    def restore(self, path):
        with open(path) as f:
            data = json.load(f)
        for k, v in data.get("background", {}).items():
            if self.bg.get_string(k) != v:
                self.bg.set_string(k, v)
        if not self.ob:
            return
        changed = False
        self.ob.set_boolean("pause-reload", True)
        for k, text in data.get("openbar", {}).items():
            if k not in self.ob_keys:
                continue
            if self.ob.get_value(k).print_(True) != text:
                self.ob.set_value(k, GLib.Variant.parse(None, text))
                changed = True
        self.ob.set_boolean("pause-reload", False)
        if changed:
            self._reload()

    # ---- apply ---------------------------------------------------------

    def _reload(self):
        self.ob.set_boolean(
            "trigger-reload", not self.ob.get_boolean("trigger-reload"))
        Gio.Settings.sync()

    def get_color(self, key):
        return tuple(float(x) for x in self.ob.get_strv(key))

    def get_alpha(self):
        return self.ob.get_double(ALPHA_KEY)

    def apply_colors(self, colors, alpha=None):
        """colors: {key: (r, g, b)} — values between 0 and 1."""
        if not self.ob:
            return
        scheme = self.ob.get_string("color-scheme")
        prefix = "dark-" if scheme == "prefer-dark" else "light-"
        self.ob.set_boolean("pause-reload", True)
        for key, rgb in colors.items():
            value = [f"{c:.3f}" for c in rgb]
            self.ob.set_strv(key, value)
            if prefix + key in self.ob_keys:
                self.ob.set_strv(prefix + key, value)
        if alpha is not None:
            self.ob.set_double(ALPHA_KEY, alpha)
        self.ob.set_boolean("pause-reload", False)
        self._reload()
