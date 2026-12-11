"""DDC/CI (VCP) codes behind the monitor's OSD settings, and how the panel groups them into pages.

Two sources:
- The settings written out below: codes from the MCCS standard (checked by write-then-read on a G27Q20;
  reset 0x04 was not tried because it wipes the settings). When the monitor reports a capabilities
  string (set_monitor), only the settings and options it supports are shown, and the input sources come
  from it too. Models that break the standard have their differences in models.py.
- learned.json: manufacturer codes (0xE1-0xFF) are undocumented. The learning tool (learn.py) records
  which code moves while a setting is changed with the monitor's joystick. Only settings whose code is
  unambiguous are added to the panel; the others are listed by name at the bottom of their page.
"""

import json
import sys
import os
from collections import namedtuple

import config
import models
from i18n import t

# kind: "range" (minimum..maximum) | "choice" (options: (label, value to write, value read back))
# inline: options sit on one line next to the label (compact); otherwise in a grid below it
Control = namedtuple("Control", "key label code kind minimum maximum options style compact confirm note inline")


def _range(key, label, code, maximum=100, style="neutral", compact=True, note=None, minimum=0):
    return Control(key, label, code, "range", minimum, maximum, (), style, compact, None, note, False)


def _choice(key, label, code, options, confirm=None, note=None, inline=False):
    options = tuple(o if len(o) == 3 else (o[0], o[1], o[1]) for o in options)
    return Control(key, label, code, "choice", 0, 0, options, None, False, confirm, note, inline)


BRIGHTNESS = _range("brightness", t("BRIGHTNESS"), 0x10, style="brightness", compact=False)
CONTRAST = _range("contrast", t("CONTRAST"), 0x12, style="contrast", compact=False)
SHARPNESS = _range("sharpness", t("SHARPNESS"), 0x87, maximum=10)

# MCCS 0x14 values. Some models do not follow the standard (models.py "color_temp").
COLOR_TEMPS = {1: "sRGB", 2: t("Native"), 3: "4000K", 4: "5000K", 5: "6500K", 6: "7500K", 7: "8200K",
               8: "9300K", 9: "10000K", 10: "11500K", 11: t("User 1"), 12: t("User 2"), 13: t("User 3")}
COLOR_TEMP = _choice("color_temp", t("COLOR TEMPERATURE"), 0x14, [(COLOR_TEMPS[v], v) for v in (4, 5, 7, 8, 11)])
RED = _range("red", t("RED"), 0x16, style="red",
             note=t("User colour: moving any of these three switches the monitor to its user colour mode."))
GREEN = _range("green", t("GREEN"), 0x18, style="green")
BLUE = _range("blue", t("BLUE"), 0x1A, style="blue")

VOLUME = _range("volume", t("VOLUME"), 0x62)
MUTE = _choice("mute", t("SOUND"), 0x8D, [(t("On"), 2), (t("Muted"), 1)], inline=True)
# MCCS 0xCC language codes (labels from the standard; only checked on a monitor set to English).
LANGUAGES = {
    2: t("English"), 12: t("Turkish"), 3: t("French"), 4: t("German"), 5: t("Italian"), 10: t("Spanish"),
    8: t("Portuguese"), 14: t("Portuguese (Brazil)"), 9: t("Russian"), 6: t("Japanese"), 7: t("Korean"),
    1: t("Chinese (trad.)"), 13: t("Chinese (simpl.)"), 15: t("Arabic"), 11: t("Swedish"), 16: t("Bulgarian"),
    17: t("Croatian"), 18: t("Czech"), 19: t("Danish"), 20: t("Dutch"), 21: t("Estonian"), 22: t("Finnish"),
    23: t("Greek"), 24: t("Hebrew"), 25: t("Hindi"), 26: t("Hungarian"), 27: t("Latvian"),
    28: t("Lithuanian"), 29: t("Norwegian"), 30: t("Polish"), 31: t("Romanian"), 32: t("Serbian"),
    33: t("Slovak"), 34: t("Slovenian"), 35: t("Thai"), 36: t("Ukrainian"), 37: t("Vietnamese"),
}
LANGUAGE = _choice("language", t("OSD LANGUAGE"), 0xCC, [(LANGUAGES[v], v) for v in (2, 3, 4, 10, 8, 9, 6, 7, 1,
                                                                                    13, 15, 36)],
                   note=t("The language of the monitor's own on-screen menu."), inline=True)

# MCCS 0x60 input sources. Named from the 60(...) list in the capabilities string.
INPUT_NAMES = {1: "VGA", 2: "VGA", 3: "DVI", 4: "DVI", 5: "Composite", 6: "Composite", 7: "S-Video",
               8: "S-Video", 9: "Tuner", 10: "Tuner", 11: "Tuner", 12: "Component", 13: "Component",
               14: "Component", 15: "DisplayPort", 16: "DisplayPort", 17: "HDMI", 18: "HDMI"}
_INPUT_NUMBER = {2: 2, 4: 2, 6: 2, 8: 2, 10: 2, 11: 3, 13: 2, 14: 3, 16: 2, 18: 2}

# Connected monitor: EDID id (e.g. "GBT2748") and capabilities {code: (values) | None}; None if unknown.
MODEL = ""
CAPS = None


def set_monitor(model, caps):
    """The monitor changed or connected. True if it changed (the panel must be rebuilt)."""
    global MODEL, CAPS
    if (model or "", caps) == (MODEL, CAPS):
        return False
    MODEL, CAPS = model or "", caps
    return True


def _supported(control):
    return CAPS is None or control.code in CAPS


def _allowed(code):
    """Values the capabilities string allows for this code (tuple), or None if unknown."""
    return CAPS.get(code) if CAPS else None


def caps_inputs():
    """Input sources from the capabilities string: [{"name", "value"}]. A single input of a kind has no number."""
    values = _allowed(0x60) or ()
    kinds = [INPUT_NAMES.get(v) for v in values]
    result = []
    for value, kind in zip(values, kinds):
        if kind is None:
            name = t("Input 0x%02X") % value
        elif kinds.count(kind) == 1:
            name = kind
        else:
            name = "%s %d" % (kind, _INPUT_NUMBER.get(value, 1))
        result.append({"name": name, "value": value})
    return result


def _color_temp():
    special = models.monitor(MODEL).get("color_temp")
    if special:
        return COLOR_TEMP._replace(options=tuple(special))
    allowed = _allowed(0x14)
    if not allowed:
        return COLOR_TEMP if CAPS is None else None
    return COLOR_TEMP._replace(options=tuple((COLOR_TEMPS.get(v, "0x%02X" % v), v, v) for v in allowed))


def _language():
    allowed = _allowed(0xCC)
    if not allowed:
        return LANGUAGE if CAPS is None else None
    order = list(LANGUAGES)
    known = sorted((v for v in allowed if v in LANGUAGES), key=order.index)
    return LANGUAGE._replace(options=tuple((LANGUAGES[v], v, v) for v in known)) if known else None
# MCCS 0x04 "restore factory defaults". The value read back never matches (None): the button never stays lit.
RESET = _choice("reset", t("FACTORY SETTINGS"), 0x04, [(t("Restore factory settings"), 1, None)],
                confirm=t("“%s”: all of the monitor's settings will be erased. Click again to confirm."),
                note=t("Returns all of the monitor's settings to their factory values."))
# (Standard MCCS command 0x04; not tried on this monitor because it wipes the settings.)

INPUT_CONFIRM = t("The screen will switch to %%s. If there is a picture there, keep it with %s within %d s; "
                  "otherwise the input counts as empty and the screen switches back. Click again to switch.")

# key -> VCP code (input included); the DDC layer uses this. pages() adds the learned settings and refreshes it.
_FIXED = {c.key: c.code for c in (BRIGHTNESS, CONTRAST, SHARPNESS, COLOR_TEMP, RED, GREEN, BLUE,
                                  VOLUME, MUTE, LANGUAGE, RESET)}
_FIXED["input"] = 0x60
CODES = dict(_FIXED)
LOW_BYTE = {"input", "color_temp", "mute", "language"}     # codes whose value is in the low byte

# ---- learned settings ---------------------------------------------------------------
LEARNED_FILE = os.path.join(config.data_dir(), "learned.json")

AS_SHOWN = "options"            # settings added by hand count as option lists

# Settings in the monitor's menu with no counterpart above: the model's menu list (models.py "osd_menu").
# Empty for monitors whose menu is unknown; the learning tool only opens for models with a known menu.
def osd_menu():
    return models.monitor(MODEL).get("osd_menu", [])


# Codes that move whatever setting changes (or by themselves): new-value flag, active control,
# horizontal/vertical frequency, hours of use.
IGNORED = {"02", "52", "AC", "AE", "C0"}

# Monitor menu -> panel page (in the order of the monitor's OSD). Anything not listed goes to System.
_PAGE_OF = {"Gaming": "gaming", "Picture": "picture", "Display": "display", "System": "system",
            "Crosshair": "game_assist", "Game Assist": "game_assist"}


def _page_of(group, name):
    return _PAGE_OF.get(group, "system")

def changed_codes(records):
    """Codes whose value differs between the records of one setting (hex text, e.g. "E5")."""
    codes = sorted({code for r in records for code in r["values"]} - IGNORED)
    return [c for c in codes if len({r["values"].get(c) for r in records}) > 1]


def resolve(records):
    """Picks the setting's code from its records: ("E5", None) | (None, "pending" | "unreadable" | "unclear").

    The code must take a different value in every record and must not belong to one of the settings
    written out above (changing the picture mode also changes brightness; that is a side effect). If more
    than one candidate is left, no guess is made.
    """
    if len(records) < 2:
        return None, "pending"
    varying = changed_codes(records)
    if not varying:
        return None, "unreadable"
    fixed = {"%02X" % code for code in _FIXED.values()}
    exact = [c for c in varying if c not in fixed
             and len({r["values"].get(c) for r in records}) == len(records)]
    return (exact[0], None) if len(exact) == 1 else (None, "unclear")


def _learned_control(name, code, records, item):
    labels = [r["label"] for r in records]
    values = [r["values"][code] for r in records]
    key = "vcp_" + code
    if all(l.isdigit() and int(l) == v for l, v in zip(labels, values)):     # number in the menu = code value
        # Range: the highest value the monitor reported (the learning tool saves it), else the values seen.
        top = item.get("max") if isinstance(item.get("max"), int) and item["max"] >= max(values) else max(values)
        return _range(key, name.upper(), int(code, 16), minimum=min(0, min(values)), maximum=top)
    return _choice(key, name.upper(), int(code, 16), list(zip(labels, values)), inline=True)


def learned():
    """learned.json -> ([(page key, Control)], {status: [(page key, setting name)]})."""
    try:
        with open(LEARNED_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        features = data["features"]
        if data.get("model", MODEL) != MODEL:   # learned on another monitor
            features = {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        features = {}
    if not osd_menu() and not features:
        return [], {"pending": [], "unreadable": [], "unclear": [], "absent": []}
    names = [(entry[0], entry[1]) for entry in osd_menu()]
    listed = {name for group, name in names}
    names += [(item.get("group", "System"), name) for name, item in features.items()
              if name not in listed and item.get("group") != "Crosshair"]     # crosshair was dropped from the panel
    found, missing = [], {"pending": [], "unreadable": [], "unclear": [], "absent": []}
    for group, name in names:
        item = features.get(name, {})
        if item.get("absent"):                 # the user said "not in my menu"
            missing["absent"].append((_page_of(group, name), name))
            continue
        records = item.get("records", [])
        code, problem = resolve(records)
        chosen = item.get("code")
        if (not code and isinstance(chosen, str) and len(records) >= 2
                and len({r["values"].get(chosen) for r in records}) == len(records)):
            code = chosen                      # the code the learning tool picked while watching live
        if code:
            found.append((_page_of(group, name), _learned_control(name, code, records, item)))
        else:
            missing[problem].append((_page_of(group, name), name))
    return found, missing


_MISSING_TEXT = (
    ("pending", t("DDC/CI code not known yet")),
    ("unreadable", t("The monitor does not expose this setting over DDC/CI")),
    ("unclear", t("Code could not be told apart (several codes changed together)")),
    ("absent", t("Not in this monitor's menu")),
)

# key: fixed English id (icons, grouping); name and osd: shown in the panel
Page = namedtuple("Page", "key name osd controls missing")

# ---- OS settings (not DDC/CI; monitorosd.pyw routes these to sysinfo/laptop) ----
WINDOWS_KEYS = {"refresh", "projection", "hdr", "hdr_video", "screen_timeout"}

# Windows' "HDR video streaming" on a panel without full HDR: plays HDR videos improved on an SDR screen.
HDR_VIDEO = _choice("hdr_video", t("HDR VIDEO STREAMING"), 0, [("ON", 1), ("OFF", 0)], inline=True,
                    note=t("This panel does not fully support HDR, but it can play HDR videos (YouTube, "
                           "Netflix, Films) improved on this screen."))

# Windows' HDR switch (Settings > Display > Use HDR); on the first page of both screens.
HDR_SWITCH = _choice("hdr", "HDR", 0, [("ON", 1), ("OFF", 0)], inline=True)

SCREEN_TIMEOUT = _choice("screen_timeout", t("TURN OFF SCREEN"), 0, [
    (t("Never"), 0), (t("5 min"), 300), (t("10 min"), 600), (t("15 min"), 900), (t("30 min"), 1800),
], note=t("How long the computer stays idle before the screens turn off (Windows power plan; plugged in "
          "and on battery)."))

def refresh_control(rates, extra=()):
    """Refresh rate choice: rates = rates the OS offers; extra = rates the monitor supports but are not
    offered right now (shown dimmed). NTSC copies of 60 such as 59 Hz, and anything under 50, are dropped."""
    shown = sorted({r for r in rates if r >= 50 and r + 1 not in rates} | set(extra))
    return _choice("refresh", t("REFRESH RATE"), 0, [("%d Hz" % r, r) for r in shown], inline=True) \
        if len(shown) > 1 else None


LAPTOP_BRIGHTNESS = _range("brightness", t("BRIGHTNESS"), 0, style="brightness", compact=False)
# The four choices of Windows' Win+P (Project) menu, same names and order.
PROJECTION = _choice("projection", t("SCREEN LAYOUT"), 0, [
    (t("PC screen only"), "internal"), (t("Duplicate"), "clone"), (t("Extend"), "extend"),
    (t("Second screen only"), "external"),
], confirm={"internal": t("“%s”: the monitor turns off and the picture is only on the laptop screen. "
                          "Click again to confirm.")},
    note=t("The Win+P (Project) menu in Windows."))


ACM = _choice("acm", t("AUTO COLOR MANAGEMENT"), 0, [("ON", 1), ("OFF", 0)], inline=True,
              note=t("Windows 11 colour management: applies the colour profile system-wide so colours look "
                     "more accurate. When off, apps treat the screen as sRGB."))
ORIENTATION = _choice("orientation", t("ORIENTATION"), 0, [
    (t("Landscape"), 0), (t("Portrait"), 1), (t("Landscape (flipped)"), 2), (t("Portrait (flipped)"), 3),
], inline=True)
LAPTOP_RESET = _choice("laptop_reset", t("DEFAULTS"), 0, [(t("Restore defaults"), 1, None)],
                       confirm=t("“%s”: the laptop screen returns to its own resolution, the highest refresh "
                                 "rate and landscape orientation. Click again to confirm."),
                       note=t("Returns resolution, refresh rate and orientation to the panel's own values."))
WINDOWS_KEYS |= {"acm", "orientation", "resolution", "laptop_reset"}


def laptop_pages(resolutions=()):
    """The laptop screen's pages. resolutions: [(width, height)] — empty while the screen is off."""
    display = ([_choice("resolution", t("RESOLUTION"), 0,
                        [("%d × %d" % r, "%dx%d" % r) for r in resolutions], inline=True)]
               if resolutions else []) + [ORIENTATION]
    return [
        Page("quick", t("Quick"), t("Laptop screen"), [LAPTOP_BRIGHTNESS, HDR_VIDEO, PROJECTION, SCREEN_TIMEOUT],
             []),
        Page("picture", t("Picture"), t("Colour"), [ACM], []),
        Page("display", t("Display"), t("Resolution · Orientation"), display, []),
        Page("reset", t("Reset"), t("Defaults"), [LAPTOP_RESET], []),
    ]


def pages(cfg):
    """[Page]: in the order of the monitor's OSD menu. The first page is "Quick"; the panel adds the
    profiles to it.

    missing: [(reason, [setting name, ...])] — in the monitor's menu but with no working control in the panel.
    """
    global CODES
    found, missing = learned()
    CODES = {key: code for key, code in _FIXED.items() if CAPS is None or code in CAPS}
    CODES.update({control.key: control.code for page, control in found})

    def extra(key):
        return [control for page, control in found if page == key]

    def absent(key):
        return [(text, names) for problem, text in _MISSING_TEXT
                for names in [[n for page, n in missing[problem] if page == key]] if names]

    if sys.platform == "win32":              # imported here to avoid a circular import
        import hotkeys
    else:
        import hotkeys_linux as hotkeys
    keep = config.hotkeys(cfg).get("keep_input")
    confirm = INPUT_CONFIRM % (hotkeys.pretty(keep) if keep else t("the hotkey"), config.INPUT_GUARD_SECONDS)
    # The input list from config.json if there is one (with the user's names), else from the capabilities string.
    choices = cfg["inputs"] or caps_inputs()
    source = _choice("input", t("INPUT SOURCE"), 0x60, [(i["name"], i["value"]) for i in choices],
                     confirm=confirm)
    inputs = [source] if len(source.options) > 1 and "input" in CODES else []
    picture = extra("picture")
    mode = [c for c in picture if c.label == "PICTURE MODE"]

    def standard(*controls):
        return [c for c in controls if c is not None and _supported(c)]

    return [
        Page("quick", t("Quick"), t("Frequently used"), standard(BRIGHTNESS, CONTRAST) + inputs, []),
        Page("gaming", t("Gaming"), "Gaming", extra("gaming"), absent("gaming")),
        Page("picture", t("Picture"), "Picture",
             mode + standard(BRIGHTNESS, CONTRAST, SHARPNESS, _color_temp(), RED, GREEN, BLUE)
             + [c for c in picture if c not in mode], absent("picture")),
        Page("display", t("Display"), "Display", inputs + extra("display") + [ORIENTATION], absent("display")),
        Page("game_assist", t("Game Assist"), "Game Assist", extra("game_assist"), absent("game_assist")),
        Page("system", t("System"), "System", standard(VOLUME, MUTE) + extra("system"), absent("system")),
        Page("language", t("Language"), "Language", standard(_language()), []),
        Page("reset", t("Reset"), "Reset All", standard(RESET), []),
    ]

# ---- Linux (GNOME) ------------------------------------------------------------------------------
# Same pages; only the Windows-only settings (HDR video streaming, auto colour management) are removed,
# and the notes describe their GNOME counterparts.
if sys.platform != "win32":
    PROJECTION = PROJECTION._replace(note=t("The Super+P (display layout) choices in GNOME."))
    SCREEN_TIMEOUT = SCREEN_TIMEOUT._replace(
        note=t("How long the computer stays idle before the screens go blank (GNOME: Settings › Power › "
               "Screen Blank)."))
    _WINDOWS_ONLY = {"hdr_video", "acm"}
    _laptop_pages = laptop_pages

    def laptop_pages(resolutions=()):
        return [page._replace(controls=[c for c in page.controls if c.key not in _WINDOWS_ONLY])
                for page in _laptop_pages(resolutions)]
