"""Opens the app's window in one language and prints the texts it shows (run by test_window.py).

Runs with its own settings folders and application id, and with the panel-colour (Open Bar /
GNOME background) part replaced by a stand-in, so the desktop is not touched.
Usage: window_check.py <language>"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

import live_desktop  # noqa: E402
import update  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402


class NoTheme:
    ob = None
    bg = None

    def __getattr__(self, name):
        return lambda *a, **k: None

    def get_alpha(self):
        return 1.0


def no_release():
    raise OSError("no network in the test")


live_desktop.Theme = NoTheme
live_desktop.APP_ID = "io.github.furkann5454.LiveDesktopTest"
update.latest = no_release
language = sys.argv[1]
load = live_desktop.App.load_config


def load_config(self):
    load(self)
    self.config["language"] = language


live_desktop.App.load_config = load_config


def texts(widget, out):
    for getter in ("get_label", "get_title", "get_subtitle", "get_text"):
        value = getattr(widget, getter, None)
        if callable(value):
            try:
                text = value()
            except TypeError:
                continue
            if isinstance(text, str) and text:
                out.add(text)
    child = widget.get_first_child()
    while child is not None:
        texts(child, out)
        child = child.get_next_sibling()
    return out


app = live_desktop.App()
result = {}


def check():
    window = app.window
    if window is None:
        return GLib.SOURCE_CONTINUE
    result["title"] = window.get_title()
    result["texts"] = sorted(texts(window, set()))
    app.quit()
    return GLib.SOURCE_REMOVE


GLib.timeout_add(1500, check)
GLib.timeout_add_seconds(30, app.quit)
status = app.run([])
print(json.dumps(result))
sys.exit(status)
