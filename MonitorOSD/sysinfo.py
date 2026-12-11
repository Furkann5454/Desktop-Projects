"""Windows'tan salt okunur bilgiler (saf ctypes):
- current_mode(device): ekranın etkin çözünürlüğü ve yenileme hızı
- default_audio_output(): Windows'un varsayılan ses çıkışının adı (monitörden ses çıkıyor mu?)
"""

import ctypes
from ctypes import wintypes

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_ole32 = ctypes.WinDLL("ole32")


class _DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPositionX", wintypes.LONG),          # ekranlar için birleşimin bu kolu kullanılır
        ("dmPositionY", wintypes.LONG),
        ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", wintypes.WCHAR * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
        ("dmICMMethod", wintypes.DWORD),
        ("dmICMIntent", wintypes.DWORD),
        ("dmMediaType", wintypes.DWORD),
        ("dmDitherType", wintypes.DWORD),
        ("dmReserved1", wintypes.DWORD),
        ("dmReserved2", wintypes.DWORD),
        ("dmPanningWidth", wintypes.DWORD),
        ("dmPanningHeight", wintypes.DWORD),
    ]


_user32.EnumDisplaySettingsW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_DEVMODEW)]
_user32.EnumDisplaySettingsW.restype = wintypes.BOOL
ENUM_CURRENT_SETTINGS = 0xFFFFFFFF


def _devmode(device, index=ENUM_CURRENT_SETTINGS):
    mode = _DEVMODEW()
    mode.dmSize = ctypes.sizeof(_DEVMODEW)
    if not device or not _user32.EnumDisplaySettingsW(device, index, ctypes.byref(mode)):
        return None
    return mode


def current_mode(device):
    """\\\\.\\DISPLAYn -> (genişlik, yükseklik, hz) ya da None."""
    mode = _devmode(device)
    return (mode.dmPelsWidth, mode.dmPelsHeight, mode.dmDisplayFrequency) if mode else None


def refresh_rates(device):
    """Etkin çözünürlükte sürücünün desteklediği yenileme hızları (küçükten büyüğe)."""
    now = _devmode(device)
    if not now:
        return []
    rates, index = set(), 0
    while True:
        mode = _devmode(device, index)
        if mode is None:
            break
        if (mode.dmPelsWidth, mode.dmPelsHeight) == (now.dmPelsWidth, now.dmPelsHeight) \
                and mode.dmDisplayFrequency > 1 and mode.dmBitsPerPel == now.dmBitsPerPel:
            rates.add(mode.dmDisplayFrequency)
        index += 1
    return sorted(rates)


_user32.ChangeDisplaySettingsExW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_DEVMODEW), wintypes.HWND,
                                             wintypes.DWORD, ctypes.c_void_p]
_user32.ChangeDisplaySettingsExW.restype = wintypes.LONG
DM_DISPLAYFREQUENCY = 0x00400000
CDS_UPDATEREGISTRY, CDS_TEST = 0x1, 0x2


def set_refresh(device, hz):
    """Yenileme hızını değiştirir (önce sürücüye sorulur). Başarılıysa True."""
    mode = _devmode(device)
    if mode is None:
        return False
    mode.dmDisplayFrequency = int(hz)
    mode.dmFields = DM_DISPLAYFREQUENCY
    if _user32.ChangeDisplaySettingsExW(device, ctypes.byref(mode), None, CDS_TEST, None) != 0:
        return False
    return _user32.ChangeDisplaySettingsExW(device, ctypes.byref(mode), None, CDS_UPDATEREGISTRY, None) == 0


def resolutions(device):
    """Sürücünün desteklediği çözünürlükler, büyükten küçüğe: [(genişlik, yükseklik)] (yatay yönde)."""
    now = _devmode(device)
    if not now:
        return []
    found, index = set(), 0
    while True:
        mode = _devmode(device, index)
        if mode is None:
            break
        index += 1
        w, h = mode.dmPelsWidth, mode.dmPelsHeight
        if mode.dmBitsPerPel == now.dmBitsPerPel and max(w, h) >= 1280:
            found.add((max(w, h), min(w, h)))
    return sorted(found, key=lambda r: r[0] * r[1], reverse=True)


DM_PELSWIDTH, DM_PELSHEIGHT, DM_DISPLAYORIENTATION = 0x00080000, 0x00100000, 0x00000080


def _apply(device, mode):
    if _user32.ChangeDisplaySettingsExW(device, ctypes.byref(mode), None, CDS_TEST, None) != 0:
        return False
    return _user32.ChangeDisplaySettingsExW(device, ctypes.byref(mode), None, CDS_UPDATEREGISTRY, None) == 0


def orientation(device):
    """0 yatay, 1 dikey, 2 yatay (ters), 3 dikey (ters) ya da None."""
    mode = _devmode(device)
    return mode.dmDisplayOrientation if mode else None


def set_mode(device, width=None, height=None, hz=None, orient=None):
    """Çözünürlük / yenileme hızı / yön değiştirir; verilmeyenler korunur. Dikey yönde genişlik ve
    yükseklik Windows'ta yer değiştirir, bu yüzden çözünürlük hep yatay yönde verilir."""
    mode = _devmode(device)
    if mode is None:
        return False
    orient = mode.dmDisplayOrientation if orient is None else int(orient)
    if width is None:
        width, height = max(mode.dmPelsWidth, mode.dmPelsHeight), min(mode.dmPelsWidth, mode.dmPelsHeight)
    if orient in (1, 3):
        width, height = height, width
    mode.dmPelsWidth, mode.dmPelsHeight, mode.dmDisplayOrientation = width, height, orient
    mode.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYORIENTATION
    if hz:
        mode.dmDisplayFrequency = int(hz)
        mode.dmFields |= DM_DISPLAYFREQUENCY
    return _apply(device, mode)


# ---- masaüstüne bağlı ekranlar ve ekran düzeni ----------------------------------------
class _DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32), ("DeviceString", wintypes.WCHAR * 128),
                ("StateFlags", wintypes.DWORD), ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]


_user32.EnumDisplayDevicesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_DISPLAY_DEVICEW),
                                        wintypes.DWORD]
_user32.EnumDisplayDevicesW.restype = wintypes.BOOL
_user32.SetDisplayConfig.argtypes = [wintypes.UINT, ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
_user32.SetDisplayConfig.restype = wintypes.LONG


def attached():
    """Masaüstüne bağlı ekranlar: [(\\\\.\\DISPLAYn, monitör kimliği ör. MONITOR\\CMN162E\\...)]."""
    found, index = [], 0
    while True:
        adapter = _DISPLAY_DEVICEW()
        adapter.cb = ctypes.sizeof(adapter)
        if not _user32.EnumDisplayDevicesW(None, index, ctypes.byref(adapter), 0):
            return found
        index += 1
        if not adapter.StateFlags & 0x1:                 # DISPLAY_DEVICE_ATTACHED_TO_DESKTOP
            continue
        monitor = _DISPLAY_DEVICEW()
        monitor.cb = ctypes.sizeof(monitor)
        ok = _user32.EnumDisplayDevicesW(adapter.DeviceName, 0, ctypes.byref(monitor), 0)
        found.append((adapter.DeviceName, monitor.DeviceID if ok else ""))


def device_of(model):
    """Monitör modeli (ör. 'CMN162E') masaüstündeyse \\\\.\\DISPLAYn, değilse None."""
    return next((device for device, ident in attached() if model and model.lower() in ident.lower()), None)


def projection(internal_model):
    """Ekran düzeni: 'external' (sadece harici) | 'extend' | 'clone' | 'internal' (sadece dizüstü)."""
    screens = attached()
    internal = [d for d, ident in screens if internal_model and internal_model.lower() in ident.lower()]
    external = [d for d, ident in screens if d not in internal]
    if not internal:
        return "external"
    if not external:
        return "internal"
    origin = {(m.dmPositionX, m.dmPositionY) for m in map(_devmode, internal + external) if m}
    return "clone" if len(origin) == 1 else "extend"


def native_mode(model):
    """Panelin kendi (doğal) çözünürlüğü ve yenileme hızı, EDID'den: ekran kapalıyken de okunur."""
    import winreg
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum\DISPLAY\%s" % model)
    except OSError:
        return None
    index = 0
    while True:
        try:
            instance = winreg.EnumKey(root, index)
        except OSError:
            return None
        index += 1
        try:
            with winreg.OpenKey(root, instance + r"\Device Parameters") as key:
                edid = bytes(winreg.QueryValueEx(key, "EDID")[0])
        except OSError:
            continue
        d = edid[54:72]                                   # ilk ayrıntılı zamanlama = tercih edilen mod
        clock = (d[0] | d[1] << 8) * 10000
        width, blank_w = d[2] | (d[4] & 0xF0) << 4, d[3] | (d[4] & 0x0F) << 8
        height, blank_h = d[5] | (d[7] & 0xF0) << 4, d[6] | (d[7] & 0x0F) << 8
        if clock and width and height:
            return width, height, round(clock / ((width + blank_w) * (height + blank_h)))


# ---- HDR video akışı (Ayarlar > Ekran > HDR > "HDR video akışı") -----------------------------
# Tam HDR'si olmayan (SDR) panellerde de HDR videoları iyileştirerek oynatır. Kullanıcı ayarıdır.
_VIDEO_SETTINGS = r"Software\Microsoft\Windows\CurrentVersion\VideoSettings"


def hdr_video():
    """1 / 0 ya da okunamazsa None."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _VIDEO_SETTINGS) as key:
            return 1 if winreg.QueryValueEx(key, "EnableHDRForPlayback")[0] else 0
    except OSError:
        return None


def set_hdr_video(on):
    import winreg
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _VIDEO_SETTINGS) as key:
            winreg.SetValueEx(key, "EnableHDRForPlayback", 0, winreg.REG_DWORD, 1 if on else 0)
        return True
    except OSError:
        return False


# ---- ekranı kapatma süresi (güç planı, prizde ve pilde aynı) ------------------------------
_VIDEO = ["SCHEME_CURRENT", "7516b95f-f776-4464-8c53-06167f40cc99", "3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e"]


def _powercfg(*args):
    import subprocess
    return subprocess.run(["powercfg.exe", *args], capture_output=True, text=True, timeout=5,
                          encoding="oem", errors="replace", creationflags=0x08000000)


def screen_timeout():
    """Bilgisayar boştayken ekranın kapanma süresi (saniye, 0 = hiç), prizdeki değer; okunamazsa None."""
    try:
        out = _powercfg("/q", *_VIDEO).stdout
    except (OSError, ValueError):
        return None
    values = [int(line.rsplit(":", 1)[1], 16) for line in out.splitlines()
              if line.strip().startswith(("Current AC", "Geçerli AC")) and ":" in line]
    return values[0] if values else None


def set_screen_timeout(seconds):
    try:
        ok = all(_powercfg(flag, *_VIDEO, str(int(seconds))).returncode == 0
                 for flag in ("/setacvalueindex", "/setdcvalueindex"))
        return ok and _powercfg("/setactive", "SCHEME_CURRENT").returncode == 0
    except OSError:
        return False


_TOPOLOGY = {"internal": 0x1, "clone": 0x2, "extend": 0x4, "external": 0x8}     # SDC_TOPOLOGY_*


def set_projection(kind):
    """Windows'un Win+P seçimi: internal | clone | extend | external."""
    flags = _TOPOLOGY[kind] | 0x80                                  # SDC_APPLY
    return _user32.SetDisplayConfig(0, None, 0, None, flags) == 0


# ---- varsayılan ses çıkışı (Core Audio, COM vtable üzerinden) ----------------------
class _GUID(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        super().__init__()
        _ole32.CLSIDFromString(text, ctypes.byref(self))


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", wintypes.DWORD)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", wintypes.WORD), ("r1", wintypes.WORD), ("r2", wintypes.WORD), ("r3", wintypes.WORD),
                ("value", ctypes.c_void_p), ("pad", ctypes.c_void_p)]


_ole32.CLSIDFromString.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p]
_ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
_ole32.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                    ctypes.POINTER(ctypes.c_void_p)]
_ole32.PropVariantClear.argtypes = [ctypes.c_void_p]

_CLSID_ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
_IID_ENUMERATOR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
_PKEY_FRIENDLY_NAME = ("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 14)
_HRESULT = ctypes.c_long


def _method(obj, index, *argtypes):
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, *argtypes)(vtable[index])


def _release(obj):
    if obj:
        ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(
            ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents[2])(obj)


def default_audio_output():
    """Windows'un varsayılan ses çıkışının adı (ör. 'G27Q20 (NVIDIA High Definition Audio)') ya da None."""
    _ole32.CoInitializeEx(None, 0x2)              # zaten başlatılmışsa sonuç önemsiz
    enumerator, device, store = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        if _ole32.CoCreateInstance(ctypes.byref(_GUID(_CLSID_ENUMERATOR)), None, 0x17,     # CLSCTX_ALL
                                   ctypes.byref(_GUID(_IID_ENUMERATOR)), ctypes.byref(enumerator)) != 0:
            return None
        get_default = _method(enumerator, 4, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))
        if get_default(enumerator, 0, 1, ctypes.byref(device)) != 0:                       # eRender, eMultimedia
            return None
        open_store = _method(device, 4, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))
        if open_store(device, 0, ctypes.byref(store)) != 0:                                 # STGM_READ
            return None
        key = _PROPERTYKEY(_GUID(_PKEY_FRIENDLY_NAME[0]), _PKEY_FRIENDLY_NAME[1])
        value = _PROPVARIANT()
        get_value = _method(store, 5, ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT))
        if get_value(store, ctypes.byref(key), ctypes.byref(value)) != 0:
            return None
        try:
            return ctypes.wstring_at(value.value) if value.vt == 31 and value.value else None   # VT_LPWSTR
        finally:
            _ole32.PropVariantClear(ctypes.byref(value))
    except OSError:
        return None
    finally:
        for obj in (store, device, enumerator):
            _release(obj)
