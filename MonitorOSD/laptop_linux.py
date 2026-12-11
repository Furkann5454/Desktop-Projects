"""laptop.py'nin Linux karşılığı: dizüstünün kendi ekranının parlaklığı /sys/class/backlight'tan.

Okuma dosyadan; yazma root gerektirmeyen systemd-logind çağrısıyla (Session.SetBrightness, GNOME'un
kendi parlaklık tuşlarının kullandığı yol). Model adı iç ekranın EDID'inden, Windows'takiyle aynı
biçimde (ör. "CMN162E"), böylece models.PANELS iki sistemde aynı çalışır.
"""

import glob
import logging
import os
import threading

import ddc_linux

log = logging.getLogger("monitorosd")

try:
    from gi.repository import Gio, GLib
except Exception:
    Gio = GLib = None

_PREFERENCE = {"firmware": 0, "platform": 1, "raw": 2}       # GNOME'un seçtiği sırayla


def _read(path):
    try:
        with open(path) as fh:
            return fh.read().strip()
    except OSError:
        return None


def _backlight():
    """Kullanılacak arka ışık klasörü (ör. /sys/class/backlight/intel_backlight) ya da None."""
    found = [p for p in glob.glob("/sys/class/backlight/*") if _read(os.path.join(p, "max_brightness"))]
    if not found:
        return None
    return min(found, key=lambda p: (_PREFERENCE.get(_read(os.path.join(p, "type")), 3), p))


def _panel_model():
    for path in glob.glob("/sys/class/drm/card*-eDP-*/edid") + glob.glob("/sys/class/drm/card*-LVDS-*/edid"):
        try:
            with open(path, "rb") as fh:
                info = ddc_linux.edid_info(fh.read())
        except OSError:
            continue
        if info:
            return info[0] + info[1]
    return None


def _set_raw(name, path, raw):
    """logind üzerinden (root gerekmez); olmazsa doğrudan dosyaya (yazma izni varsa)."""
    if Gio is not None:
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            bus.call_sync("org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
                          "org.freedesktop.login1.Session", "SetBrightness",
                          GLib.Variant("(ssu)", ("backlight", name, raw)), None,
                          Gio.DBusCallFlags.NONE, 3000, None)
            return
        except Exception as exc:
            log.info("logind SetBrightness başarısız, dosya deneniyor: %s", exc)
    with open(os.path.join(path, "brightness"), "w") as fh:
        fh.write(str(raw))


class Laptop:
    """notify(state) iş parçacığından çağrılır: {"present", "model", "brightness"}."""

    def __init__(self, notify):
        self._notify = notify
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._pending = None
        self._read = True
        self._stopping = False
        self.present = False
        self.model = None
        self.brightness = None
        self._thread = threading.Thread(target=self._loop, name="laptop-worker", daemon=True)

    def start(self):
        self._wake.set()
        self._thread.start()

    def set_brightness(self, value):
        with self._lock:
            self._pending = max(0, min(100, int(value)))
        self._wake.set()

    def refresh(self):
        with self._lock:
            self._read = True
        self._wake.set()

    def stop(self):
        with self._lock:
            self._stopping = True
        self._wake.set()

    def _loop(self):
        while True:
            self._wake.wait()
            with self._lock:
                self._wake.clear()
                if self._stopping:
                    return
                pending, self._pending = self._pending, None
                read, self._read = self._read, False
            if pending is not None and self.present:
                try:
                    path = _backlight()
                    top = int(_read(os.path.join(path, "max_brightness")))
                    # 0 arka ışığı tamamen kapatabilir; Windows'taki gibi en kısık ama açık kalsın.
                    raw = max(1, round(pending * top / 100))
                    _set_raw(os.path.basename(path), path, raw)
                    self.brightness = pending
                except (OSError, TypeError, ValueError) as exc:
                    log.warning("dizüstü parlaklığı yazılamadı: %s", exc)
                    read = True
            if read:
                self._read_now()
            self._notify({"present": self.present, "model": self.model, "brightness": self.brightness})

    def _read_now(self):
        path = _backlight()
        try:
            current = int(_read(os.path.join(path, "brightness")))
            top = int(_read(os.path.join(path, "max_brightness")))
        except (TypeError, ValueError):          # arka ışık yok (masaüstü bilgisayar) / okunamadı
            current = top = None
        if not path or not top:
            if self.present:
                log.warning("dizüstü parlaklığı okunamadı")
            self.present, self.brightness = False, None
            return
        self.model = self.model or _panel_model()
        self.brightness = round(current * 100 / top)
        if not self.present:
            log.info("dizüstü ekranı bulundu: %s (%s, parlaklık %s)", self.model, os.path.basename(path),
                     self.brightness)
        self.present = True
