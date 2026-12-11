"""The controller with several (simulated) monitors: each is found, selected and written to on its own."""
import threading
import unittest

import controller
import controls
from display import Display, DisplayError


class FakeMonitor(Display):
    """Keeps its values in memory; records writes."""

    def __init__(self, name, description, device, brightness, answers=True):
        self.name, self.description, self.device = name, description, device
        self.values = {"brightness": brightness, "contrast": 50}
        self.answers = answers
        self.writes = []

    @property
    def features(self):
        return tuple(controls.CODES)

    def probe(self):
        if not self.answers:
            raise DisplayError("DDC/CI is off")

    def capabilities(self):
        return "vcp(10 12)"

    def read(self, feature):
        if feature not in self.values:
            raise DisplayError("no " + feature)
        return self.values[feature], 100

    def write(self, feature, value):
        self.writes.append((feature, value))
        self.values[feature] = value


class Controller(unittest.TestCase):
    def setUp(self):
        self.monitors = [FakeMonitor("DEL4321", "DELL U2723QE", "DP-1", 70),
                         FakeMonitor("GSM5B7F", "LG 27GL850", "DP-2", 40),
                         FakeMonitor("GSM5B7F", "LG 27GL850", "HDMI-1", 20),
                         FakeMonitor("SAM0001", "Old TV", "HDMI-2", 10, answers=False)]
        self.states, self.event = [], threading.Event()

        def notify(state):
            self.states.append(state)
            self.event.set()

        self.controller = controller.Controller(notify)
        self.controller._find = lambda: list(self.monitors)
        self.controller.start()

    def tearDown(self):
        self.controller.stop()

    def state(self):
        self.assertTrue(self.event.wait(5), "no answer from the controller")
        self.event.clear()
        return self.states[-1]

    def test_finds_every_monitor_that_answers(self):
        state = self.state()
        self.assertEqual([label for _key, label in state["monitors"]],
                         ["DELL U2723QE", "LG 27GL850 1", "LG 27GL850 2"])
        self.assertEqual(state["name"], "DEL4321")

    def test_select_reads_that_monitor(self):
        monitors = self.state()["monitors"]
        for (key, _label), expected in zip(monitors, (70, 40, 20)):
            self.controller.select(key)
            state = self.state()
            self.assertEqual((state["key"], state["values"]["brightness"][0]), (key, expected))

    def test_write_goes_to_the_selected_monitor_only(self):
        monitors = self.state()["monitors"]
        self.controller.select(monitors[2][0])
        self.state()
        self.controller.set("brightness", 55)
        self.controller.refresh()
        self.state()
        self.assertEqual([m.writes for m in self.monitors], [[], [], [("brightness", 55)], []])

    def test_selection_survives_a_rescan(self):
        monitors = self.state()["monitors"]
        self.controller.select(monitors[1][0])
        self.state()
        self.controller.rescan()
        self.assertEqual(self.state()["key"], monitors[1][0])

    def test_no_monitor(self):
        self.monitors = [FakeMonitor("SAM0001", "Old TV", "HDMI-2", 10, answers=False)]
        self.controller.rescan()
        state = self.state()
        while state["connected"]:
            state = self.state()
        self.assertEqual(state["monitors"], [])
        self.assertTrue(state["error"])


if __name__ == "__main__":
    unittest.main()
