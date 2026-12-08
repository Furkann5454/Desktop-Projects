#!/usr/bin/env python3
"""Helper process that shows a web page on the desktop layer (below the windows).

Usage: webbg.py <x> <y> <width> <height> <url> [mouse]

With "mouse" at the end the page receives pointer motion (it still never takes
keyboard focus); without it, clicks pass through the window to the desktop.
"""
import sys

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("GdkX11", "4.0")
gi.require_version("WebKit", "6.0")
from gi.repository import GdkX11, GLib, Gtk, WebKit  # noqa: E402
from Xlib import Xatom, Xutil, display  # noqa: E402

x, y, width, height = (int(a) for a in sys.argv[1:5])
url = sys.argv[5]
pointer = sys.argv[6:] == ["mouse"]

window = Gtk.Window(decorated=False, default_width=width,
                    default_height=height, title="live-desktop-web")
view = WebKit.WebView()
settings = view.get_settings()
settings.set_enable_webgl(True)
settings.set_hardware_acceleration_policy(
    WebKit.HardwareAccelerationPolicy.ALWAYS)
if url.startswith("file://"):
    # Local scenes may load the textures in their own folder.
    settings.set_allow_file_access_from_file_urls(True)
view.set_size_request(width, height)


def start_music_levels(*_):
    """If the page asks through the "music" message channel, sends it the level
    (RMS, dBFS) of the computer's audio output ~30 times a second through
    window.music(dB) (the Sun's music pulse in the solar system scene). Nothing
    is recorded, only the momentary level is computed. Measuring stops while the
    process is paused (SIGSTOP)."""
    if getattr(start_music_levels, "pipe", None):
        return
    try:
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        Gst.init(None)
        pipe = Gst.parse_launch(
            "pulsesrc device=@DEFAULT_MONITOR@ ! audioconvert ! "
            "audio/x-raw,channels=1 ! level interval=33000000 "
            "post-messages=true ! fakesink sync=false")
    except (ValueError, GLib.Error):
        return

    def on_level(_bus, msg):
        s = msg.get_structure()
        if s and s.get_name() == "level":
            db = max(s.get_value("rms"))
            view.evaluate_javascript(
                f"window.music && window.music({max(db, -100):.1f})",
                -1, None, None, None, None)

    bus = pipe.get_bus()
    bus.add_signal_watch()
    bus.connect("message::element", on_level)
    pipe.set_state(Gst.State.PLAYING)
    start_music_levels.pipe = pipe


content = view.get_user_content_manager()
content.register_script_message_handler("music", None)
content.connect("script-message-received::music", start_music_levels)
view.load_uri(url)
window.set_child(view)
window.realize()
if not pointer:
    # Clicks pass through the window to the desktop.
    window.get_surface().set_input_region(cairo.Region())

# Before the window is mapped its type is set to "desktop"; the window manager
# keeps it below all windows, at the position of the given screen.
d = display.Display()
xwin = d.create_resource_object(
    "window", GdkX11.X11Surface.get_xid(window.get_surface()))
xwin.set_wm_class("live-desktop-bg", "LiveDesktopBg")
xwin.change_property(
    d.intern_atom("_NET_WM_WINDOW_TYPE"), Xatom.ATOM, 32,
    [d.intern_atom("_NET_WM_WINDOW_TYPE_DESKTOP")])


def no_focus():
    """Makes the window unable to take focus: keyboard focus stays in the window
    being worked in."""
    xwin.set_wm_hints(flags=Xutil.InputHint, input=0)
    xwin.set_wm_protocols([d.intern_atom("WM_DELETE_WINDOW")])
    xwin.change_property(
        d.intern_atom("_NET_WM_USER_TIME"), Xatom.CARDINAL, 32, [0])
    d.sync()
    return GLib.SOURCE_REMOVE


no_focus()
xwin.set_wm_normal_hints(
    flags=Xutil.USPosition | Xutil.USSize,
    x=x, y=y, width=width, height=height)
xwin.configure(x=x, y=y, width=width, height=height)
d.sync()
window.set_visible(True)
# GTK rewrites the focus hints while showing the window; they are applied once
# more after it is shown.
no_focus()
GLib.timeout_add(500, no_focus)

if pointer:
    # The scene's mouse event counters (window.sceneStatus) are written to a file;
    # it shows whether mouse events reach the page.
    import os
    status_file = os.path.join(
        os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "live-desktop",
        f"scene-status-{x}-{y}.json")
    last_status = [None]

    def status_done(_view, result):
        try:
            text = view.evaluate_javascript_finish(result).to_string()
        except GLib.Error:
            return
        if text != last_status[0]:
            last_status[0] = text
            with open(status_file, "w") as f:
                f.write(text)

    def poll_status():
        view.evaluate_javascript(
            "JSON.stringify(window.sceneStatus || null)", -1, None, None, None,
            status_done)
        return GLib.SOURCE_CONTINUE

    GLib.timeout_add_seconds(2, poll_status)
GLib.MainLoop().run()
