"""MonitorOSD: G27Q20'nin OSD ayarlarını DDC/CI ile masaüstünden yönetir (tray + menülü panel).

Çalıştırma: pythonw monitorosd.pyw   (hata ayıklarken: python monitorosd.pyw)
Linux (Ubuntu/GNOME): linux/install.sh kurar; aynı dosyalar, Windows'a özgü modüllerin yerine *_linux.py.
"""

import ctypes
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox

import config
import controls
import models
import ui
from controller import Controller

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import hdr
    import hotkeys
    import laptop
    import sysinfo
else:
    import hdr_linux as hdr
    import hotkeys_linux as hotkeys
    import laptop_linux as laptop
    import sysinfo_linux as sysinfo
OS_NAME = "Windows" if WINDOWS else "GNOME"

log = logging.getLogger("monitorosd")

if WINDOWS:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CreateEventW.restype = ctypes.c_void_p
    kernel32.OpenEventW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.OpenEventW.restype = ctypes.c_void_p
    kernel32.SetEvent.argtypes = [ctypes.c_void_p]
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel32.WaitForSingleObject.restype = ctypes.c_uint32
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

MUTEX_NAME = "MonitorOSD.SingleInstance"
SHOW_EVENT_NAME = "MonitorOSD.ShowPanel"     # ikinci kopya, çalışan kopyaya "paneli göster" der
TICK_MS = 4000                               # panel açıkken değerlerin yeniden okunma aralığı


def _tray_image():
    """Tray ikonu: kehribar bir monitör (ekran çerçevesi + ayak)."""
    from PIL import Image, ImageDraw

    amber = (255, 165, 59, 255)
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle([3, 8, 60, 44], outline=amber, width=7)     # ekran
    draw.rectangle([28, 44, 35, 51], fill=amber)               # boyun
    draw.rectangle([17, 51, 46, 57], fill=amber)               # ayak
    return image


class App:
    def __init__(self, pystray):
        self._pystray = pystray
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.report_callback_exception = lambda *exc: log.error("arayüz hatası", exc_info=exc)
        self.scale = self.root.winfo_fpixels("1i") / 96.0
        self.fonts = ui.make_fonts(self.root)
        self.events = queue.Queue()      # diğer iş parçacıklarından arayüze gelen olaylar

        self.connected = False
        self.name = ""
        self.description = ""          # monitörün EDID'deki model adı (ör. "G27Q20")
        self.values = {}                 # {feature: mevcut değer}
        self.error = None
        self.profile_index = -1
        self._edited_at = 0.0
        self._sync_timer = None
        self.device = None               # \\.\DISPLAYn (HDR'de SDR parlaklığı bu ekrana yazılır)
        self.sdr_level = None            # HDR açıkken Windows'un SDR içerik parlaklığı (0-100)
        # Giriş koruması: {"previous", "target", "timer", "reverting", "tries"} | None
        self._guard = None
        self._audio_checked = 0.0        # varsayılan ses çıkışının en son ne zaman sorulduğu
        # Panelde gösterilen ekran: "monitor" (DDC/CI) | "laptop" (dizüstünün kendi ekranı, WMI + Windows)
        self.screen = "monitor"
        self._rates = None               # panel kurulurken kullanılan yenileme hızları (değişince yeniden kurulur)
        self._unavailable_rates = []
        self._rates_checked = 0.0
        self._timeout = sysinfo.screen_timeout()     # ekranı kapatma süresi (sn), güç planından

        self.hotkeys = None
        self.panel = None
        self.toast = ui.Toast(self.root, self.fonts, self.scale)
        self.controller = Controller(lambda state: self.events.put(("display", state)))
        self.laptop = laptop.Laptop(lambda state: self.events.put(("laptop", state)))
        self._load_config()
        self.tray = pystray.Icon("MonitorOSD", _tray_image(), "MonitorOSD", self._menu())

    def run(self, show_event=None, show_panel=True):
        self.controller.start()          # açılışta mevcut değerleri okur
        self.laptop.start()              # dizüstü ekranı var mı (WMI), parlaklığı ne
        if WINDOWS:
            self.tray.run_detached()
        else:
            # GTK/AppIndicator kendi olay döngüsünü ister; Tk ana iş parçacığında kaldığı için ayrı iş parçacığında.
            threading.Thread(target=self.tray.run, name="tray", daemon=True).start()
        if show_event is not None:
            watch = self._watch if WINDOWS else self._listen
            threading.Thread(target=watch, args=(show_event,), name="show-watch", daemon=True).start()
        if show_panel:                   # başlatıldığı belli olsun; --hidden ile kapatılır
            self.root.after(400, lambda: self.events.put(("show",)))
        self.root.after(40, self._pump)
        self.root.after(TICK_MS, self._tick)
        self.root.mainloop()

    def _watch(self, show_event):
        while kernel32.WaitForSingleObject(show_event, 0xFFFFFFFF) == 0:
            self.events.put(("show",))

    def _listen(self, server):
        """Linux: ikinci kopyanın "show" ve GNOME kısayollarının (linux/osdctl.py) "hotkey <ad>" mesajları."""
        while True:
            try:
                client, _ = server.accept()
            except OSError:
                return
            with client:
                client.settimeout(1)
                try:
                    text = client.recv(256).decode("utf-8", "replace")
                except OSError:
                    continue
            for line in text.splitlines():
                words = line.split()
                if words == ["show"]:
                    self.events.put(("show",))
                elif len(words) == 2 and words[0] == "hotkey" and words[1] in config.DEFAULTS["hotkeys"]:
                    self.events.put(("hotkey", words[1]))

    # ---- kurulum -----------------------------------------------------------------
    def _load_config(self):
        self.cfg, problem = config.load()
        if self.hotkeys:
            self.hotkeys.stop()
        keys = config.hotkeys(self.cfg)
        self.hotkeys = hotkeys.Hotkeys(keys, lambda name: self.events.put(("hotkey", name)))
        self.hotkeys.start()
        self.hotkeys.ready.wait(2)

        notes = [problem] if problem else []
        if getattr(self.hotkeys, "note", None):           # Linux: GNOME'a kayıt sırasındaki sorun
            notes.append("Kısayol: " + self.hotkeys.note)
        elif self.hotkeys.failed:
            notes.append("Kısayol kaydedilemedi (başka bir program kullanıyor olabilir): "
                         + ", ".join(hotkeys.pretty(c) for c in self.hotkeys.failed))
        for note in notes:
            log.warning(note)

        hints = []
        if keys.get("brightness_up") and keys.get("brightness_down"):
            hints.append("%s / %s  parlaklık" % (hotkeys.pretty(keys["brightness_up"]),
                                                hotkeys.pretty(keys["brightness_down"])))
        if keys.get("next_profile"):
            hints.append("%s  sonraki profil" % hotkeys.pretty(keys["next_profile"]))
        if keys.get("keep_input"):
            hints.append("%s  yeni girişi koru" % hotkeys.pretty(keys["keep_input"]))

        self._hint = "Kısayollar\n" + "\n".join(hints) if hints else ""
        self._warning = " ".join(notes) or None
        self._build_panel()

    # ---- ekranlar ----------------------------------------------------------------
    def _screen_device(self):
        """Panelde seçili ekranın \\\\.\\DISPLAYn adı (dizüstü ekranı kapalıysa None)."""
        if self.screen == "laptop":
            return sysinfo.device_of(self.laptop.model)
        return self.device if self.connected else None

    def _screens(self):
        # Masadaki sırayla: solda dizüstü, sağda monitör.
        items = [("laptop", "Dizüstü")] if self.laptop.present else []
        return items + [("monitor", self.cfg["display_name"] or self.name or "Monitör")]

    def _build_panel(self):
        """Paneli seçili ekrana göre (yeniden) kurar; konumu ve görünürlüğü korunur."""
        if self.screen == "laptop" and not self.laptop.present:
            self.screen = "monitor"
        device = self._screen_device()
        self._rates = sysinfo.refresh_rates(device) if device else []
        self._resolutions = sysinfo.resolutions(device) if device and self.screen == "laptop" else []
        # Monitörün desteklediği ama Windows'un bu bağlantıda sunmadığı hızlar (panelde sönük durur)
        extra = models.monitor(self.name).get("extra_rates", ()) if self.screen == "monitor" and device else ()
        self._unavailable_rates = [r for r in extra if r not in self._rates]
        self._rates_checked = time.monotonic()
        self._built_screens = self._screens()
        laptop_screen = self.screen == "laptop"
        old, visible, position = self.panel, False, None
        if old:
            # X11'de deiconify'dan sonra pencere yöneticisi eşleyene kadar winfo_viewable() 0 döner;
            # açılışta dizüstü/monitör bulununca panel yeniden kurulursa gösterilmesi kaybolmasın.
            visible = bool(old.winfo_viewable()) or old.state() == "normal"
            position = old._position or (old.winfo_x(), old.winfo_y()) if visible else old._position
        if laptop_screen:
            pages = controls.laptop_pages(self._resolutions)
        else:
            pages = controls.pages(self.cfg)
            if self.laptop.present:      # ekran düzeni (görselli) monitör tarafında da ilk sayfada
                pages[0] = pages[0]._replace(controls=pages[0].controls + [controls.PROJECTION])
        self.panel = ui.Panel(self.root, self.cfg, pages,
                              self.fonts, self.scale, self, hint=self._hint, warning=self._warning,
                              icon=os.path.join(config.app_dir(), "monitor.ico"),
                              monitors=self._screens(), current=self.screen,
                              refresh=controls.refresh_control(self._rates, self._unavailable_rates),
                              unavailable_rates=self._unavailable_rates, profiles=not laptop_screen,
                              title="Dizüstü ekranı" if laptop_screen else None,
                              hdr_control=controls.HDR_SWITCH if WINDOWS or hdr.available() else None,
                              info=models.PANELS.get(self.laptop.model, self.laptop.model)
                              if laptop_screen else None)
        self._audio_checked = 0.0
        self._render()
        if old:
            old.destroy()
            if position:
                self.panel._position = position
                self.panel.geometry("+%d+%d" % position)
            if visible:
                self.panel.show()

    def switch_monitor(self, key):
        """Başlıktaki ekran seçiciden çağrılır."""
        if key != self.screen:
            self.screen = key
            log.info("panelde gösterilen ekran: %s", key)
            self._build_panel()
            if key == "laptop":
                self.laptop.refresh()
            else:
                self.controller.refresh()

    def _on_laptop(self, state):
        self._render()                   # dizüstü ilk kez bulunduysa _render seçiciyi kurar

    def _menu(self):
        Item, Menu = self._pystray.MenuItem, self._pystray.Menu

        def post(*event):
            return lambda icon, item: self.events.put(event)

        items = [Item("Paneli aç / kapat", post("toggle"), default=True)]
        if self.cfg["profiles"]:
            items.append(Item("Profiller", Menu(*[
                Item(p["name"], post("profile", i)) for i, p in enumerate(self.cfg["profiles"])
            ])))
        items.append(Menu.SEPARATOR)
        if controls.osd_menu():          # öğrenme aracı sadece menüsü bilinen modellerde (models.py)
            items.append(Item("Monitör ayarlarını öğren…", post("learn")))
        items += [
            Item("Ayar dosyasını aç (config.json)", post("open_config")),
            Item("Ayarları yeniden yükle", post("reload")),
            Menu.SEPARATOR,
            Item("Çıkış", post("quit")),
        ]
        return Menu(*items)

    # ---- olay döngüsü -----------------------------------------------------------
    def _pump(self):
        self.root.after(40, self._pump)
        while True:
            try:
                kind, *args = self.events.get_nowait()
            except queue.Empty:
                return
            getattr(self, "_on_" + kind)(*args)

    def _hdr(self):
        return self.connected and self.values.get("hdr") == 1

    def _sdr_brightness(self):
        """HDR açıkken parlaklık kaydırıcısı monitörün değil, işletim sisteminin SDR içerik parlaklığı mı?
        Windows'ta evet. Linux'ta bu ayar yok: sadece HDR'de arka ışığı kilitlenen modellerde parlaklık
        ayarlanamaz (models.py), diğerlerinde monitörün parlaklığı yazılır."""
        return self._hdr() and (WINDOWS or bool(models.monitor(self.name).get("hdr_locks_brightness")))

    def _view(self):
        """Panelde gösterilen değerler: HDR açıkken parlaklık = Windows'un SDR içerik parlaklığı."""
        values = dict(self.values)
        if self._hdr() and self.sdr_level is not None:
            values["brightness"] = self.sdr_level
        return values

    def _render(self):
        now = time.monotonic()
        # Seçicideki ekranlar ya da yenileme hızı seçenekleri değiştiyse panel yeniden kurulur.
        if self._screens() != self._built_screens:
            self._build_panel()
            return
        if now - self._rates_checked > 2:
            self._rates_checked = now
            device = self._screen_device()
            resolutions = sysinfo.resolutions(device) if device and self.screen == "laptop" else []
            rates = sysinfo.refresh_rates(device) if device else []
            extra = models.monitor(self.name).get("extra_rates", ()) if self.screen == "monitor" and device else ()
            if rates != self._rates or resolutions != self._resolutions \
                    or [r for r in extra if r not in rates] != self._unavailable_rates:
                self._build_panel()
                return
        if self.screen == "laptop":
            device = self._screen_device()
            values = {"projection": sysinfo.projection(self.laptop.model)}
            if self.laptop.brightness is not None:
                values["brightness"] = self.laptop.brightness
            if self._timeout is not None:
                values["screen_timeout"] = self._timeout
            video = sysinfo.hdr_video()
            if video is not None:
                values["hdr_video"] = video
            mode = sysinfo.current_mode(device) if device else None
            if mode:
                values["refresh"] = mode[2]
                values["resolution"] = "%dx%d" % (max(mode[:2]), min(mode[:2]))
                values["orientation"] = sysinfo.orientation(device)
                values["laptop_reset"] = 0           # düğme etkin olsun (okunan değer hiç eşleşmez)
                target = hdr.find(device)
                if target and hdr.acm_supported(target):
                    values["acm"] = 1 if hdr.acm_on(target) else 0
            self._hdr_state(device, values, off_hint="Ekran kapalı")
            self.panel.render(True, "", values, None, status="Açık" if device else "Ekran kapalı")
            if mode:
                self.panel.set_mode(mode)
            else:                        # kapalıyken panelin kendi (doğal) modu sönük gösterilir
                self.panel.set_mode(sysinfo.native_mode(self.laptop.model), note="ekran kapalı",
                                    off_text="Ekran kapalı")
            self.panel.set_audio(False)
            return
        values = self._view()
        mode = sysinfo.current_mode(self.device) if self.connected else None
        if mode:
            values["refresh"] = mode[2]
        values.pop("hdr", None)
        if mode:
            values["orientation"] = sysinfo.orientation(self.device)
        if self.laptop.present:
            values["projection"] = sysinfo.projection(self.laptop.model)
        self._hdr_state(self.device if self.connected else None, values, off_hint="")
        self.panel.render(self.connected, self.name, values, self.error)
        self.panel.set_mode(mode)
        if now - self._audio_checked > 2:            # Core Audio sorgusu: sürüklerken her karede değil
            self._audio_checked = now
            output = (sysinfo.default_audio_output() or "").lower()
            names = [n.lower() for n in (self.cfg["display_name"], self.name, self.description) if n]
            self.panel.set_audio(any(n in output for n in names))

    def _hdr_state(self, device, values, off_hint):
        """values["hdr"] = 1/0 (Windows'tan canlı); desteklenmiyorsa anahtar eklenmez ve açıklama yazılır."""
        target = hdr.find(device) if device else None
        if target is None:
            hint = off_hint
        elif hdr.supported(target):
            values["hdr"] = 1 if hdr.is_on(target) else 0
            hint = ""
        else:
            hint = "Tam HDR desteklenmiyor"
        self.panel.set_hdr_hint(hint)

    def _tick(self):
        """Panel açıkken değerleri birkaç saniyede bir yeniden okur (joystick, Fn tuşları, Windows Ayarları
        ile yapılan değişiklikler de panele yansısın)."""
        self.root.after(TICK_MS, self._tick)
        if not self.panel.winfo_viewable() or time.monotonic() - self._edited_at < 2:
            return
        self._timeout = sysinfo.screen_timeout()
        if self.screen == "laptop":
            self.laptop.refresh()
        else:
            self.controller.refresh()
        self._render()

    def _target(self):
        return hdr.find(self.device) if self.device else None

    def _read_sdr(self):
        target = self._target()
        self.sdr_level = hdr.get_sdr(target) if target else None

    def _set_sdr(self, value):
        value = max(0, min(100, int(value)))
        target = self._target()
        if target and hdr.set_sdr(target, value):
            self.sdr_level = value
        else:
            log.warning("SDR içerik parlaklığı yazılamadı (ekran=%s)", self.device)
            self._read_sdr()
            if not getattr(hdr, "SDR_CONTROL", True):
                self.panel.notice("HDR açıkken monitör parlaklığı kilitli ve Linux'ta SDR içerik parlaklığı "
                                  "ayarlanamıyor. Parlaklık için GNOME Ayarlar › Ekranlar'dan HDR'yi kapat.")
        self._edited_at = time.monotonic()
        self._render()

    def _on_display(self, state):
        self.connected, self.name, self.error = state["connected"], state["name"], state["error"]
        self.device = state.get("device")
        if self.connected:
            self.description = state.get("description") or ""
            if controls.set_monitor(self.name, state.get("caps")):
                # Monitörün ayarları ve seçenekleri belli oldu: menüler ona göre yeniden kurulur.
                log.info("monitör yetenekleri: %s", "okundu" if state.get("caps") else "yok (bütün ayarlar denenir)")
                self._build_panel()
                self.tray.menu = self._menu()
                self.tray.update_menu()
        fresh = {feature: pair[0] for feature, pair in state["values"].items()}
        recent = time.monotonic() - self._edited_at < 0.6
        if self.connected and recent:
            # Az önce elle değiştirilen değerleri, yolda olan eski bir okuma ezmesin.
            fresh.update(self.values)
        self.values = fresh
        guard = self._guard
        if guard and guard["reverting"] and self.connected and self.values.get("input") == guard["previous"]:
            self._end_guard()            # eski girişe dönüldü, monitör yine cevap veriyor
        if self._hdr() and not recent:
            self._read_sdr()             # Windows Ayarlar'dan değiştirilmiş olabilir
        self._render()

    def _on_toggle(self):
        if self.panel.toggle():
            self._audio_checked = 0.0
            self.controller.refresh()    # joystick ile yapılmış değişiklikleri yakala

    def _on_show(self):
        self._audio_checked = 0.0        # kulaklık/çıkış değişmiş olabilir: açılışta hemen sor
        self.panel.show()
        self.controller.refresh()

    def _on_profile(self, index):
        self.apply_profile(index)

    def _on_open_config(self):
        subprocess.Popen(["notepad.exe" if WINDOWS else "xdg-open", config.path()])

    def _on_learn(self):
        """Öğrenme aracını ayrı süreçte açar; kapanınca bulunan ayarlar panele eklenir."""
        process = subprocess.Popen([sys.executable, os.path.join(config.app_dir(), "ogren.py")])

        def wait():
            process.wait()
            self.events.put(("reload",))
            self.events.put(("show",))

        threading.Thread(target=wait, name="learn-wait", daemon=True).start()

    def _on_reload(self):
        self._load_config()
        self.tray.menu = self._menu()
        self.tray.update_menu()

    def _on_quit(self):
        self.hotkeys.stop()
        self.controller.stop()
        self.laptop.stop()
        self.tray.stop()
        self.root.destroy()

    def _on_hotkey(self, name):
        log.info("kısayol: %s (bağlı=%s, hdr=%s, sdr=%s)", name, self.connected,
                 self.values.get("hdr"), self.sdr_level)
        if name == "keep_input":
            # Yeni girişte görüntü var: geri dönüşü iptal et. (Ekran o an başka cihazı gösterir,
            # bu yüzden monitörün cevap verip vermediğine bakılmaz.)
            if self._guard and not self._guard["reverting"]:
                log.info("giriş korundu: %s", self._guard["target"])
                self._end_guard()
            return
        if not self.connected or "brightness" not in self.values:
            self.controller.refresh()    # yeniden bağlanmayı dene
            self.toast.show_text("MONİTÖR", "Cevap vermiyor")
            return
        if name == "next_profile":
            profiles = self.cfg["profiles"]
            if not profiles:
                return
            current = next((i for i, p in enumerate(profiles) if ui.profile_matches(p, self._view())),
                           self.profile_index)
            index = (current + 1) % len(profiles)
            self.apply_profile(index)
            self.toast.show_text("PROFİL", profiles[index]["name"])
        elif self._sdr_brightness() and not getattr(hdr, "SDR_CONTROL", True):
            self.toast.show_text("PARLAKLIK", "HDR açıkken ayarlanamıyor")
        else:
            step = self.cfg["brightness_step"] * (1 if name == "brightness_up" else -1)
            value = max(0, min(100, self._view()["brightness"] + step))
            self.set_feature("brightness", value, screen="monitor")
            self.toast.show_level("PARLAKLIK · HDR" if self._hdr() else "PARLAKLIK", value)

    # ---- panelin çağırdığı eylemler ----------------------------------------------
    def set_feature(self, feature, value, screen=None):
        """screen: verilmezse paneldeki ekran. Kısayollar ve profiller her zaman monitörü değiştirir."""
        if (screen or self.screen) == "laptop":
            if feature == "brightness":
                self.laptop.brightness = max(0, min(100, int(value)))
                self.laptop.set_brightness(value)
                self._render()
            return
        if feature == "brightness" and self._sdr_brightness():
            # Monitör HDR'de arka ışığını kilitliyor; parlaklık Windows'un SDR içerik parlaklığıdır (hdr.py).
            self._set_sdr(value)
            return
        self.set_choice(feature, value, value)

    # ---- giriş koruması ---------------------------------------------------------
    # DDC/CI, bir girişte görüntü olup olmadığını geçmeden önce söylemiyor. Bu yüzden geçişten sonra
    # sayaç başlar: yeni girişte görüntü varsa kullanıcı kısayolla korur; korumazsa giriş boş sayılır,
    # eski girişe dönülür ve hata gösterilir. Dönüş için monitör birkaç kez yeniden denenir
    # (DisplayPort'tan çıkınca Windows ekranı kısa süre kaybedebilir).
    def _input_name(self, value):
        inputs = self.cfg["inputs"] or controls.caps_inputs()
        return next((i["name"] for i in inputs if i["value"] == value), str(value))

    def _start_guard(self, previous, target):
        self._end_guard()
        seconds = config.INPUT_GUARD_SECONDS
        log.info("giriş değişiyor: %s -> %s (%d sn içinde korunmazsa geri dönülecek)",
                 self._input_name(previous), self._input_name(target), seconds)
        self._guard = {"previous": previous, "target": target, "reverting": False, "tries": 0,
                       "timer": self.root.after(seconds * 1000, self._revert_input)}

    def _end_guard(self):
        if self._guard:
            self.root.after_cancel(self._guard["timer"])
            self._guard = None

    def _revert_input(self):
        guard = self._guard
        if not guard:
            return
        if not guard["reverting"]:
            guard["reverting"] = True
            target, previous = self._input_name(guard["target"]), self._input_name(guard["previous"])
            log.warning("giriş korunmadı, boş sayıldı: %s -> %s girişine dönülüyor", target, previous)
            self.panel.notice("%s girişinde görüntü yok (%d sn içinde korunmadı); %s girişine geri dönüldü."
                              % (target, config.INPUT_GUARD_SECONDS, previous))
            self.toast.show_text("GİRİŞ", "%s boş · %s girişine dönüldü" % (target, previous))
        if guard["tries"] >= 6:
            log.error("eski girişe dönülemedi (%s); monitörün joystick'i ile seçilmeli",
                      self._input_name(guard["previous"]))
            self._guard = None
            return
        guard["tries"] += 1
        self.values["input"] = guard["previous"]
        self._edited_at = time.monotonic()
        self.controller.set("input", guard["previous"])
        self.controller.refresh()
        self._render()
        guard["timer"] = self.root.after(2000, self._revert_input)    # cevap gelene kadar tekrar dene

    def set_choice(self, feature, write, read):
        """write: monitöre gönderilecek değer; read: monitörün o durumda geri bildirdiği değer."""
        if feature in controls.WINDOWS_KEYS:
            self._set_windows(feature, write)
            return
        if feature == "input":
            previous = self.values.get("input")
            if self._guard and write == self._guard["previous"]:
                self._end_guard()                      # elle eski girişe dönüldü
            elif self.connected and previous is not None and read != previous:
                self._start_guard(previous, read)
        self.values[feature] = read
        self._edited_at = time.monotonic()
        self.controller.set(feature, write)
        self._render()
        # Değişiklik durulunca monitörden gerçek durumu geri oku (bazı ayarlar başkalarını da değiştirir).
        if self._sync_timer:
            self.root.after_cancel(self._sync_timer)
        self._sync_timer = self.root.after(1200, self._sync)

    def _sync(self):
        self._sync_timer = None
        self.controller.refresh()

    def _set_windows(self, feature, value):
        """Windows tarafındaki ayarlar: yenileme hızı (seçili ekranın), ekran düzeni (Win+P)."""
        if feature == "refresh":
            device = self._screen_device()
            if device and sysinfo.set_refresh(device, value):
                log.info("yenileme hızı: %s -> %d Hz", device, value)
            elif value in self._unavailable_rates:
                log.info("yenileme hızı %s Hz bu bağlantıda sunulmuyor", value)
                known = models.monitor(self.name)
                details = [known.get("rate_note"), known.get("rate_notes", {}).get(value)]
                self.panel.notice("%d Hz şu anki bağlantıda %s tarafından sunulmuyor (%s)."
                                  % (value, OS_NAME, "; ".join(d for d in details if d)))
            else:
                log.warning("yenileme hızı değiştirilemedi: %s -> %s Hz", device, value)
                self.panel.notice("%s Hz bu ekranda şu an seçilemedi." % value)
        elif feature == "hdr":
            device = self._screen_device()
            target = hdr.find(device) if device else None
            if target and hdr.set_on(target, value == 1):
                log.info("HDR %s: %s", "açıldı" if value == 1 else "kapandı", device)
                if self.screen == "monitor":
                    self.values["hdr"] = value
                    self._read_sdr()
            else:
                log.warning("HDR değiştirilemedi: %s", device)
                self.panel.notice("HDR değiştirilemedi.")
            self._edited_at = time.monotonic()
            self.root.after(1500, self._render)           # Windows birkaç yüz ms içinde uygular
        elif feature in ("resolution", "orientation", "laptop_reset", "acm"):
            device = self._screen_device()
            if not device:
                self.panel.notice("Dizüstü ekranı kapalı. Önce Hızlı › Ekran düzeni'nden Uzat ya da Yinele seç."
                                  if self.screen == "laptop" else "Monitöre şu an ulaşılamıyor.")
            elif feature == "acm":
                target = hdr.find(device)
                ok = bool(target) and hdr.set_acm(target, value == 1)
                log.info("otomatik renk yönetimi %s: %s", "açık" if value == 1 else "kapalı", ok)
                if not ok:
                    self.panel.notice("Otomatik renk yönetimi değiştirilemedi.")
            else:
                if feature == "resolution":
                    width, height = map(int, value.split("x"))
                    ok = sysinfo.set_mode(device, width, height)
                elif feature == "orientation":
                    ok = sysinfo.set_mode(device, orient=value)
                else:                                     # varsayılanlar: EDID'deki doğal mod, en yüksek Hz, yatay
                    native = sysinfo.native_mode(self.laptop.model)
                    rates = self._rates or ([native[2]] if native else [])
                    ok = bool(native) and sysinfo.set_mode(device, native[0], native[1],
                                                           hz=max(rates) if rates else None, orient=0)
                log.info("%s %s -> %s: %s", device, feature, value, ok)
                if not ok:
                    self.panel.notice("Bu ayar şu an uygulanamadı.")
                self._rates_checked = 0.0             # seçenekler değişmiş olabilir: panel yeniden kurulur
            self._edited_at = time.monotonic()
        elif feature == "hdr_video":
            if sysinfo.set_hdr_video(value == 1):
                log.info("HDR video akışı: %s", "açık" if value == 1 else "kapalı")
            else:
                self.panel.notice("HDR video akışı değiştirilemedi.")
        elif feature == "screen_timeout":
            if sysinfo.set_screen_timeout(value):
                self._timeout = value
                log.info("ekranı kapatma süresi: %s sn", value)
            else:
                self.panel.notice("Ekranı kapatma süresi değiştirilemedi.")
        elif feature == "projection":
            done = sysinfo.set_projection(value) if WINDOWS else \
                sysinfo.set_projection(value, self.cfg["laptop_side"])
            if done:
                log.info("ekran düzeni: %s", value)
            else:
                log.warning("ekran düzeni değiştirilemedi: %s", value)
                self.panel.notice("Ekran düzeni değiştirilemedi.")
            # Windows ekranları birkaç saniyede yeniden düzenler; sonra hızlar/durum yeniden okunur.
            self.root.after(3000, lambda: (setattr(self, "_rates_checked", 0.0), self._render()))
        self._render()

    def apply_profile(self, index):
        if not self.connected:
            self.controller.refresh()
            return
        profile = self.cfg["profiles"][index]
        self.profile_index = index
        for feature in ("brightness", "contrast"):
            if feature in profile and feature in self.values:
                self.set_feature(feature, profile[feature], screen="monitor")

    def retry(self):
        self.controller.refresh()


def main():
    logging.basicConfig(
        filename=os.path.join(config.data_dir(), "monitorosd.log"), level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8",
    )
    if not WINDOWS:
        return _main_linux()
    # Aynı anda tek kopya çalışsın (kısayollar iki kez kaydedilemez).
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.get_last_error() == 183:      # ERROR_ALREADY_EXISTS: çalışan kopyanın panelini göster
        event = kernel32.OpenEventW(0x0002, False, SHOW_EVENT_NAME)   # EVENT_MODIFY_STATE
        if event:
            ctypes.windll.user32.AllowSetForegroundWindow(-1)         # çalışan kopya öne gelebilsin
            kernel32.SetEvent(event)
            kernel32.CloseHandle(event)
        return 0
    show_event = kernel32.CreateEventW(None, False, False, SHOW_EVENT_NAME)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)   # sistem DPI'ına göre net çizim
        # Görev çubuğunda Python'un altında gruplanmasın, kendi simgesiyle görünsün.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MonitorOSD.Panel")
    except (AttributeError, OSError):
        pass
    try:
        import pystray
        from PIL import Image  # noqa: F401
    except ImportError as exc:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "MonitorOSD",
            "Gerekli paket eksik: %s\n\nKurmak için:\n    python -m pip install pystray Pillow" % exc.name)
        return 1
    try:
        App(pystray).run(show_event, show_panel="--hidden" not in sys.argv)
    except Exception:
        log.exception("beklenmeyen hata")
        raise
    finally:
        kernel32.CloseHandle(mutex)
    return 0


def _socket_path():
    """Linux'ta tek kopya + kısayol mesajları için yerel soket (linux/osdctl.py de aynı yolu kullanır)."""
    folder = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return os.path.join(folder, "monitorosd-%d.sock" % os.getuid())


def _main_linux():
    import socket
    path = _socket_path()
    try:                                   # çalışan kopya varsa ona "paneli göster" de ve çık
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(1)
            client.connect(path)
            client.sendall(b"show\n")
        return 0
    except OSError:
        pass
    try:
        os.unlink(path)                    # önceki çalışmadan kalan soket
    except FileNotFoundError:
        pass
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    os.chmod(path, 0o600)
    server.listen(8)
    try:
        import pystray
        from PIL import Image, ImageTk  # noqa: F401
    except ImportError as exc:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "MonitorOSD",
            "Gerekli paket eksik: %s\n\nKurulum betiğini çalıştır:\n    bash linux/install.sh" % exc.name)
        return 1
    try:
        App(pystray).run(server, show_panel="--hidden" not in sys.argv)
    except Exception:
        log.exception("beklenmeyen hata")
        raise
    finally:
        server.close()
        try:
            os.unlink(path)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
