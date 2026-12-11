"""hdr.py'nin Linux (GNOME) karşılığı.

GNOME 48 ve sonrası HDR'yi Mutter'ın "color-mode" monitör özelliğiyle açıp kapatır (0 = SDR,
1 = BT.2100 / HDR); GNOME Ayarlar > Ekranlar'daki HDR anahtarı budur. Daha eski GNOME'da bu özellik
yoktur: find() None döner ve panel HDR anahtarını göstermez.

Windows'taki "SDR içerik parlaklığı" çağrısının Linux'ta karşılığı yok. G27Q20 HDR'de arka ışığını
kilitlediği için HDR açıkken parlaklık kaydırıcısı çalışmaz; panel bunu açıkça yazar (SDR_CONTROL).
Otomatik renk yönetimi (ACM) Windows'a özgüdür.
"""

import mutter

SDR_CONTROL = False        # HDR açıkken SDR içerik parlaklığı ayarlanabiliyor mu


def _monitor(target):
    current = mutter.state()
    monitor = current.monitors.get(target) if current and target else None
    return current, monitor


def available():
    """Bu GNOME HDR'yi biliyor mu (Mutter monitörlerde "supported-color-modes" bildiriyor mu)?
    Bilmiyorsa (GNOME 47 ve öncesi, X11 oturumu) panelde HDR satırı hiç çizilmez."""
    current = mutter.state()
    return bool(current) and any("supported-color-modes" in m.props for m in current.monitors.values())


def find(device):
    """Bağlayıcı adı (HDR bilgisi veren GNOME'da) ya da None."""
    current, monitor = _monitor(device)
    if monitor is None or "supported-color-modes" not in monitor.props:
        return None
    return device


def supported(target):
    current, monitor = _monitor(target)
    return bool(monitor) and 1 in list(monitor.props.get("supported-color-modes", ()))


def is_on(target):
    current, monitor = _monitor(target)
    return bool(monitor) and monitor.props.get("color-mode") == 1


def set_on(target, on):
    current = mutter.state(fresh=True)
    if current is None or target not in current.monitors or not current.active(target):
        return False
    layout = mutter.layout_from(current, extra_props={target: {"color-mode": ("u", 1 if on else 0)}})
    return mutter.apply(layout)


def acm_supported(target):
    return False


def acm_on(target):
    return False


def set_acm(target, on):
    return False


def get_sdr(target):
    return None


def set_sdr(target, value):
    return False
