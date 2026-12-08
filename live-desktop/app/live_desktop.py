#!/usr/bin/env python3
"""Live Desktop: animated wallpapers and quick settings panel colors.

While the app is open the look you chose is applied; when it closes the saved
default is restored.
"""
import colorsys
import hashlib
import json
import os
import random
import signal
import subprocess
import sys
import threading
import urllib.parse
import urllib.request

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import i18n  # noqa: E402
import update  # noqa: E402
from engine import (ANIM_EXTS, EFFECTS, IMAGE_EXTS, LOCAL_SCENES,  # noqa: E402
                    VIZ_PREFIX, WEB_PREFIX, Engine, monitors)
from i18n import _  # noqa: E402
from theme import COLOR_KEYS, Theme  # noqa: E402

APP_ID = "io.github.furkann5454.LiveDesktop"
# The window's WM_CLASS comes from the program name (otherwise "live_desktop.py");
# GNOME matches the window to StartupWMClass in the .desktop file and finds its
# icon from there. Without a match the dock shows a generic icon.
GLib.set_prgname(APP_ID)
CONFIG_DIR = os.path.join(GLib.get_user_config_dir(), "live-desktop")
CACHE_DIR = os.path.join(GLib.get_user_cache_dir(), "live-desktop")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
DEFAULT_FILE = os.path.join(CONFIG_DIR, "default.json")
ACTIVE_FLAG = os.path.join(CONFIG_DIR, "active")
# The code is in <repo>/app; examples and scenes are next to it. Downloads go to
# the user's data folder, so updating or deleting the app leaves them alone.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES_DIR = os.path.join(ROOT, "examples")
DOWNLOAD_DIR = os.path.join(GLib.get_user_data_dir(), "live-desktop", "downloads")
SOLAR_SYSTEM = (WEB_PREFIX + "file://"
                + os.path.join(ROOT, "scenes", "solar-system", "index.html"))
ALL = "*"
FIT_NAMES = [("crop", "Crop to fill"), ("fit", "Fit (black borders)"),
             ("stretch", "Stretch")]
# Effect sliders: (key, name, min, max)
EFFECT_ROWS = [("brightness", "Brightness", -50, 50),
               ("contrast", "Contrast", -50, 50),
               ("saturation", "Saturation", -100, 100),
               ("blur", "Blur", 0, 100),
               ("vignette", "Vignette", 0, 100)]
MPRIS = "org.mpris.MediaPlayer2"

# Playlist: intervals at which the wallpaper changes by itself (seconds)
INTERVALS = [("30 seconds", 30), ("1 minute", 60), ("5 minutes", 300),
             ("10 minutes", 600), ("30 minutes", 1800), ("1 hour", 3600)]

# Wallpaper list: kind tabs on top; in each tab the files are grouped by how
# their size compares with the connected screens (see App.sharpness).
KINDS = {"video": "Videos", "image": "Images"}
GROUPS = ("all", "some", "low")
LANGUAGES = [("en", "English"), ("tr", "Türkçe")]

# Color modes: (name, accent hue, base hue, accent saturation, base saturation)
MODES = [
    ("Blue-Green", 0.47, 0.58, 0.72, 1.0),
    ("Ocean", 0.58, 0.63, 0.75, 1.0),
    ("Forest", 0.36, 0.42, 0.65, 0.9),
    ("Sunset", 0.06, 0.93, 0.78, 1.0),
    ("Crimson", 0.99, 0.98, 0.78, 0.9),
    ("Gold", 0.12, 0.07, 0.75, 0.8),
    ("Lavender", 0.74, 0.70, 0.50, 0.9),
    ("Pink-Purple", 0.90, 0.76, 0.70, 1.0),
    ("Ice", 0.54, 0.60, 0.35, 0.6),
    ("Gray", 0.0, 0.0, 0.0, 0.0),
]


def mode_palette(accent, base, accent_sat, base_sat):
    """Builds the six panel colors from two hues (accent + base)."""
    hsv = colorsys.hsv_to_rgb
    return {
        "mscolor": hsv(accent, accent_sat, 0.80),
        "mhcolor": hsv(accent, accent_sat * 0.85, 0.72),
        "mbcolor": hsv(accent, accent_sat * 0.9, 0.62),
        "mbgcolor": hsv(base, 0.50 * base_sat, 0.13),
        "smbgcolor": hsv(base, 0.36 * base_sat, 0.25),
        "mfgcolor": hsv(base, 0.05 * base_sat, 0.96),
    }


def css_rgb(rgb):
    return "rgb({},{},{})".format(*(round(c * 255) for c in rgb))


def screen_name(mon):
    """The screen's name shown to the user: the laptop's own screen or a monitor
    (internal screens are called eDP, LVDS or DSI in xrandr)."""
    kind = (_("Laptop screen") if mon["name"].startswith(("eDP", "LVDS", "DSI"))
            else _("Monitor"))
    return f"{kind} — {mon['name']} ({mon['w']}×{mon['h']})"


def special(path):
    """Is it a live source that is not a file (audio visualizer, web page)?"""
    return path.startswith((VIZ_PREFIX, WEB_PREFIX))


def ext(path):
    return "" if special(path) else os.path.splitext(path)[1].lower()


def usable(path):
    return special(path) or os.path.exists(path)


def display_name(path):
    if path.startswith(VIZ_PREFIX):
        return _("audio visualizer")
    if path == SOLAR_SYSTEM:
        return _("solar system")
    if path.startswith(WEB_PREFIX):
        return path[len(WEB_PREFIX):]
    return os.path.splitext(os.path.basename(path))[0]


def cache_path(path, suffix):
    key = f"{path}:{os.path.getmtime(path)}".encode()
    return os.path.join(CACHE_DIR, hashlib.sha1(key).hexdigest() + suffix)


def thumbnail(path):
    """Returns a small preview (pixbuf) of the file; a single frame for videos."""
    source = path
    if ext(path) in ANIM_EXTS and ext(path) != ".gif":
        source = cache_path(path, ".jpg")
        if not os.path.exists(source):
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", path,
                 "-frames:v", "1", "-vf", "scale=416:-2", source],
                stdin=subprocess.DEVNULL)
            if not os.path.exists(source):  # video shorter than 1 second
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", path,
                     "-frames:v", "1", "-vf", "scale=416:-2", source],
                    stdin=subprocess.DEVNULL)
    try:
        return GdkPixbuf.Pixbuf.new_from_file_at_scale(source, 240, 240, True)
    except GLib.Error:
        return None


def palette_from(pixbuf):
    """Derives a matching panel palette from the image's dominant vivid color."""
    small = pixbuf.scale_simple(32, 32, GdkPixbuf.InterpType.BILINEAR)
    data, n = small.get_pixels(), small.get_n_channels()
    stride = small.get_rowstride()
    buckets = {}
    for y in range(32):
        for x in range(32):
            i = y * stride + x * n
            h, s, v = colorsys.rgb_to_hsv(
                data[i] / 255, data[i + 1] / 255, data[i + 2] / 255)
            if s > 0.3 and v > 0.3:
                buckets.setdefault(int(h * 12), []).append((h, s * v))
    if not buckets:
        return None
    best = max(buckets.values(), key=lambda b: sum(w for _k, w in b))
    hue = sum(h for h, _v in best) / len(best)
    hsv = colorsys.hsv_to_rgb
    return {
        "mscolor": hsv(hue, 0.70, 0.78),
        "mhcolor": hsv(hue, 0.60, 0.72),
        "mbcolor": hsv(hue, 0.64, 0.66),
        "mbgcolor": hsv(hue, 0.45, 0.14),
        "smbgcolor": hsv(hue, 0.33, 0.25),
        "mfgcolor": hsv(hue, 0.06, 0.96),
    }


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=_("Live Desktop"),
                         default_width=1120, default_height=780)
        self.app = app
        self.color_buttons = {}
        self.updating = False
        self.color_timer = 0

        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView()
        self.toasts.set_child(view)
        self.set_content(self.toasts)

        self.stack = stack = Adw.ViewStack()
        header = Adw.HeaderBar()
        switcher = Adw.ViewSwitcher(
            stack=stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)
        header.pack_start(Gtk.Image(
            icon_name="live-desktop", pixel_size=28, margin_start=4))
        reset = Gtk.Button(label=_("Restore default"))
        reset.connect("clicked", lambda *_args: app.reset())
        header.pack_start(reset)
        self.pause_button = Gtk.ToggleButton(
            icon_name="media-playback-pause-symbolic",
            tooltip_text=_("Pause / resume the animated wallpaper"),
            active=app.engine.manual_pause)
        self.pause_button.connect(
            "toggled", lambda b: app.set_paused(b.get_active()))
        header.pack_start(self.pause_button)
        menu = Gio.Menu()
        menu.append(_("Make the current look the default"), "app.save-default")
        menu.append(_("Quit and restore the default"), "app.quit")
        header.pack_end(Gtk.MenuButton(
            icon_name="open-menu-symbolic", menu_model=menu))
        view.add_top_bar(header)
        view.set_content(stack)

        stack.add_titled_with_icon(
            self.build_wallpaper_page(), "bg", _("Wallpaper"),
            "preferences-desktop-wallpaper-symbolic")
        stack.add_titled_with_icon(
            self.build_color_page(), "colors", _("Colors"),
            "preferences-color-symbolic")
        stack.add_titled_with_icon(
            self.build_effects_page(), "effects", _("Effects"),
            "applications-graphics-symbolic")
        stack.add_titled_with_icon(
            self.build_looks_page(), "looks", _("Looks"),
            "starred-symbolic")
        self.extend_settings()
        stack.connect("notify::visible-child", self.refresh_open_apps)
        stack.add_titled_with_icon(
            self.settings_page, "settings", _("Settings"),
            "emblem-system-symbolic")
        self.connect("close-request", self.on_close)
        self.add_css_class("cm-window")
        self.toasts.add_css_class("cm-root")
        provider = Gtk.CssProvider()
        provider.load_from_data(
            b"window.cm-window { background: transparent; }"
            b".cm-root { background-color: @window_bg_color;"
            b" border-radius: 12px; }")
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        self.apply_opacity(app.config.get("opacity", 1.0))

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text, timeout=3))

    def on_close(self, *_args):
        if self.app.config.get("run_in_background"):
            self.set_visible(False)
            return True
        return False

    # ---- wallpaper page ------------------------------------------------

    def build_wallpaper_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                      margin_top=16, margin_bottom=16,
                      margin_start=16, margin_end=16)

        bar = Gtk.Box(spacing=8)
        self.target = Gtk.DropDown()
        self.refresh_targets()
        bar.append(Gtk.Label(label=_("Apply to screen:")))
        bar.append(self.target)
        self.kinds = Gtk.Stack(
            vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        bar.append(Gtk.StackSwitcher(
            stack=self.kinds, halign=Gtk.Align.CENTER, hexpand=True))
        lucky = Gtk.Button(
            label=_("Random"),
            tooltip_text=_("Picks a random wallpaper from the open tab"))
        lucky.connect("clicked", self.on_random)
        bar.append(lucky)
        link = Gtk.Button(
            label=_("Add from link"),
            tooltip_text=_("Downloads and adds a video or image from the internet"))
        link.connect("clicked", self.on_add_url)
        bar.append(link)
        add = Gtk.Button(label=_("Add file"), halign=Gtk.Align.END)
        add.add_css_class("suggested-action")
        add.connect("clicked", self.on_add)
        bar.append(add)
        box.append(bar)

        # In each kind tab, a heading + thumbnails per resolution group
        self.sections = {}
        for kind, kind_title in KINDS.items():
            groups = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            for res in GROUPS:
                heading = Gtk.Label(xalign=0, margin_top=6)
                heading.add_css_class("heading")
                flow = Gtk.FlowBox(
                    selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                    max_children_per_line=8, column_spacing=8, row_spacing=8,
                    halign=Gtk.Align.START, valign=Gtk.Align.START)
                section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                                  spacing=4)
                section.append(heading)
                section.append(flow)
                groups.append(section)
                self.sections[(kind, res)] = (section, flow, heading)
            self.kinds.add_titled(Gtk.ScrolledWindow(
                child=groups, hscrollbar_policy=Gtk.PolicyType.NEVER),
                kind, _(kind_title))
        self.kinds.add_titled(self.build_live_page(), "live", _("Live"))
        box.append(self.kinds)

        playlist = self.app.config["playlist"]
        playlist_bar = Gtk.Box(spacing=12)
        playlist_title = Gtk.Label(label=_("Playlist"))
        playlist_bar.append(playlist_title)
        self.playlist_status = Gtk.Label(
            xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self.playlist_status.add_css_class("dim-label")
        playlist_bar.append(self.playlist_status)
        seconds = [s for _k, s in INTERVALS]
        self.interval = Gtk.DropDown.new_from_strings(
            [_(name) for name, _v in INTERVALS])
        self.interval.set_tooltip_text(_("How often the wallpaper changes"))
        self.interval.set_selected(
            seconds.index(playlist["interval"])
            if playlist["interval"] in seconds else 3)
        self.interval.connect("notify::selected", self.on_interval_changed)
        playlist_bar.append(self.interval)
        shuffle = Gtk.CheckButton(label=_("Shuffle"),
                                  active=playlist["shuffle"])
        shuffle.connect("toggled", self.on_shuffle_toggle)
        playlist_bar.append(shuffle)
        self.playlist_skip = Gtk.Button(label=_("Next"))
        self.playlist_skip.connect(
            "clicked", lambda *_args: self.app.playlist_next())
        playlist_bar.append(self.playlist_skip)
        self.playlist_button = Gtk.Button()
        self.playlist_button.connect("clicked", self.on_playlist_clicked)
        playlist_bar.append(self.playlist_button)
        box.append(playlist_bar)

        self.size_groups = []
        speed_bar = Gtk.Box(spacing=12)
        speed_bar.append(Gtk.Label(label=_("Video speed")))
        self.speed = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.1, 2.0, 0.05)
        self.speed.set_hexpand(True)
        self.speed.add_mark(1.0, Gtk.PositionType.BOTTOM, None)
        self.speed.set_value(self.app.config.get("speed", 1.0))
        self.speed.connect("value-changed", self.on_speed_changed)
        speed_bar.append(self.speed)
        self.speed_label = Gtk.Label(width_chars=6, xalign=1)
        self.speed_label.set_label(f"{self.speed.get_value():.2f}×")
        speed_bar.append(self.speed_label)
        normal = Gtk.Button(label=_("Normal"))
        normal.connect("clicked", lambda *_args: self.speed.set_value(1.0))
        speed_bar.append(normal)

        opacity_bar = Gtk.Box(spacing=12)
        opacity_bar.append(Gtk.Label(label=_("Window transparency")))
        self.opacity = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.3, 1.0, 0.05)
        self.opacity.set_hexpand(True)
        self.opacity.set_value(self.app.config.get("opacity", 1.0))
        self.opacity.connect("value-changed", self.on_opacity_changed)
        opacity_bar.append(self.opacity)
        self.opacity_label = Gtk.Label(width_chars=6, xalign=1)
        self.opacity_label.set_label(
            _("{}%").format(round(self.opacity.get_value() * 100)))
        opacity_bar.append(self.opacity_label)
        opaque = Gtk.Button(label=_("Opaque"))
        opaque.connect("clicked", lambda *_args: self.opacity.set_value(1.0))
        opacity_bar.append(opaque)

        # Keep the labels and buttons of the two bars aligned
        for widgets in zip(*(list(bar_) for bar_ in (speed_bar, opacity_bar))):
            if not isinstance(widgets[0], Gtk.Scale):
                size = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
                for widget in widgets:
                    size.add_widget(widget)
                self.size_groups.append(size)
        self.size_groups[0].add_widget(playlist_title)
        box.append(speed_bar)
        box.append(opacity_bar)

        group = Adw.PreferencesGroup()
        pause = Adw.SwitchRow(
            title=_("Pause when the screen is covered"),
            subtitle=_("Stops playback while a fullscreen or maximized window is "
                     "open; spares the processor"))
        pause.set_active(self.app.config.get("pause_covered", True))
        pause.connect("notify::active", self.on_pause_toggle)
        group.add(pause)
        battery = Adw.SwitchRow(
            title=_("Pause on battery"),
            subtitle=_("Stops the animated wallpaper while the charger is unplugged"))
        battery.set_active(self.app.config.get("pause_battery", True))
        battery.connect("notify::active", self.on_battery_toggle)
        group.add(battery)
        background = Adw.SwitchRow(
            title=_("Keep running when the window is closed"),
            subtitle=_("When off, closing the window quits the app and "
                     "restores the default"))
        background.set_active(self.app.config.get("run_in_background", False))
        background.connect("notify::active", self.on_background_toggle)
        group.add(background)
        self.settings_page = Adw.PreferencesPage()
        self.settings_page.add(group)

        self.fill_tiles()
        self.refresh_playlist()
        return box

    def fill_tiles(self):
        """Puts the library's thumbnails into their groups; called again when a
        screen is plugged in or removed, since the groups depend on the screens."""
        for _section, flow, _heading in self.sections.values():
            while child := flow.get_first_child():
                flow.remove(child)
        for path in self.app.config["library"]:
            self.add_tile(path)
        titles = self.app.group_titles()
        for (_kind, res), (_section, _flow, heading) in self.sections.items():
            heading.set_label(titles[res])
        self.update_sections()

    def build_live_page(self):
        """The “Live” section of the Wallpaper tab: scenes that are not files."""
        config = self.app.config
        live = Adw.PreferencesGroup(
            title=_("Live scenes"),
            description=_("Applied to the screen selected at the top. They use more "
                        "processor than videos."))
        viz = Adw.ActionRow(
            title=_("Audio visualizer"),
            subtitle=_("Bars that move with the audio playing on the computer"))
        button = Gtk.Button(label=_("Apply"), valign=Gtk.Align.CENTER)
        button.connect("clicked", lambda *_args: self.on_pick(VIZ_PREFIX + "bars"))
        viz.add_suffix(button)
        live.add(viz)
        solar = Adw.ActionRow(
            title=_("Solar system"),
            subtitle=_("Planets and their moons move along their orbits. Opens only "
                     "on the screen chosen beside it; if open elsewhere it closes there"))
        # Independent of the shared screen menu at the top: the solar system opens on one screen
        self.solar_screen = Gtk.DropDown(valign=Gtk.Align.CENTER)
        self.refresh_solar_screens()
        solar.add_suffix(self.solar_screen)
        button = Gtk.Button(label=_("Apply"), valign=Gtk.Align.CENTER)
        button.connect("clicked", self.on_solar_apply)
        solar.add_suffix(button)
        live.add(solar)
        self.web = Adw.EntryRow(title=_("Web page address (https://…)"),
                                show_apply_button=True)
        self.web.set_text(config.get("web_url", ""))
        self.web.connect("apply", self.on_web_apply)
        live.add(self.web)
        page = Adw.PreferencesPage()
        page.add(live)
        return page

    def refresh_playlist(self):
        """Updates the playlist bar to the current state."""
        playlist = self.app.config["playlist"]
        count = len(self.app.playlist_items())
        text = _("{} items selected").format(count) if count else _(
            "Add items with the + at the top left of the thumbnails")
        if playlist["active"]:
            target = playlist["target"]
            text += " · " + _("running on: {}").format(
                _("all screens") if target == ALL else target)
        self.playlist_status.set_label(text)
        self.playlist_skip.set_sensitive(playlist["active"])
        self.playlist_button.set_label(
            _("Stop") if playlist["active"] else _("Start"))
        for css in ("suggested-action", "destructive-action"):
            self.playlist_button.remove_css_class(css)
        self.playlist_button.add_css_class(
            "destructive-action" if playlist["active"] else "suggested-action")

    def on_playlist_clicked(self, *_args):
        if self.app.config["playlist"]["active"]:
            self.app.playlist_stop()
        else:
            self.app.playlist_start(self.targets[self.target.get_selected()])

    def on_interval_changed(self, dropdown, _pspec):
        self.app.playlist_set_interval(INTERVALS[dropdown.get_selected()][1])

    def on_shuffle_toggle(self, check):
        self.app.config["playlist"]["shuffle"] = check.get_active()
        self.app.save_config()

    def apply_opacity(self, value):
        """Makes the window transparent.

        GTK4 does not apply set_opacity to a toplevel window, so the window's own
        background is left transparent, the background moves to the content box
        and the opacity is given to that box.
        """
        self.toasts.set_opacity(value)

    def refresh_targets(self):
        """Rebuilds the screen menu with the screens connected right now."""
        mons = self.app.monitors.values()
        self.targets = [ALL] + [m["name"] for m in mons]
        self.target.set_model(Gtk.StringList.new(
            [_("All screens")] + [
                f"{m['name']} ({m['w']}×{m['h']})" for m in mons]))
        self.target.set_selected(0)

    def refresh_solar_screens(self):
        """Builds the solar system screen picker from the connected screens. Selected:
        the last chosen screen, else the one the solar system is open on, else the primary."""
        mons = list(self.app.monitors.values())
        self.solar_names = [m["name"] for m in mons]
        self.solar_screen.set_model(Gtk.StringList.new(
            [screen_name(m) for m in mons]))
        live = self.app.config["live"]
        for want in [self.app.config.get("solar_screen")] + [
                n for n, p in live.items() if p == SOLAR_SYSTEM]:
            if want in self.solar_names:
                self.solar_screen.set_selected(self.solar_names.index(want))
                return
        self.solar_screen.set_selected(0)

    def on_solar_apply(self, *_args):
        if not self.solar_names:
            return
        if self.app.config["playlist"]["active"]:
            self.app.playlist_stop()
            self.toast(_("Playlist stopped"))
        name = self.solar_names[self.solar_screen.get_selected()]
        self.app.solar_only(name)
        self.toast(_("Solar system: {}").format(
            screen_name(self.app.monitors[name])))

    def show_error(self, heading, body):
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("ok", _("OK"))
        dialog.present(self)
        self.last_error = (heading, body)

    def update_sections(self):
        """Hides empty groups."""
        for section, flow, _heading in self.sections.values():
            section.set_visible(flow.get_first_child() is not None)

    def on_speed_changed(self, scale):
        value = round(scale.get_value(), 2)
        self.speed_label.set_label(f"{value:.2f}×")
        self.app.config["speed"] = value
        self.app.engine.set_speed(value)
        self.app.save_config()

    def on_opacity_changed(self, scale):
        value = round(scale.get_value(), 2)
        self.opacity_label.set_label(_("{}%").format(round(value * 100)))
        self.apply_opacity(value)
        self.app.config["opacity"] = value
        self.app.save_config()

    def add_tile(self, path):
        pixbuf = thumbnail(path)
        picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER,
                              can_shrink=True)
        if pixbuf:
            picture.set_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
        picture.set_size_request(208, 117)
        overlay = Gtk.Overlay(child=picture, overflow=Gtk.Overflow.HIDDEN)
        overlay.add_css_class("card")
        if ext(path) in ANIM_EXTS:
            badge = Gtk.Label(
                label=_("GIF") if ext(path) == ".gif" else _("Video"),
                halign=Gtk.Align.START, valign=Gtk.Align.END,
                margin_start=6, margin_bottom=6)
            badge.add_css_class("osd")
            badge.add_css_class("caption")
            overlay.add_overlay(badge)
        remove = Gtk.Button(
            icon_name="window-close-symbolic", halign=Gtk.Align.END,
            valign=Gtk.Align.START, margin_end=4, margin_top=4,
            tooltip_text=_("Remove from the list (the file is not deleted)"))
        remove.add_css_class("osd")
        remove.add_css_class("circular")
        overlay.add_overlay(remove)
        listed = Gtk.ToggleButton(
            halign=Gtk.Align.START, valign=Gtk.Align.START,
            margin_start=4, margin_top=4,
            active=path in self.app.config["playlist"]["items"])
        listed.add_css_class("osd")
        listed.add_css_class("circular")
        listed.connect("toggled", self.on_listed_toggle, path)
        self.style_listed(listed)
        overlay.add_overlay(listed)

        button = Gtk.Button(child=overlay, halign=Gtk.Align.CENTER,
                            valign=Gtk.Align.START,
                            tooltip_text=os.path.basename(path))
        button.add_css_class("flat")
        button.connect("clicked", lambda *_args: self.on_pick(path))
        self.sections[self.app.category(path)][1].append(button)
        remove.connect("clicked", lambda *_args: self.on_remove(path, button))

    def style_listed(self, button):
        active = button.get_active()
        button.set_icon_name(
            "object-select-symbolic" if active else "list-add-symbolic")
        button.set_tooltip_text(
            _("Remove from playlist") if active else _("Add to playlist"))
        if active:
            button.add_css_class("suggested-action")
        else:
            button.remove_css_class("suggested-action")

    def on_listed_toggle(self, button, path):
        self.style_listed(button)
        self.app.playlist_toggle(path, button.get_active())

    def selected_target(self):
        return self.targets[self.target.get_selected()]

    def on_pick(self, path):
        if self.app.config["playlist"]["active"]:
            # A manual choice overrides the playlist.
            self.app.playlist_stop()
            self.toast(_("Playlist stopped"))
        return self.app.set_wallpaper(self.selected_target(), path)

    def on_random(self, *_args):
        kind = self.kinds.get_visible_child_name()
        self.app.random_wallpaper(
            self.selected_target(), kind if kind in KINDS else None)

    def on_add_url(self, *_args):
        entry = Gtk.Entry(placeholder_text="https://…", width_chars=44,
                          activates_default=True)
        dialog = Adw.AlertDialog(
            heading=_("Add from link"),
            body=_("Paste the address of a video or image. The file is downloaded and "
                 "added to the list. Only download content you have the "
                 "right to use."),
            extra_child=entry, default_response="add")
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("add", _("Download"))
        dialog.set_response_appearance(
            "add", Adw.ResponseAppearance.SUGGESTED)

        def done(_dialog, response):
            if response == "add":
                self.app.add_from_url(entry.get_text().strip())
        dialog.connect("response", done)
        dialog.present(self)

    def on_remove(self, path, button):
        child = button.get_parent()
        child.get_parent().remove(child)
        self.app.config["library"].remove(path)
        self.app.playlist_toggle(path, False)
        self.app.save_config()
        self.update_sections()

    def on_add(self, *_args):
        patterns = Gtk.FileFilter(name=_("Images, GIFs and videos"))
        for e in sorted(IMAGE_EXTS | ANIM_EXTS):
            patterns.add_suffix(e[1:])
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(patterns)
        dialog = Gtk.FileDialog(title=_("Add wallpaper"), filters=filters)
        dialog.open_multiple(self, None, self.on_add_done)

    def on_add_done(self, dialog, result):
        try:
            files = dialog.open_multiple_finish(result)
        except GLib.Error:
            return
        for f in files:
            path = f.get_path()
            if path and path not in self.app.config["library"]:
                self.app.config["library"].append(path)
                self.add_tile(path)
        self.app.save_config()
        self.update_sections()

    def on_pause_toggle(self, row, _pspec):
        self.app.config["pause_covered"] = row.get_active()
        self.app.engine.set_pause_when_covered(row.get_active())
        self.app.save_config()

    def on_battery_toggle(self, row, _pspec):
        self.app.config["pause_battery"] = row.get_active()
        self.app.engine.set_pause_on_battery(row.get_active())
        self.app.save_config()

    def on_background_toggle(self, row, _pspec):
        self.app.config["run_in_background"] = row.get_active()
        self.app.save_config()

    # ---- color page ----------------------------------------------------

    def build_color_page(self):
        page = Adw.PreferencesPage()
        theme = self.app.theme
        if not theme.ob:
            page.add(Adw.PreferencesGroup(
                title=_("Open Bar extension not found"),
                description=_("Panel colors are set through the Open Bar "
                            "extension.")))
            return page

        modes = Adw.PreferencesGroup(
            title=_("Color mode"),
            description=_("Click a mode; the panel at the top right switches to those "
                        "colors at once."))
        flow = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
            min_children_per_line=3, max_children_per_line=6,
            column_spacing=6, row_spacing=6)
        css = []
        entries = [(_("Default"), self.app.default_colors)] + [
            (_(name), (lambda a=args: mode_palette(*a)))
            for name, *args in MODES]
        for i, (name, palette) in enumerate(entries):
            colors = palette()
            css.append(
                f".mode-{i} {{ border-radius: 10px; background: "
                f"linear-gradient(135deg, {css_rgb(colors['mscolor'])} 50%, "
                f"{css_rgb(colors['smbgcolor'])} 50%); }}")
            swatch = Gtk.Box()
            swatch.set_size_request(96, 48)
            swatch.add_css_class(f"mode-{i}")
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                              margin_top=6, margin_bottom=6)
            content.append(swatch)
            content.append(Gtk.Label(label=name))
            button = Gtk.Button(child=content)
            button.add_css_class("flat")
            button.connect(
                "clicked", lambda _b, p=palette: self.app.apply_palette(p()))
            flow.append(button)
        provider = Gtk.CssProvider()
        provider.load_from_data("\n".join(css).encode())
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        modes.add(flow)
        page.add(modes)

        group = Adw.PreferencesGroup()
        fine = Adw.ExpanderRow(
            title=_("Fine tuning"),
            subtitle=_("Change the colors one by one"))
        group.add(fine)
        for key, label in COLOR_KEYS.items():
            row = Adw.ActionRow(title=_(label))
            button = Gtk.ColorDialogButton(
                dialog=Gtk.ColorDialog(with_alpha=False),
                valign=Gtk.Align.CENTER)
            button.connect("notify::rgba", self.on_color_changed)
            row.add_suffix(button)
            fine.add_row(row)
            self.color_buttons[key] = button

        self.alpha = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.3, 1.0, 0.01)
        self.alpha.set_size_request(220, -1)
        self.alpha.set_valign(Gtk.Align.CENTER)
        self.alpha.connect("value-changed", self.on_color_changed)
        row = Adw.ActionRow(title=_("Panel opacity"))
        row.add_suffix(self.alpha)
        fine.add_row(row)

        actions = Adw.PreferencesGroup()
        auto = Adw.ActionRow(
            title=_("Take colors from the wallpaper"),
            subtitle=_("Builds a palette matching the dominant color of the "
                     "selected wallpaper"), activatable=True)
        auto.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        auto.connect("activated", lambda *_args: self.app.colors_from_wallpaper())
        actions.add(auto)
        page.add(actions)
        page.add(group)

        self.refresh_colors()
        return page

    # ---- effects page --------------------------------------------------

    def build_effects_page(self):
        page = Adw.PreferencesPage()
        config = self.app.config

        image = Adw.PreferencesGroup(
            title=_("Picture"),
            description=_("Affects videos and images."))
        reset = Gtk.Button(label=_("Reset"), valign=Gtk.Align.CENTER)
        reset.connect("clicked", self.on_effects_reset)
        image.set_header_suffix(reset)
        self.fit = Adw.ComboRow(
            title=_("Fit"),
            model=Gtk.StringList.new([_(name) for _k, name in FIT_NAMES]))
        self.fit.set_selected(
            [key for key, _v in FIT_NAMES].index(config["fit"]))
        self.fit.connect("notify::selected", self.on_fit_changed)
        image.add(self.fit)
        self.effect_scales = {}
        for key, title, low, high in EFFECT_ROWS:
            scale = Gtk.Scale.new_with_range(
                Gtk.Orientation.HORIZONTAL, low, high, 5)
            scale.set_size_request(320, -1)
            scale.set_draw_value(True)
            scale.set_value_pos(Gtk.PositionType.RIGHT)
            scale.set_digits(0)
            scale.add_mark(0, Gtk.PositionType.BOTTOM, None)
            scale.set_value(config["effects"][key])
            scale.connect("value-changed", self.on_effect_changed, key)
            row = Adw.ActionRow(title=_(title))
            row.add_suffix(scale)
            image.add(row)
            self.effect_scales[key] = scale
        page.add(image)

        sound = Adw.PreferencesGroup(title=_("Sound"))
        self.sound = Adw.SwitchRow(
            title=_("Play video sound"),
            subtitle=_("Turns on wallpaper sound for videos that have audio"))
        self.sound.set_active(config["sound"])
        self.sound.connect("notify::active", self.on_sound_changed)
        sound.add(self.sound)
        self.volume = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.volume.set_size_request(320, -1)
        self.volume.set_draw_value(True)
        self.volume.set_value_pos(Gtk.PositionType.RIGHT)
        self.volume.set_digits(0)
        self.volume.set_value(config["volume"])
        self.volume.connect("value-changed", self.on_sound_changed)
        row = Adw.ActionRow(title=_("Volume"))
        row.add_suffix(self.volume)
        sound.add(row)
        page.add(sound)

        return page

    def on_fit_changed(self, row, _pspec):
        self.app.config["fit"] = FIT_NAMES[row.get_selected()][0]
        self.app.apply_look_settings()

    def on_effect_changed(self, scale, key):
        self.app.config["effects"][key] = int(scale.get_value())
        self.app.apply_look_settings()

    def on_effects_reset(self, *_args):
        for scale in self.effect_scales.values():
            scale.set_value(0)
        self.fit.set_selected(0)

    def on_sound_changed(self, *_args):
        self.app.config["sound"] = self.sound.get_active()
        self.app.config["volume"] = int(self.volume.get_value())
        self.app.apply_look_settings()

    def on_web_apply(self, entry):
        url = entry.get_text().strip()
        if not url.startswith(("http://", "https://", "file://")):
            self.show_error(
                _("Invalid address"),
                _("The address must start with http:// or https://."))
            return
        self.app.config["web_url"] = url
        self.on_pick(WEB_PREFIX + url)

    # ---- additions to the settings page --------------------------------

    def extend_settings(self):
        config = self.app.config
        extra = Adw.PreferencesGroup()
        auto = Adw.SwitchRow(
            title=_("Match panel colors to the wallpaper"),
            subtitle=_("Each time the wallpaper changes, the panel colors follow its "
                     "dominant color"))
        auto.set_active(config["auto_colors"])
        auto.connect("notify::active", self.on_auto_colors_toggle)
        extra.add(auto)
        playing = Adw.SwitchRow(
            title=_("Show the playing song on the wallpaper"),
            subtitle=_("While music plays, writes the song title at the bottom "
                     "left of the animated wallpaper"))
        playing.set_active(config["now_playing"])
        playing.connect("notify::active", self.on_now_playing_toggle)
        extra.add(playing)
        self.settings_page.add(extra)

        self.rules_group = Adw.PreferencesGroup(
            title=_("App rules"),
            description=_("While one of the apps in the list is open, the animated "
                        "wallpaper is paused."))
        self.open_apps = Gtk.DropDown(valign=Gtk.Align.CENTER)
        add = Gtk.Button(label=_("Add"), valign=Gtk.Align.CENTER)
        add.connect("clicked", self.on_rule_add)
        row = Adw.ActionRow(title=_("Add from open apps"))
        row.add_suffix(self.open_apps)
        row.add_suffix(add)
        self.rules_group.add(row)
        self.rule_rows = []
        self.settings_page.add(self.rules_group)
        self.refresh_open_apps()
        self.refresh_rules()

        language = Adw.PreferencesGroup()
        choice = Adw.ComboRow(
            title=_("Language"),
            model=Gtk.StringList.new([name for _code, name in LANGUAGES]))
        codes = [code for code, _name in LANGUAGES]
        choice.set_selected(codes.index(i18n.language))
        choice.connect("notify::selected", lambda row, _pspec:
                       self.app.set_language(codes[row.get_selected()]))
        language.add(choice)
        self.settings_page.add(language)

        updates = Adw.PreferencesGroup(title=_("Updates"))
        self.version_row = Adw.ActionRow(
            title=_("Version {}").format(update.VERSION))
        self.update_button = Gtk.Button(
            label=_("Update"), valign=Gtk.Align.CENTER, visible=False)
        self.update_button.add_css_class("suggested-action")
        self.update_button.connect(
            "clicked", lambda *_args: self.app.install_update())
        self.version_row.add_suffix(self.update_button)
        updates.add(self.version_row)
        check = Adw.SwitchRow(
            title=_("Check for updates"),
            subtitle=_("Looks for a new release on GitHub when the app starts"))
        check.set_active(config["check_updates"])
        check.connect("notify::active", self.on_check_updates_toggle)
        updates.add(check)
        self.settings_page.add(updates)
        self.show_update()

    def show_update(self):
        """Shows the Update button if a newer release was found."""
        if self.app.update_info:
            self.version_row.set_subtitle(
                _("Version {} is available").format(self.app.update_info[0]))
            self.update_button.set_visible(True)

    def on_check_updates_toggle(self, row, _pspec):
        self.app.config["check_updates"] = row.get_active()
        self.app.save_config()
        if row.get_active():
            self.app.check_updates()

    def refresh_open_apps(self, *_args):
        self.open_classes = sorted(
            c for c in self.app.engine.open_classes
            if c not in self.app.config["pause_apps"])
        self.open_apps.set_model(Gtk.StringList.new(self.open_classes))

    def refresh_rules(self):
        for row in self.rule_rows:
            self.rules_group.remove(row)
        self.rule_rows = []
        for name in self.app.config["pause_apps"]:
            row = Adw.ActionRow(title=GLib.markup_escape_text(name),
                                subtitle=_("Pause while open"))
            delete = Gtk.Button(icon_name="user-trash-symbolic",
                                valign=Gtk.Align.CENTER,
                                tooltip_text=_("Delete rule"))
            delete.add_css_class("flat")
            delete.connect(
                "clicked", lambda _b, n=name: self.app.set_rule(n, False))
            row.add_suffix(delete)
            self.rules_group.add(row)
            self.rule_rows.append(row)

    def on_rule_add(self, *_args):
        index = self.open_apps.get_selected()
        if index < len(self.open_classes):
            self.app.set_rule(self.open_classes[index], True)

    def on_auto_colors_toggle(self, row, _pspec):
        self.app.config["auto_colors"] = row.get_active()
        self.app.save_config()
        if row.get_active():
            self.app.colors_from_wallpaper(quiet=True)

    def on_now_playing_toggle(self, row, _pspec):
        self.app.config["now_playing"] = row.get_active()
        self.app.save_config()
        self.app.setup_now_playing()

    # ---- looks page ----------------------------------------------------

    def build_looks_page(self):
        page = Adw.PreferencesPage()
        new = Adw.PreferencesGroup(
            title=_("Save the current look"),
            description=_("Stores the wallpaper and panel colors together."))
        entry = Adw.EntryRow(title=_("Look name"), show_apply_button=True)
        entry.connect("apply", self.on_look_save)
        new.add(entry)
        page.add(new)
        self.looks_group = Adw.PreferencesGroup(title=_("Saved looks"))
        self.look_rows = []
        page.add(self.looks_group)
        self.refresh_looks()
        return page

    def refresh_looks(self):
        for row in self.look_rows:
            self.looks_group.remove(row)
        self.look_rows = []
        looks = self.app.config["looks"]
        if not looks:
            row = Adw.ActionRow(title=_("No saved looks yet"))
            self.looks_group.add(row)
            self.look_rows.append(row)
        for name, look in looks.items():
            files = set(look["live"].values())
            if look.get("static"):
                files.add(look["static"])
            parts = [display_name(f) for f in sorted(files)] or [
                _("default wallpaper")]
            parts.append(_("custom colors") if look.get("colors")
                         else _("default colors"))
            row = Adw.ActionRow(title=GLib.markup_escape_text(name),
                                subtitle=GLib.markup_escape_text(
                                    " · ".join(parts)))
            apply = Gtk.Button(label=_("Apply"), valign=Gtk.Align.CENTER)
            apply.connect("clicked",
                          lambda _b, n=name: self.app.apply_look(n))
            delete = Gtk.Button(icon_name="user-trash-symbolic",
                                valign=Gtk.Align.CENTER,
                                tooltip_text=_("Delete look"))
            delete.add_css_class("flat")
            delete.connect("clicked",
                           lambda _b, n=name: self.app.delete_look(n))
            row.add_suffix(apply)
            row.add_suffix(delete)
            self.looks_group.add(row)
            self.look_rows.append(row)

    def on_look_save(self, entry):
        name = entry.get_text().strip()
        if not name:
            return
        self.app.save_look(name)
        entry.set_text("")
        self.toast(_("“{}” saved").format(name))

    def refresh_colors(self):
        """Syncs the buttons with the colors currently set in the system."""
        theme = self.app.theme
        if not theme.ob:
            return
        self.updating = True
        for key, button in self.color_buttons.items():
            rgba = Gdk.RGBA()
            rgba.red, rgba.green, rgba.blue = theme.get_color(key)
            rgba.alpha = 1.0
            button.set_rgba(rgba)
        self.alpha.set_value(theme.get_alpha())
        self.updating = False

    def on_color_changed(self, *_args):
        if self.updating:
            return
        # Open Bar rebuilds its stylesheet on every change; a short delay keeps
        # it from being triggered again and again while dragging.
        if self.color_timer:
            GLib.source_remove(self.color_timer)
        self.color_timer = GLib.timeout_add(250, self.commit_colors)

    def commit_colors(self):
        self.color_timer = 0
        colors = {}
        for key, button in self.color_buttons.items():
            c = button.get_rgba()
            colors[key] = [round(c.red, 3), round(c.green, 3),
                           round(c.blue, 3)]
        self.app.set_colors(colors, round(self.alpha.get_value(), 2))
        return GLib.SOURCE_REMOVE


class App(Adw.Application):
    def __init__(self):
        # Registers with the session manager: “query-end” arrives before the
        # session ends and the default look is restored.
        super().__init__(application_id=APP_ID, register_session=True)
        self.connect("query-end", self.on_query_end)
        self.window = None
        self.cleaned = False
        self.playlist_timer = 0
        self.mpris_sub = 0
        self.players_playing = {}
        self.now_text = ""
        self.update_info = None  # (version, page) of a newer release

    def do_startup(self):
        Adw.Application.do_startup(self)
        os.makedirs(CONFIG_DIR, exist_ok=True)
        os.makedirs(CACHE_DIR, exist_ok=True)
        self.theme = Theme()
        self.engine = Engine()
        self.monitors = {m["name"]: m for m in monitors()}

        # If the previous session did not end cleanly, restore the default first.
        if os.path.exists(ACTIVE_FLAG) and os.path.exists(DEFAULT_FILE):
            self.theme.restore(DEFAULT_FILE)
            os.unlink(ACTIVE_FLAG)
        if not os.path.exists(DEFAULT_FILE):
            self.theme.save_snapshot(DEFAULT_FILE)
        self.load_config()
        i18n.set_language(self.config["language"])
        self.engine.language = i18n.language
        Gtk.Window.set_default_icon_name("live-desktop")

        for name, callback in (
                ("save-default", self.save_default),
                ("quit", lambda *_args: self.quit()),
                ("next", lambda *_args: self.next_wallpaper()),
                ("random", lambda *_args: self.random_wallpaper(ALL)),
                ("toggle-pause", lambda *_args: self.set_paused(
                    not self.engine.manual_pause))):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            self.add_action(action)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self.on_signal)

        self.engine.pause_when_covered = self.config.get("pause_covered", True)
        self.engine.pause_on_battery = self.config.get("pause_battery", True)
        self.engine.speed = self.config.get("speed", 1.0)
        self.engine.pause_apps = set(self.config["pause_apps"])
        self.sync_look()
        Gdk.Display.get_default().get_monitors().connect(
            "items-changed", self.on_monitors_changed)
        # UPower reports the battery state with a signal; no polling.
        try:
            self.upower = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, None,
                "org.freedesktop.UPower", "/org/freedesktop/UPower",
                "org.freedesktop.UPower", None)
            self.upower.connect("g-properties-changed", self.on_power_changed)
            self.on_power_changed()
        except GLib.Error:
            self.upower = None
        # GNOME sends a signal when the screen locks and the screensaver starts;
        # web scenes stop meanwhile (videos and images are not affected).
        try:
            Gio.bus_get_sync(Gio.BusType.SESSION, None).signal_subscribe(
                "org.gnome.ScreenSaver", "org.gnome.ScreenSaver",
                "ActiveChanged", "/org/gnome/ScreenSaver", None,
                Gio.DBusSignalFlags.NONE,
                lambda *a: self.engine.set_screen_locked(a[5].unpack()[0]))
        except GLib.Error:
            pass
        self.apply_saved()
        self.setup_now_playing()
        if self.config["check_updates"]:
            self.check_updates()
        # If the playlist was left on, it continues where it stopped.
        if self.config["playlist"]["active"]:
            if len(self.playlist_items()) >= 2:
                self.playlist_arm()
            else:
                self.config["playlist"]["active"] = False

    def do_activate(self):
        if not self.window:
            self.window = Window(self)
        self.window.present()

    def do_shutdown(self):
        self.cleanup()
        Adw.Application.do_shutdown(self)

    def on_query_end(self, *_args):
        # When the session ends the display connection drops and the app may die
        # before reaching its shutdown steps; the default is restored right away.
        self.cleanup()
        self.quit()

    def on_signal(self):
        self.quit()
        return GLib.SOURCE_REMOVE

    def on_monitors_changed(self, *_args):
        # GDK may update the monitor list slightly before the X server does;
        # read the new geometry once it has settled.
        GLib.timeout_add(1500, self.refresh_monitors)

    def refresh_monitors(self):
        """Rebuilds the wallpaper windows when a screen is plugged in or removed."""
        self.monitors = {m["name"]: m for m in monitors()}
        self.engine.stop_missing(self.monitors)
        for name, path in self.config.get("live", {}).items():
            if name in self.monitors and usable(path):
                self.engine.restart(self.monitors[name], self.playable(path))
        self.show_now_playing_later()
        if self.window:
            self.window.refresh_targets()
            self.window.refresh_solar_screens()
            self.window.fill_tiles()
        return GLib.SOURCE_REMOVE

    def on_power_changed(self, *_args):
        value = self.upower.get_cached_property("OnBattery")
        self.engine.set_on_battery(bool(value and value.unpack()))

    def cleanup(self):
        """Turns off the animated wallpaper and returns to the default look."""
        if self.cleaned:
            return
        self.cleaned = True
        self.engine.stop_all()
        if os.path.exists(DEFAULT_FILE):
            self.theme.restore(DEFAULT_FILE)
        Gio.Settings.sync()
        if os.path.exists(ACTIVE_FLAG):
            os.unlink(ACTIVE_FLAG)

    # ---- settings file -------------------------------------------------

    def load_config(self):
        self.config = {"library": [], "static": None, "live": {},
                       "colors": {}, "alpha": None, "looks": {},
                       "meta": {}, "opacity": 1.0,
                       "seen_examples": [], "pause_covered": True,
                       "pause_battery": True, "run_in_background": False,
                       "speed": 1.0, "fit": "crop", "sound": False,
                       "volume": 50, "effects": {}, "auto_colors": False,
                       "now_playing": False, "pause_apps": [],
                       "language": "en", "check_updates": True}
        playlist = {"items": [], "interval": 600, "shuffle": False,
                    "active": False, "target": ALL, "current": None}
        try:
            with open(CONFIG_FILE) as f:
                self.config.update(json.load(f))
        except (OSError, ValueError):
            pass
        playlist.update(self.config.get("playlist", {}))
        self.config["playlist"] = playlist
        self.config["effects"] = {**EFFECTS, **self.config["effects"]}
        if self.config["language"] not in dict(LANGUAGES):
            self.config["language"] = "en"

        def moved(path):
            # Before the app had its own repository the solar system was kept
            # in a "solar-system" folder next to the code.
            if (path.startswith(WEB_PREFIX)
                    and path.endswith("/solar-system/index.html")):
                return SOLAR_SYSTEM
            return path
        self.config["live"] = {
            n: moved(p) for n, p in self.config["live"].items()}
        for look in self.config["looks"].values():
            look["live"] = {n: moved(p) for n, p in look["live"].items()}
        library = [p for p in self.config["library"] if os.path.exists(p)]
        if not library:
            folder = os.path.expanduser("~/Pictures/Wallpapers")
            if os.path.isdir(folder):
                library = sorted(
                    os.path.join(folder, n) for n in os.listdir(folder)
                    if ext(n) in IMAGE_EXTS | ANIM_EXTS)
        # Videos newly added to the examples folder are added to the list once.
        if os.path.isdir(EXAMPLES_DIR):
            for n in sorted(os.listdir(EXAMPLES_DIR)):
                path = os.path.join(EXAMPLES_DIR, n)
                if (ext(n) in ANIM_EXTS | IMAGE_EXTS
                        and path not in self.config["seen_examples"]):
                    self.config["seen_examples"].append(path)
                    if path not in library:
                        library.append(path)
        self.config["library"] = library

    def category(self, path):
        """Returns the file's place in the list as (kind, group)."""
        kind = "image" if ext(path) in IMAGE_EXTS else "video"
        return kind, self.sharpness(path)

    def sharpness(self, path):
        """“all” if the file is at least as large as every connected screen,
        “some” if only as large as some of them, “low” if smaller than all."""
        w, h = self.media_size(path)
        sharp = [m for m in self.monitors.values()
                 if w >= m["w"] and h >= m["h"]]
        if len(sharp) == len(self.monitors):
            return "all"
        return "some" if sharp else "low"

    def group_titles(self):
        """Headings of the list's groups, worded for the connected screens."""
        mons = list(self.monitors.values())
        if len(mons) == 1:
            size = f"{mons[0]['w']}×{mons[0]['h']}"
            return {"all": _("Sharp on your screen ({})").format(size),
                    "some": "",
                    "low": _("Lower resolution than your screen ({})").format(size)}
        return {"all": _("Sharp on all your screens"),
                "some": _("Sharp on some of your screens"),
                "low": _("Lower resolution than your screens")}

    def media_size(self, path):
        """The file's width and height (cached in the settings file)."""
        image = ext(path) in IMAGE_EXTS
        size = self.config["meta"].get(path)
        if not size and image:
            info = GdkPixbuf.Pixbuf.get_file_info(path)
            size = [info[1], info[2]] if info[0] else [0, 0]
        elif not size:
            out = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height", "-of", "csv=p=0",
                 path], capture_output=True, text=True,
                stdin=subprocess.DEVNULL).stdout.strip()
            try:
                size = [int(x) for x in out.split(",")[:2]]
            except ValueError:
                size = [0, 0]
        self.config["meta"][path] = size
        return size

    def save_config(self):
        with open(CONFIG_FILE, "w") as f:
            json.dump(self.config, f, indent=1, ensure_ascii=False)

    def mark_active(self):
        open(ACTIVE_FLAG, "w").close()

    # ---- actions -------------------------------------------------------

    def apply_saved(self):
        """Reapplies the last used look."""
        # Older versions made an image chosen for “All screens” the system
        # wallpaper; now that image is also shown in the screens' wallpaper
        # windows and the system wallpaper is left untouched.
        static = self.config.get("static")
        if static and os.path.exists(static):
            for name in self.monitors:
                self.config["live"].setdefault(name, static)
        self.config["static"] = None
        for name, path in list(self.config.get("live", {}).items()):
            if name in self.monitors and usable(path):
                self.start_live(name, path)
        if self.config.get("colors"):
            self.mark_active()
            self.theme.apply_colors(
                self.config["colors"], self.config.get("alpha"))

    def solar_only(self, name):
        """Opens the solar system only on the given screen. If it is open on another
        screen, the scene there is closed; that screen shows the system wallpaper."""
        for other, path in list(self.config["live"].items()):
            if other != name and path == SOLAR_SYSTEM:
                self.engine.stop(other)
                del self.config["live"][other]
        self.config["solar_screen"] = name
        return self.set_wallpaper(name, SOLAR_SYSTEM)

    def set_wallpaper(self, target, path, quiet=False):
        """Applies the chosen file to the target screen(s); False if it cannot.

        quiet: no error dialogs are shown (playlist switches).
        """
        names = list(self.monitors) if target == ALL else [target]
        self.mark_active()
        for name in names:
            self.config["live"][name] = path
            self.start_live(name, path)
        self.save_config()
        if self.config["auto_colors"] and not special(path):
            self.colors_from_wallpaper(quiet=True)
        if not quiet and not special(path) and self.window:
            # Any file can go on any screen; a smaller one is only stretched.
            w, h = self.media_size(path)
            soft = [n for n in names
                    if w < self.monitors[n]["w"] or h < self.monitors[n]["h"]]
            if soft:
                self.window.toast(_("Smaller than {}; it may look soft").format(
                    ", ".join(self.screen_label(n) for n in soft)))
        return True

    # ---- playlist ------------------------------------------------------

    def playlist_items(self):
        return [p for p in self.config["playlist"]["items"]
                if os.path.exists(p)]

    def playlist_toggle(self, path, enabled):
        items = self.config["playlist"]["items"]
        if enabled and path not in items:
            items.append(path)
        elif not enabled and path in items:
            items.remove(path)
        self.save_config()
        if self.window:
            self.window.refresh_playlist()

    def playlist_start(self, target):
        if len(self.playlist_items()) < 2:
            self.window.show_error(
                _("Not enough items in the playlist"),
                _("Select at least two wallpapers with the + button at the "
                "top left of the thumbnails."))
            return False
        self.config["playlist"].update(active=True, target=target)
        return self.playlist_next()

    def playlist_stop(self):
        if self.playlist_timer:
            GLib.source_remove(self.playlist_timer)
            self.playlist_timer = 0
        self.config["playlist"]["active"] = False
        self.save_config()
        if self.window:
            self.window.refresh_playlist()

    def playlist_set_interval(self, seconds):
        self.config["playlist"]["interval"] = seconds
        self.save_config()
        if self.config["playlist"]["active"]:
            self.playlist_arm()

    def playlist_arm(self):
        """(Re)sets the timer for the next switch."""
        if self.playlist_timer:
            GLib.source_remove(self.playlist_timer)
        self.playlist_timer = GLib.timeout_add_seconds(
            self.config["playlist"]["interval"], self.playlist_tick)

    def playlist_tick(self):
        self.playlist_timer = 0
        self.playlist_next()
        return GLib.SOURCE_REMOVE

    def playlist_next(self):
        """Switches to the next item in the list that suits the target screen."""
        playlist = self.config["playlist"]
        if not playlist["active"]:
            return False
        target, current = playlist["target"], playlist["current"]
        if target != ALL and target not in self.monitors:
            self.playlist_arm()  # screen unplugged; continues when it is back
            return True
        items = self.playlist_items()
        if playlist["shuffle"]:
            order = [p for p in items if p != current]
            random.shuffle(order)
        else:
            i = items.index(current) + 1 if current in items else 0
            order = [p for p in items[i:] + items[:i] if p != current]
        if current in items:
            order.append(current)  # stays put if there is no other suitable item
        for path in order:
            if self.set_wallpaper(target, path, quiet=True):
                playlist["current"] = path
                self.save_config()
                self.playlist_arm()
                if self.window:
                    self.window.refresh_playlist()
                return True
        self.playlist_stop()
        if self.window:
            self.window.show_error(
                _("Could not start the playlist"),
                _("None of the files in the playlist exist any more."))
        return False

    def screen_label(self, name):
        mon = self.monitors[name]
        return f"{name} ({mon['w']}×{mon['h']})"

    def playable(self, path):
        """The file to give mpv: for GIFs, the cached video."""
        if ext(path) == ".gif":
            video = cache_path(path, ".mp4")
            return video if os.path.exists(video) else path
        return path

    def start_live(self, name, path):
        self.mark_active()
        if ext(path) != ".gif":
            self.engine.play(self.monitors[name], path)
            self.show_now_playing_later()
            return
        # GIFs are decoded in software and load the processor; they are converted
        # to video once and then played on the graphics card.
        video = cache_path(path, ".mp4")
        if os.path.exists(video):
            self.engine.play(self.monitors[name], video)
            return
        if self.window:
            self.window.toast(_("Preparing GIF…"))

        def convert():
            tmp = video + ".tmp.mp4"
            ok = subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", path,
                 "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                 "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "20",
                 "-movflags", "+faststart", tmp],
                stdin=subprocess.DEVNULL).returncode == 0
            if ok:
                os.replace(tmp, video)
            GLib.idle_add(done, ok)

        def done(ok):
            if not ok:
                if self.window:
                    self.window.toast(_("Could not convert the GIF"))
            elif self.config["live"].get(name) == path:
                self.engine.play(self.monitors[name], video)
            return GLib.SOURCE_REMOVE

        threading.Thread(target=convert, daemon=True).start()

    def set_colors(self, colors, alpha):
        self.mark_active()
        self.config["colors"] = colors
        self.config["alpha"] = alpha
        self.theme.apply_colors(colors, alpha)
        self.save_config()

    def default_colors(self):
        """Panel colors of the saved default."""
        with open(DEFAULT_FILE) as f:
            saved = json.load(f)["openbar"]
        return {k: tuple(float(x) for x in
                         GLib.Variant.parse(None, saved[k]).unpack())
                for k in COLOR_KEYS}

    def apply_palette(self, palette):
        colors = {k: [round(c, 3) for c in v] for k, v in palette.items()}
        self.set_colors(colors, self.theme.get_alpha())
        self.window.refresh_colors()

    # ---- saved looks ---------------------------------------------------

    def save_look(self, name):
        self.config["looks"][name] = {
            "static": self.config.get("static"),
            "live": dict(self.config.get("live", {})),
            "colors": dict(self.config.get("colors", {})),
            "alpha": self.config.get("alpha"),
        }
        self.save_config()
        self.window.refresh_looks()

    def delete_look(self, name):
        self.config["looks"].pop(name, None)
        self.save_config()
        self.window.refresh_looks()

    def apply_look(self, name):
        look = self.config["looks"][name]
        self.playlist_stop()
        self.engine.stop_all()
        self.theme.restore(DEFAULT_FILE)
        self.config.update(
            static=look.get("static"), live=dict(look.get("live", {})),
            colors=dict(look.get("colors", {})), alpha=look.get("alpha"))
        self.apply_saved()
        self.save_config()
        self.window.refresh_colors()
        self.window.toast(_("“{}” applied").format(name))

    def colors_from_wallpaper(self, quiet=False):
        if not self.theme.ob:
            return
        live = self.config.get("live", {})
        primary = next(iter(self.monitors), None)
        path = (live.get(primary) or next(iter(live.values()), None)
                or self.config.get("static"))
        if not path or not os.path.exists(path):
            path = GLib.filename_from_uri(
                self.theme.bg.get_string("picture-uri"))[0]
        pixbuf = thumbnail(path) if os.path.exists(path) else None
        palette = palette_from(pixbuf) if pixbuf else None
        if not palette:
            if not quiet and self.window:
                self.window.toast(
                    _("No distinct color found in this wallpaper"))
            return
        colors = {k: [round(c, 3) for c in v] for k, v in palette.items()}
        self.set_colors(colors, self.theme.get_alpha())
        if self.window:
            self.window.refresh_colors()

    # ---- effects, pause, random, rules ---------------------------------

    def sync_look(self):
        engine, config = self.engine, self.config
        engine.fit, engine.sound = config["fit"], config["sound"]
        engine.volume = config["volume"]
        engine.effects = dict(config["effects"])

    def apply_look_settings(self):
        self.sync_look()
        self.engine.apply_look()
        self.save_config()

    def set_paused(self, paused):
        self.engine.set_manual_pause(paused)
        if self.window and self.window.pause_button.get_active() != paused:
            self.window.pause_button.set_active(paused)

    def next_wallpaper(self):
        """“Next” in the dock menu: the next item if the playlist is on, else random."""
        if self.config["playlist"]["active"]:
            self.playlist_next()
        else:
            self.random_wallpaper(ALL)

    def random_wallpaper(self, target, kind=None):
        current = set(self.config["live"].values()) | {self.config["static"]}
        pool = [p for p in self.config["library"]
                if os.path.exists(p) and p not in current
                and (kind is None or self.category(p)[0] == kind)]
        if not pool:
            if self.window:
                self.window.toast(_("No other wallpaper to switch to"))
            return None
        if self.config["playlist"]["active"]:
            self.playlist_stop()
        path = random.choice(pool)
        self.set_wallpaper(target, path, quiet=True)
        return path

    def set_rule(self, name, enabled):
        rules = self.config["pause_apps"]
        if enabled and name not in rules:
            rules.append(name)
        elif not enabled and name in rules:
            rules.remove(name)
        self.engine.set_pause_apps(rules)
        self.save_config()
        if self.window:
            self.window.refresh_open_apps()
            self.window.refresh_rules()

    # ---- language and updates ------------------------------------------

    def set_language(self, language):
        if language == self.config["language"]:
            return
        self.config["language"] = language
        self.save_config()
        i18n.set_language(language)
        self.engine.language = language
        # Scenes shipped with the app show text too: they are reopened.
        for name, path in self.config["live"].items():
            if name in self.monitors and path.startswith(LOCAL_SCENES):
                self.engine.restart(self.monitors[name], path)
        if self.window:
            old = self.window
            self.window = Window(self)
            self.window.stack.set_visible_child_name("settings")
            self.window.present()
            old.destroy()

    def check_updates(self):
        """Asks GitHub for the latest release in the background."""
        def work():
            try:
                found = update.latest()
            except Exception:  # offline, no release yet, rate limit
                return
            GLib.idle_add(done, found)

        def done(found):
            if update.newer(found[0], update.VERSION):
                self.update_info = found
                if self.window:
                    self.window.show_update()
            return GLib.SOURCE_REMOVE

        threading.Thread(target=work, daemon=True).start()

    def install_update(self):
        """A git copy updates itself and restarts; any other copy opens the
        release page so the user can download it."""
        if not update.is_git_copy():
            Gtk.UriLauncher.new(self.update_info[1]).launch(
                self.window, None, None, None)
            return
        self.window.toast(_("Updating…"))

        def work():
            error = update.pull()
            GLib.idle_add(done, error)

        def done(error):
            if error:
                self.window.show_error(_("Update failed"), error)
                return GLib.SOURCE_REMOVE
            self.cleanup()
            os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])

        threading.Thread(target=work, daemon=True).start()

    # ---- downloading from a link ---------------------------------------

    def add_from_url(self, url):
        if not url.startswith(("http://", "https://")):
            self.window.show_error(
                _("Invalid address"), _("The address must start with http:// or https://."))
            return
        os.makedirs(DOWNLOAD_DIR, exist_ok=True)
        self.window.toast(_("Downloading…"))
        name = os.path.basename(urllib.parse.unquote(
            urllib.parse.urlsplit(url).path))
        direct = ext(name) in IMAGE_EXTS | ANIM_EXTS

        def work():
            try:
                path = None
                if direct:
                    request = urllib.request.Request(
                        url, headers={"User-Agent": "LiveDesktop/1.0"})
                    with urllib.request.urlopen(request, timeout=30) as r:
                        # Pages whose name looks like a file (e.g. a Commons file
                        # page) are left to yt-dlp below.
                        if r.headers.get_content_type() != "text/html":
                            path = os.path.join(
                                DOWNLOAD_DIR, name.replace("/", "_")[-120:])
                            with open(path + ".part", "wb") as f:
                                while chunk := r.read(1 << 20):
                                    f.write(chunk)
                            os.replace(path + ".part", path)
                if path is None:
                    # Pages on video sites are downloaded with yt-dlp.
                    out = subprocess.run(
                        ["yt-dlp", "--no-playlist", "--no-progress", "-f",
                         "bv*[height<=1440][ext=mp4]/b[height<=1440]/bv*/b",
                         "-o", os.path.join(
                             DOWNLOAD_DIR, "%(title).80B.%(ext)s"),
                         "--print", "after_move:filepath", "--no-simulate",
                         url], capture_output=True, text=True,
                        stdin=subprocess.DEVNULL)
                    found = out.stdout.strip().splitlines()[-1:]
                    if out.returncode or not found:
                        raise OSError((out.stderr.strip().splitlines()
                                       or ["yt-dlp could not download it"])[-1])
                    path = found[0]
                GLib.idle_add(done, path, None)
            except Exception as error:  # network, disk, yt-dlp
                GLib.idle_add(done, None, str(error))

        def done(path, error):
            if error:
                self.window.show_error(_("Download failed"), error)
            elif path not in self.config["library"]:
                self.config["library"].append(path)
                self.window.add_tile(path)
                self.window.update_sections()
                self.save_config()
                self.window.toast(_("“{}” added").format(os.path.basename(path)))
            self.last_download = (path, error)
            return GLib.SOURCE_REMOVE

        threading.Thread(target=work, daemon=True).start()

    # ---- now playing ---------------------------------------------------

    def setup_now_playing(self):
        """Listens to the announcements of music players (MPRIS); does no polling."""
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        if self.mpris_sub:
            bus.signal_unsubscribe(self.mpris_sub)
            self.mpris_sub = 0
        self.players_playing = {}
        if not self.config["now_playing"]:
            self.show_now_playing()
            return
        self.mpris_sub = bus.signal_subscribe(
            None, "org.freedesktop.DBus.Properties", "PropertiesChanged",
            "/org/mpris/MediaPlayer2", None, Gio.DBusSignalFlags.NONE,
            self.on_mpris_changed)
        try:
            names = bus.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus",
                "org.freedesktop.DBus", "ListNames", None, None,
                Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
            for name in names:
                if name.startswith(MPRIS + "."):
                    owner = bus.call_sync(
                        "org.freedesktop.DBus", "/org/freedesktop/DBus",
                        "org.freedesktop.DBus", "GetNameOwner",
                        GLib.Variant("(s)", (name,)), None,
                        Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
                    props = bus.call_sync(
                        name, "/org/mpris/MediaPlayer2",
                        "org.freedesktop.DBus.Properties", "GetAll",
                        GLib.Variant("(s)", (MPRIS + ".Player",)), None,
                        Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
                    self.update_player(owner, props)
        except GLib.Error:
            pass
        self.show_now_playing()

    def on_mpris_changed(self, _bus, sender, _path, _iface, _signal, params):
        iface, changed, _unused = params.unpack()
        if iface == MPRIS + ".Player":
            self.update_player(sender, changed)
            self.show_now_playing()

    def update_player(self, key, props):
        state = self.players_playing.setdefault(
            key, {"status": "Stopped", "text": ""})
        if "PlaybackStatus" in props:
            state["status"] = props["PlaybackStatus"]
        if "Metadata" in props:
            meta = props["Metadata"]
            artist = ", ".join(meta.get("xesam:artist") or [])
            title = meta.get("xesam:title") or ""
            state["text"] = " — ".join(x for x in (title, artist) if x)

    def show_now_playing(self):
        text = next((s["text"] for s in self.players_playing.values()
                     if s["status"] == "Playing" and s["text"]), "")
        self.now_text = "♪ " + text if text else ""
        self.engine.show_text(self.now_text)
        return GLib.SOURCE_REMOVE

    def show_now_playing_later(self):
        # The text is refreshed once the new player's command socket is ready.
        if self.now_text:
            GLib.timeout_add(1500, self.show_now_playing)

    def reset(self, *_args):
        self.playlist_stop()
        self.engine.stop_all()
        self.theme.restore(DEFAULT_FILE)
        self.config.update(static=None, live={}, colors={}, alpha=None)
        self.save_config()
        if os.path.exists(ACTIVE_FLAG):
            os.unlink(ACTIVE_FLAG)
        if self.window:
            self.window.refresh_colors()
            self.window.toast(_("Default look restored"))

    def save_default(self, *_args):
        self.theme.save_snapshot(DEFAULT_FILE)
        if self.window:
            self.window.toast(
                _("The current panel colors and wallpaper are now the default"))


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
