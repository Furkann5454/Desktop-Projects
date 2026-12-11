"""config.json: language, profiles, input sources, hotkeys. Created with the defaults if missing."""

import json
import os
import sys

DEFAULTS = {
    # Interface language: "auto" (follows the system), "en" or "tr". Also in the tray menu.
    "language": "auto",
    # Name shown in the panel title when there is one monitor. Empty: the model name from the monitor.
    "display_name": "",
    # Brightness step for the hotkeys
    "brightness_step": 10,
    # Input sources: [{"name": "HDMI 1", "value": 17}, ...] (VCP 0x60 values). Empty: the inputs the
    # monitor reports itself (capabilities string), with their MCCS names.
    "inputs": [],
    # On Linux, which side of the monitor the laptop screen goes for "Extend": "left" or "right".
    # (Windows uses the layout it remembers.)
    "laptop_side": "left",
    "profiles": [
        {"name": "Day", "brightness": 70, "contrast": 50},
        {"name": "Night", "brightness": 15, "contrast": 45},
        {"name": "Film", "brightness": 40, "contrast": 55},
    ],
    # Format: "ctrl+alt+up". An empty hotkey is not registered.
    "hotkeys": {
        "brightness_up": "ctrl+alt+up",
        "brightness_down": "ctrl+alt+down",
        "next_profile": "ctrl+alt+p",
        # After an input switch, confirms there is a picture on the new input; without it the screen
        # switches back after INPUT_GUARD_SECONDS (so an empty input does not leave the screen black).
        "keep_input": "ctrl+alt+enter",
    },
}

INPUT_GUARD_SECONDS = 10


def hotkeys(cfg):
    """The user's hotkeys + new defaults missing from their file (e.g. keep_input)."""
    return dict(DEFAULTS["hotkeys"], **cfg["hotkeys"])


def app_dir():
    if getattr(sys, "frozen", False):          # PyInstaller exe
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def data_dir():
    """Where config.json, learned.json and the log live: the app folder on Windows, ~/.config/monitorosd
    on Linux."""
    if sys.platform == "win32":
        return app_dir()
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    folder = os.path.join(base, "monitorosd")
    os.makedirs(folder, exist_ok=True)
    return folder


def path():
    return os.path.join(data_dir(), "config.json")


def _check(cfg):
    """Describes a format error, or returns None."""
    from i18n import t
    if not isinstance(cfg, dict):
        return t("expected { } at the top level")
    if not isinstance(cfg.get("brightness_step"), int) or not 1 <= cfg["brightness_step"] <= 100:
        return t('"brightness_step" must be a whole number from 1 to 100')
    for item in cfg.get("inputs"):
        if not (isinstance(item, dict) and isinstance(item.get("name"), str) and isinstance(item.get("value"), int)):
            return t('"inputs" items must be {"name": text, "value": whole number}')
    for item in cfg.get("profiles"):
        if not (isinstance(item, dict) and isinstance(item.get("name"), str)):
            return t('"profiles" items need a "name"')
        for key in ("brightness", "contrast"):
            if key in item and not (isinstance(item[key], int) and 0 <= item[key] <= 100):
                return t('profile "%s": "%s" must be a whole number from 0 to 100') % (item["name"], key)
    if cfg.get("laptop_side") not in ("left", "right"):
        return t('"laptop_side" must be "left" or "right"')
    if cfg.get("language") not in ("auto", "en", "tr"):
        return t('"language" must be "auto", "en" or "tr"')
    if not isinstance(cfg.get("hotkeys"), dict):
        return t('"hotkeys" must be { }')
    return None


def _defaults():
    """The defaults, with the profile names in the interface language."""
    from i18n import t
    cfg = json.loads(json.dumps(DEFAULTS))
    for profile in cfg["profiles"]:
        profile["name"] = t(profile["name"])
    return cfg


def load():
    """(config, error message | None). On an error the defaults are returned; the user's file is left alone."""
    from i18n import t
    file = path()
    if not os.path.exists(file):
        cfg = _defaults()
        try:
            with open(file, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            return cfg, t("config.json could not be created: %s") % exc
        return cfg, None
    try:
        with open(file, encoding="utf-8-sig") as fh:
            user = json.load(fh)
        cfg = dict(DEFAULTS)
        if isinstance(user, dict):
            cfg.update(user)
        else:
            cfg = user
        problem = _check(cfg)
    except (OSError, ValueError, TypeError) as exc:
        problem = str(exc)
    if problem:
        return _defaults(), t("config.json could not be read, using the default settings: %s") % problem
    return cfg, None


def save_language(code):
    """Writes "language" into config.json, keeping everything else in the file as it is."""
    file = path()
    try:
        with open(file, encoding="utf-8-sig") as fh:
            user = json.load(fh)
    except (OSError, ValueError):
        user = _defaults()
    if not isinstance(user, dict):
        return False
    user["language"] = code
    try:
        with open(file, "w", encoding="utf-8") as fh:
            json.dump(user, fh, ensure_ascii=False, indent=2)
    except OSError:
        return False
    return True
