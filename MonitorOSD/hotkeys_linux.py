"""hotkeys.py'nin Linux (GNOME) karşılığı.

Wayland'de bir uygulama kendi başına genel kısayol kaydedemez. Bu yüzden config.json'daki kısayollar
GNOME'un "Özel kısayollar"ına (Ayarlar > Klavye > Klavye kısayolları > Özel kısayollar) yazılır;
GNOME tuşa basılınca linux/osdctl.py'yi çalıştırır, o da çalışan MonitorOSD'ye yerel soketten haber
verir. X11 oturumunda da aynı şekilde çalışır. Kısayollar uygulama her açıldığında config.json'a göre
eşitlenir; MonitorOSD'nin kendi eklemedikleri hiçbir kısayola dokunulmaz.
"""

import os
import shlex
import sys
import threading

import config

try:
    from gi.repository import Gio
except Exception:
    Gio = None

MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM = MEDIA_KEYS + ".custom-keybinding"
BASE = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
PREFIX = BASE + "monitorosd-"
# Aynı tuşu kullanıyor olabilecek GNOME kısayol şemaları (çakışma denetimi için)
OTHER_SCHEMAS = ("org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings",
                 "org.gnome.mutter.keybindings", "org.gnome.mutter.wayland.keybindings", MEDIA_KEYS)

LABELS = {"brightness_up": "parlaklık +", "brightness_down": "parlaklık -",
          "next_profile": "sonraki profil", "keep_input": "yeni girişi koru"}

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
    """'ctrl+alt+up' -> 'Ctrl+Alt+↑' (hotkeys.py ile aynı)"""
    return "+".join(SYMBOLS.get(p, p.capitalize()) for p in combo.lower().replace(" ", "").split("+"))


def accel(combo):
    """'ctrl+alt+up' -> '<Control><Alt>Up' ya da geçersizse None."""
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
    """GTK kısayol yazısını karşılaştırılabilir hale getirir: (değiştiriciler, tuş)."""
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
    """{ad: başka GNOME kısayolunun adı} — aynı tuşu GNOME'un kendi kısayolu da kullanıyorsa."""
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
    """config.json'daki kısayolları GNOME'a yazar. (kaydedilemeyenler, açıklama) döndürür."""
    if _schema(MEDIA_KEYS) is None or _schema(CUSTOM) is None:
        return [c for c in bindings.values() if c], "GNOME kısayol ayarları bulunamadı"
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
        if path not in new:                              # config.json'dan çıkarılmış kısayol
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
        note = "GNOME'un kendi kısayoluyla çakışıyor: " + ", ".join(
            "%s (%s)" % (pretty(bindings[n]), clash[n]) for n in clash)
    return failed, note


def remove_all():
    """MonitorOSD'nin eklediği bütün GNOME kısayollarını siler (kaldırma betiği kullanır)."""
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
    """Windows'taki Hotkeys ile aynı arayüz. Tuş olayları buraya değil, soket üzerinden
    monitorosd.pyw'ye gelir (osdctl.py); bu sınıf sadece GNOME'a kaydı yapar."""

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
        except Exception as exc:                          # GNOME ayarları beklenmedik durumda
            self.failed, self.note = [c for c in self._bindings.values() if c], str(exc)
        self.ready.set()

    def stop(self):
        self.ready.wait(2)
