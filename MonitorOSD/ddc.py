"""DDC/CI arka ucu: saf ctypes ile user32.dll + dxva2.dll. Dış bağımlılık yok."""

import ctypes
import time
from ctypes import wintypes

import controls
import hdr
from display import Display, DisplayError

RETRIES = 3          # DDC ilk denemede boş dönebiliyor
RETRY_DELAY = 0.05   # saniye
SETTLE = 0.05        # yazmadan sonra monitörün toparlanması için bekleme

user32 = ctypes.WinDLL("user32", use_last_error=True)
dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)


class PHYSICAL_MONITOR(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("hPhysicalMonitor", wintypes.HANDLE),
        ("szPhysicalMonitorDescription", wintypes.WCHAR * 128),
    ]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("DeviceName", wintypes.WCHAR * 32),
        ("DeviceString", wintypes.WCHAR * 128),
        ("StateFlags", wintypes.DWORD),
        ("DeviceID", wintypes.WCHAR * 128),
        ("DeviceKey", wintypes.WCHAR * 128),
    ]


MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
)

user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.c_void_p, MONITORENUMPROC, wintypes.LPARAM]
user32.EnumDisplayMonitors.restype = wintypes.BOOL
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.EnumDisplayDevicesW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(DISPLAY_DEVICEW), wintypes.DWORD
]
user32.EnumDisplayDevicesW.restype = wintypes.BOOL

dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, ctypes.POINTER(wintypes.DWORD)]
dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [
    wintypes.HMONITOR, wintypes.DWORD, ctypes.POINTER(PHYSICAL_MONITOR)
]
dxva2.GetPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
dxva2.DestroyPhysicalMonitor.argtypes = [wintypes.HANDLE]
dxva2.DestroyPhysicalMonitor.restype = wintypes.BOOL
dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes = [
    wintypes.HANDLE, wintypes.BYTE,
    ctypes.POINTER(ctypes.c_int), ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
]
dxva2.GetVCPFeatureAndVCPFeatureReply.restype = wintypes.BOOL
dxva2.SetVCPFeature.argtypes = [wintypes.HANDLE, wintypes.BYTE, wintypes.DWORD]
dxva2.SetVCPFeature.restype = wintypes.BOOL
dxva2.GetCapabilitiesStringLength.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
dxva2.GetCapabilitiesStringLength.restype = wintypes.BOOL
dxva2.CapabilitiesRequestAndCapabilitiesReply.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD]
dxva2.CapabilitiesRequestAndCapabilitiesReply.restype = wintypes.BOOL


def _last_error():
    code = ctypes.get_last_error()
    text = ctypes.FormatError(code).strip() if code else "bilinmeyen hata"
    return "0x%08X %s" % (code & 0xFFFFFFFF, text)


class DdcDisplay(Display):
    @property
    def features(self):
        # controls.CODES, öğrenilen ayarlar yeniden yüklenince değişir; her seferinde güncelini al.
        return tuple(controls.CODES) + ("hdr",)      # "hdr": salt okunur, 1 = Windows'ta HDR açık

    def __init__(self, handle, description, device, hardware_id):
        self._handle = handle
        self.description = description
        self.device = device              # \\.\DISPLAYn
        self.hardware_id = hardware_id    # MONITOR\GBT2748\{...}\0002
        parts = hardware_id.split("\\")
        self.name = parts[1] if len(parts) > 1 else (description or device)

    def probe(self):
        self._read_vcp("brightness")

    def capabilities(self):
        """MCCS yetenek dizesi ya da None (monitör vermiyorsa)."""
        for _ in range(RETRIES):
            size = wintypes.DWORD()
            if dxva2.GetCapabilitiesStringLength(self._handle, ctypes.byref(size)) and size.value:
                buffer = ctypes.create_string_buffer(size.value)
                if dxva2.CapabilitiesRequestAndCapabilitiesReply(self._handle, buffer, size.value):
                    return buffer.value.decode("ascii", "replace") or None
            time.sleep(RETRY_DELAY)
        return None

    def read(self, feature):
        if feature == "hdr":
            # Salt okunur bilgi. G27Q20 HDR açıkken parlaklık komutunu kabul edip geri bildiriyor ama
            # ekrana uygulamıyor (2026-11-17 testinde gözle doğrulandı); arayüz bunu göstermek için kullanır.
            target = hdr.find(self.device)
            return (1 if target and hdr.is_on(target) else 0), 1
        return self._read_vcp(feature)

    def _read_vcp(self, feature):
        code = controls.CODES.get(feature)
        if code is None:                      # ayarlar yeniden yüklenirken listeden çıkmış
            raise DisplayError("bilinmeyen ayar: %s" % feature)
        vtype, cur, top = ctypes.c_int(), wintypes.DWORD(), wintypes.DWORD()
        for _ in range(RETRIES):
            if dxva2.GetVCPFeatureAndVCPFeatureReply(
                self._handle, code, ctypes.byref(vtype), ctypes.byref(cur), ctypes.byref(top)
            ):
                if feature in controls.LOW_BYTE:
                    # Seçenek kodu düşük baytta; bazı monitörler üst bayta başka bilgi koyuyor.
                    return cur.value & 0xFF, 0
                return cur.value, top.value
            error = _last_error()
            time.sleep(RETRY_DELAY)
        raise DisplayError("%s okunamadı: %s" % (feature, error))

    def write(self, feature, value):
        code = controls.CODES.get(feature)
        if code is None:                      # ayarlar yeniden yüklenirken listeden çıkmış
            raise DisplayError("bilinmeyen ayar: %s" % feature)
        for _ in range(RETRIES):
            if dxva2.SetVCPFeature(self._handle, code, int(value)):
                time.sleep(SETTLE)
                return
            error = _last_error()
            time.sleep(RETRY_DELAY)
        raise DisplayError("%s yazılamadı: %s" % (feature, error))

    def close(self):
        if self._handle is not None:
            dxva2.DestroyPhysicalMonitor(self._handle)
            self._handle = None


def find_displays():
    """Bağlı tüm fiziksel monitörler için DdcDisplay listesi (DDC'ye cevap verip vermediğine bakmadan).

    Dönen her nesne kullanılmayacaksa close() ile kapatılmalı.
    """
    hmonitors = []

    def callback(hmon, hdc, rect, lparam):
        hmonitors.append(hmon)
        return True

    if not user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(callback), 0):
        return []

    displays = []
    for hmon in hmonitors:
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            continue
        count = wintypes.DWORD()
        if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(hmon, ctypes.byref(count)) or not count.value:
            continue
        array = (PHYSICAL_MONITOR * count.value)()
        if not dxva2.GetPhysicalMonitorsFromHMONITOR(hmon, count.value, array):
            continue
        for index, pm in enumerate(array):
            dd = DISPLAY_DEVICEW()
            dd.cb = ctypes.sizeof(DISPLAY_DEVICEW)
            hardware_id = ""
            if user32.EnumDisplayDevicesW(info.szDevice, index, ctypes.byref(dd), 0):
                hardware_id = dd.DeviceID
            displays.append(
                DdcDisplay(pm.hPhysicalMonitor, pm.szPhysicalMonitorDescription, info.szDevice, hardware_id)
            )
    return displays
