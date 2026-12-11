"""MonitorOSD: controls the monitor's OSD settings from the desktop over DDC/CI (tray + panel with pages).

Run: pythonw monitorosd.pyw   (for debugging: python monitorosd.pyw)
Linux (Ubuntu/GNOME): installed by linux/install.sh; same files, with *_linux.py in place of the
Windows-only modules.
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
import i18n
import models
import ui
from controller import Controller
from i18n import t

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
SHOW_EVENT_NAME = "MonitorOSD.ShowPanel"     # a second copy tells the running one "show the panel"
TICK_MS = 4000                               # how often values are read again while the panel is open


def _tray_image():
    """Tray icon: an amber monitor (screen frame + stand)."""
    from PIL import Image, ImageDraw

    amber = (255, 165, 59, 255)
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle([3, 8, 60, 44], outline=amber, width=7)     # screen
    draw.rectangle([28, 44, 35, 51], fill=amber)               # neck
    draw.rectangle([17, 51, 46, 57], fill=amber)               # foot
    return image


class App:
    def __init__(self, pystray):
        self._pystray = pystray
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.report_callback_exception = lambda *exc: log.error("interface error", exc_info=exc)
        self.scale = self.root.winfo_fpixels("1i") / 96.0
        self.fonts = ui.make_fonts(self.root)
        self.events = queue.Queue()      # events from other threads to the interface

        self.connected = False
        self.name = ""
        self.description = ""          # the monitor's model name in its EDID (e.g. "G27Q20")
        self.values = {}                 # {feature: current value}
        self.error = None
        self.profile_index = -1
        self._edited_at = 0.0
        self._sync_timer = None
        self.device = None               # \\.\DISPLAYn (in HDR, SDR brightness is written to this screen)
        self.sdr_level = None            # Windows' SDR content brightness while HDR is on (0-100)
        # Input guard: {"previous", "target", "timer", "reverting", "tries"} | None
        self._guard = None
        self._audio_checked = 0.0        # when the default audio output was last asked for
        # Screen shown in the panel: "monitor" (DDC/CI) | "laptop" (the laptop's own screen, through the OS)
        self.screen = "monitor"
        self.monitors = []               # [(key, label)] of the monitors that answer over DDC/CI
        self.monitor_key = None          # the selected one (panel, hotkeys and profiles work on it)
        self._rates = None               # refresh rates the panel was built with (rebuilt when they change)
        self._unavailable_rates = []
        self._rates_checked = 0.0
        self._timeout = sysinfo.screen_timeout()     # screen-off delay (s), from the power settings

        self.restart = False             # quit and start again (language change)
        self.hotkeys = None
        self.panel = None
        self.toast = ui.Toast(self.root, self.fonts, self.scale)
        self.controller = Controller(lambda state: self.events.put(("display", state)))
        self.laptop = laptop.Laptop(lambda state: self.events.put(("laptop", state)))
        self._load_config()
        self.tray = pystray.Icon("MonitorOSD", _tray_image(), "MonitorOSD", self._menu())

    def run(self, show_event=None, show_panel=True):
        self.controller.start()          # reads the current values at start
        self.laptop.start()              # is there a laptop screen, and its brightness
        if WINDOWS:
            self.tray.run_detached()
        else:
            # GTK/AppIndicator wants its own event loop; Tk keeps the main thread, so it runs on another thread.
            threading.Thread(target=self.tray.run, name="tray", daemon=True).start()
        if show_event is not None:
            watch = self._watch if WINDOWS else self._listen
            threading.Thread(target=watch, args=(show_event,), name="show-watch", daemon=True).start()
        if show_panel:                   # show that it started; --hidden turns this off
            self.root.after(400, lambda: self.events.put(("show",)))
        self.root.after(40, self._pump)
        self.root.after(TICK_MS, self._tick)
        self.root.mainloop()

    def _watch(self, show_event):
        while kernel32.WaitForSingleObject(show_event, 0xFFFFFFFF) == 0:
            self.events.put(("show",))

    def _listen(self, server):
        """Linux: "show" from a second copy and "hotkey <name>" from the GNOME shortcuts (linux/osdctl.py)."""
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

    # ---- setup -------------------------------------------------------------------
    def _load_config(self):
        self.cfg, problem = config.load()
        if self.hotkeys:
            self.hotkeys.stop()
        keys = config.hotkeys(self.cfg)
        self.hotkeys = hotkeys.Hotkeys(keys, lambda name: self.events.put(("hotkey", name)))
        self.hotkeys.start()
        self.hotkeys.ready.wait(2)

        notes = [problem] if problem else []
        if getattr(self.hotkeys, "note", None):           # Linux: problem while registering with GNOME
            notes.append(t("Hotkey: ") + self.hotkeys.note)
        elif self.hotkeys.failed:
            notes.append(t("Hotkey could not be registered (another program may be using it): ")
                         + ", ".join(hotkeys.pretty(c) for c in self.hotkeys.failed))
        for note in notes:
            log.warning(note)

        hints = []
        if keys.get("brightness_up") and keys.get("brightness_down"):
            hints.append(t("%s / %s  brightness") % (hotkeys.pretty(keys["brightness_up"]),
                                                hotkeys.pretty(keys["brightness_down"])))
        if keys.get("next_profile"):
            hints.append(t("%s  next profile") % hotkeys.pretty(keys["next_profile"]))
        if keys.get("keep_input"):
            hints.append(t("%s  keep new input") % hotkeys.pretty(keys["keep_input"]))

        self._hint = t("Hotkeys") + "\n" + "\n".join(hints) if hints else ""
        self._warning = " ".join(notes) or None
        self._build_panel()

    # ---- screens -----------------------------------------------------------------
    def _screen_device(self):
        """Device name of the screen selected in the panel (None if the laptop screen is off)."""
        if self.screen == "laptop":
            return sysinfo.device_of(self.laptop.model)
        return self.device if self.connected else None

    def _screens(self):
        # In desk order: laptop on the left, then the monitors.
        items = [("laptop", t("Laptop"))] if self.laptop.present else []
        if not self.monitors:
            return items + [("monitor", self.cfg["display_name"] or self.name or t("Monitor"))]
        if len(self.monitors) == 1 and self.cfg["display_name"]:
            return items + [("monitor:" + self.monitors[0][0], self.cfg["display_name"])]
        return items + [("monitor:" + key, label) for key, label in self.monitors]

    def _current(self):
        """Key of the screen selected in the switcher."""
        if self.screen == "laptop" or not self.monitors:
            return self.screen
        return "monitor:" + (self.monitor_key or self.monitors[0][0])

    def _single_monitor(self):
        """The screen layout choices (with pictures) are for a laptop with one monitor."""
        return self.laptop.present and len(self.monitors) <= 1

    def _build_panel(self):
        """(Re)builds the panel for the selected screen; position and visibility are kept."""
        if self.screen == "laptop" and not self.laptop.present:
            self.screen = "monitor"
        device = self._screen_device()
        self._rates = sysinfo.refresh_rates(device) if device else []
        self._resolutions = sysinfo.resolutions(device) if device and self.screen == "laptop" else []
        # Rates the monitor supports but the OS does not offer on this connection (shown dimmed)
        extra = models.monitor(self.name).get("extra_rates", ()) if self.screen == "monitor" and device else ()
        self._unavailable_rates = [r for r in extra if r not in self._rates]
        self._rates_checked = time.monotonic()
        self._built_screens = (self._screens(), self._current())
        laptop_screen = self.screen == "laptop"
        old, visible, position = self.panel, False, None
        if old:
            # On X11, winfo_viewable() is 0 after deiconify until the window manager maps the window;
            # if the panel is rebuilt when the laptop/monitor is found at start, it must stay shown.
            visible = bool(old.winfo_viewable()) or old.state() == "normal"
            position = old._position or (old.winfo_x(), old.winfo_y()) if visible else old._position
        if laptop_screen:
            pages = controls.laptop_pages(self._resolutions)
            if not self._single_monitor():
                pages = [p._replace(controls=[c for c in p.controls if c is not controls.PROJECTION]) for p in pages]
        else:
            pages = controls.pages(self.cfg)
            if self._single_monitor():   # screen layout (with pictures) on the monitor's first page too
                pages[0] = pages[0]._replace(controls=pages[0].controls + [controls.PROJECTION])
        self.panel = ui.Panel(self.root, self.cfg, pages,
                              self.fonts, self.scale, self, hint=self._hint, warning=self._warning,
                              icon=os.path.join(config.app_dir(), "monitor.ico"),
                              monitors=self._screens(), current=self._current(),
                              refresh=controls.refresh_control(self._rates, self._unavailable_rates),
                              unavailable_rates=self._unavailable_rates, profiles=not laptop_screen,
                              title=t("Laptop screen") if laptop_screen else dict(self._screens()).get(self._current()),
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
        """Called from the screen switcher in the title bar."""
        if key == self._current():
            return
        log.info("screen shown in the panel: %s", key)
        if key == "laptop":
            self.screen = "laptop"
            self._build_panel()
            self.laptop.refresh()
            return
        self.screen = "monitor"
        monitor = key.split(":", 1)[1] if ":" in key else None
        if monitor and monitor != self.monitor_key:
            self.monitor_key = monitor
            self.values = {}             # the other monitor's values until this one's are read
            self._end_guard()
            self.controller.select(monitor)
        else:
            self.controller.refresh()
        self._build_panel()

    def _on_laptop(self, state):
        self._render()                   # if the laptop was just found, _render builds the switcher

    def _menu(self):
        Item, Menu = self._pystray.MenuItem, self._pystray.Menu

        def post(*event):
            return lambda icon, item: self.events.put(event)

        def language(code):
            return Item(t("Automatic") if code == "auto" else i18n.NAMES[code], post("language", code),
                        checked=lambda item: self.cfg.get("language", "auto") == code, radio=True)

        items = [Item(t("Show / hide panel"), post("toggle"), default=True)]
        if self.cfg["profiles"]:
            items.append(Item(t("Profiles"), Menu(*[
                Item(p["name"], post("profile", i)) for i, p in enumerate(self.cfg["profiles"])
            ])))
        items.append(Menu.SEPARATOR)
        if controls.osd_menu():          # the learning tool only for models with a known menu (models.py)
            items.append(Item(t("Learn monitor settings…"), post("learn")))
        items += [
            Item(t("Language"), Menu(*[language(code) for code in ("auto", "en", "tr")])),
            Item(t("Open settings file (config.json)"), post("open_config")),
            Item(t("Reload settings"), post("reload")),
            Menu.SEPARATOR,
            Item(t("Quit"), post("quit")),
        ]
        return Menu(*items)

    # ---- event loop --------------------------------------------------------------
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
        """While HDR is on, is the brightness slider the OS's SDR content brightness instead of the monitor's?
        Yes on Windows. Linux has no such setting: only on models that lock their backlight in HDR can
        brightness not be set (models.py); on the others the monitor's brightness is written."""
        return self._hdr() and (WINDOWS or bool(models.monitor(self.name).get("hdr_locks_brightness")))

    def _view(self):
        """Values shown in the panel: while HDR is on, brightness = Windows' SDR content brightness."""
        values = dict(self.values)
        if self._hdr() and self.sdr_level is not None:
            values["brightness"] = self.sdr_level
        return values

    def _render(self):
        now = time.monotonic()
        # The panel is rebuilt if the screens in the switcher or the refresh rate options changed.
        if (self._screens(), self._current()) != self._built_screens:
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
            values = {"projection": sysinfo.projection(self.laptop.model)} if self._single_monitor() else {}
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
                values["laptop_reset"] = 0           # keep the button enabled (the value read never matches)
                target = hdr.find(device)
                if target and hdr.acm_supported(target):
                    values["acm"] = 1 if hdr.acm_on(target) else 0
            self._hdr_state(device, values, off_hint=t("Screen off"))
            self.panel.render(True, "", values, None, status=t("On") if device else t("Screen off"))
            if mode:
                self.panel.set_mode(mode)
            else:                        # while off, the panel's own (native) mode is shown dimmed
                self.panel.set_mode(sysinfo.native_mode(self.laptop.model), note=t("screen off"),
                                    off_text=t("Screen off"))
            self.panel.set_audio(False)
            return
        values = self._view()
        mode = sysinfo.current_mode(self.device) if self.connected else None
        if mode:
            values["refresh"] = mode[2]
        values.pop("hdr", None)
        if mode:
            values["orientation"] = sysinfo.orientation(self.device)
        if self._single_monitor():
            values["projection"] = sysinfo.projection(self.laptop.model)
        self._hdr_state(self.device if self.connected else None, values, off_hint="")
        self.panel.render(self.connected, self.name, values, self.error)
        self.panel.set_mode(mode)
        if now - self._audio_checked > 2:            # audio query: not on every frame while dragging
            self._audio_checked = now
            output = (sysinfo.default_audio_output() or "").lower()
            names = [n.lower() for n in (self.cfg["display_name"], self.name, self.description) if n]
            self.panel.set_audio(any(n in output for n in names))

    def _hdr_state(self, device, values, off_hint):
        """values["hdr"] = 1/0 (live from the OS); if unsupported the key is left out and a hint is shown."""
        target = hdr.find(device) if device else None
        if target is None:
            hint = off_hint
        elif hdr.supported(target):
            values["hdr"] = 1 if hdr.is_on(target) else 0
            hint = ""
        else:
            hint = t("Full HDR not supported")
        self.panel.set_hdr_hint(hint)

    def _tick(self):
        """While the panel is open, reads the values again every few seconds (so changes made with the
        joystick, Fn keys or the OS settings show in the panel too)."""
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
            log.warning("SDR content brightness could not be written (screen=%s)", self.device)
            self._read_sdr()
            if not getattr(hdr, "SDR_CONTROL", True):
                self.panel.notice(t("While HDR is on the monitor's brightness is locked, and Linux cannot set "
                                    "SDR content brightness. To change brightness, turn HDR off in GNOME "
                                    "Settings › Displays."))
        self._edited_at = time.monotonic()
        self._render()

    def _on_display(self, state):
        self.connected, self.name, self.error = state["connected"], state["name"], state["error"]
        self.device = state.get("device")
        self.monitors = state.get("monitors", [])
        if self.connected:
            self.monitor_key = state.get("key")
        if self.connected:
            self.description = state.get("description") or ""
            if controls.set_monitor(self.name, state.get("caps")):
                # The monitor's settings and options are known now: the pages are rebuilt for them.
                log.info("monitor capabilities: %s", "read" if state.get("caps") else "none (all settings are tried)")
                self._build_panel()
                self.tray.menu = self._menu()
                self.tray.update_menu()
                self.controller.refresh()    # this read used the previous monitor's list of settings
        fresh = {feature: pair[0] for feature, pair in state["values"].items()}
        recent = time.monotonic() - self._edited_at < 0.6
        if self.connected and recent:
            # A stale read on its way must not overwrite values just changed by hand.
            fresh.update(self.values)
        self.values = fresh
        guard = self._guard
        if guard and guard["reverting"] and self.connected and self.values.get("input") == guard["previous"]:
            self._end_guard()            # back on the old input, the monitor answers again
        if self._hdr() and not recent:
            self._read_sdr()             # may have been changed in the OS settings
        self._render()

    def _on_toggle(self):
        if self.panel.toggle():
            self._audio_checked = 0.0
            self.controller.rescan()     # pick up changes made with the joystick and new monitors

    def _on_show(self):
        self._audio_checked = 0.0        # headphones/output may have changed: ask right away
        self.panel.show()
        self.controller.rescan()         # a monitor may have been plugged in or out

    def _on_profile(self, index):
        self.apply_profile(index)

    def _on_open_config(self):
        subprocess.Popen(["notepad.exe" if WINDOWS else "xdg-open", config.path()])

    def _on_learn(self):
        """Opens the learning tool in its own process; when it closes, the settings found are added to the panel."""
        if getattr(sys, "frozen", False):   # the packaged exe has no learn.py: it runs the tool itself
            cmd = [sys.executable, "--learn"]
        else:
            cmd = [sys.executable, os.path.join(config.app_dir(), "learn.py")]
        process = subprocess.Popen(cmd)

        def wait():
            process.wait()
            self.events.put(("reload",))
            self.events.put(("show",))

        threading.Thread(target=wait, name="learn-wait", daemon=True).start()

    def _on_reload(self):
        self._load_config()
        self.tray.menu = self._menu()
        self.tray.update_menu()

    def _on_language(self, code):
        """Saves the language and restarts the app (texts are set when the modules load)."""
        if code == self.cfg.get("language", "auto"):
            return
        if not config.save_language(code):
            log.warning("language could not be saved: %s", code)
            return
        log.info("language: %s, restarting", code)
        self.restart = True
        self._on_quit()

    def _on_quit(self):
        self.hotkeys.stop()
        self.controller.stop()
        self.laptop.stop()
        self.tray.stop()
        self.root.destroy()

    def _on_hotkey(self, name):
        log.info("hotkey: %s (connected=%s, hdr=%s, sdr=%s)", name, self.connected,
                 self.values.get("hdr"), self.sdr_level)
        if name == "keep_input":
            # There is a picture on the new input: cancel switching back. (The screen shows another device
            # at that moment, so whether the monitor answers does not matter.)
            if self._guard and not self._guard["reverting"]:
                log.info("input kept: %s", self._guard["target"])
                self._end_guard()
            return
        if not self.connected or "brightness" not in self.values:
            self.controller.refresh()    # try to reconnect
            self.toast.show_text(t("MONITOR"), t("Not answering"))
            return
        if name == "next_profile":
            profiles = self.cfg["profiles"]
            if not profiles:
                return
            current = next((i for i, p in enumerate(profiles) if ui.profile_matches(p, self._view())),
                           self.profile_index)
            index = (current + 1) % len(profiles)
            self.apply_profile(index)
            self.toast.show_text(t("PROFILE"), profiles[index]["name"])
        elif self._sdr_brightness() and not getattr(hdr, "SDR_CONTROL", True):
            self.toast.show_text(t("BRIGHTNESS"), t("Cannot be set while HDR is on"))
        else:
            step = self.cfg["brightness_step"] * (1 if name == "brightness_up" else -1)
            value = max(0, min(100, self._view()["brightness"] + step))
            self.set_feature("brightness", value, screen="monitor")
            self.toast.show_level(t("BRIGHTNESS") + " · HDR" if self._hdr() else t("BRIGHTNESS"), value)

    # ---- actions called by the panel ---------------------------------------------
    def set_feature(self, feature, value, screen=None):
        """screen: the panel's screen if not given. Hotkeys and profiles always change the monitor."""
        if (screen or self.screen) == "laptop":
            if feature == "brightness":
                self.laptop.brightness = max(0, min(100, int(value)))
                self.laptop.set_brightness(value)
                self._render()
            return
        if feature == "brightness" and self._sdr_brightness():
            # The monitor locks its backlight in HDR; brightness is Windows' SDR content brightness (hdr.py).
            self._set_sdr(value)
            return
        self.set_choice(feature, value, value)

    # ---- input guard -------------------------------------------------------------
    # DDC/CI does not say whether an input has a picture before switching. So a timer starts after the
    # switch: if the new input has a picture the user keeps it with the hotkey; otherwise the input counts
    # as empty, the screen switches back and an error is shown. Switching back is retried a few times
    # (leaving DisplayPort, the OS may lose the screen for a moment).
    def _input_name(self, value):
        inputs = self.cfg["inputs"] or controls.caps_inputs()
        return next((i["name"] for i in inputs if i["value"] == value), str(value))

    def _start_guard(self, previous, target):
        self._end_guard()
        seconds = config.INPUT_GUARD_SECONDS
        log.info("input switching: %s -> %s (switching back unless kept within %d s)",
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
            log.warning("input not kept, counted as empty: %s -> switching back to %s", target, previous)
            self.panel.notice(t("No picture on %s (not kept within %d s); switched back to %s.")
                              % (target, config.INPUT_GUARD_SECONDS, previous))
            self.toast.show_text(t("INPUT"), t("%s empty · back to %s") % (target, previous))
        if guard["tries"] >= 6:
            log.error("could not switch back to the old input (%s); pick it with the monitor's joystick",
                      self._input_name(guard["previous"]))
            self._guard = None
            return
        guard["tries"] += 1
        self.values["input"] = guard["previous"]
        self._edited_at = time.monotonic()
        self.controller.set("input", guard["previous"])
        self.controller.refresh()
        self._render()
        guard["timer"] = self.root.after(2000, self._revert_input)    # try again until it answers

    def set_choice(self, feature, write, read):
        """write: the value sent to the monitor; read: the value the monitor reports back in that state."""
        if feature in controls.WINDOWS_KEYS:
            self._set_windows(feature, write)
            return
        if feature == "input":
            previous = self.values.get("input")
            if self._guard and write == self._guard["previous"]:
                self._end_guard()                      # switched back to the old input by hand
            elif self.connected and previous is not None and read != previous:
                self._start_guard(previous, read)
        self.values[feature] = read
        self._edited_at = time.monotonic()
        self.controller.set(feature, write)
        self._render()
        # Once changes settle, read the real state back from the monitor (some settings change others).
        if self._sync_timer:
            self.root.after_cancel(self._sync_timer)
        self._sync_timer = self.root.after(1200, self._sync)

    def _sync(self):
        self._sync_timer = None
        self.controller.refresh()

    def _set_windows(self, feature, value):
        """OS-side settings: refresh rate (of the selected screen), screen layout (Win+P), and so on."""
        if feature == "refresh":
            device = self._screen_device()
            if device and sysinfo.set_refresh(device, value):
                log.info("refresh rate: %s -> %d Hz", device, value)
            elif value in self._unavailable_rates:
                log.info("refresh rate %s Hz not offered on this connection", value)
                known = models.monitor(self.name)
                details = [known.get("rate_note"), known.get("rate_notes", {}).get(value)]
                self.panel.notice(t("%d Hz is not offered by %s on the current connection (%s).")
                                  % (value, OS_NAME, "; ".join(d for d in details if d)))
            else:
                log.warning("refresh rate could not be changed: %s -> %s Hz", device, value)
                self.panel.notice(t("%s Hz could not be selected on this screen right now.") % value)
        elif feature == "hdr":
            device = self._screen_device()
            target = hdr.find(device) if device else None
            if target and hdr.set_on(target, value == 1):
                log.info("HDR %s: %s", "on" if value == 1 else "off", device)
                if self.screen == "monitor":
                    self.values["hdr"] = value
                    self._read_sdr()
            else:
                log.warning("HDR could not be changed: %s", device)
                self.panel.notice(t("HDR could not be changed."))
            self._edited_at = time.monotonic()
            self.root.after(1500, self._render)           # the OS applies it within a few hundred ms
        elif feature in ("resolution", "orientation", "laptop_reset", "acm"):
            device = self._screen_device()
            if not device:
                self.panel.notice(t("The laptop screen is off. First pick Extend or Duplicate in Quick › Screen layout.")
                                  if self.screen == "laptop" else t("The monitor cannot be reached right now."))
            elif feature == "acm":
                target = hdr.find(device)
                ok = bool(target) and hdr.set_acm(target, value == 1)
                log.info("auto colour management %s: %s", "on" if value == 1 else "off", ok)
                if not ok:
                    self.panel.notice(t("Auto colour management could not be changed."))
            else:
                if feature == "resolution":
                    width, height = map(int, value.split("x"))
                    ok = sysinfo.set_mode(device, width, height)
                elif feature == "orientation":
                    ok = sysinfo.set_mode(device, orient=value)
                else:                                     # defaults: native mode from the EDID, highest Hz, landscape
                    native = sysinfo.native_mode(self.laptop.model)
                    rates = self._rates or ([native[2]] if native else [])
                    ok = bool(native) and sysinfo.set_mode(device, native[0], native[1],
                                                           hz=max(rates) if rates else None, orient=0)
                log.info("%s %s -> %s: %s", device, feature, value, ok)
                if not ok:
                    self.panel.notice(t("This setting could not be applied right now."))
                self._rates_checked = 0.0             # the options may have changed: the panel is rebuilt
            self._edited_at = time.monotonic()
        elif feature == "hdr_video":
            if sysinfo.set_hdr_video(value == 1):
                log.info("HDR video streaming: %s", "on" if value == 1 else "off")
            else:
                self.panel.notice(t("HDR video streaming could not be changed."))
        elif feature == "screen_timeout":
            if sysinfo.set_screen_timeout(value):
                self._timeout = value
                log.info("screen-off delay: %s s", value)
            else:
                self.panel.notice(t("The screen-off delay could not be changed."))
        elif feature == "projection":
            done = sysinfo.set_projection(value) if WINDOWS else \
                sysinfo.set_projection(value, self.cfg["laptop_side"])
            if done:
                log.info("screen layout: %s", value)
            else:
                log.warning("screen layout could not be changed: %s", value)
                self.panel.notice(t("The screen layout could not be changed."))
            # The OS rearranges the screens over a few seconds; then rates and state are read again.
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
    if "--learn" in sys.argv:              # the learning tool (packaged exe: see _on_learn)
        import learn
        learn.Learner().root.mainloop()
        return 0
    if not WINDOWS:
        return _main_linux()
    # Only one copy at a time (hotkeys cannot be registered twice).
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.get_last_error() == 183:      # ERROR_ALREADY_EXISTS: show the running copy's panel
        event = kernel32.OpenEventW(0x0002, False, SHOW_EVENT_NAME)   # EVENT_MODIFY_STATE
        if event:
            ctypes.windll.user32.AllowSetForegroundWindow(-1)         # let the running copy come to the front
            kernel32.SetEvent(event)
            kernel32.CloseHandle(event)
        return 0
    show_event = kernel32.CreateEventW(None, False, False, SHOW_EVENT_NAME)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)   # sharp drawing at the system DPI
        # Do not group under Python on the taskbar; show with its own icon.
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
            t("A required package is missing: %s\n\nTo install it:\n    python -m pip install pystray Pillow") % exc.name)
        return 1
    try:
        app = App(pystray)
        app.run(show_event, show_panel="--hidden" not in sys.argv)
    except Exception:
        log.exception("unexpected error")
        raise
    finally:
        kernel32.CloseHandle(mutex)
    if app.restart:
        _restart()
    return 0


def _restart():
    """Starts the app again with the panel shown (after a language change)."""
    args = [a for a in sys.argv if a != "--hidden"]
    os.execv(sys.executable, [sys.executable] + args)


def _socket_path():
    """Local socket on Linux for the single copy + hotkey messages (linux/osdctl.py uses the same path)."""
    folder = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return os.path.join(folder, "monitorosd-%d.sock" % os.getuid())


def _main_linux():
    import socket
    path = _socket_path()
    try:                                   # if a copy is running, tell it "show the panel" and quit
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(1)
            client.connect(path)
            client.sendall(b"show\n")
        return 0
    except OSError:
        pass
    try:
        os.unlink(path)                    # socket left over from an earlier run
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
            t("A required package is missing: %s\n\nRun the install script:\n    bash install.sh") % exc.name)
        return 1
    try:
        app = App(pystray)
        app.run(server, show_panel="--hidden" not in sys.argv)
    except Exception:
        log.exception("unexpected error")
        raise
    finally:
        server.close()
        try:
            os.unlink(path)
        except OSError:
            pass
    if app.restart:
        _restart()
    return 0


if __name__ == "__main__":
    sys.exit(main())
