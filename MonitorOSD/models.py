"""Data for particular models. Monitors are named by their EDID id (manufacturer + product code, e.g. "GBT2748").

For a monitor not listed here everything comes from the MCCS standard and the monitor's own capabilities
string (which settings exist, input sources, colour temperature and language options). Add a model here
when it breaks the standard or when manufacturer data is known.
"""

from i18n import t

_ON_OFF = ("ON", "OFF")

# Gigabyte G27Q20 / G27U on-screen menu (menu tree from the manual). The learning tool (learn.py) finds the
# DDC/CI code of the settings in this list: (menu, setting, kind, where in the menu, known options)
#   kind: "toggle" (on/off), "numeric" (number), "options" (list of options)
GIGABYTE_G27_MENU = [
    ("Gaming", "Aim Stabilizer Sync", "toggle", "Gaming", _ON_OFF),
    ("Gaming", "AI Black Equalizer", "numeric", "Gaming", ()),
    ("Gaming", "Super Resolution", "options", "Gaming", ()),
    ("Gaming", "Overdrive", "options", "Gaming", ()),
    ("Gaming", "VRR", "toggle", "Gaming", _ON_OFF),
    ("Picture", "Picture Mode", "options", "Picture", ()),
    ("Picture", "Color Vibrance", "numeric", "Picture", ()),
    ("Picture", "Gamma", "options", "Picture", ()),
    ("Picture", "Low Blue Light", "numeric", "Picture", ()),
    ("Display", "Overclock", "toggle", t("Display (the screen may go black briefly when changed)"), _ON_OFF),
    ("Display", "RGB Range", "options", "Display", ()),
    ("Display", "Apply Picture Mode", "options", "Display", ()),
    ("System", "OSD Display Time", "options", "System › OSD Settings", ()),
    ("System", "OSD Transparency", "options", "System › OSD Settings", ()),
    ("System", "OSD Lock", "toggle", t("System › OSD Settings (when locked the joystick stops working; unlock it right away)"),
     _ON_OFF),
    ("System", "Quick Switch Up", "options", "System › Quick Switch", ()),
    ("System", "Quick Switch Down", "options", "System › Quick Switch", ()),
    ("System", "Quick Switch Left", "options", "System › Quick Switch", ()),
    ("System", "Quick Switch Right", "options", "System › Quick Switch", ()),
    ("System", "Resolution Notice", "toggle", "System › Other Settings", _ON_OFF),
    ("System", "Input Auto Switch", "toggle", "System › Other Settings", _ON_OFF),
    ("System", "Auto Power OFF", "toggle", "System › Other Settings", _ON_OFF),
    ("System", "LED Indicator", "options", "System › Other Settings", ()),
    ("Game Assist", "Game Timer", "options", t("Game Assist (joystick right)"), ()),
    ("Game Assist", "Refresh Rate", "toggle", "Game Assist", _ON_OFF),
    ("Game Assist", "Info Location", "options", "Game Assist", ()),
    ("Game Assist", "Eagle Eye", "toggle", "Game Assist", _ON_OFF),
    ("Game Assist", "Night Vision", "toggle", "Game Assist", _ON_OFF),
]

MONITORS = {
    "GBT2748": {                                       # Gigabyte G27Q20
        # 0x14 does not follow the standard on this monitor: written and read values differ (measured).
        # (label, value to write, value read back)
        "color_temp": [("5000K", 8, 4), ("6500K", 7, 5), ("7500K", 5, 7), ("8200K", 4, 8), ("9300K", 11, 11)],
        # Rates the monitor supports that the computer may not offer over the current connection
        # (gigabyte.com): 200 Hz, 210 Hz with Overclock; HDMI 2.0 carries 2560×1440 at 144 Hz at most.
        "extra_rates": (165, 200, 210),
        "rate_note": t("HDMI 2.0 carries 2560×1440 at 144 Hz at most. This button works when the monitor is "
                       "connected over DisplayPort"),
        "rate_notes": {210: t("210 Hz also needs Display › Overclock turned on in the monitor's menu")},
        # In HDR the backlight is locked: the brightness command is accepted and ignored (checked by eye).
        "hdr_locks_brightness": True,
        "osd_menu": GIGABYTE_G27_MENU,
    },
}

# Laptop panels: the info line shown in the panel (LaptopMedia measurements).
PANELS = {
    "CMN162E": t("Innolux CMN162E · 16.1″ IPS · ~250 nits · 53% sRGB · no PWM (flicker-free)"),
}


def monitor(name):
    """What is known about the model (dict); an empty dict for an unknown model."""
    return MONITORS.get(name, {})
