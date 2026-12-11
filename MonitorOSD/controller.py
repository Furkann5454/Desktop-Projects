"""Background thread that talks to the display.

- The interface never waits for a DDC call; requests are left here.
- Debounce: the last pending value for a feature wins, and at least MIN_INTERVAL passes between
  writes. While a slider is dragged a value goes out about every 150 ms, and the last one on release.
- If a write or read fails (sleep, unplugged cable -> invalid handle) the monitors are enumerated
  again and it is tried once more.
- Every monitor that answers over DDC/CI is kept; reads and writes go to the selected one (select()).
"""

import logging
import sys
import threading
import time

from display import DisplayError, parse_capabilities
from i18n import t

if sys.platform == "win32":
    import ddc
else:
    import ddc_linux as ddc

log = logging.getLogger("monitorosd")

MIN_INTERVAL = 0.15

NO_DISPLAY = t("Could not reach the monitor. Check that DDC/CI is on in the monitor's own menu and that "
               "the cable is connected directly (no adapter or dock).")
# The detailed error (Windows error code) only goes to the log; the panel shows a plain message.
WRITE_FAILED = t("Could not send the command to the monitor. Press “Retry” to try again.")
READ_FAILED = t("Could not read the settings from the monitor. Press “Retry” to try again.")


class Controller:
    def __init__(self, notify):
        """notify(state): called from the worker thread.

        state = {"connected": bool, "name": str, "values": {feature: (current, max)}, "error": str|None,
                 "monitors": [(key, label)]}
        """
        self._notify = notify
        self._display = None          # the selected monitor
        self._displays = []           # every monitor that answered, in the order found
        self._selected = None         # key of the selected monitor
        self._caps = {}               # key -> capabilities (read once per monitor; slow)
        self._rescan = False
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._pending = {}
        self._refresh = True          # read the current values at start
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="display-worker", daemon=True)

    # ---- called from the interface thread ----------------------------------
    def start(self):
        self._wake.set()
        self._thread.start()

    def set(self, feature, value):
        with self._lock:
            self._pending[feature] = value
        self._wake.set()

    def select(self, key):
        """Selects the monitor the panel and the hotkeys work on, then reads its values."""
        with self._lock:
            self._selected = key
            self._pending = {}
            self._refresh = True
        self._wake.set()

    def rescan(self):
        """Looks for monitors again (one may have been plugged in), then reads the values."""
        with self._lock:
            self._rescan = self._refresh = True
        self._wake.set()

    def refresh(self):
        with self._lock:
            self._refresh = True
        self._wake.set()

    def stop(self):
        with self._lock:
            self._stopping = True
        self._wake.set()
        self._thread.join(timeout=2)

    # ---- worker thread -------------------------------------------------------
    def _run(self):
        while True:
            self._wake.wait()
            with self._lock:
                self._wake.clear()
                if self._stopping:
                    break
                pending, self._pending = self._pending, {}
                refresh, self._refresh = self._refresh, False
                rescan, self._rescan = self._rescan, False
                selected = self._selected
            if rescan:
                self._drop()
            elif self._display is not None and _key(self._display) != selected:
                self._display = next((d for d in self._displays if _key(d) == selected), self._display)
            started = time.monotonic()
            if pending:
                self._write(pending)
            if refresh:
                self._read_all()
            if pending:
                time.sleep(max(0.0, MIN_INTERVAL - (time.monotonic() - started)))
        self._drop()

    def _connect(self):
        """Keeps every monitor that answers over DDC; selects the one selected before, else the first."""
        self._drop()
        keys = set()
        for display in self._find():
            try:
                display.probe()
            except DisplayError:
                display.close()
                continue
            key = base = _key(display)
            number = 2
            while key in keys:                  # two monitors of the same model on the same output name
                key, number = "%s#%d" % (base, number), number + 1
            keys.add(key)
            display.key = key
            if key not in self._caps:
                try:                            # which settings and options exist (if unknown, all are tried)
                    self._caps[key] = parse_capabilities(display.capabilities())
                except Exception as exc:        # garbled reply: carry on without capabilities
                    log.info("capabilities string could not be read: %s", exc)
                    self._caps[key] = None
                log.info("monitor found: %s (%s)", display.name, display.device)
            display.caps = self._caps[key]
            self._displays.append(display)
        if self._displays:
            with self._lock:
                if self._selected not in keys:
                    self._selected = _key(self._displays[0])
                selected = self._selected
            self._display = next(d for d in self._displays if _key(d) == selected)
        return self._display is not None

    @staticmethod
    def _find():
        # Other back ends would be added here.
        return ddc.find_displays()

    def _drop(self):
        for display in self._displays:
            display.close()
        self._displays = []
        self._display = None

    def _monitors(self):
        """[(key, label)] of the monitors found; two of the same model get a number."""
        labels = [d.description or d.name for d in self._displays]
        result = []
        for display, label in zip(self._displays, labels):
            if labels.count(label) > 1:
                label = "%s %d" % (label, labels[:len(result) + 1].count(label))
            result.append((_key(display), label))
        return result

    def _write(self, pending):
        error = NO_DISPLAY
        for _ in range(2):
            if self._display is None and not self._connect():
                break
            try:
                for feature, value in pending.items():
                    self._display.write(feature, value)
                return
            except DisplayError as exc:
                log.warning("write failed, scanning the monitors again: %s", exc)
                error = WRITE_FAILED
                self._drop()
        self._notify({"connected": False, "name": "", "values": {}, "error": error, "monitors": []})

    def _read_all(self):
        error = NO_DISPLAY
        for _ in range(2):
            if self._display is None and not self._connect():
                break
            try:
                self._display.probe()           # is the handle still valid (in HDR, brightness does not use DDC)
                values = {"brightness": self._display.read("brightness")}
            except DisplayError as exc:
                log.warning("read failed, scanning the monitors again: %s", exc)
                error = READ_FAILED
                self._drop()
                continue
            for feature in self._display.features:
                if feature == "brightness":
                    continue
                if self._pending:
                    # A read pass is long (~60 ms per setting); do not keep a write waiting.
                    with self._lock:
                        self._refresh = True
                    self._wake.set()
                    return
                try:
                    values[feature] = self._display.read(feature)
                except DisplayError as exc:
                    log.info("%s not supported: %s", feature, exc)
            self._notify({"connected": True, "name": self._display.name, "device": self._display.device,
                          "description": getattr(self._display, "description", ""),
                          "caps": self._display.caps, "values": values, "error": None,
                          "key": _key(self._display), "monitors": self._monitors()})
            return
        self._notify({"connected": False, "name": "", "values": {}, "error": error, "monitors": []})


def _key(display):
    """Stable name of a monitor across rescans: model + the output it is on."""
    return getattr(display, "key", None) or "%s@%s" % (display.name, display.device)
