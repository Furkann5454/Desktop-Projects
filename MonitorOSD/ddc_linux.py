"""DDC/CI arka ucu, Linux: /dev/i2c-N üzerinden doğrudan (saf Python, ek paket yok).

Windows'ta dxva2.dll'in yaptığını burada protokol düzeyinde yapıyoruz (VESA DDC/CI 1.1):
  okuma isteği  -> 0x37: 51 82 01 <kod> <sağlama>
  cevap         <- 0x37: 6E 88 02 <sonuç> <kod> <tür> <maxH> <maxL> <değerH> <değerL> <sağlama>
  yazma         -> 0x37: 51 84 03 <kod> <değerH> <değerL> <sağlama>
Gerekenler: i2c-dev çekirdek modülü ve /dev/i2c-* için kullanıcı izni (linux/install.sh kurar).

Monitör adı Windows'takiyle aynı biçimde EDID'den üretilir (üretici + ürün kodu, ör. "GBT2748"); böylece
models.py ve ogrenilen.json iki sistemde aynı çalışır.
"""

import contextlib
import fcntl
import glob
import os
import time

import controls
import hdr_linux as hdr
import mutter
from display import Display, DisplayError

I2C_SLAVE = 0x0703
I2C_SLAVE_FORCE = 0x0706
DDC_ADDR = 0x37
EDID_ADDR = 0x50
EDID_HEADER = b"\x00\xff\xff\xff\xff\xff\xff\x00"

RETRIES = 4
REPLY_DELAY = 0.045      # istekten sonra cevabı okumadan önce (standart: en az 40 ms)
GAP = 0.05               # iki komut arası (standart: en az 50 ms)
SETTLE = 0.05            # yazmadan sonra monitörün toparlanması için bekleme (Windows'taki gibi)

# İç ekran bağlayıcıları DDC/CI konuşmaz; dizüstü parlaklığı laptop_linux.py'de.
_INTERNAL = ("eDP", "LVDS", "DSI")


def edid_info(edid):
    """EDID -> (üretici, ürün kodu "2748", model adı ya da None) veya geçersizse None."""
    if len(edid) < 128 or edid[:8] != EDID_HEADER:
        return None
    raw = edid[8] << 8 | edid[9]
    vendor = "".join(chr(((raw >> shift) & 0x1F) + 64) for shift in (10, 5, 0))
    code = "%04X" % (edid[10] | edid[11] << 8)
    name = None
    for start in range(54, 126, 18):
        block = edid[start:start + 18]
        if block[0] == 0 and block[1] == 0 and block[3] == 0xFC:
            name = block[5:18].split(b"\n")[0].decode("ascii", "replace").strip() or None
    return vendor, code, name


def _checksum(first, data):
    value = first
    for byte in data:
        value ^= byte
    return value


def _read_file(path, mode="rb"):
    try:
        with open(path, mode) as fh:
            return fh.read()
    except OSError:
        return None


def _bus_number(path):
    name = os.path.basename(os.path.realpath(path))
    return int(name[4:]) if name.startswith("i2c-") and name[4:].isdigit() else None


def _read_edid(bus):
    try:
        fd = os.open("/dev/i2c-%d" % bus, os.O_RDWR)
    except OSError:
        return None
    try:
        try:
            fcntl.ioctl(fd, I2C_SLAVE, EDID_ADDR)
        except OSError:
            fcntl.ioctl(fd, I2C_SLAVE_FORCE, EDID_ADDR)     # adresi çekirdeğin EEPROM sürücüsü tutuyorsa
        for attempt in range(2):                            # bozuk veri gelirse bir kez daha
            fcntl.flock(fd, fcntl.LOCK_EX)                  # DdcDisplay._exclusive ile aynı kilit
            try:
                os.write(fd, b"\x00")
                data = os.read(fd, 128)
                if data[:8] == EDID_HEADER:
                    return data
            except OSError:
                return None                                 # hatta cihaz yok (cevap vermiyor)
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
            time.sleep(GAP)
        return None
    except OSError:
        return None
    finally:
        os.close(fd)


def _drm_connectors():
    """[(bus ya da None, EDID, DRM bağlayıcı adı ör. 'HDMI-A-1')] — bağlı harici ekranlar."""
    found = []
    for path in sorted(glob.glob("/sys/class/drm/card*-*")):
        connector = os.path.basename(path).split("-", 1)[1]
        if connector.startswith(_INTERNAL):
            continue
        if (_read_file(os.path.join(path, "status"), "r") or "").strip() != "connected":
            continue
        edid = _read_file(os.path.join(path, "edid")) or b""
        bus = None
        if os.path.exists(os.path.join(path, "ddc")):                 # i915, nouveau, radeon
            bus = _bus_number(os.path.join(path, "ddc"))
        if bus is None:                                               # amdgpu: i2c-N alt klasörü
            for sub in glob.glob(os.path.join(path, "i2c-*")):
                bus = _bus_number(sub)
                break
        found.append((bus, edid, connector))
    return found


def _mutter_connector(info, drm_name):
    """EDID'deki monitörün Mutter'daki bağlayıcı adı (sysinfo/hdr bu adı kullanır)."""
    current = mutter.state()
    if current is not None and info:
        vendor, code, name = info
        for monitor in current.externals():
            if monitor.vendor == vendor and monitor.product in (name, "0x%s" % code.lower(), code):
                return monitor.connector
        externals = current.externals()
        if len(externals) == 1:
            return externals[0].connector
    if drm_name:
        return drm_name.replace("HDMI-A-", "HDMI-").replace("DVI-D-", "DVI-")
    return None


class DdcDisplay(Display):
    @property
    def features(self):
        # controls.CODES, öğrenilen ayarlar yeniden yüklenince değişir; her seferinde güncelini al.
        return tuple(controls.CODES) + ("hdr",)      # "hdr": salt okunur, 1 = GNOME'da HDR açık

    def __init__(self, bus, edid, device):
        self.bus = bus
        self._fd = os.open("/dev/i2c-%d" % bus, os.O_RDWR)
        self._last = 0.0
        info = edid_info(edid) if edid else None
        vendor, code, model = info or ("", "", None)
        self.name = vendor + code if info else "i2c-%d" % bus
        self.description = model or self.name
        self.device = device                                # Mutter bağlayıcı adı (ör. "DP-1")
        self.hardware_id = "MONITOR\\%s\\i2c-%d" % (self.name, bus)
        self._handle = self                                 # ogren.py için (Windows'ta ham tutamaç)

    def _wait(self, seconds):
        remaining = self._last + seconds - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)

    @contextlib.contextmanager
    def _exclusive(self):
        """Bir DDC işlemi (istek + cevap) boyunca hattı başka süreçlere kapatır: panel açıkken
        ogren.py ya da kurulumdaki monitör testi aynı hatta konuşursa cevaplar karışır.
        Kilit, standart 50 ms'lik ara dolmadan bırakılmaz; sıradaki süreç hemen yazabilir."""
        fcntl.flock(self._fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            self._wait(GAP)
            fcntl.flock(self._fd, fcntl.LOCK_UN)

    def _send(self, payload):
        self._wait(GAP)
        fcntl.ioctl(self._fd, I2C_SLAVE, DDC_ADDR)
        packet = bytes(payload) + bytes([_checksum(0x6E, payload)])
        try:
            os.write(self._fd, packet)
        finally:
            self._last = time.monotonic()

    def read_code(self, code):
        """Ham VCP okuması: (mevcut, maksimum). Desteklenmiyorsa ya da cevap yoksa DisplayError."""
        if self._fd is None:
            raise DisplayError("kapalı")
        error = "cevap yok"
        for _ in range(RETRIES):
            try:
                with self._exclusive():
                    self._send([0x51, 0x82, 0x01, code])
                    time.sleep(REPLY_DELAY)
                    reply = os.read(self._fd, 11)
                    self._last = time.monotonic()
            except OSError as exc:
                error = "i2c: %s" % exc
                continue
            if len(reply) < 11 or reply[1] == 0x80:              # boş cevap: monitör meşgul
                error = "boş cevap"
                continue
            if reply[0] != 0x6E or reply[1] != 0x88 or reply[2] != 0x02 or reply[4] != code:
                error = "beklenmeyen cevap %s" % reply.hex()
                continue
            if _checksum(0x50, reply[:10]) != reply[10]:
                error = "sağlama hatası"
                continue
            if reply[3] != 0:
                raise DisplayError("VCP %02X desteklenmiyor" % code)
            return reply[8] << 8 | reply[9], reply[6] << 8 | reply[7]
        raise DisplayError("VCP %02X okunamadı: %s" % (code, error))

    def probe(self):
        self.read("brightness")

    def capabilities(self):
        """MCCS yetenek dizesi (VCP F3 isteği, parça parça okunur) ya da None."""
        if self._fd is None:
            return None
        text, offset = b"", 0
        while offset < 4096:
            for _ in range(RETRIES):
                try:
                    with self._exclusive():
                        self._send([0x51, 0x83, 0xF3, offset >> 8, offset & 0xFF])
                        time.sleep(REPLY_DELAY)
                        reply = os.read(self._fd, 38)
                        self._last = time.monotonic()
                except OSError:
                    continue
                size = reply[1] & 0x7F                   # cevap: 6E 80|n E3 ofsH ofsL veri... sağlama
                if (reply[0] == 0x6E and reply[2] == 0xE3 and 3 <= size <= 35
                        and (reply[3] << 8 | reply[4]) == offset
                        and _checksum(0x50, reply[:size + 2]) == reply[size + 2]):
                    break
            else:
                return None
            chunk = reply[5:size + 2]
            if not chunk:
                break
            text += chunk
            offset += len(chunk)
        return text.rstrip(b"\x00").decode("ascii", "replace") or None

    def read(self, feature):
        if feature == "hdr":
            target = hdr.find(self.device)
            return (1 if target and hdr.is_on(target) else 0), 1
        code = controls.CODES.get(feature)
        if code is None:                      # ayarlar yeniden yüklenirken listeden çıkmış
            raise DisplayError("bilinmeyen ayar: %s" % feature)
        current, top = self.read_code(code)
        if feature in controls.LOW_BYTE:
            return current & 0xFF, 0
        return current, top

    def write(self, feature, value):
        code = controls.CODES.get(feature)
        if code is None:
            raise DisplayError("bilinmeyen ayar: %s" % feature)
        if self._fd is None:
            raise DisplayError("kapalı")
        value = int(value) & 0xFFFF
        error = None
        for _ in range(RETRIES):
            try:
                with self._exclusive():
                    self._send([0x51, 0x84, 0x03, code, value >> 8, value & 0xFF])
                    time.sleep(SETTLE)
                return
            except OSError as exc:
                error = exc
                time.sleep(GAP)
        raise DisplayError("%s yazılamadı: %s" % (feature, error))

    def close(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


def find_displays():
    """Bağlı harici monitörler için DdcDisplay listesi (DDC'ye cevap verip vermediğine bakmadan).

    Önce DRM bağlayıcılarının bildirdiği i2c hatları; NVIDIA'nın kapalı sürücüsü gibi bunu
    bildirmeyenlerde izin verilen bütün i2c hatlarında EDID aranır. Kullanılmayanlar close() ile kapatılmalı.
    """
    candidates, seen = [], set()
    connectors = _drm_connectors()
    for bus, edid, connector in connectors:
        if bus is not None and bus not in seen:
            seen.add(bus)
            candidates.append((bus, edid, connector))
    unmatched = [(edid, connector) for bus, edid, connector in connectors if bus is None]
    internal = {(_read_file(p) or b"")[:128] for p in glob.glob("/sys/class/drm/card*-*/edid")
                if os.path.basename(os.path.dirname(p)).split("-", 1)[1].startswith(_INTERNAL)}
    if unmatched or not candidates:
        for path in sorted(glob.glob("/dev/i2c-*"), key=lambda p: int(p.rsplit("-", 1)[1])):
            bus = int(path.rsplit("-", 1)[1])
            name = (_read_file("/sys/bus/i2c/devices/i2c-%d/name" % bus, "r") or "").lower()
            if bus in seen or "smbus" in name or not os.access(path, os.R_OK | os.W_OK):
                continue
            edid = _read_edid(bus)
            if not edid or (edid_info(edid) or ("",))[0] == "":
                continue
            if edid[:128] in internal:
                continue                      # dizüstünün kendi paneli
            connector = next((c for e, c in unmatched if e[:128] == edid[:128]), None)
            seen.add(bus)
            candidates.append((bus, edid, connector))
    displays = []
    for bus, edid, connector in candidates:
        try:
            displays.append(DdcDisplay(bus, edid, _mutter_connector(edid_info(edid) if edid else None, connector)))
        except OSError:
            continue                          # izin yok / hat kayboldu
    return displays
