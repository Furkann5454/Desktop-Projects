"""Ekranla konuşan arka plan iş parçacığı.

- Arayüz hiçbir zaman DDC çağrısını beklemez; istekler buraya bırakılır.
- Debounce: aynı özellik için bekleyen son değer kazanır ve yazmalar arasında en az
  MIN_INTERVAL geçer. Slider sürüklenirken ~150 ms'de bir, bırakılınca son değer gönderilir.
- Yazma/okuma başarısız olursa (uyku, kablo çıkarma -> handle geçersiz) monitörler
  yeniden enumerate edilip bir kez daha denenir.
"""

import logging
import sys
import threading
import time

from display import DisplayError, parse_capabilities

if sys.platform == "win32":
    import ddc
else:
    import ddc_linux as ddc

log = logging.getLogger("monitorosd")

MIN_INTERVAL = 0.15

NO_DISPLAY = (
    "Monitöre ulaşılamadı. Monitörün kendi menüsünde DDC/CI açık mı ve kablo doğrudan "
    "(adaptör/dock olmadan) bağlı mı kontrol et."
)
# Ayrıntılı hata (Windows hata kodu) sadece günlüğe yazılır; panelde sade mesaj görünür.
WRITE_FAILED = "Monitöre komut gönderilemedi. Tekrar denemek için “Yeniden dene”ye bas."
READ_FAILED = "Monitörden ayarlar okunamadı. Tekrar denemek için “Yeniden dene”ye bas."


class Controller:
    def __init__(self, notify):
        """notify(state): iş parçacığından çağrılır.

        state = {"connected": bool, "name": str, "values": {feature: (mevcut, max)}, "error": str|None}
        """
        self._notify = notify
        self._display = None
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._pending = {}
        self._refresh = True          # açılışta mevcut değerleri oku
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="display-worker", daemon=True)

    # ---- arayüz iş parçacığından çağrılanlar -------------------------------
    def start(self):
        self._wake.set()
        self._thread.start()

    def set(self, feature, value):
        with self._lock:
            self._pending[feature] = value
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

    # ---- iş parçacığı --------------------------------------------------------
    def _run(self):
        while True:
            self._wake.wait()
            with self._lock:
                self._wake.clear()
                if self._stopping:
                    break
                pending, self._pending = self._pending, {}
                refresh, self._refresh = self._refresh, False
            started = time.monotonic()
            if pending:
                self._write(pending)
            if refresh:
                self._read_all()
            if pending:
                time.sleep(max(0.0, MIN_INTERVAL - (time.monotonic() - started)))
        self._drop()

    def _connect(self):
        """DDC'ye cevap veren ilk monitörü seçer."""
        self._drop()
        for display in self._find():
            if self._display is None:
                try:
                    display.probe()
                    try:                        # hangi ayarlar ve seçenekler var (yoksa hepsi denenir)
                        display.caps = parse_capabilities(display.capabilities())
                    except Exception as exc:    # bozuk cevap: yeteneksiz devam
                        log.info("yetenek dizesi okunamadı: %s", exc)
                        display.caps = None
                    self._display = display
                    log.info("monitör bulundu: %s (%s)", display.name, display.device)
                    continue
                except DisplayError:
                    pass
            display.close()
        return self._display is not None

    @staticmethod
    def _find():
        # İleride başka arka uçlar (ör. laptop paneli için WMI) buraya eklenir.
        return ddc.find_displays()

    def _drop(self):
        if self._display is not None:
            self._display.close()
            self._display = None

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
                log.warning("yazma başarısız, monitörler yeniden taranacak: %s", exc)
                error = WRITE_FAILED
                self._drop()
        self._notify({"connected": False, "name": "", "values": {}, "error": error})

    def _read_all(self):
        error = NO_DISPLAY
        for _ in range(2):
            if self._display is None and not self._connect():
                break
            try:
                self._display.probe()           # handle hâlâ geçerli mi (HDR'de parlaklık DDC'ye dokunmaz)
                values = {"brightness": self._display.read("brightness")}
            except DisplayError as exc:
                log.warning("okuma başarısız, monitörler yeniden taranacak: %s", exc)
                error = READ_FAILED
                self._drop()
                continue
            for feature in self._display.features:
                if feature == "brightness":
                    continue
                if self._pending:
                    # Okuma turu uzun (ayar başına ~60 ms); araya giren yazma bekletilmesin.
                    with self._lock:
                        self._refresh = True
                    self._wake.set()
                    return
                try:
                    values[feature] = self._display.read(feature)
                except DisplayError as exc:
                    log.info("%s desteklenmiyor: %s", feature, exc)
            self._notify({"connected": True, "name": self._display.name, "device": self._display.device,
                          "description": getattr(self._display, "description", ""),
                          "caps": self._display.caps, "values": values, "error": None})
            return
        self._notify({"connected": False, "name": "", "values": {}, "error": error})
