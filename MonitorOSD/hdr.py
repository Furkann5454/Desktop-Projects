"""Brightness while HDR is on: Windows' "SDR content brightness" setting (plain ctypes, user32 DisplayConfig).

Some monitors (e.g. the G27Q20) lock their backlight in HDR mode (VCP 0x10 is accepted and ignored;
checked by eye). Windows then sets the brightness of normal (SDR) content on screen: the "SDR content
brightness" slider in Settings > Display > HDR. It applies equally to all SDR content, including the
desktop, windows, the Start menu and screenshots; HDR video and games stay at the monitor's own HDR
brightness.

Reading is a documented API; writing (type 0xFFFFFFEE) is a call Windows does not document but its
Settings app uses. Windows stores the value itself.
"""

import ctypes
import struct

_user32 = ctypes.WinDLL("user32", use_last_error=True)

_ACTIVE_PATHS = 2          # QDC_ONLY_ACTIVE_PATHS
_PATH_SIZE = 72            # sizeof(DISPLAYCONFIG_PATH_INFO)
_MODE_SIZE = 64            # sizeof(DISPLAYCONFIG_MODE_INFO)
_GET_SOURCE_NAME = 1
_GET_ADVANCED_COLOR_INFO = 9
_GET_SDR_WHITE_LEVEL = 11
_SET_SDR_WHITE_LEVEL = 0xFFFFFFEE
_LEVEL_MIN, _LEVEL_STEP = 1000, 50      # 1000 = 80 nits; Windows slider 0-100 -> 1000-6000


def _query(kind, size, ids):
    """DisplayConfigGetDeviceInfo; the raw bytes of the returned packet on success, else None."""
    packet = struct.pack("<II", kind, size) + ids
    buffer = ctypes.create_string_buffer(packet.ljust(size, b"\0"), size)
    if _user32.DisplayConfigGetDeviceInfo(buffer) != 0:
        return None
    return buffer.raw


def find(gdi_name):
    r"""The DisplayConfig target id (12 bytes) of a display name such as '\\.\DISPLAY6', or None."""
    paths, modes = ctypes.c_uint32(), ctypes.c_uint32()
    if _user32.GetDisplayConfigBufferSizes(_ACTIVE_PATHS, ctypes.byref(paths), ctypes.byref(modes)) != 0:
        return None
    path_buffer = (ctypes.c_ubyte * (_PATH_SIZE * paths.value))()
    mode_buffer = (ctypes.c_ubyte * (_MODE_SIZE * modes.value))()
    if _user32.QueryDisplayConfig(_ACTIVE_PATHS, ctypes.byref(paths), path_buffer,
                                  ctypes.byref(modes), mode_buffer, None) != 0:
        return None
    raw = bytes(path_buffer)
    for index in range(paths.value):
        path = raw[index * _PATH_SIZE:(index + 1) * _PATH_SIZE]
        source, target = path[0:12], path[20:32]          # adapterId (8) + id (4)
        reply = _query(_GET_SOURCE_NAME, 84, source)
        if reply and reply[20:84].decode("utf-16-le").split("\0")[0].lower() == gdi_name.lower():
            return target
    return None


_GET_ADVANCED_COLOR_INFO_2 = 15      # Windows 11 24H2+: separates HDR from SDR colour management (ACM)


def _info2(target):
    reply = _query(_GET_ADVANCED_COLOR_INFO_2, 36, target)
    return struct.unpack_from("<I", reply, 20)[0] if reply else None


def supported(target):
    """Does the display support real HDR? The old query can say yes on SDR panels too ('advanced colour'
    for ACM), so the highDynamicRangeSupported bit of the new query is used."""
    flags = _info2(target)
    if flags is not None:
        return bool(flags & 0x10)
    reply = _query(_GET_ADVANCED_COLOR_INFO, 32, target)
    return bool(reply and struct.unpack_from("<I", reply, 20)[0] & 0x1)      # advancedColorSupported


def set_on(target, on):
    """Turns HDR on or off (Settings > Display > Use HDR). True on success.

    Windows 11 24H2+ uses a separate call for HDR (SET_HDR_STATE, 16); otherwise the old
    SET_ADVANCED_COLOR_STATE (10) is tried. Both take the same packet: target id + a 1-bit value.
    """
    for kind in (16, 10):
        packet = struct.pack("<II", kind, 24) + target + struct.pack("<I", 1 if on else 0)
        if _user32.DisplayConfigSetDeviceInfo(ctypes.create_string_buffer(packet, 24)) == 0:
            return True
    return False


def acm_supported(target):
    """Is auto colour management (ACM, wide colour on an SDR screen) supported (24H2+)?"""
    flags = _info2(target)
    return bool(flags is not None and flags & 0x40)                           # wideColorSupported


def acm_on(target):
    flags = _info2(target)
    return bool(flags is not None and flags & 0x80)                           # wideColorUserEnabled


def set_acm(target, on):
    """Settings > Display > 'Automatically manage color for apps' (SET_WCG_STATE, 17). True on success."""
    packet = struct.pack("<II", 17, 24) + target + struct.pack("<I", 1 if on else 0)
    return _user32.DisplayConfigSetDeviceInfo(ctypes.create_string_buffer(packet, 24)) == 0


def is_on(target):
    flags = _info2(target)
    if flags is not None:
        return bool(flags & 0x20)                                             # highDynamicRangeUserEnabled
    reply = _query(_GET_ADVANCED_COLOR_INFO, 32, target)
    return bool(reply and struct.unpack_from("<I", reply, 20)[0] & 0x2)      # advancedColorEnabled


def get_sdr(target):
    """SDR content brightness 0-100 (same scale as the slider in Settings) or None."""
    reply = _query(_GET_SDR_WHITE_LEVEL, 24, target)
    if not reply:
        return None
    level = struct.unpack_from("<I", reply, 20)[0]
    return max(0, min(100, round((level - _LEVEL_MIN) / _LEVEL_STEP)))


def set_sdr(target, value):
    """Sets SDR content brightness on a 0-100 scale. True on success."""
    level = _LEVEL_MIN + _LEVEL_STEP * max(0, min(100, int(value)))
    packet = struct.pack("<II", _SET_SDR_WHITE_LEVEL, 28) + target + struct.pack("<IB3x", level, 1)
    return _user32.DisplayConfigSetDeviceInfo(ctypes.create_string_buffer(packet, 28)) == 0
