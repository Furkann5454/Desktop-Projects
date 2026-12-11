#!/usr/bin/python3
"""Keyboard RGB window and command line.

  keyboard_rgb.py                         open the window (or bring it to the front)
  keyboard_rgb.py status                  print the current settings
  keyboard_rgb.py mode wave               change the mode
  keyboard_rgb.py next                    go to the next mode
  keyboard_rgb.py color ff0078 [00c8ff]   set the main (and second) color
  keyboard_rgb.py speed 70 | brightness 40

On Windows the same commands work with KeyboardRGB.exe (the packaged app).
"""

import colorsys
import json
import os
import random
import subprocess
import sys
import threading
import time

import keyboard_rgbd as service

WINDOWS = service.WINDOWS
FROZEN = getattr(sys, "frozen", False)   # the packaged Windows app (PyInstaller)
# the app's folder (in the packaged app: where its data files were unpacked)
APP_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.realpath(__file__)))
SCREEN_ROWS = 12   # screen color mode: number of horizontal strips sampled
AUTOSTART = os.path.expanduser("~/.config/autostart/keyboard-rgb.desktop")
LOGO = os.path.join(APP_DIR, "keyboard-rgb.png")

# key, name, description, settings it uses (1: main color, 2: 2nd color, s: speed)
MODES = [
    ("default", "Default", "Keyboard in its default color (also returns to it when the window closes)", ""),
    ("static", "Static", "One color, never changes", "1"),
    ("breathe", "Breathe", "Main color slowly fades out and in", "1s"),
    ("timeofday", "Time of day",
     "Orange in the morning, white at noon, pink-purple in the evening, navy at night", ""),
    ("reactive", "Reactive", "Flashes the 2nd color on every key, fades back to the main color", "12s"),
    ("wave", "Wave",
     "Color flows from the pressed key into its neighbors' colors (left red → right purple)", "1s"),
    ("combo", "Combo", "Type without pausing: the color heats up as the combo grows, fire mode at 200",
     "12"),
    ("music", "Music", "Lights up with the computer's audio, flashes on beats", "12"),
    ("screen", "Screen color", "Keyboard takes the screen's current average color (Ambilight)", "s"),
    ("rainbow", "Rainbow", "Cycles through all colors", "s"),
    ("fire", "Fire", "Flickering red-orange flame", "s"),
    ("candle", "Candle", "Warm, occasionally flickering candlelight", "s"),
    ("storm", "Storm", "Random lightning on a night-blue sky", "s"),
    ("underwater", "Underwater", "Water light rippling between blue and turquoise", "s"),
    ("stars", "Stars", "Stars twinkling in the 2nd color over a dim main color", "12s"),
    ("heartbeat", "Heartbeat", "Double-beat pulse; speed = pulse", "1s"),
    ("aurora", "Aurora", "Northern lights drifting between two colors", "12s"),
    ("police", "Police", "Red / blue flasher", "s"),
]
MODE_KEYS = [m[0] for m in MODES]
# the window's backgrounds: (key, name); the same keys as BACKGROUNDS in the service
BACKDROPS = [("still", "Still"), ("drift", "Drifting colors"),
             ("keyboard", "Follows keyboard"), ("aurora", "Aurora"),
             ("cycle", "Color cycle"), ("ripples", "Key ripples")]
# preview layouts: (key, name); the same keys as LAYOUTS in the service
LAYOUTS = [("tr", "Turkish Q"), ("tr-tkl", "Turkish Q, no numpad"),
           ("us", "US"), ("us-tkl", "US, no numpad")]
# mode groups in the window: (title, how many modes of MODES in order)
MODE_GROUPS = [("CALM", 4), ("INTERACTIVE", 5), ("ATMOSPHERE", 9)]
MODE_COLUMNS = 9

# Window language: texts are written in English and translated from TR in Turkish.
LANG = "en"
TR = {
    # modes
    "Static": "Sabit", "One color, never changes": "Tek renk, hiç değişmez",
    "Breathe": "Nefes", "Main color slowly fades out and in": "Ana renk yavaşça söner ve yanar",
    "Time of day": "Günün saati",
    "Orange in the morning, white at noon, pink-purple in the evening, navy at night":
        "Sabah turuncu, öğlen beyaz, akşam pembe-mor, gece lacivert",
    "Default": "Varsayılan",
    "Keyboard in its default color (also returns to it when the window closes)":
        "Klavye varsayılan renginde (pencere kapanınca da bu renge döner)",
    "Reactive": "Tepki", "Flashes the 2nd color on every key, fades back to the main color":
        "Her tuşta 2. renkle parlar, ana renge söner",
    "Wave": "Dalga",
    "Color flows from the pressed key into its neighbors' colors (left red → right purple)":
        "Renk bastığın tuştan komşu tuşların renklerine akarak yayılır (sol kırmızı → sağ mor)",
    "Combo": "Kombo",
    "Type without pausing: the color heats up as the combo grows, fire mode at 200":
        "Ara vermeden yaz: kombo büyüdükçe renk ısınır, 200'de alev modu",
    "Music": "Müzik", "Lights up with the computer's audio, flashes on beats":
        "Bilgisayardan çalan sesle yanar, vuruşlarda parlar",
    "Screen color": "Ekran rengi",
    "Keyboard takes the screen's current average color (Ambilight)":
        "Klavye ekranın o anki ortalama rengini alır (Ambilight)",
    "Rainbow": "Gökkuşağı", "Cycles through all colors": "Tüm renkler arasında döner",
    "Fire": "Ateş", "Flickering red-orange flame": "Titreyen kırmızı-turuncu alev",
    "Candle": "Mum", "Warm, occasionally flickering candlelight": "Sıcak, arada titreyen mum ışığı",
    "Storm": "Fırtına", "Random lightning on a night-blue sky":
        "Gece mavisinde rastgele çakan şimşekler",
    "Underwater": "Su altı", "Water light rippling between blue and turquoise":
        "Mavi-turkuaz arası dalgalanan su ışığı",
    "Stars": "Yıldız", "Stars twinkling in the 2nd color over a dim main color":
        "Soluk ana renk üzerinde 2. renkte parlayan yıldızlar",
    "Heartbeat": "Kalp atışı", "Double-beat pulse; speed = pulse": "Çift vuruşlu nabız; hız = nabız",
    "Aurora": "Aurora", "Northern lights drifting between two colors":
        "İki renk arasında süzülen kuzey ışıkları",
    "Police": "Polis", "Red / blue flasher": "Kırmızı / mavi çakar",
    "Keyboard RGB": "Klavye RGB",
    # sections and cards
    "CALM": "SAKİN", "INTERACTIVE": "ETKİLEŞİMLİ", "ATMOSPHERE": "ATMOSFER",
    "COLORS": "RENKLER", "SETTINGS": "AYARLAR", "LIGHT": "IŞIK", "APP": "UYGULAMA",
    "BACKGROUND": "ARKA PLAN", "SELECTED": "SEÇİLİ", "PRESETS": "HAZIR",
    # color names
    "Red": "Kırmızı", "Orange": "Turuncu", "Yellow": "Sarı", "Green": "Yeşil",
    "Turquoise": "Turkuaz", "Blue": "Mavi", "Purple": "Mor", "Pink": "Pembe", "White": "Beyaz",
    "Sunset": "Gün batımı", "Ocean": "Okyanus", "Forest": "Orman", "Lava": "Lav", "Ice": "Buz",
    # labels and tooltips
    "App": "Uygulama",
    "When off, the app writes the default color to the keyboard once, then leaves "
    "the keyboard colors alone":
        "Kapalıyken uygulama klavyeye bir kez varsayılan rengi yazar, sonra klavye "
        "renklerine dokunmaz",
    "Main color": "Ana renk", "2nd color": "2. renk", "Swap colors": "Renkleri değiştir",
    "Main": "Ana", "2nd": "2.", "Speed": "Hız", "Brightness": "Parlaklık", "Light": "Işık",
    "Keyboard light on / off (Space)": "Klavye ışığı açık / kapalı (Boşluk)",
    "Default color": "Varsayılan renk",
    "Color the keyboard returns to when the window closes":
        "Pencere kapanınca klavyenin döneceği renk",
    "Run in background": "Arka planda çalış",
    "When on, effects continue after closing the window and the app starts in the "
    "background at login. When off, the keyboard returns to the default color when "
    "the window closes.":
        "Açıkken pencereyi kapatınca efektler sürer ve uygulama oturum açılışında arka "
        "planda başlar. Kapalıyken pencereyi kapatınca klavye varsayılan renge döner.",
    "Language": "Dil", "Layout": "Dizilim",
    "Keyboard layout of the preview": "Önizlemedeki klavyenin dizilimi",
    "Turkish Q": "Türkçe Q", "Turkish Q, no numpad": "Türkçe Q, sayı tuşları yok",
    "US": "ABD", "US, no numpad": "ABD, sayı tuşları yok",
    "Still": "Sabit", "Drifting colors": "Süzülen renkler", "Follows keyboard": "Klavyeyle birlikte",
    "Color cycle": "Renk döngüsü", "Key ripples": "Tuşlara tepki",
    "Expand / collapse": "Aç / kapat",
    "Service not responding": "Servis yanıt vermiyor",
    "No sound output found": "Ses çıkışı bulunamadı",
    "keyboard-rgb service is not running": "keyboard-rgb servisi çalışmıyor",
    "Keyboards showing the color: ": "Rengi gösteren klavyeler: ",
    # info lines from the service
    "App off": "Uygulama kapalı", "Light off": "Işık kapalı",
    "Window closed · default color": "Pencere kapalı · varsayılan renk",
    "No RGB keyboard found": "RGB klavye bulunamadı",
    "No keyboard chosen": "Hiç klavye seçili değil",
    # keyboards card
    "KEYBOARDS": "KLAVYELER", "Built-in keyboard": "Dahili klavye",
    "Laptop's own light": "Dizüstünün kendi ışığı", "through OpenRGB": "OpenRGB ile",
    "No light control": "Işık kontrolü yok",
    "Show the effects on this keyboard": "Efektler bu klavyede görünsün",
    "The app knows no way to change this keyboard's color. If it has RGB lighting, "
    "OpenRGB may support it: install OpenRGB and start its SDK server.":
        "Uygulama bu klavyenin rengini değiştirmenin bir yolunu bilmiyor. RGB ışığı "
        "varsa OpenRGB destekliyor olabilir: OpenRGB'yi kurup SDK sunucusunu aç.",
    "No keyboard found": "Klavye bulunamadı",
    "OpenRGB is not running: other RGB keyboards need it.":
        "OpenRGB çalışmıyor: diğer RGB klavyeler için gerekli.",
}
# parts of the service's changing info lines
TR_PARTS = [("FIRE MODE", "ALEV MODU"), ("Combo", "Kombo"), ("wpm", "kelime/dk"),
            ("Volume", "Ses seviyesi"), ("bpm", "nabız/dk")]


def tr(text):
    """Translates the text to the window language (English is the source)."""
    if LANG != "tr" or not text:
        return text
    if text in TR:
        return TR[text]
    for a, b in TR_PARTS:
        text = text.replace(a, b)
    return text


SOLIDS = [
    ("Red", [255, 0, 0]),
    ("Orange", [255, 90, 0]),
    ("Yellow", [255, 200, 0]),
    ("Green", [0, 255, 0]),
    ("Turquoise", [0, 200, 255]),
    ("Blue", [0, 0, 255]),
    ("Purple", [140, 0, 255]),
    ("Pink", [255, 0, 120]),
    ("White", [255, 255, 255]),
]

PRESETS = [
    ("Neon", [255, 0, 120], [0, 200, 255]),
    ("Sunset", [255, 40, 0], [255, 190, 0]),
    ("Ocean", [0, 60, 255], [0, 255, 180]),
    ("Forest", [0, 255, 40], [200, 255, 0]),
    ("Lava", [255, 0, 0], [255, 120, 0]),
    ("Ice", [120, 200, 255], [255, 255, 255]),
    ("Purple", [140, 0, 255], [255, 0, 200]),
    ("White", [255, 255, 255], [255, 0, 0]),
]


def app_command():
    """The command that starts this app (the .exe in the packaged Windows app)."""
    if FROZEN:
        return [sys.executable]
    return [sys.executable, os.path.realpath(__file__)]


def start_daemon():
    """Starts the effect service (keyboard_rgbd.py) as the user, in the background."""
    if FROZEN:
        cmd = [sys.executable, "--service"]
    else:
        cmd = [sys.executable, "-I", os.path.join(APP_DIR, "keyboard_rgbd.py")]
    if WINDOWS:   # no console window; keeps running when the window closes
        extra = {"creationflags": subprocess.DETACHED_PROCESS
                 | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    else:
        extra = {"start_new_session": True}
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, **extra)


def connect():
    """Connects to the effect service; if it is not running, starts it and waits ~3 s."""
    for i in range(31):
        try:
            return service.ipc_socket()
        except OSError:
            if i == 30:
                raise
            if i == 0:
                start_daemon()
            time.sleep(0.1)


def send(cmd=None):
    s = connect()
    s.sendall(json.dumps(cmd or {}).encode() + b"\n")
    buf = b""
    while not buf.endswith(b"\n"):
        chunk = s.recv(4096)
        if not chunk:
            break
        buf += chunk
    s.close()
    return json.loads(buf)


def set_autostart(enabled):
    """With run in background on, start hidden at login."""
    if WINDOWS:   # the Run key of the user's registry
        import winreg
        run = r"Software\Microsoft\Windows\CurrentVersion\Run"
        try:
            # the Run key may be missing on a fresh account: create it only when needed
            key = (winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, run, 0, winreg.KEY_SET_VALUE)
                   if enabled else
                   winreg.OpenKey(winreg.HKEY_CURRENT_USER, run, 0, winreg.KEY_SET_VALUE))
        except FileNotFoundError:   # turning off, and there is no Run key: nothing to remove
            return
        with key:
            if enabled:
                cmd = " ".join(f'"{c}"' for c in app_command()) + " --background"
                winreg.SetValueEx(key, "KeyboardRGB", 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, "KeyboardRGB")
                except FileNotFoundError:
                    pass
        return
    if not enabled:
        if os.path.exists(AUTOSTART):
            os.remove(AUTOSTART)
        return
    os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
    with open(AUTOSTART, "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Keyboard RGB (background)\n"
                f'Exec="{os.path.join(APP_DIR, "keyboard_rgb.py")}" --background\n'
                f"Icon={LOGO}\nNoDisplay=true\n"
                "X-GNOME-Autostart-enabled=true\n")


def windows_turkish(lang_id):
    """Whether a Windows language id (LANGID) is Turkish (primary language 0x1F)."""
    return lang_id & 0x3FF == 0x1F


def system_language():
    """'tr' if the system language is Turkish, otherwise 'en'."""
    if WINDOWS:
        import ctypes
        return "tr" if windows_turkish(ctypes.windll.kernel32.GetUserDefaultUILanguage()) else "en"
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(var):
            return "tr" if os.environ[var].startswith("tr") else "en"
    return "en"


def guess_layout():
    """Preview layout from the first keyboard layout of GNOME (or X11, or Windows)."""
    if WINDOWS:
        import ctypes
        return "tr" if windows_turkish(ctypes.windll.user32.GetKeyboardLayout(0)) else "us"
    try:
        out = subprocess.run(["gsettings", "get", "org.gnome.desktop.input-sources",
                              "sources"], capture_output=True, text=True, timeout=2).stdout
        first = out.split("'xkb', '", 1)[1].split("'", 1)[0] if "'xkb', '" in out else ""
        if not first:
            out = subprocess.run(["setxkbmap", "-query"], capture_output=True, text=True,
                                 timeout=2).stdout
            first = next((ln.split()[-1] for ln in out.splitlines()
                          if ln.startswith("layout:")), "")
    except (OSError, subprocess.SubprocessError):
        first = ""
    return "tr" if first.startswith("tr") else "us"


def hex_to_rgb(text):
    text = text.lstrip("#")
    return [int(text[i:i + 2], 16) for i in (0, 2, 4)]


def rgb_hex(c):
    return "#%02x%02x%02x" % tuple(int(x) for x in c)


def cli(args):
    cmd, rest = args[0], args[1:]
    if cmd == "status":
        st = send()
    elif cmd == "mode" and rest:
        st = send({"mode": rest[0]})
    elif cmd == "next":
        st = send()
        modes = st["modes"]
        st = send({"mode": modes[(modes.index(st["mode"]) + 1) % len(modes)]})
    elif cmd == "color" and rest:
        c = {"color": hex_to_rgb(rest[0])}
        if len(rest) > 1:
            c["color2"] = hex_to_rgb(rest[1])
        st = send(c)
    elif cmd == "speed" and rest:
        st = send({"speed": int(rest[0])})
    elif cmd == "brightness" and rest:
        st = send({"brightness": int(rest[0])})
    else:
        sys.exit(__doc__)
    print("mode: {mode}  color: {color}  2nd color: {color2}  speed: {speed}  "
          "brightness: {brightness}".format(**st))
    print("keyboards: " + (", ".join(st.get("outputs", [])) or "none found"))
    if st.get("info"):
        print(st["info"])


def keyboard_layout(name):
    """Keys of a laptop-style keyboard in the given layout (LAYOUTS).

    Each key: (label, Linux key code, x, y, width, height) in units (1 unit =
    one letter key). Keys with code 0 (Fn) send no events. The main block is
    15 units wide, the numpad starts at 15.25; the F row is low (0.6).
    Returns (keys, width in units).
    """
    keys = []
    turkish, numpad = name.startswith("tr"), not name.endswith("-tkl")

    def row(y, items, x=0.0, h=1.0):
        for label, code, w in items:
            keys.append((label, code, x, y, w, h))
            x += w

    # F row: 16 keys over the 15 units of the main block, 4 keys over the numpad
    frow = [("Esc", 1), ("F1", 59), ("F2", 60), ("F3", 61), ("F4", 62), ("F5", 63),
            ("F6", 64), ("F7", 65), ("F8", 66), ("F9", 67), ("F10", 68), ("F11", 87),
            ("F12", 88), ("PrtSc", 99), ("Ins", 110), ("Del", 111)]
    row(0, [(l, c, 15 / 16) for l, c in frow], h=0.6)

    y = 0.75
    if turkish:   # ISO: L-shaped Enter, extra key next to left Shift
        row(y, [('"', 41, 1)] + [(str(n % 10), n + 1, 1) for n in range(1, 11)]
            + [("*", 12, 1), ("-", 13, 1), (BACKSPACE, 14, 2)])
        row(y + 1, [("Tab", 15, 1.5)] + [(c, k, 1) for c, k in zip(
            "QWERTYUIOPĞÜ", [16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27])])
        row(y + 2, [("Caps", 58, 1.75)] + [(c, k, 1) for c, k in zip(
            "ASDFGHJKLŞİ,", [30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 43])])
        keys.append(("Enter", 28, 13.5, y + 1, 1.5, 2))   # ISO Enter (drawn L-shaped)
        row(y + 3, [("Shift", 42, 1.25), ("<", 86, 1)] + [(c, k, 1) for c, k in zip(
            "ZXCVBNMÖÇ.", [44, 45, 46, 47, 48, 49, 50, 51, 52, 53])] + [("Shift", 54, 2.75)])
    else:         # ANSI: wide one-row Enter, backslash above it
        row(y, [("`", 41, 1)] + [(str(n % 10), n + 1, 1) for n in range(1, 11)]
            + [("-", 12, 1), ("=", 13, 1), (BACKSPACE, 14, 2)])
        row(y + 1, [("Tab", 15, 1.5)] + [(c, k, 1) for c, k in zip(
            "QWERTYUIOP[]", [16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27])]
            + [("\\", 43, 1.5)])
        row(y + 2, [("Caps", 58, 1.75)] + [(c, k, 1) for c, k in zip(
            "ASDFGHJKL;'", [30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40])]
            + [("Enter", 28, 2.25)])
        row(y + 3, [("Shift", 42, 2.25)] + [(c, k, 1) for c, k in zip(
            "ZXCVBNM,./", [44, 45, 46, 47, 48, 49, 50, 51, 52, 53])] + [("Shift", 54, 2.75)])
    row(y + 4, [("Ctrl", 29, 1.25), ("Fn", 0, 1), ("❖", 125, 1), ("Alt", 56, 1.25),
                ("", 57, 5), ("AltGr" if turkish else "Alt", 100, 1.25), ("Ctrl", 97, 1.25),
                ("◀", 105, 1)])
    keys.append(("▲", 103, 13, y + 4, 1, 0.5))
    keys.append(("▼", 108, 13, y + 4.5, 1, 0.5))
    keys.append(("▶", 106, 14, y + 4, 1, 1))
    if not numpad:
        return keys, 15.0

    row(0, [("Home", 102, 1), ("End", 107, 1), ("PgUp", 104, 1), ("PgDn", 109, 1)],
        x=15.25, h=0.6)
    nx = 15.25
    row(y, [("Num", 69, 1), ("/", 98, 1), ("*", 55, 1), ("-", 74, 1)], x=nx)
    row(y + 1, [("7", 71, 1), ("8", 72, 1), ("9", 73, 1)], x=nx)
    row(y + 2, [("4", 75, 1), ("5", 76, 1), ("6", 77, 1)], x=nx)
    row(y + 3, [("1", 79, 1), ("2", 80, 1), ("3", 81, 1)], x=nx)
    row(y + 4, [("0", 82, 2), ("," if turkish else ".", 83, 1)], x=nx)
    keys.append(("+", 78, nx + 3, y + 1, 1, 2))
    keys.append(("⏎", 96, nx + 3, y + 3, 1, 2))
    return keys, 19.25


# Windows fonts have no ⌫ (it shows as a box there)
BACKSPACE = "←" if WINDOWS else "⌫"
LEGEND_FONT = "Ubuntu Sans Condensed SemiBold"   # key letters in the preview
SERVICE_WAIT = 15          # seconds to wait for the service when the window opens
SERVICE_WAIT_HIDDEN = 90   # seconds to wait at login (hidden start)
PRESS_FADE = 0.6   # seconds a pressed key takes to fade in the preview
KEYBOARD_H = 5.75
ICON_PX = 40   # size of the mode card icons (icons/, Noto Animated Emoji, CC BY 4.0)
ICON_FPS = 30   # playback speed of the icon strips
RIPPLE_LIFE = 0.9   # key ripples background: seconds a ripple spreads and fades


def gui(start_hidden=False, selftest=None):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    import math
    import cairo
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, PangoCairo

    CSS = b"""
    window, label, button { font-family: "Lato", "Ubuntu Sans", sans-serif; }
    .preview-frame { border-radius: 14px; }
    /* The window's colorful background (the glass cards sit on it), only on the
       main window, not on dialogs such as the color chooser. The background
       (BACKDROPS) is drawn in Window.draw_backdrop; window and frame stay clear */
    window.tinted { background: transparent; }
    window.tinted decoration { background: transparent; }
    /* clear header bar: the background reaches the top of the window */
    window.tinted headerbar { background: transparent; box-shadow: none;
                              border-color: transparent; }
    window.tinted scrolledwindow, window.tinted viewport { background: transparent;
                                                           border: none; }
    /* glass switches: see-through track, shiny glass knob */
    window.tinted switch {
        background-color: alpha(white, 0.10);
        border: 1px solid alpha(white, 0.18);
        border-top-color: alpha(white, 0.35);
        box-shadow: inset 0 1px 2px alpha(black, 0.35);
    }
    window.tinted switch:checked {
        background-color: alpha(@theme_selected_bg_color, 0.45);
        border-color: alpha(@theme_selected_bg_color, 0.8);
        box-shadow: inset 0 1px 2px alpha(black, 0.25), 0 0 10px alpha(@theme_selected_bg_color, 0.5);
    }
    window.tinted switch slider {
        background: linear-gradient(to bottom, alpha(white, 0.95), alpha(white, 0.65));
        border: 1px solid alpha(white, 0.6);
        box-shadow: 0 1px 4px alpha(black, 0.45), inset 0 -1px alpha(black, 0.10);
    }
    window.tinted switch:hover slider { box-shadow: 0 1px 4px alpha(black, 0.45),
                                                    0 0 0 5px alpha(white, 0.10); }
    /* glass cards: light from the top, fill that clears toward the bottom */
    .mode-card {
        border-radius: 14px; padding: 8px 4px;
        border: 1px solid alpha(currentColor, 0.10);
        border-top-color: alpha(currentColor, 0.35);
        background: linear-gradient(to bottom, alpha(currentColor, 0.13),
                                    alpha(currentColor, 0.03));
        /* sharp shadow: a blurred one is recomputed on every frame of a moving
           background and doubles the CPU use */
        box-shadow: inset 0 1px alpha(currentColor, 0.18), 0 2px 0 alpha(black, 0.25);
        transition: all 200ms ease;
    }
    /* the chosen card is already highlighted: no dotted focus frame (Windows draws one) */
    .mode-card:focus { outline-style: none; }
    .mode-card:hover { background: linear-gradient(to bottom, alpha(currentColor, 0.20),
                                                   alpha(currentColor, 0.06)); }
    .mode-card.chosen {
        border: 1px solid alpha(@theme_selected_bg_color, 0.9);
        background: linear-gradient(to bottom, alpha(@theme_selected_bg_color, 0.38),
                                    alpha(@theme_selected_bg_color, 0.10));
        box-shadow: inset 0 1px alpha(white, 0.3), 0 0 14px alpha(@theme_selected_bg_color, 0.45);
    }
    .mode-name { font-size: 11px; font-weight: 600; }
    .mode-num { font-size: 9px; opacity: 0.45; }
    .section-title { font-family: "Ubuntu Sans Condensed", "Segoe UI", sans-serif; font-weight: 700; font-size: 12px;
                     opacity: 0.6; letter-spacing: 2px; }
    .section-button { padding: 0 4px 0 0; min-height: 0; }
    .description { opacity: 0.75; }
    .info { font-family: "Ubuntu Sans Condensed", "Segoe UI", sans-serif; font-weight: 700; letter-spacing: 1px; }
    /* settings cards and background previews (glass) */
    .glass-card { border-radius: 14px; padding: 10px 12px;
                  border: 1px solid alpha(currentColor, 0.10);
                  border-top-color: alpha(currentColor, 0.30);
                  background: linear-gradient(to bottom, alpha(currentColor, 0.10),
                                              alpha(currentColor, 0.03)); }
    .card-title { font-family: "Ubuntu Sans Condensed", "Segoe UI", sans-serif; font-weight: 700; font-size: 10px;
                  letter-spacing: 2px; opacity: 0.6; }
    .backdrop-tile { border-radius: 10px; padding: 3px; border: 1px solid alpha(currentColor, 0.15);
                     background: alpha(currentColor, 0.04); }
    .backdrop-tile:hover { background: alpha(currentColor, 0.10); }
    .backdrop-tile.chosen { border: 2px solid @theme_selected_bg_color;
                            box-shadow: 0 0 10px alpha(@theme_selected_bg_color, 0.5); }
    /* chosen colors: big round buttons glowing in their own color */
    button.big-color { border-radius: 9999px; padding: 3px; min-width: 0; min-height: 0;
                       border: 2px solid alpha(white, 0.55); background: transparent; }
    button.big-color colorswatch { border-radius: 9999px; min-width: 42px; min-height: 42px; }
    .preset { border-radius: 16px; min-height: 26px; min-width: 26px; padding: 0;
              border: 2px solid alpha(currentColor, 0.15); }
    .preset:hover { border-color: alpha(currentColor, 0.6); }
    """

    def to_rgba(rgb):
        c = Gdk.RGBA()
        c.parse(rgb_hex(rgb))
        return c

    def from_rgba(c):
        return [round(c.red * 255), round(c.green * 255), round(c.blue * 255)]

    class Preview(Gtk.DrawingArea):
        """Live preview of the keyboard.

        The letters glow in the keyboard's current color as if backlit; a
        pressed key fills with light for a moment and fades.
        """

        def __init__(self, layout):
            super().__init__()
            self.color = (0, 0, 0)
            self.pressed = {}          # key code -> press time
            self.tick = None
            self.legend_font = Pango.FontDescription.from_string(LEGEND_FONT)
            self.layers = None   # (width, height, caps, edge mask, letter mask)
            self.set_layout(layout)
            self.set_size_request(-1, 236)
            self.connect("draw", self.on_draw)

        def set_layout(self, layout):
            self.keys, self.units = keyboard_layout(layout)
            self.layers = None
            self.queue_draw()

        def update(self, rgb):
            rgb = tuple(c / 255 for c in rgb)
            if rgb != self.color:
                self.color = rgb
                self.queue_draw()

        def press(self, codes):
            """Lights a key press from the service at once; the fade is drawn
            at the screen refresh rate (tick callback)."""
            now = time.monotonic()
            for code in codes:
                self.pressed[code] = now
            if self.tick is None:
                self.tick = self.add_tick_callback(self.on_tick)
            self.queue_draw()

        def on_tick(self, *_):
            now = time.monotonic()
            self.pressed = {c: t0 for c, t0 in self.pressed.items() if now - t0 < PRESS_FADE}
            self.queue_draw()
            if not self.pressed:
                self.tick = None
                return False
            return True

        @staticmethod
        def rounded(cr, x, y, w, h, r):
            cr.new_sub_path()
            cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()

        @staticmethod
        def iso_enter(cr, x, y, w, h, u, r):
            """L-shaped ISO Enter: wide on top, 0.25 units narrower below."""
            inset = 0.25 * u
            top = h / 2
            cr.new_sub_path()
            cr.move_to(x + r, y)
            cr.line_to(x + w - r, y)
            cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
            cr.line_to(x + w, y + h - r)
            cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
            cr.line_to(x + inset + r, y + h)
            cr.arc(x + inset + r, y + h - r, r, math.pi / 2, math.pi)
            cr.line_to(x + inset, y + top)
            cr.line_to(x + r, y + top)
            cr.arc(x + r, y + top - r, r, math.pi / 2, math.pi)
            cr.line_to(x, y + r)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()

        def key_geometry(self, w, h):
            """For every key (label, code, x, y, width, height, shape, letter
            size, letter height) in pixels."""
            pad = 12
            u = min((w - 2 * pad) / self.units, (h - 2 * pad) / KEYBOARD_H)
            ox = (w - u * self.units) / 2
            oy = (h - u * KEYBOARD_H) / 2
            gap = max(1.5, u * 0.09)
            for label, code, kx, ky, kw, kh in self.keys:
                x, y = ox + kx * u + gap / 2, oy + ky * u + gap / 2
                kwp, khp = kw * u - gap, kh * u - gap
                rad = min(4.0, khp / 4)
                enter = label == "Enter" and kh == 2

                def shape(cr, x=x, y=y, kwp=kwp, khp=khp, rad=rad, enter=enter):
                    if enter:
                        self.iso_enter(cr, x, y, kwp, khp, u, rad)
                    else:
                        self.rounded(cr, x, y, kwp, khp, rad)
                size = u * (0.46 if len(label) == 1 else 0.30 if len(label) <= 3 else 0.25)
                if ky == 0:
                    size *= 0.85
                lh = min(khp, u - gap) if enter else khp
                yield label, code, x, y, kwp, khp, shape, size, lh

        def show_label(self, cr, layout, font, label, x, y, kwp, size, lh):
            font.set_absolute_size(size * Pango.SCALE)
            layout.set_font_description(font)
            layout.set_text(label, -1)
            ink, _ = layout.get_pixel_extents()
            cr.move_to(x + (kwp - ink.width) / 2 - ink.x, y + (lh - ink.height) / 2 - ink.y)
            PangoCairo.show_layout(cr, layout)

        def build_layers(self, cr, w, h):
            """Color-independent layers (drawn once per size): key caps, edge
            mask and letter mask. Each frame only paints the masks in the
            current color."""
            # Drawn in memory (drawing text into an alpha mask on an X surface
            # showed only the first label), then copied to a screen surface
            target = cr.get_target()
            sx, sy = target.get_device_scale()

            def image(fmt):
                img = cairo.ImageSurface(fmt, math.ceil(w * sx), math.ceil(h * sy))
                img.set_device_scale(sx, sy)
                return img
            caps, edges = image(cairo.FORMAT_ARGB32), image(cairo.FORMAT_A8)
            legends = image(cairo.FORMAT_A8)
            cc, ec, lc = cairo.Context(caps), cairo.Context(edges), cairo.Context(legends)
            cc.set_source_rgb(0.12, 0.12, 0.14)
            ec.set_line_width(1.0)
            layout = PangoCairo.create_layout(lc)
            font = self.legend_font.copy()
            for label, _, x, y, kwp, _, shape, size, lh in self.key_geometry(w, h):
                shape(cc)
                cc.fill()
                shape(ec)
                ec.stroke()
                if label:
                    self.show_label(lc, layout, font, label, x, y, kwp, size, lh)

            def to_screen(img, content):
                sim = target.create_similar(content, w, h)
                c = cairo.Context(sim)
                c.set_source_surface(img, 0, 0)
                c.paint()
                return sim
            self.layers = (w, h, to_screen(caps, cairo.CONTENT_COLOR_ALPHA),
                           to_screen(edges, cairo.CONTENT_ALPHA),
                           to_screen(legends, cairo.CONTENT_ALPHA))

        def on_draw(self, _, cr):
            w, h = self.get_allocated_width(), self.get_allocated_height()
            r, g, b = self.color
            glow = max(r, g, b)
            # body: dark, with a halo of light around the keys
            cr.set_source_rgb(0.07, 0.07, 0.09)
            self.rounded(cr, 0, 0, w, h, 14)
            cr.fill()
            # light leaking from under the keys
            grad = cairo.RadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w * 0.6)
            grad.add_color_stop_rgba(0, r, g, b, 0.22 * glow)
            grad.add_color_stop_rgba(1, r, g, b, 0.05 * glow)
            cr.set_source(grad)
            self.rounded(cr, 4, 4, w - 8, h - 8, 11)
            cr.fill()

            if self.layers is None or self.layers[:2] != (w, h):
                self.build_layers(cr, w, h)
            _, _, caps, edges, legends = self.layers
            cr.set_source_surface(caps, 0, 0)
            cr.paint()
            # light leaking at the edges and backlit letters
            cr.set_source_rgba(r, g, b, 0.35 + 0.4 * glow)
            cr.mask_surface(edges, 0, 0)
            cr.set_source_rgba(0.25 + 0.75 * r, 0.25 + 0.75 * g, 0.25 + 0.75 * b,
                               0.55 + 0.45 * glow)
            cr.mask_surface(legends, 0, 0)
            if not self.pressed:
                return

            # pressed keys: the cap fills with light, the letter darkens
            now = time.monotonic()
            layout = PangoCairo.create_layout(cr)
            font = self.legend_font.copy()
            for label, code, x, y, kwp, _, shape, size, lh in self.key_geometry(w, h):
                if code not in self.pressed:
                    continue
                hit = max(0.0, 1 - (now - self.pressed[code]) / PRESS_FADE)
                if not hit:
                    continue
                shape(cr)
                cr.set_source_rgb(0.12 + 0.75 * r * hit, 0.12 + 0.75 * g * hit,
                                  0.14 + 0.75 * b * hit)
                cr.fill()
                shape(cr)
                cr.set_source_rgba(1, 1, 1, 0.35 * hit)
                cr.fill()
                # the cap covers the inner half of the edge: paint the edge again inside the key
                cr.save()
                shape(cr)
                cr.clip()
                cr.set_source_rgba(r, g, b, 0.35 + 0.4 * glow)
                cr.mask_surface(edges, 0, 0)
                cr.restore()
                if label:
                    cr.set_source_rgba(0.05, 0.05, 0.07, 0.6 + 0.4 * hit)
                    self.show_label(cr, layout, font, label, x, y, kwp, size, lh)

    class Window(Gtk.ApplicationWindow):
        def __init__(self, app, st, hidden=False):
            global LANG
            LANG = st.get("lang") or system_language()
            super().__init__(application=app, title=tr("Keyboard RGB"))
            self.background = st.get("background", False)
            set_autostart(self.background)   # keep the autostart file in step with the setting
            self.set_default_size(780, -1)
            self.set_resizable(False)
            self.set_position(Gtk.WindowPosition.CENTER)
            self.get_style_context().add_class("tinted")
            self.cards = {}
            self.minis = {}
            self.icons = {}   # mode -> (scaled frame strip, frame count)
            self.hovered = None   # mode card under the mouse; only its icon plays
            self.hover_t0 = 0.0   # when the mouse entered the card
            self.updating = False
            self.mode = st["mode"]
            self.backdrop = st.get("backdrop", "still")
            self.ripples = []   # key ripples background: (start, x share, y share, color)
            self.tiles = {}   # background -> (button, drawing area)
            self.tile_hovered = None   # background preview under the mouse; only it plays
            self.tile_id = 0
            self.poll_id = 0
            self.capture_id = 0
            layout = st.get("layout") or guess_layout()

            hb = Gtk.HeaderBar(show_close_button=True, title=tr("Keyboard RGB"))
            self.set_titlebar(hb)
            if os.path.exists(LOGO):
                self.set_icon_from_file(LOGO)
                logo = GdkPixbuf.Pixbuf.new_from_file_at_size(LOGO, 26, 26)
                hb.pack_start(Gtk.Image.new_from_pixbuf(logo))
            self.enable = Gtk.Switch(active=st.get("enabled", True), valign=Gtk.Align.CENTER)
            self.enable.set_tooltip_text(tr("When off, the app writes the default color to "
                                            "the keyboard once, then leaves the keyboard "
                                            "colors alone"))
            self.enable.connect("notify::active", self.on_enable)
            hb.pack_end(self.enable)
            hb.pack_end(Gtk.Label(label=tr("App")))

            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            box.set_border_width(16)
            # On a short screen the content scrolls instead of the window
            # running off the bottom of the screen
            scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                          propagate_natural_height=True)
            # the window opens centered on the screen under the mouse pointer
            display = Gdk.Display.get_default()
            _, px, py = display.get_default_seat().get_pointer().get_position()
            monitor = display.get_monitor_at_point(px, py)
            if monitor:
                scroller.set_max_content_height(monitor.get_workarea().height - 80)
            scroller.add(box)
            self.add(scroller)
            self.body = box   # dimmed while the app is off

            # Preview + info
            self.preview = Preview(layout)
            box.pack_start(self.preview, False, False, 0)
            row = Gtk.Box(spacing=8)
            self.desc = Gtk.Label(xalign=0, wrap=True, max_width_chars=40)
            self.desc.get_style_context().add_class("description")
            self.info = Gtk.Label(xalign=1)
            self.info.get_style_context().add_class("info")
            row.pack_start(self.desc, True, True, 0)
            row.pack_end(self.info, False, False, 0)
            box.pack_start(row, False, False, 0)

            # Modes: groups share a row as long as they fit
            grid = Gtk.Grid(column_homogeneous=True, column_spacing=6, row_spacing=6)
            i, col, row = 0, 0, 0
            for title, count in MODE_GROUPS:
                if col + count > MODE_COLUMNS:
                    col, row = 0, row + 2
                cards = []
                grid.attach(self.section(tr(title), cards), col, row, count, 1)
                for j in range(count):
                    key, name = MODES[i][:2]
                    cards.append(self.mode_card(i, key, name))
                    grid.attach(cards[-1], col + j, row + 1, 1, 1)
                    i += 1
                col += count
            box.pack_start(grid, False, False, 0)
            self.minis_id = 0   # icon animation: only while the mouse is over a card

            # Colors: the two chosen colors on the left, presets on the right (two glass cards)
            color_parts = []
            box.pack_start(self.section(tr("COLORS"), color_parts), False, False, 0)
            self.c1 = Gtk.ColorButton.new_with_rgba(to_rgba(st["color"]))
            self.c2 = Gtk.ColorButton.new_with_rgba(to_rgba(st["color2"]))
            self.c1.set_tooltip_text(tr("Main color"))
            self.c2.set_tooltip_text(tr("2nd color"))
            self.c1.connect("color-set", lambda b: send({"color": from_rgba(b.get_rgba())}))
            self.c2.connect("color-set", lambda b: send({"color2": from_rgba(b.get_rgba())}))
            for btn in (self.c1, self.c2):
                btn.get_style_context().add_class("big-color")
                btn.set_valign(Gtk.Align.CENTER)
                btn.connect("notify::rgba", self.glow_color_button)
                self.glow_color_button(btn)
            swap = Gtk.Button.new_from_icon_name("object-flip-horizontal-symbolic",
                                                 Gtk.IconSize.BUTTON)
            swap.set_tooltip_text(tr("Swap colors"))
            swap.set_valign(Gtk.Align.CENTER)
            swap.connect("clicked", self.on_swap)
            self.c1_lbl = Gtk.Label(label=tr("Main"))
            self.c2_lbl = Gtk.Label(label=tr("2nd"))
            self.color_box = self.glass_card(tr("SELECTED"))   # dimmed in modes without colors
            crow = Gtk.Box(spacing=14, halign=Gtk.Align.CENTER)
            for pair in ((self.c1, self.c1_lbl), None, (self.c2, self.c2_lbl)):
                if pair is None:   # swap button between the two colors
                    crow.pack_start(swap, False, False, 0)
                    continue
                btn, lbl = pair
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                lbl.get_style_context().add_class("mode-name")
                col.pack_start(btn, False, False, 0)
                col.pack_start(lbl, False, False, 0)
                crow.pack_start(col, False, False, 0)
            self.color_box.pack_start(crow, True, False, 0)
            presets = self.glass_card(tr("PRESETS"))
            self.presets_row = Gtk.Box(spacing=6)
            for name, a, b in PRESETS:
                self.presets_row.pack_start(self.preset_button(name, a, b), False, False, 0)
            presets.pack_start(self.presets_row, False, False, 0)
            # Solid colors: a click switches to Static with that color (outside the
            # dimmed parts, so they work even when the colors are dimmed)
            srow = Gtk.Box(spacing=6)
            for name, c in SOLIDS:
                srow.pack_start(self.preset_button(name, c, c, self.apply_solid), False, False, 0)
            presets.pack_start(srow, False, False, 0)
            colors = Gtk.Grid(column_spacing=8, column_homogeneous=True)
            colors.attach(self.color_box, 0, 0, 2, 1)
            colors.attach(presets, 2, 0, 3, 1)
            box.pack_start(colors, False, False, 0)
            color_parts.append(colors)

            # Settings: two glass cards (Light, App), background previews below
            setting_parts = []
            box.pack_start(self.section(tr("SETTINGS"), setting_parts), False, False, 0)
            self.speed_row, self.speed = self.slider(tr("Speed"), st["speed"], "speed")
            bright_row, self.bright = self.slider(tr("Brightness"), st["brightness"], "brightness")
            prow = Gtk.Box(spacing=8)
            self.power = Gtk.Switch(valign=Gtk.Align.CENTER)
            self.power.connect("notify::active", self.on_power)
            prow.pack_start(self.power, False, False, 0)
            prow.pack_start(Gtk.Label(label=tr("Light"), xalign=0), False, False, 0)
            prow.set_tooltip_text(tr("Keyboard light on / off (Space)"))
            drow = Gtk.Box(spacing=8)
            drow.pack_start(Gtk.Label(label=tr("Default color"), xalign=0), False, False, 0)
            self.cdef = Gtk.ColorButton.new_with_rgba(to_rgba(st["default_color"]))
            self.cdef.set_tooltip_text(tr("Color the keyboard returns to when the window closes"))
            self.cdef.connect("color-set",
                              lambda b: send({"default_color": from_rgba(b.get_rgba())}))
            drow.pack_start(self.cdef, False, False, 0)
            bg = Gtk.Box(spacing=8)
            self.bg_switch = Gtk.Switch(active=self.background, valign=Gtk.Align.CENTER)
            self.bg_switch.connect("notify::active", self.on_background)
            bg.pack_start(self.bg_switch, False, False, 0)
            bg.pack_start(Gtk.Label(label=tr("Run in background"), xalign=0), False, False, 0)
            bg.set_tooltip_text(tr("When on, effects continue after closing the window and "
                                   "the app starts in the background at login. When off, "
                                   "the keyboard returns to the default color when the "
                                   "window closes."))
            lrow = Gtk.Box(spacing=8)
            lrow.pack_start(Gtk.Label(label=tr("Language"), xalign=0), False, False, 0)
            self.lang = Gtk.ComboBoxText()
            self.lang.append("en", "English")
            self.lang.append("tr", "Türkçe")
            self.lang.set_active_id(LANG)
            self.lang.connect("changed", self.on_lang)
            lrow.pack_start(self.lang, False, False, 0)
            krow = Gtk.Box(spacing=8)
            krow.set_tooltip_text(tr("Keyboard layout of the preview"))
            krow.pack_start(Gtk.Label(label=tr("Layout"), xalign=0), False, False, 0)
            self.layout = Gtk.ComboBoxText()
            for key, name in LAYOUTS:
                self.layout.append(key, tr(name))
            self.layout.set_active_id(layout)
            self.layout.connect("changed", self.on_layout)
            krow.pack_start(self.layout, False, False, 0)
            light = self.glass_card(tr("LIGHT"))
            top = Gtk.Box(spacing=8)
            top.pack_start(prow, False, False, 0)
            top.pack_end(drow, False, False, 0)
            for w in (top, self.speed_row, bright_row):
                light.pack_start(w, False, False, 0)
            app_card = self.glass_card(tr("APP"))
            for w in (bg, lrow, krow):
                app_card.pack_start(w, False, False, 0)
            cards = Gtk.Grid(column_spacing=8, column_homogeneous=True)
            cards.attach(light, 0, 0, 1, 1)
            cards.attach(app_card, 1, 0, 1, 1)
            box.pack_start(cards, False, False, 0)
            bcard = self.glass_card(tr("BACKGROUND"))
            bgrid = Gtk.Grid(column_spacing=6, column_homogeneous=True)
            for n, (key, name) in enumerate(BACKDROPS):
                bgrid.attach(self.backdrop_tile(key, name), n, 0, 1, 1)
            bcard.pack_start(bgrid, False, False, 0)
            # Keyboards: every plugged-in keyboard; the RGB ones can be turned on/off
            self.kbd_card = self.glass_card(tr("KEYBOARDS"))
            self.kbd_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            self.kbd_card.pack_start(self.kbd_rows, False, False, 0)
            self.kbd_state = None
            box.pack_start(self.kbd_card, False, False, 0)
            box.pack_start(bcard, False, False, 0)
            setting_parts += [cards, self.kbd_card, bcard]

            # While the window (or the app running in the background) is open
            # the effects stay on: when this connection closes the service
            # returns to the default color. Status requests use it too.
            self.connect_hold()
            self.ev = None
            self.got_press = False   # a key press arrived (checked by --selftest)
            self.closed = False   # the old window closes when the language changes
            self.connect_events()

            self.connect("key-press-event", self.on_key)
            # moving background: every frame redraws the whole window (CPU
            # load), so it plays only while the window is in front (active)
            self.backdrop_id = 0
            self.connect("draw", self.draw_backdrop)
            self.connect("notify::is-active", self.backdrop_active)
            self.connect("delete-event", self.on_delete)
            self.connect("destroy", self.on_destroy)
            hb.show_all()
            scroller.show_all()
            self.body.set_sensitive(self.enable.get_active())
            if not hidden:
                self.show()
            self.select_mode(st["mode"], send_cmd=False)
            self.refresh(st)
            # While hidden the preview is not drawn; the service is polled once a second
            self.connect("show", lambda *_: self.set_poll(66))
            self.connect("hide", lambda *_: self.set_poll(1000))
            self.set_poll(66 if self.get_visible() else 1000)

        # helpers
        def section(self, text, parts=None):
            """Section title. With parts, clicking the title shows or hides
            them (the arrow points down while open, right while closed)."""
            lbl = Gtk.Label(label=text, xalign=0)
            lbl.get_style_context().add_class("section-title")
            if parts is None:
                return lbl
            arrow = Gtk.Image.new_from_icon_name("pan-down-symbolic", Gtk.IconSize.MENU)
            arrow.get_style_context().add_class("section-title")
            row = Gtk.Box(spacing=2)
            row.pack_start(arrow, False, False, 0)
            row.pack_start(lbl, False, False, 0)
            btn = Gtk.Button(relief=Gtk.ReliefStyle.NONE, halign=Gtk.Align.START)
            btn.get_style_context().add_class("section-button")
            btn.set_tooltip_text(tr("Expand / collapse"))
            btn.add(row)

            def toggle(_):
                # the window keeps its size: on the first click the content's
                # full height is pinned, a closed section leaves empty space.
                # GTK takes the border (top + bottom) off the requested height,
                # so it is added back.
                body = self.body
                if body.get_size_request()[1] < 0:
                    body.set_size_request(-1, body.get_allocated_height()
                                          + 2 * body.get_border_width())
                shown = not parts[0].get_visible()
                for w in parts:
                    w.set_visible(shown)
                arrow.set_from_icon_name("pan-down-symbolic" if shown else "pan-end-symbolic",
                                         Gtk.IconSize.MENU)
            btn.connect("clicked", toggle)
            return btn

        def glass_card(self, title):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.get_style_context().add_class("glass-card")
            lbl = Gtk.Label(label=title, xalign=0)
            lbl.get_style_context().add_class("card-title")
            card.pack_start(lbl, False, False, 0)
            return card

        def backdrop_tile(self, key, name):
            """Background preview: a click chooses that background, it plays
            while the mouse is over it."""
            btn = Gtk.Button(relief=Gtk.ReliefStyle.NONE)
            ctx = btn.get_style_context()
            ctx.add_class("backdrop-tile")
            if key == self.backdrop:
                ctx.add_class("chosen")
            da = Gtk.DrawingArea()
            da.set_size_request(-1, 40)
            da.connect("draw", self.draw_tile, key)
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            nm = Gtk.Label(label=tr(name), ellipsize=Pango.EllipsizeMode.END)
            nm.get_style_context().add_class("mode-name")
            v.pack_start(da, False, False, 0)
            v.pack_start(nm, False, False, 0)
            btn.add(v)
            btn.connect("enter-notify-event", lambda *_: self.tile_hover(key))
            btn.connect("leave-notify-event", lambda *_: self.tile_hover(None))
            btn.connect("clicked", lambda _: self.choose_backdrop(key))
            self.tiles[key] = (btn, da)
            return btn

        def draw_tile(self, da, cr, key):
            w, h = da.get_allocated_width(), da.get_allocated_height()
            r = 7
            cr.new_sub_path()
            cr.arc(w - r, r, r, -math.pi / 2, 0)
            cr.arc(w - r, h - r, r, 0, math.pi / 2)
            cr.arc(r, h - r, r, math.pi / 2, math.pi)
            cr.arc(r, r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()
            cr.clip()
            # a still frame at rest; running time while the mouse is over it
            t = time.monotonic() if key == self.tile_hovered else 2.2
            ripple = [(t - t % RIPPLE_LIFE, 0.5, 0.5, (0.36, 0.61, 0.97))]
            self.paint_backdrop(cr, 0, 0, w, h, key, t, ripple)
            return False

        def tile_hover(self, key):
            old, self.tile_hovered = self.tile_hovered, key
            for k in (old, key):
                if k:
                    self.tiles[k][1].queue_draw()
            if key and not self.tile_id:
                self.tile_id = GLib.timeout_add(33, self.tile_step)
            return False

        def tile_step(self):
            if not self.tile_hovered:
                self.tile_id = 0
                return False
            self.tiles[self.tile_hovered][1].queue_draw()
            return True

        def choose_backdrop(self, key):
            self.backdrop = key
            send({"backdrop": key})
            for k, (btn, _) in self.tiles.items():
                ctx = btn.get_style_context()
                (ctx.add_class if k == key else ctx.remove_class)("chosen")
            self.backdrop_active()
            self.queue_draw()

        def mode_card(self, i, key, name):
            btn = Gtk.Button(relief=Gtk.ReliefStyle.NONE)
            btn.get_style_context().add_class("mode-card")
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            # the mode's icon; plays the effect while the mouse is over the card
            ic = Gtk.DrawingArea(halign=Gtk.Align.CENTER)
            ic.set_size_request(ICON_PX + 8, ICON_PX + 4)
            # strip: frames side by side; frame count = width / height
            sf = self.get_scale_factor()
            pb = GdkPixbuf.Pixbuf.new_from_file(os.path.join(APP_DIR, "icons", key + ".png"))
            n = pb.get_width() // pb.get_height()
            pb = pb.scale_simple(ICON_PX * sf * n, ICON_PX * sf, GdkPixbuf.InterpType.HYPER)
            self.icons[key] = (Gdk.cairo_surface_create_from_pixbuf(pb, sf, None), n)
            ic.connect("draw", self.draw_mini, key)
            self.minis[key] = ic
            btn.connect("enter-notify-event", lambda *_: self.set_hovered(key))
            btn.connect("leave-notify-event", lambda *_: self.set_hovered(None))
            nm = Gtk.Label(label=tr(name))
            nm.get_style_context().add_class("mode-name")
            num = Gtk.Label(label=str((i + 1) % 10) if i < 10 else " ")
            num.get_style_context().add_class("mode-num")
            for w in (ic, nm, num):
                v.pack_start(w, False, False, 0)
            btn.add(v)
            btn.set_tooltip_text(tr(MODES[i][2]))
            btn.connect("clicked", lambda _: self.select_mode(key))
            self.cards[key] = btn
            return btn

        def set_hovered(self, key):
            old, self.hovered = self.hovered, key
            if key != old:
                self.hover_t0 = time.monotonic()   # the animation starts over on every entry
            if key and not self.minis_id:
                self.minis_id = GLib.timeout_add(33, self.tick_minis)
            for k in (old, key):
                if k:
                    self.minis[k].queue_draw()   # the old card goes back to its first frame
            return False

        def tick_minis(self):
            """Redraws the icon of the card under the mouse 30 times a second."""
            if not self.hovered:
                self.minis_id = 0
                return False
            if self.get_visible():
                self.minis[self.hovered].queue_draw()
            return True

        def draw_mini(self, w, cr, key):
            """The mode's moving icon (icons/): first frame at rest, plays under the mouse."""
            strip, n = self.icons[key]
            i = int((time.monotonic() - self.hover_t0) * ICON_FPS) % n if key == self.hovered else 0
            x = (w.get_allocated_width() - ICON_PX) / 2
            y = (w.get_allocated_height() - ICON_PX) / 2
            cr.rectangle(x, y, ICON_PX, ICON_PX)
            cr.clip()
            cr.set_source_surface(strip, x - i * ICON_PX, y)
            cr.paint()

        def preset_button(self, name, a, b, action=None):
            btn = Gtk.Button()
            btn.set_tooltip_text(tr(name))
            ctx = btn.get_style_context()
            ctx.add_class("preset")
            prov = Gtk.CssProvider()
            prov.load_from_data(
                ("button { background-image: linear-gradient(135deg, %s 50%%, %s 50%%); }"
                 % (rgb_hex(a), rgb_hex(b))).encode())
            ctx.add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            btn.connect("clicked", lambda _: (action or self.apply_preset)(a, b))
            return btn

        def slider(self, label, value, key):
            row = Gtk.Box(spacing=8)
            lbl = Gtk.Label(label=label, xalign=0)
            lbl.set_size_request(76, -1)
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
            sc.set_value(value)
            # the value in a fixed-width label instead of GTK's own: 32 and 100 line up
            sc.set_draw_value(False)
            val = Gtk.Label(label=str(int(value)), width_chars=3, xalign=1)
            sc.connect("value-changed", lambda s: send({key: int(s.get_value())}))
            sc.connect("value-changed", lambda s: val.set_text(str(int(s.get_value()))))
            row.pack_start(lbl, False, False, 0)
            row.pack_start(sc, True, True, 0)
            row.pack_start(val, False, False, 0)
            return row, sc

        def show_keyboards(self, st):
            """Fills the keyboards card from the service's list (only when it changed)."""
            state = (st.get("keyboards", []), st.get("openrgb", False))
            if state == self.kbd_state:
                return
            self.kbd_state = state
            for child in self.kbd_rows.get_children():
                child.destroy()
            keyboards, openrgb = state
            if not keyboards:
                self.kbd_rows.pack_start(Gtk.Label(label=tr("No keyboard found"), xalign=0),
                                         False, False, 0)
            for k in keyboards:
                row = Gtk.Box(spacing=8)
                sw = Gtk.Switch(active=k["on"], valign=Gtk.Align.CENTER)
                name = Gtk.Label(label=tr(k["name"]), xalign=0,
                                 ellipsize=Pango.EllipsizeMode.END)
                kind = Gtk.Label(xalign=1)
                kind.get_style_context().add_class("description")
                if k["id"]:
                    kind.set_text(tr("Laptop's own light") if k["via"] == "HP"
                                  else tr("through OpenRGB"))
                    sw.set_tooltip_text(tr("Show the effects on this keyboard"))
                    sw.connect("notify::active", lambda w, _, oid=k["id"]:
                               send({"keyboard": oid, "on": w.get_active()}))
                else:   # no known way to light it: shown dimmed, with the reason
                    kind.set_text(tr("No light control"))
                    sw.set_sensitive(False)
                    name.set_sensitive(False)
                    row.set_tooltip_text(tr(
                        "The app knows no way to change this keyboard's color. If it has "
                        "RGB lighting, OpenRGB may support it: install OpenRGB and start "
                        "its SDK server."))
                row.pack_start(sw, False, False, 0)
                row.pack_start(name, True, True, 0)
                row.pack_end(kind, False, False, 0)
                self.kbd_rows.pack_start(row, False, False, 0)
            if not openrgb:
                hint = Gtk.Box(spacing=4)
                lbl = Gtk.Label(label=tr("OpenRGB is not running: other RGB keyboards need it."),
                                xalign=0, wrap=True)
                lbl.get_style_context().add_class("description")
                hint.pack_start(lbl, False, False, 0)
                hint.pack_start(Gtk.LinkButton.new_with_label("https://openrgb.org",
                                                              "openrgb.org"), False, False, 0)
                self.kbd_rows.pack_start(hint, False, False, 0)
            self.kbd_rows.show_all()

        # events
        def select_mode(self, key, send_cmd=True):
            if send_cmd:
                send({"mode": key, "off": False})   # choosing a mode also turns the light on
            self.mode = key
            self.update_capture()
            for k, card in self.cards.items():
                ctx = card.get_style_context()
                (ctx.add_class if k == key else ctx.remove_class)("chosen")
            meta = MODES[MODE_KEYS.index(key)]
            self.desc.set_text(tr(meta[2]))
            uses = meta[3]
            # in a mode without colors the section is dimmed, not hidden: the window keeps its height
            for w in (self.color_box, self.presets_row):
                w.set_sensitive("1" in uses or "2" in uses)
            for w in (self.c1, self.c1_lbl):
                w.set_sensitive("1" in uses)
            for w in (self.c2, self.c2_lbl):
                w.set_sensitive("2" in uses)
            self.speed_row.set_sensitive("s" in uses)
            if send_cmd:
                self.set_power({"off": False})
            self.cards[key].grab_focus()

        def on_power(self, sw, _):
            if self.updating:
                return
            send({"off": not sw.get_active()})

        def set_power(self, st):
            """Sets the switch to the service's light state (without sending)."""
            self.updating = True
            self.power.set_active(not st.get("off", False))
            self.updating = False

        def on_swap(self, _):
            a, b = self.c1.get_rgba(), self.c2.get_rgba()
            self.c1.set_rgba(b)
            self.c2.set_rgba(a)
            send({"color": from_rgba(b), "color2": from_rgba(a)})

        def glow_color_button(self, btn, *_):
            """A halo in the big color button's own color."""
            c = btn.get_rgba()
            prov = getattr(btn, "glow", None)
            if prov is None:
                prov = btn.glow = Gtk.CssProvider()
                btn.get_style_context().add_provider(
                    prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            prov.load_from_data(("button { box-shadow: 0 0 14px rgba(%d, %d, %d, 0.6); }"
                                 % (c.red * 255, c.green * 255, c.blue * 255)).encode())

        def apply_preset(self, a, b):
            self.c1.set_rgba(to_rgba(a))
            self.c2.set_rgba(to_rgba(b))
            send({"color": a, "color2": b})

        def apply_solid(self, c, _):
            self.c1.set_rgba(to_rgba(c))
            send({"color": c})
            self.select_mode("static")

        def on_lang(self, combo):
            lang = combo.get_active_id()
            if lang == LANG:
                return
            send({"lang": lang})
            # The window is rebuilt in the new language. The new window connects
            # before the old one closes, so the keyboard does not fall back to
            # the default color meanwhile.
            Window(self.get_application(), send())
            self.destroy()

        def on_layout(self, combo):
            send({"layout": combo.get_active_id()})
            self.preview.set_layout(combo.get_active_id())

        def on_enable(self, sw, _):
            send({"enabled": sw.get_active()})
            self.body.set_sensitive(sw.get_active())

        def refresh(self, st):
            self.preview.update(st.get("current", [0, 0, 0]))
            self.info.set_text(tr(st.get("info", "")))
            names = st.get("outputs", [])
            self.info.set_tooltip_text(tr("Keyboards showing the color: ") + ", ".join(names)
                                       if names else None)
            self.show_keyboards(st)
            if st["mode"] != self.mode:   # changed from the command line
                self.select_mode(st["mode"], send_cmd=False)
            if self.power.get_active() == st.get("off", False):
                self.set_power(st)

        def connect_hold(self):
            self.hold = connect()   # restarts the service if it stopped
            self.hold_file = self.hold.makefile("rb")
            self.req({"hold": True})

        def connect_events(self):
            """Subscribes to the service in a reader thread; key presses arrive
            on this connection at once. (A thread rather than a GLib watch: a
            GLib watch cannot take a socket on Windows.)"""
            threading.Thread(target=self.read_events, daemon=True).start()

        def read_events(self):
            while not self.closed:
                try:
                    self.ev = service.ipc_socket()
                    self.ev.settimeout(None)
                    self.ev.sendall(b'{"subscribe": true}\n')
                    for line in self.ev.makefile("rb"):
                        if line.startswith(b'{"press"'):
                            GLib.idle_add(self.on_press, json.loads(line)["press"])
                except (OSError, ValueError):
                    pass
                time.sleep(2)   # the service restarted: subscribe again

        def on_press(self, codes):
            self.got_press = True
            if self.get_visible():
                self.preview.press(codes)
                self.add_ripple()
            return False

        def req(self, cmd=None):
            """Sends a command on the lasting connection and reads the answer."""
            try:
                self.hold.sendall(json.dumps(cmd or {}).encode() + b"\n")
                return json.loads(self.hold_file.readline())
            except (OSError, ValueError):
                # if the service restarted, renew the connection
                try:
                    self.hold.close()
                    self.connect_hold()
                except OSError:
                    pass
                raise OSError("service not responding")

        def update_capture(self):
            """The screen capture timer runs only in the screen color mode."""
            if self.mode == "screen" and not self.capture_id:
                self.capture_id = GLib.timeout_add(150, self.capture_screen)

        def set_poll(self, ms):
            if self.poll_id:
                GLib.source_remove(self.poll_id)
            self.poll_id = GLib.timeout_add(ms, self.poll)

        def capture_screen(self):
            """Screen color mode: sends the screen's average color to the service.

            Copying the whole screen (8 MB at 1080p) is costly; instead 12
            evenly spaced horizontal strips (1 pixel high each) are taken and
            40 points of each strip are sampled. Works on X11 (on Wayland the
            screen cannot be read this way).
            """
            if self.mode != "screen":
                self.capture_id = 0
                return False
            root = Gdk.get_default_root_window()
            width, height = root.get_width(), root.get_height()
            step = max(1, width // 40)
            tot, wsum = [0.0, 0.0, 0.0], 0.0
            for row in range(SCREEN_ROWS):
                y = int((row + 0.5) * height / SCREEN_ROWS)
                pb = Gdk.pixbuf_get_from_window(root, 0, y, width, 1)
                if pb is None:
                    return True
                data, nch = pb.get_pixels(), pb.get_n_channels()
                for i in range(0, width * nch, step * nch):
                    r, g, b = data[i], data[i + 1], data[i + 2]
                    # vivid colors count more, gray/black areas less
                    w = (max(r, g, b) - min(r, g, b)) + 8
                    tot[0] += r * w
                    tot[1] += g * w
                    tot[2] += b * w
                    wsum += w
            avg = [c / wsum / 255 for c in tot]
            h, s, v = colorsys.rgb_to_hsv(*avg)
            rgb = colorsys.hsv_to_rgb(h, min(1.0, s * 1.5), max(0.15, v))
            try:
                self.req({"screen": [round(c * 255) for c in rgb]})
            except OSError:
                pass
            return True

        def on_background(self, sw, _):
            self.background = sw.get_active()
            send({"background": self.background})
            set_autostart(self.background)

        def backdrop_active(self, *_):
            """A moving background redraws the whole window every frame (CPU
            load): it plays only while the window is active and the
            background moves."""
            run = self.is_active() and self.backdrop != "still"
            if run and not self.backdrop_id:
                self.backdrop_id = GLib.timeout_add(33, self.backdrop_step)   # 30 FPS
            elif not run and self.backdrop_id:
                GLib.source_remove(self.backdrop_id)
                self.backdrop_id = 0

        def backdrop_step(self):
            # the key ripples background is redrawn only while a ripple spreads
            if self.backdrop != "ripples" or self.ripples:
                self.queue_draw()
            return True

        def add_ripple(self):
            # only while the background plays (window in front): otherwise the
            # ripple is drawn once and stays frozen on the screen
            if self.backdrop == "ripples" and self.backdrop_id:
                r, g, b = self.preview.color
                if max(r, g, b) < 0.15:   # dark keyboard: whitish ripple
                    r = g = b = 0.8
                self.ripples.append((time.monotonic(), random.random(),
                                     random.random(), (r, g, b)))
                self.queue_draw()   # draw now, without waiting for the next frame

        @staticmethod
        def blob(cr, cx, cy, rx, ry, rgb, alpha):
            """An elliptical spot of light centered on (cx, cy), fading to its edge."""
            cr.save()
            cr.translate(cx, cy)
            cr.scale(rx, ry)
            grad = cairo.RadialGradient(0, 0, 0, 0, 0, 1)
            grad.add_color_stop_rgba(0, *rgb, alpha)
            grad.add_color_stop_rgba(1, *rgb, 0)
            cr.set_source(grad)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.fill()
            cr.restore()

        def paint_backdrop(self, cr, x, y, w, h, z, t, ripples):
            """Draws background z into (x, y, w, h): the window and the
            previews in the settings use the same drawing."""
            cr.set_source_rgb(0x14 / 255, 0x28 / 255, 0x3c / 255)
            cr.paint()
            orange, green, purple = (0.88, 0.48, 0.25), (0.21, 0.63, 0.48), (0.54, 0.31, 0.82)
            if z in ("still", "ripples"):
                k = 1 if z == "still" else 0.6
                self.blob(cr, x + w * 0.08, y, w * 0.6, h * 0.45, orange, 0.85 * k)
                self.blob(cr, x + w * 0.5, y + h, w * 0.6, h * 0.5, green, 0.75 * k)
                self.blob(cr, x + w * 0.95, y + h * 0.1, w * 0.6, h * 0.5, purple, 0.85 * k)
            elif z == "drift":
                for (cx, cy, rgb, al, f) in ((0.3, 0.3, orange, 0.85, 0),
                                             (0.5, 0.75, green, 0.75, 2),
                                             (0.7, 0.35, purple, 0.85, 4)):
                    self.blob(cr, x + w * (cx + 0.25 * math.sin(t * 0.17 + f)),
                              y + h * (cy + 0.25 * math.cos(t * 0.13 + f)),
                              w * 0.55, h * 0.4, rgb, al)
            elif z == "keyboard":
                # the keyboard's current color; with the light off / a dark
                # keyboard the two chosen colors
                kr, kg, kb = self.preview.color
                bright = max(kr, kg, kb)
                if bright < 0.05:
                    chosen = [(c.red, c.green, c.blue)
                              for c in (self.c1.get_rgba(), self.c2.get_rgba())]
                    colors, bright = (chosen[0], chosen[1], chosen[0]), 0.6
                else:
                    hh, ll, ss = colorsys.rgb_to_hls(kr, kg, kb)
                    colors = [colorsys.hls_to_rgb((hh + d) % 1, max(ll, 0.35), ss)
                              for d in (-0.08, 0.08, 0)]
                # the spots drift, so the background stays alive in one-color modes too
                for (cx, cy, f), rgb in zip(((0.2, 0.2, 0), (0.8, 0.3, 2), (0.5, 0.85, 4)),
                                            colors):
                    self.blob(cr, x + w * (cx + 0.15 * math.sin(t * 0.3 + f)),
                              y + h * (cy + 0.15 * math.cos(t * 0.25 + f)),
                              w * 0.6, h * 0.45, rgb, 0.25 + 0.6 * bright)
            elif z == "cycle":
                for (cx, cy, d, ry) in ((0.08, 0, 0, 0.45), (0.5, 1, 1 / 3, 0.5),
                                        (0.95, 0.1, 2 / 3, 0.5)):
                    rgb = colorsys.hls_to_rgb((t / 40 + d) % 1, 0.5, 0.65)
                    self.blob(cr, x + w * cx, y + h * cy, w * 0.6, h * ry, rgb, 0.85)
            if z == "aurora":
                # three waving curtains of light hanging from the top
                cr.set_operator(cairo.OPERATOR_ADD)
                for i, color in enumerate(((60, 230, 150), (150, 90, 240), (60, 190, 230))):
                    mid = h * (0.16 + 0.07 * i)
                    cr.move_to(x, y)
                    for k in range(0, int(w) + 8, 8):
                        u = k / w
                        cr.line_to(x + k, y + mid + math.sin(u * 5 + t * 0.5 + i * 2) * h * 0.06
                                   + math.sin(u * 11 - t * 0.35) * h * 0.025)
                    cr.line_to(x + w, y)
                    cr.close_path()
                    grad = cairo.LinearGradient(0, y, 0, y + mid + h * 0.09)
                    c = tuple(v / 255 for v in color)
                    grad.add_color_stop_rgba(0, *c, 0)
                    grad.add_color_stop_rgba(0.65, *c, 0.55)
                    grad.add_color_stop_rgba(1, *c, 0)
                    cr.set_source(grad)
                    cr.fill()
            elif z == "ripples":
                # a ring of light spreading from every key press
                for (t0, hx, hy, rgb) in ripples:
                    age = t - t0
                    rr = max(1.0, age * w * 0.7)
                    cx, cy = x + w * hx, y + h * hy
                    grad = cairo.RadialGradient(cx, cy, rr * 0.6, cx, cy, rr)
                    grad.add_color_stop_rgba(0, *rgb, 0)
                    grad.add_color_stop_rgba(0.8, *rgb, 0.6 * (1 - age / RIPPLE_LIFE))
                    grad.add_color_stop_rgba(1, *rgb, 0)
                    cr.set_source(grad)
                    cr.paint()

        def draw_backdrop(self, _, cr):
            """Draws the chosen background over the whole window, header bar
            included; the child widgets (cards, switches) are drawn on it."""
            a = self.get_titlebar().get_allocation()
            b = self.get_child().get_allocation()
            x, y = min(a.x, b.x), a.y
            w = max(a.x + a.width, b.x + b.width) - x
            h = b.y + b.height - y
            cr.save()
            r = 12   # the theme's window corner radius
            cr.new_sub_path()
            cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()
            cr.clip()
            t = time.monotonic()
            self.ripples = [rp for rp in self.ripples if t - rp[0] < RIPPLE_LIFE]
            self.paint_backdrop(cr, x, y, w, h, self.backdrop, t, self.ripples)
            cr.restore()
            return False

        def on_delete(self, *_):
            if self.background:
                self.hide()      # the app keeps running in the background
                return True
            return False

        def on_destroy(self, _):
            self.closed = True
            for sid in (self.poll_id, self.capture_id, self.minis_id,
                        self.backdrop_id, self.tile_id):
                if sid:
                    GLib.source_remove(sid)
            self.hold.close()
            if self.ev:
                self.ev.close()

        def poll(self):
            # While hidden there is no need to draw the preview; only follow
            # the mode (for the screen color mode's capture)
            if not self.get_visible():
                try:
                    self.mode = self.req()["mode"]
                    self.update_capture()
                except OSError:
                    pass
                return True
            try:
                self.refresh(self.req())
            except OSError:
                self.info.set_text(tr("Service not responding"))
            return True

        def on_key(self, _, ev):
            name = Gdk.keyval_name(ev.keyval) or ""
            if name == "Escape":
                self.close()
            elif name.isdigit():
                i = (int(name) - 1) % 10
                if i < len(MODES):
                    self.select_mode(MODES[i][0])
            elif (name == "space" and self.body.get_sensitive()
                  and not isinstance(self.get_focus(), Gtk.Scale)):
                self.power.set_active(not self.power.get_active())
            elif name in ("plus", "KP_Add", "equal"):
                self.bright.set_value(self.bright.get_value() + 10)
            elif name in ("minus", "KP_Subtract"):
                self.bright.set_value(self.bright.get_value() - 10)
            else:
                return False
            return True

    class App(Gtk.Application):
        def __init__(self):
            super().__init__(application_id="io.github.furkann5454.KeyboardRGB")
            self.waiting = False
            self.show_when_ready = False

        def do_activate(self):
            if self.get_windows():
                win = self.get_windows()[0]
                win.show()
                win.present()
                return
            if self.waiting:
                # opened from the menu while waiting for the service: show it when ready
                self.show_when_ready = True
                return
            # the glass cards sit on a dark background: light text on every theme
            Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
            prov = Gtk.CssProvider()
            prov.load_from_data(CSS)
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            # At login the service may not have started yet: wait a while
            # instead of failing at once (longer on a hidden start)
            self.show_when_ready = not start_hidden
            self.deadline = time.monotonic() + (SERVICE_WAIT_HIDDEN if start_hidden
                                                else SERVICE_WAIT)
            self.waiting = True
            self.hold()
            self.try_start()

        def try_start(self):
            global LANG
            try:
                st = send()
            except OSError:
                if time.monotonic() < self.deadline:
                    GLib.timeout_add(500, self.try_start)
                    return False
                self.waiting = False
                self.release()
                if self.show_when_ready:
                    LANG = system_language()
                    dlg = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR,
                                            buttons=Gtk.ButtonsType.OK,
                                            text=tr("keyboard-rgb service is not running"))
                    dlg.format_secondary_text(os.path.join(APP_DIR, "keyboard_rgbd.py"))
                    dlg.run()
                    dlg.destroy()
                return False
            self.waiting = False
            # On a hidden start with run in background turned off, do not start at all
            if self.show_when_ready or st.get("background"):
                win = Window(self, st, hidden=not self.show_when_ready)
                if selftest:
                    GLib.timeout_add(3000, self.selftest_press, win)
            self.release()
            return False

        # --selftest PNG: a check that the packaged app really runs (used by the
        # Windows build on GitHub): the service answers, a key press reaches
        # the window (Windows: through the keyboard hook), and the window is
        # saved as a picture. Results go to PNG + ".txt"; exit code 0 = passed.
        def selftest_press(self, win):
            if WINDOWS:   # press and release A (scan code 0x1E), as a keyboard would
                import ctypes
                from ctypes import wintypes

                class KEYBDINPUT(ctypes.Structure):
                    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                                ("dwExtraInfo", ctypes.c_size_t)]

                class MOUSEINPUT(ctypes.Structure):   # the largest member of the union
                    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

                class UNION(ctypes.Union):
                    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

                class INPUT(ctypes.Structure):
                    _fields_ = [("type", wintypes.DWORD), ("u", UNION)]
                keys = (INPUT * 2)(INPUT(1, UNION(ki=KEYBDINPUT(0, 0x1E, 0x8, 0, 0))),
                                   INPUT(1, UNION(ki=KEYBDINPUT(0, 0x1E, 0x8 | 0x2, 0, 0))))
                ctypes.windll.user32.SendInput(2, keys, ctypes.sizeof(INPUT))
            GLib.timeout_add(2000, self.selftest_finish, win)
            return False

        def selftest_finish(self, win):
            # the music mode for a moment: on Windows this opens the speakers' meter
            mode = send()["mode"]
            send({"mode": "music"})
            time.sleep(0.5)
            music = send()
            st = send({"mode": mode})
            # let GTK finish laying out the window first: drawing a window
            # that still waits for its size draws nothing
            while Gtk.events_pending():
                Gtk.main_iteration()
            alloc = win.get_allocation()
            img = cairo.ImageSurface(cairo.FORMAT_ARGB32, alloc.width, alloc.height)
            win.draw(cairo.Context(img))
            img.write_to_png(selftest)
            press = win.got_press if WINDOWS else None   # Linux: needs the root gate
            lines = [f"platform: {sys.platform}", f"service: mode {st['mode']}",
                     f"keyboards: {st.get('keyboards')}", f"info: {st.get('info')}",
                     f"music: sound output {'found' if music.get('sound') else 'not found'}"
                     f" ({music.get('sound_error')})",
                     f"window: {alloc.width}x{alloc.height}",
                     f"key press: {'skipped' if press is None else press}"]
            with open(selftest + ".txt", "w") as f:
                f.write("\n".join(lines) + "\n")
            result[0] = 0 if press is not False else 1
            self.quit()
            return False

    result = [0]
    App().run([])
    return result[0]


if __name__ == "__main__":
    if sys.argv[1:2] == ["--service"]:   # the packaged app starts its service this way
        service.main()
    elif sys.argv[1:2] == ["--selftest"]:
        sys.exit(gui(selftest=os.path.abspath(sys.argv[2])))
    elif len(sys.argv) > 1 and sys.argv[1] != "--background":
        cli(sys.argv[1:])
    else:
        gui(start_hidden="--background" in sys.argv)
