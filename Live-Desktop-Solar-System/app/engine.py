"""Animated wallpaper engine.

For each screen it opens an X11 window on the desktop layer (below the windows)
and embeds mpv in it. Video decoding is left to the graphics card; playback is
paused while a window covers the screen.
"""
import json
import os
import signal
import socket
import subprocess
import threading
import time

from Xlib import X, Xatom, Xutil, display
from Xlib.ext import randr, shape  # noqa: F401  (loads the extensions into Display)

RUNTIME_DIR = os.path.join(
    os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "live-desktop")

# Special sources: wallpapers generated live instead of from a file
VIZ_PREFIX = "viz:"   # audio visualizer (viz:bars)
WEB_PREFIX = "web:"   # web page (web:https://...)
VIZ_FILTERS = {
    "bars": "showcqt=s=960x540:fps=30:axis=0:sono_h=0:bar_h=540:count=3",
}
VIZ_SOURCE = "@DEFAULT_MONITOR@"  # the audio playing on the default output
FITS = {"crop": ("1.0", "yes"), "fit": ("0.0", "yes"), "stretch": ("0.0", "no")}
EFFECTS = {"brightness": 0, "contrast": 0, "saturation": 0,
           "blur": 0, "vignette": 0}
APP_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_HELPER = os.path.join(APP_DIR, "webbg.py")
# Scenes shipped with the app live in <repo>/scenes.
LOCAL_SCENES = (WEB_PREFIX + "file://"
                + os.path.join(os.path.dirname(APP_DIR), "scenes") + "/")

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
ANIM_EXTS = {".gif", ".mp4", ".webm", ".mkv", ".mov", ".m4v"}


def monitors(d=None):
    """Returns the connected screens as [{name, x, y, w, h, primary}]."""
    d = d or display.Display()
    result = []
    for m in d.screen().root.xrandr_get_monitors().monitors:
        result.append({
            "name": d.get_atom_name(m.name),
            "x": m.x, "y": m.y,
            "w": m.width_in_pixels, "h": m.height_in_pixels,
            "primary": bool(m.primary),
        })
    result.sort(key=lambda m: not m["primary"])
    return result


class Player:
    def __init__(self, win, proc, sock):
        self.win = win
        self.proc = proc
        self.sock = sock
        self.paused = False
        self.special = None
        self.osd = None

    def command(self, *args):
        if not self.sock:
            return False
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(0.5)
                s.connect(self.sock)
                s.sendall(json.dumps({"command": list(args)}).encode() + b"\n")
            return True
        except OSError:
            return False


class Engine:
    def __init__(self):
        os.makedirs(RUNTIME_DIR, exist_ok=True)
        self.d = display.Display()
        self.root = self.d.screen().root
        self.players = {}
        self.language = "en"
        self.covered = set()
        self.pause_when_covered = True
        self.pause_on_battery = True
        self.on_battery = False
        self.screen_locked = False
        self.speed = 1.0
        self.fit = "crop"
        self.sound = False
        self.volume = 50
        self.effects = dict(EFFECTS)
        self.manual_pause = False
        self.pause_apps = set()
        self.open_classes = {}
        self.shader = None
        self.lock = threading.Lock()
        threading.Thread(target=self._watch, daemon=True).start()

    # ---- window + mpv --------------------------------------------------

    def _create_window(self, mon):
        d, screen = self.d, self.d.screen()
        win = self.root.create_window(
            mon["x"], mon["y"], mon["w"], mon["h"], 0, screen.root_depth,
            X.InputOutput, X.CopyFromParent,
            background_pixel=screen.black_pixel, event_mask=0)
        win.set_wm_name("live-desktop-bg")  # WM_NAME is latin-1 only
        win.set_wm_class("live-desktop-bg", "LiveDesktopBg")
        win.set_wm_normal_hints(
            flags=Xutil.USPosition | Xutil.USSize,
            x=mon["x"], y=mon["y"], width=mon["w"], height=mon["h"])
        win.change_property(
            d.intern_atom("_NET_WM_WINDOW_TYPE"), Xatom.ATOM, 32,
            [d.intern_atom("_NET_WM_WINDOW_TYPE_DESKTOP")])
        # Empty input region: clicks pass through the window to the desktop.
        try:
            win.shape_rectangles(shape.SO.Set, shape.SK.Input, 0, 0, 0, [])
        except Exception:
            pass
        win.map()
        win.configure(x=mon["x"], y=mon["y"],
                      width=mon["w"], height=mon["h"])
        d.sync()
        return win

    def play(self, mon, path):
        """Makes the file (video or image) the wallpaper of the given screen."""
        name = mon["name"]
        with self.lock:
            player = self.players.get(name)
            special = path.startswith((VIZ_PREFIX, WEB_PREFIX))
            if (player and player.proc.poll() is None and not special
                    and not player.special):
                if player.command("loadfile", path, "replace"):
                    return
            self._stop(name)
            paused = self._should_pause(name, path.startswith(WEB_PREFIX))
            if path.startswith(WEB_PREFIX):
                # A separate helper process draws the web page in its own
                # desktop window.
                local = path.startswith(LOCAL_SCENES)
                url = path[len(WEB_PREFIX):]
                if local and self.language != "en":
                    # Local scenes show their text in the app's language.
                    url += ("&" if "?" in url else "?") + "lang=" + self.language
                proc = subprocess.Popen(
                    ["python3", WEB_HELPER, str(mon["x"]), str(mon["y"]),
                     str(mon["w"]), str(mon["h"]), url,
                     # Local scenes shipped with the app may follow the pointer.
                     *(["mouse"] if local else [])],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True)
                player = Player(None, proc, None)
                player.special = "web"
                self.players[name] = player
                if paused:
                    self._set_paused(player, True)
                return
            win = self._create_window(mon)
            sock = os.path.join(RUNTIME_DIR, f"mpv-{name}.sock")
            source = [path]
            if path.startswith(VIZ_PREFIX):
                # The audio playing on the system is captured and turned into
                # an image; it is not played again.
                source = [
                    f"av://pulse:{VIZ_SOURCE}", "--profile=low-latency",
                    "--cache=no", "--lavfi-complex=[aid1]"
                    + VIZ_FILTERS[path[len(VIZ_PREFIX):]] + "[vo]"]
            proc = subprocess.Popen([
                "mpv", f"--wid={win.id}", "--no-config", "--no-terminal",
                # Unused built-in scripts (stats, console, ytdl)
                "--load-scripts=no", "--ytdl=no", "--load-stats-overlay=no",
                "--load-osd-console=no", "--load-auto-profiles=no",
                "--profile=fast", "--vo=gpu",
                # VA-API first: auto-safe tries NVIDIA CUDA first and loads the
                # CUDA libraries on every start, holding memory for nothing.
                "--hwdec=vaapi,auto-safe",
                "--loop-file=inf", "--image-display-duration=inf",
                "--background=#000000", *self._look_options(bool(special)),
                "--no-osc", "--no-osd-bar", "--osd-level=0",
                "--no-input-default-bindings", "--input-vo-keyboard=no",
                "--input-cursor=no", "--cursor-autohide=no",
                "--stop-screensaver=no",
                f"--pause={'yes' if paused else 'no'}",
                *self._speed_options(),
                f"--input-ipc-server={sock}", *source,
            ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
            player = Player(win, proc, sock)
            player.paused = paused
            player.special = "viz" if special else None
            self.players[name] = player
            threading.Thread(
                target=self._ensure_mapped, args=(win.id,), daemon=True).start()

    def _ensure_mapped(self, wid):
        """Makes mpv's drawing window visible if it stayed hidden.

        mpv sometimes leaves its own child window unmapped at startup; the
        wallpaper stays black although the video is playing. During the first
        seconds the child window is checked and shown if hidden.
        """
        d = display.Display()
        try:
            parent = d.create_resource_object("window", wid)
            for _ in range(40):
                time.sleep(0.25)
                for child in parent.query_tree().children:
                    if child.get_attributes().map_state == X.IsUnmapped:
                        child.map()
                d.sync()
        except Exception:
            pass  # the window was closed in the meantime
        finally:
            d.close()

    def _set_paused(self, player, paused):
        if player.special == "web":
            # The process group drawing the web page is frozen / resumed.
            try:
                os.killpg(player.proc.pid,
                          signal.SIGSTOP if paused else signal.SIGCONT)
            except OSError:
                return False
        elif not player.command("set_property", "pause", paused):
            return False
        player.paused = paused
        return True

    def _stop(self, name):
        player = self.players.pop(name, None)
        if not player:
            return
        if player.special == "web":
            try:
                os.killpg(player.proc.pid, signal.SIGCONT)
                os.killpg(player.proc.pid, signal.SIGTERM)
            except OSError:
                pass
        else:
            player.proc.terminate()
        try:
            player.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            if player.special == "web":
                try:
                    os.killpg(player.proc.pid, signal.SIGKILL)
                except OSError:
                    pass
            player.proc.kill()
        if player.osd:
            player.osd.close()
        try:
            player.win.destroy()
            self.d.sync()
        except Exception:
            pass
        try:
            os.unlink(player.sock)
        except (OSError, TypeError):
            pass

    def stop(self, name):
        with self.lock:
            self._stop(name)

    def stop_all(self):
        with self.lock:
            for name in list(self.players):
                self._stop(name)

    def _speed_options(self):
        # Slowing down only slows the playback clock: each frame is shown
        # longer. No frame blending tied to the display refresh is used.
        return [f"--speed={self.speed}", "--video-sync=audio",
                "--interpolation=no"]

    def set_speed(self, speed):
        self.speed = speed
        with self.lock:
            for player in self.players.values():
                player.command("set_property", "video-sync", "audio")
                player.command("set_property", "interpolation", False)
                player.command("set_property", "speed", speed)

    # ---- look: fit, sound, effects -------------------------------------

    def _shader_file(self):
        """Shader running on the graphics card for blur / vignette."""
        blur, vignette = self.effects["blur"], self.effects["vignette"]
        if not blur and not vignette:
            return None
        path = os.path.join(RUNTIME_DIR, f"effect-{blur}-{vignette}.glsl")
        if not os.path.exists(path):
            parts = []
            if blur:
                step = blur / 100 * 4.0  # distance between samples (pixels)
                for axis in ("vec2(d, 0.0)", "vec2(0.0, d)"):
                    parts.append(
                        "//!HOOK MAIN\n//!BIND HOOKED\n//!DESC blur\n"
                        "vec4 hook() {\n vec4 c = vec4(0.0); float w = 0.0;\n"
                        " for (int i = -8; i <= 8; i++) {\n"
                        "  float g = exp(-float(i * i) / 24.0);\n"
                        f"  float d = float(i) * {step:.3f};\n"
                        f"  c += g * HOOKED_texOff({axis}); w += g;\n"
                        " }\n return c / w;\n}\n")
            if vignette:
                parts.append(
                    "//!HOOK OUTPUT\n//!BIND HOOKED\n//!DESC vignette\n"
                    "vec4 hook() {\n vec4 c = HOOKED_texOff(vec2(0.0));\n"
                    " float r = distance(HOOKED_pos, vec2(0.5)) * 1.41;\n"
                    f" c.rgb *= 1.0 - {vignette / 100:.3f}"
                    " * smoothstep(0.35, 1.0, r);\n return c;\n}\n")
            with open(path, "w") as f:
                f.write("".join(parts))
        return path

    def _look_options(self, special=False):
        panscan, keepaspect = FITS[self.fit]
        options = [f"--panscan={panscan}", f"--keepaspect={keepaspect}",
                   f"--brightness={self.effects['brightness']}",
                   f"--contrast={self.effects['contrast']}",
                   f"--saturation={self.effects['saturation']}"]
        if not special:
            options += [f"--volume={self.volume}",
                        "--aid=auto" if self.sound else "--aid=no"]
        shader = self._shader_file()
        if shader:
            options.append(f"--glsl-shaders={shader}")
        return options

    def apply_look(self):
        """Applies the fit, sound and effect settings to the running players."""
        panscan, keepaspect = FITS[self.fit]
        shader = self._shader_file()
        with self.lock:
            for player in self.players.values():
                if player.special == "web":
                    continue
                cmd = player.command
                cmd("set_property", "panscan", float(panscan))
                cmd("set_property", "keepaspect", keepaspect == "yes")
                for key in ("brightness", "contrast", "saturation"):
                    cmd("set_property", key, self.effects[key])
                cmd("set_property", "glsl-shaders",
                    [shader] if shader else [])
                if not player.special:
                    cmd("set_property", "volume", self.volume)
                    cmd("set_property", "aid",
                        "auto" if self.sound else "no")

    def show_text(self, text):
        """Prints text at the bottom left of the wallpaper (empty text removes it)."""
        data = ("{\\an1\\fs26\\bord2\\shad1\\1c&HFFFFFF&}"
                + text.replace("\\", "/").replace("{", "(").replace("}", ")")
                ) if text else ""
        message = json.dumps({"command": [
            "osd-overlay", 1, "ass-events" if text else "none", data]})
        with self.lock:
            for player in self.players.values():
                if player.special == "web":
                    continue
                # mpv removes the text when the connection that sent it
                # closes, so the connection is kept open while the player lives.
                try:
                    if not player.osd:
                        player.osd = socket.socket(socket.AF_UNIX)
                        player.osd.settimeout(0.5)
                        player.osd.connect(player.sock)
                        player.osd.sendall(
                            b'{"command": ["disable_event", "all"]}\n')
                    player.osd.sendall(message.encode() + b"\n")
                except OSError:
                    player.osd = None

    def set_manual_pause(self, paused):
        self.manual_pause = paused
        self._sync_pause()

    def set_pause_apps(self, classes):
        self.pause_apps = set(classes)
        self._sync_pause()

    def stop_missing(self, names):
        """Closes the players of screens that are no longer connected."""
        with self.lock:
            for name in list(self.players):
                if name not in names:
                    self._stop(name)

    def restart(self, mon, path):
        """Reopens the window at the new position when the screen layout changes."""
        with self.lock:
            self._stop(mon["name"])
        self.play(mon, path)

    def _should_pause(self, name, web=False):
        # The screen lock only stops web scenes; video and image wallpapers
        # behave as before.
        return (self.manual_pause
                or (web and self.screen_locked)
                or (self.pause_when_covered and name in self.covered)
                or (self.pause_on_battery and self.on_battery)
                or bool(self.pause_apps & set(self.open_classes)))

    def set_pause_when_covered(self, enabled):
        self.pause_when_covered = enabled
        self._sync_pause()

    def set_pause_on_battery(self, enabled):
        self.pause_on_battery = enabled
        self._sync_pause()

    def set_on_battery(self, on_battery):
        self.on_battery = on_battery
        self._sync_pause()

    def set_screen_locked(self, locked):
        """Web scenes stop while the screen is locked (or the screensaver is on)."""
        self.screen_locked = locked
        self._sync_pause()

    def _sync_pause(self):
        with self.lock:
            for name, player in self.players.items():
                want = self._should_pause(name, player.special == "web")
                if player.paused != want:
                    self._set_paused(player, want)

    # ---- watching windows that cover a screen --------------------------

    def _watch(self):
        """Event-driven watcher: does no work until the window state changes."""
        d = display.Display()
        root = d.screen().root
        atom = d.intern_atom
        root.change_attributes(event_mask=X.PropertyChangeMask)
        interesting = {atom(n) for n in (
            "_NET_ACTIVE_WINDOW", "_NET_CLIENT_LIST", "_NET_CURRENT_DESKTOP",
            "_NET_WM_STATE", "_NET_WM_DESKTOP")}
        fullscreen = atom("_NET_WM_STATE_FULLSCREEN")
        max_v = atom("_NET_WM_STATE_MAXIMIZED_VERT")
        max_h = atom("_NET_WM_STATE_MAXIMIZED_HORZ")
        hidden = atom("_NET_WM_STATE_HIDDEN")
        watched = set()

        def prop(win, name):
            try:
                p = win.get_full_property(atom(name), X.AnyPropertyType)
                return list(p.value) if p else []
            except Exception:
                return []

        def scan():
            mons = monitors(d)
            current = (prop(root, "_NET_CURRENT_DESKTOP") or [0])[0]
            covered = set()
            classes = {}
            for wid in prop(root, "_NET_CLIENT_LIST"):
                win = d.create_resource_object("window", wid)
                try:
                    cls = win.get_wm_class()
                    if cls and not cls[1].startswith("LiveDesktop"):
                        classes[cls[1]] = True
                except Exception:
                    pass
                if wid not in watched:
                    try:
                        win.change_attributes(
                            event_mask=X.PropertyChangeMask)
                        watched.add(wid)
                    except Exception:
                        continue
                state = prop(win, "_NET_WM_STATE")
                if hidden in state:
                    continue
                if not (fullscreen in state
                        or (max_v in state and max_h in state)):
                    continue
                desk = (prop(win, "_NET_WM_DESKTOP") or [current])[0]
                if desk not in (current, 0xFFFFFFFF):
                    continue
                try:
                    geo = win.get_geometry()
                    pos = win.translate_coords(root, 0, 0)
                except Exception:
                    continue
                cx = -pos.x + geo.width // 2
                cy = -pos.y + geo.height // 2
                for m in mons:
                    if (m["x"] <= cx < m["x"] + m["w"]
                            and m["y"] <= cy < m["y"] + m["h"]):
                        covered.add(m["name"])
            self.covered = covered
            self.open_classes = classes
            self._sync_pause()

        scan()
        while True:
            ev = d.next_event()
            if ev.type == X.PropertyNotify and ev.atom in interesting:
                while d.pending_events():
                    d.next_event()
                scan()
