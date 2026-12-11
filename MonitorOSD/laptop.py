"""Dizüstünün kendi ekranı: parlaklık Windows'un WMI arayüzüyle (DDC/CI değil).

WMI'a PowerShell üzerinden gidilir (ek paket gerekmez). Her çağrı ~0,5 sn sürdüğü için işler arka plan
iş parçacığında yapılır; kaydırıcı sürüklenirken bekleyen son değer kazanır.
"""

import json
import logging
import subprocess
import threading

log = logging.getLogger("monitorosd")

_PS = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command"]
_READ = ("Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness -ErrorAction Stop | "
         "Select-Object -First 1 InstanceName, CurrentBrightness | ConvertTo-Json -Compress")
_WRITE = ("Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop | "
          "Select-Object -First 1 | Invoke-CimMethod -MethodName WmiSetBrightness "
          "-Arguments @{Timeout=[uint32]0; Brightness=[byte]%d} | Out-Null")


def _run(command):
    result = subprocess.run(_PS + [command], capture_output=True, text=True, timeout=10,
                            creationflags=0x08000000)                     # CREATE_NO_WINDOW
    if result.returncode != 0:
        raise OSError(result.stderr.strip() or "powershell %d" % result.returncode)
    return result.stdout.strip()


class Laptop:
    """notify(state) iş parçacığından çağrılır: {"present", "model", "brightness"}."""

    def __init__(self, notify):
        self._notify = notify
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._pending = None
        self._read = True
        self._stopping = False
        self.present = False
        self.model = None             # ör. "CMN162E" (EDID üretici + ürün kodu)
        self.brightness = None
        self._thread = threading.Thread(target=self._loop, name="laptop-worker", daemon=True)

    def start(self):
        self._wake.set()
        self._thread.start()

    def set_brightness(self, value):
        with self._lock:
            self._pending = max(0, min(100, int(value)))
        self._wake.set()

    def refresh(self):
        with self._lock:
            self._read = True
        self._wake.set()

    def stop(self):
        with self._lock:
            self._stopping = True
        self._wake.set()

    def _loop(self):
        while True:
            self._wake.wait()
            with self._lock:
                self._wake.clear()
                if self._stopping:
                    return
                pending, self._pending = self._pending, None
                read, self._read = self._read, False
            if pending is not None and self.present:
                try:
                    _run(_WRITE % pending)
                    self.brightness = pending
                except (OSError, subprocess.SubprocessError) as exc:
                    log.warning("dizüstü parlaklığı yazılamadı: %s", exc)
                    read = True
            if read:
                self._read_now()
            self._notify({"present": self.present, "model": self.model, "brightness": self.brightness})

    def _read_now(self):
        try:
            data = json.loads(_run(_READ) or "null")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            if self.present:
                log.warning("dizüstü parlaklığı okunamadı: %s", exc)
            data = None
        if not data:
            self.present, self.brightness = False, None
            return
        parts = str(data.get("InstanceName", "")).split("\\")
        self.model = parts[1] if len(parts) > 1 else None
        self.brightness = data.get("CurrentBrightness")
        if not self.present:
            log.info("dizüstü ekranı bulundu: %s (parlaklık %s)", self.model, self.brightness)
        self.present = True
