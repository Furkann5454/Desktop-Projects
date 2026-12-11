"""The solar system scene in WebKitGTK (the engine the app uses, not a web browser).

Needs a graphical session; skipped without one. A small window shows for a few seconds."""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENE = os.path.join(ROOT, "scenes", "solar-system", "index.html")
HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))

# Collects script errors before the scene's own code runs.
CATCH_ERRORS = """
window.__errors = [];
window.addEventListener("error", e => window.__errors.push(String(e.message)));
const __error = console.error;
console.error = (...a) => { window.__errors.push(a.map(String).join(" ")); __error(...a); };
"""


@unittest.skipUnless(HAS_DISPLAY, "needs a graphical session")
class Scene(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("WebKit", "6.0")
        from gi.repository import GLib, Gtk, WebKit
        cls.GLib = GLib
        loop = GLib.MainLoop()
        cls.music_requests = []
        window = Gtk.Window(default_width=320, default_height=180, title="live-desktop-test")
        view = WebKit.WebView()
        settings = view.get_settings()
        settings.set_enable_webgl(True)
        settings.set_allow_file_access_from_file_urls(True)
        content = view.get_user_content_manager()
        content.add_script(WebKit.UserScript.new(
            CATCH_ERRORS, WebKit.UserContentInjectedFrames.TOP_FRAME,
            WebKit.UserScriptInjectionTime.START, None, None))
        content.register_script_message_handler("music", None)
        content.connect("script-message-received::music",
                        lambda _c, value: cls.music_requests.append(value.to_string()))

        def on_title(*_):
            if view.get_title() == "ready" or view.get_title().startswith("texture failed"):
                loop.quit()

        view.connect("notify::title", on_title)
        GLib.timeout_add_seconds(60, loop.quit)
        window.set_child(view)
        window.present()
        view.load_uri("file://" + SCENE)
        loop.run()
        cls.title = view.get_title()

        def evaluate(script):
            box = {}

            def done(_v, result):
                box["value"] = view.evaluate_javascript_finish(result).to_string()
                loop.quit()

            view.evaluate_javascript(script, -1, None, None, None, done)
            loop.run()
            return box["value"]

        cls.errors = json.loads(evaluate("JSON.stringify(window.__errors)"))
        cls.music_goal = float(evaluate("window.music(-10); String(musicGoal)"))
        cls.music_quiet = float(evaluate("window.music(-80); String(musicGoal)"))
        window.destroy()

    def test_loads_all_textures(self):
        self.assertEqual(self.title, "ready")

    def test_no_script_errors(self):
        self.assertEqual(self.errors, [])

    def test_asks_for_the_music_level(self):
        self.assertEqual(self.music_requests, ["start"])

    def test_music_level_moves_the_pulse(self):
        self.assertEqual(self.music_goal, 1.0)
        self.assertEqual(self.music_quiet, 0.0)


class MusicLevels(unittest.TestCase):
    """The audio level pipeline webbg.py uses: it must build and report levels (silence is fine)."""

    def test_pipeline_reports_levels(self):
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import GLib, Gst
        Gst.init(None)
        try:
            pipe = Gst.parse_launch(
                "pulsesrc device=@DEFAULT_MONITOR@ ! audioconvert ! "
                "audio/x-raw,channels=1 ! level interval=33000000 "
                "post-messages=true ! fakesink sync=false")
        except GLib.Error as exc:
            self.skipTest("no PulseAudio/PipeWire source: %s" % exc)
        levels = []
        loop = GLib.MainLoop()
        bus = pipe.get_bus()
        bus.add_signal_watch()

        def on_level(_bus, msg):
            s = msg.get_structure()
            if s and s.get_name() == "level":
                levels.append(max(s.get_value("rms")))
                loop.quit()

        bus.connect("message::element", on_level)
        if pipe.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            pipe.set_state(Gst.State.NULL)
            self.skipTest("no sound server to listen to")
        GLib.timeout_add_seconds(10, loop.quit)
        loop.run()
        pipe.set_state(Gst.State.NULL)
        bus.remove_signal_watch()
        self.assertTrue(levels, "no level message within 10 s")


if __name__ == "__main__":
    unittest.main()
