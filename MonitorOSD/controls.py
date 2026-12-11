"""Monitörün OSD ayarlarının DDC/CI (VCP) karşılıkları ve arayüzdeki sekme düzeni.

İki kaynak var:
- Aşağıda elle yazılı ayarlar: MCCS standardındaki kodlar (G27Q20 üzerinde yaz-oku ile doğrulandı;
  sıfırlama 0x04 ayarları sildiği için denenmedi). Monitör yetenek dizesini veriyorsa (set_monitor)
  sadece desteklediği ayarlar ve seçenekler gösterilir; giriş kaynakları da oradan gelir. Standart
  dışı davranan modellerin farkları models.py'de.
- ogrenilen.json: üreticiye özel kodların (0xE1-0xFF) anlamı belgeli değil; öğrenme aracı (ogren.py)
  bir ayar joystick ile değiştirilirken hangi kodun oynadığını kaydeder. Buradan sadece kodu tek
  anlamlı bulunan ayarlar arayüze eklenir; bulunamayanlar sayfanın altında adıyla yazılır.
"""

import json
import sys
import os
from collections import namedtuple

import config
import models

# kind: "range" (minimum..maximum) | "choice" (options: (etiket, yazılacak değer, okunan değer))
# inline: seçenekler etiketin yanında tek satırda (az yer kaplar); değilse altında ızgara halinde
Control = namedtuple("Control", "key label code kind minimum maximum options style compact confirm note inline")


def _range(key, label, code, maximum=100, style="neutral", compact=True, note=None, minimum=0):
    return Control(key, label, code, "range", minimum, maximum, (), style, compact, None, note, False)


def _choice(key, label, code, options, confirm=None, note=None, inline=False):
    options = tuple(o if len(o) == 3 else (o[0], o[1], o[1]) for o in options)
    return Control(key, label, code, "choice", 0, 0, options, None, False, confirm, note, inline)


BRIGHTNESS = _range("brightness", "PARLAKLIK", 0x10, style="brightness", compact=False)
CONTRAST = _range("contrast", "KONTRAST", 0x12, style="contrast", compact=False)
SHARPNESS = _range("sharpness", "KESKİNLİK", 0x87, maximum=10)

# MCCS 0x14 değerleri. Bazı modeller standarda uymuyor (models.py "color_temp").
COLOR_TEMPS = {1: "sRGB", 2: "Doğal", 3: "4000K", 4: "5000K", 5: "6500K", 6: "7500K", 7: "8200K",
               8: "9300K", 9: "10000K", 10: "11500K", 11: "Kullanıcı 1", 12: "Kullanıcı 2", 13: "Kullanıcı 3"}
COLOR_TEMP = _choice("color_temp", "RENK SICAKLIĞI", 0x14, [(COLOR_TEMPS[v], v) for v in (4, 5, 7, 8, 11)])
RED = _range("red", "KIRMIZI", 0x16, style="red",
             note="Kullanıcı rengi: bu üçünden biri oynatılınca monitör kullanıcı renk moduna geçer.")
GREEN = _range("green", "YEŞİL", 0x18, style="green")
BLUE = _range("blue", "MAVİ", 0x1A, style="blue")

VOLUME = _range("volume", "SES DÜZEYİ", 0x62)
MUTE = _choice("mute", "SES", 0x8D, [("Açık", 2), ("Sessiz", 1)], inline=True)
# MCCS 0xCC dil kodları (etiketler standarda göre; sadece İngilizce bir monitörde doğrulandı).
LANGUAGES = {
    2: "İngilizce", 12: "Türkçe", 3: "Fransızca", 4: "Almanca", 5: "İtalyanca", 10: "İspanyolca",
    8: "Portekizce", 14: "Portekizce (Brezilya)", 9: "Rusça", 6: "Japonca", 7: "Korece", 1: "Çince (gel.)",
    13: "Çince (basit)", 15: "Arapça", 11: "İsveççe", 16: "Bulgarca", 17: "Hırvatça", 18: "Çekçe",
    19: "Danca", 20: "Felemenkçe", 21: "Estonca", 22: "Fince", 23: "Yunanca", 24: "İbranice",
    25: "Hintçe", 26: "Macarca", 27: "Letonca", 28: "Litvanca", 29: "Norveççe", 30: "Lehçe",
    31: "Rumence", 32: "Sırpça", 33: "Slovakça", 34: "Slovence", 35: "Tayca", 36: "Ukraynaca",
    37: "Vietnamca",
}
LANGUAGE = _choice("language", "OSD DİLİ", 0xCC, [(LANGUAGES[v], v) for v in (2, 3, 4, 10, 8, 9, 6, 7, 1, 13,
                                                                              15, 36)],
                   note="Monitörün kendi ekran menüsünün dili.", inline=True)

# MCCS 0x60 giriş kaynakları. Yetenek dizesindeki 60(...) listesinden adlandırılır.
INPUT_NAMES = {1: "VGA", 2: "VGA", 3: "DVI", 4: "DVI", 5: "Composite", 6: "Composite", 7: "S-Video",
               8: "S-Video", 9: "Tuner", 10: "Tuner", 11: "Tuner", 12: "Component", 13: "Component",
               14: "Component", 15: "DisplayPort", 16: "DisplayPort", 17: "HDMI", 18: "HDMI"}
_INPUT_NUMBER = {2: 2, 4: 2, 6: 2, 8: 2, 10: 2, 11: 3, 13: 2, 14: 3, 16: 2, 18: 2}

# Bağlı monitör: EDID kimliği (ör. "GBT2748") ve yetenekleri {kod: (değerler) | None}; bilinmiyorsa None.
MODEL = ""
CAPS = None


def set_monitor(model, caps):
    """Monitör değişti / bağlandı. Değiştiyse True (panel yeniden kurulmalı)."""
    global MODEL, CAPS
    if (model or "", caps) == (MODEL, CAPS):
        return False
    MODEL, CAPS = model or "", caps
    return True


def _supported(control):
    return CAPS is None or control.code in CAPS


def _allowed(code):
    """Yetenek dizesinin bu kod için verdiği değerler (tuple) ya da bilinmiyorsa None."""
    return CAPS.get(code) if CAPS else None


def caps_inputs():
    """Yetenek dizesindeki giriş kaynakları: [{"name", "value"}]. Aynı türden tek giriş numarasız yazılır."""
    values = _allowed(0x60) or ()
    kinds = [INPUT_NAMES.get(v) for v in values]
    result = []
    for value, kind in zip(values, kinds):
        if kind is None:
            name = "Giriş 0x%02X" % value
        elif kinds.count(kind) == 1:
            name = kind
        else:
            name = "%s %d" % (kind, _INPUT_NUMBER.get(value, 1))
        result.append({"name": name, "value": value})
    return result


def _color_temp():
    special = models.monitor(MODEL).get("color_temp")
    if special:
        return COLOR_TEMP._replace(options=tuple(special))
    allowed = _allowed(0x14)
    if not allowed:
        return COLOR_TEMP if CAPS is None else None
    return COLOR_TEMP._replace(options=tuple((COLOR_TEMPS.get(v, "0x%02X" % v), v, v) for v in allowed))


def _language():
    allowed = _allowed(0xCC)
    if not allowed:
        return LANGUAGE if CAPS is None else None
    order = list(LANGUAGES)
    known = sorted((v for v in allowed if v in LANGUAGES), key=order.index)
    return LANGUAGE._replace(options=tuple((LANGUAGES[v], v, v) for v in known)) if known else None
# MCCS 0x04 "fabrika ayarlarına dön". Okunan değer hiçbir zaman eşleşmez (None): düğme yanık kalmaz.
RESET = _choice("reset", "FABRİKA AYARLARI", 0x04, [("Fabrika ayarlarına dön", 1, None)],
                confirm="“%s”: monitörün bütün ayarları silinir. Onaylamak için tekrar tıkla.",
                note="Monitörün bütün ayarlarını fabrika değerlerine döndürür.")
# (MCCS standart komutu 0x04; ayarları sildiği için bu monitörde denenmedi.)

INPUT_CONFIRM = ("Ekran %%s girişine geçecek. Orada görüntü varsa %d sn içinde %s ile koru; "
                 "basılmazsa giriş boş sayılır ve bu girişe geri dönülür. Geçmek için tekrar tıkla.")

# key -> VCP kodu (giriş dahil); DDC katmanı bunu kullanır. pages() öğrenilen ayarları ekleyip yeniler.
_FIXED = {c.key: c.code for c in (BRIGHTNESS, CONTRAST, SHARPNESS, COLOR_TEMP, RED, GREEN, BLUE,
                                  VOLUME, MUTE, LANGUAGE, RESET)}
_FIXED["input"] = 0x60
CODES = dict(_FIXED)
LOW_BYTE = {"input", "color_temp", "mute", "language"}     # değeri düşük baytta taşıyan kodlar

# ---- öğrenilen ayarlar ------------------------------------------------------------
LEARNED_FILE = os.path.join(config.data_dir(), "ogrenilen.json")

AS_SHOWN = "options"            # elle eklenen ayarlar seçenekli sayılır

# Monitör menüsünde olup yukarıda karşılığı olmayan ayarlar: modelin menü listesi (models.py "osd_menu").
# Menüsü bilinmeyen monitörde boş; öğrenme aracı da sadece menüsü bilinen modellerde açılır.
def osd_menu():
    return models.monitor(MODEL).get("osd_menu", [])


# Hangi ayar değişirse değişsin (ya da kendiliğinden) oynayan kodlar: yeni değer bayrağı, etkin
# kontrol, yatay/dikey frekans, kullanım saati.
IGNORED = {"02", "52", "AC", "AE", "C0"}

# Monitör menüsü -> paneldeki menü (monitörün OSD'sindeki sırayla). Listede olmayanlar Sistem'e düşer.
_PAGE_OF = {"Gaming": "Oyun", "Picture": "Görüntü", "Display": "Ekran", "System": "Sistem",
            "Crosshair": "Oyun Asistanı", "Game Assist": "Oyun Asistanı"}


def _page_of(group, name):
    return _PAGE_OF.get(group, "Sistem")

def changed_codes(records):
    """Bir ayarın kayıtları arasında değeri farklılaşan kodlar (onaltılık yazı, ör. "E5")."""
    codes = sorted({code for r in records for code in r["values"]} - IGNORED)
    return [c for c in codes if len({r["values"].get(c) for r in records}) > 1]


def resolve(records):
    """Kayıtlardan ayarın kodunu seçer: ("E5", None) | (None, "pending" | "unreadable" | "unclear").

    Kod, her kayıtta farklı değer almalı ve elle yazılı ayarlardan birine ait olmamalı (görüntü modu
    değişince parlaklık da değişir; o yan etkidir). Birden fazla aday kalırsa tahmin yürütülmez.
    """
    if len(records) < 2:
        return None, "pending"
    varying = changed_codes(records)
    if not varying:
        return None, "unreadable"
    fixed = {"%02X" % code for code in _FIXED.values()}
    exact = [c for c in varying if c not in fixed
             and len({r["values"].get(c) for r in records}) == len(records)]
    return (exact[0], None) if len(exact) == 1 else (None, "unclear")


def _learned_control(name, code, records, item):
    labels = [r["label"] for r in records]
    values = [r["values"][code] for r in records]
    key = "vcp_" + code
    if all(l.isdigit() and int(l) == v for l, v in zip(labels, values)):     # menüdeki sayı = kod değeri
        # Aralık: monitörün bildirdiği en yüksek değer (öğrenme aracı kaydeder), yoksa görülen değerler.
        top = item.get("max") if isinstance(item.get("max"), int) and item["max"] >= max(values) else max(values)
        return _range(key, name.upper(), int(code, 16), minimum=min(0, min(values)), maximum=top)
    return _choice(key, name.upper(), int(code, 16), list(zip(labels, values)), inline=True)


def learned():
    """ogrenilen.json -> ([(sekme, Control)], {durum: [(sekme, ayar adı)]})."""
    try:
        with open(LEARNED_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        features = data["features"]
        if data.get("model", MODEL) != MODEL:   # başka bir monitörde öğrenilmiş (eski dosyada model yok)
            features = {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        features = {}
    if not osd_menu() and not features:
        return [], {"pending": [], "unreadable": [], "unclear": [], "absent": []}
    names = [(entry[0], entry[1]) for entry in osd_menu()]
    listed = {name for group, name in names}
    names += [(item.get("group", "System"), name) for name, item in features.items()
              if name not in listed and item.get("group") != "Crosshair"]     # crosshair panelden kaldırıldı
    found, missing = [], {"pending": [], "unreadable": [], "unclear": [], "absent": []}
    for group, name in names:
        item = features.get(name, {})
        if item.get("absent"):                 # kullanıcı "menümde yok" dedi
            missing["absent"].append((_page_of(group, name), name))
            continue
        records = item.get("records", [])
        code, problem = resolve(records)
        chosen = item.get("code")
        if (not code and isinstance(chosen, str) and len(records) >= 2
                and len({r["values"].get(chosen) for r in records}) == len(records)):
            code = chosen                      # öğrenme aracının canlı izlemede seçtiği kod
        if code:
            found.append((_page_of(group, name), _learned_control(name, code, records, item)))
        else:
            missing[problem].append((_page_of(group, name), name))
    return found, missing


_MISSING_TEXT = (
    ("pending", "DDC/CI kodu henüz bilinmiyor"),
    ("unreadable", "Monitör bu ayarı DDC/CI üzerinden vermiyor"),
    ("unclear", "Kodu ayırt edilemedi (birden fazla kod birlikte değişti)"),
    ("absent", "Bu monitörün menüsünde yok"),
)

Page = namedtuple("Page", "name osd controls missing")

# ---- Windows tarafındaki ayarlar (DDC/CI değil; monitorosd.pyw bunları sysinfo/laptop'a yönlendirir) ----
WINDOWS_KEYS = {"refresh", "projection", "hdr", "hdr_video", "screen_timeout"}

# Tam HDR'si olmayan panelde Windows'un "HDR video akışı": HDR videoları SDR ekranda iyileştirerek oynatır.
HDR_VIDEO = _choice("hdr_video", "HDR VİDEO AKIŞI", 0, [("ON", 1), ("OFF", 0)], inline=True,
                    note="Bu panel tam HDR desteklemiyor ama HDR videoları (YouTube, Netflix, Filmler) "
                         "bu ekranda iyileştirerek oynatabilir.")

# Windows'un HDR anahtarı (Ayarlar > Ekran > HDR'yi kullan); iki ekranda da ilk sayfada.
HDR_SWITCH = _choice("hdr", "HDR", 0, [("ON", 1), ("OFF", 0)], inline=True)

SCREEN_TIMEOUT = _choice("screen_timeout", "EKRANI KAPAT", 0, [
    ("Hiç", 0), ("5 dk", 300), ("10 dk", 600), ("15 dk", 900), ("30 dk", 1800),
], note="Bilgisayar boştayken ekranların kapanma süresi (Windows güç planı; prizde ve pilde).")

def refresh_control(rates, extra=()):
    """Yenileme hızı seçimi: rates = Windows'un sunduğu hızlar; extra = monitörün desteklediği ama şu an
    sunulmayanlar (panelde sönük görünür). 59 Hz gibi 60'ın NTSC kopyaları ve 50 altı atılır."""
    shown = sorted({r for r in rates if r >= 50 and r + 1 not in rates} | set(extra))
    return _choice("refresh", "YENİLEME HIZI", 0, [("%d Hz" % r, r) for r in shown], inline=True) \
        if len(shown) > 1 else None


LAPTOP_BRIGHTNESS = _range("brightness", "PARLAKLIK", 0, style="brightness", compact=False)
# Windows'un Win+P (Yansıt) menüsündeki dört seçenek, aynı adlar ve sırayla.
PROJECTION = _choice("projection", "EKRAN DÜZENİ", 0, [
    ("Sadece bilgisayar ekranı", "internal"), ("Yinele", "clone"), ("Uzat", "extend"),
    ("Sadece ikinci ekran", "external"),
], confirm={"internal": "“%s”: monitör kapanır, görüntü sadece dizüstü ekranında olur. "
                        "Onaylamak için tekrar tıkla."},
    note="Windows'taki Win+P (Yansıt) menüsü.")


ACM = _choice("acm", "OTOMATİK RENK YÖNETİMİ", 0, [("ON", 1), ("OFF", 0)], inline=True,
              note="Windows 11'in renk yönetimi: renk profilini sistem genelinde uygular, renkler daha doğru "
                   "görünür. Kapalıyken uygulamalar ekranı sRGB sayar.")
ORIENTATION = _choice("orientation", "EKRAN YÖNÜ", 0, [
    ("Yatay", 0), ("Dikey", 1), ("Yatay (ters)", 2), ("Dikey (ters)", 3),
], inline=True)
LAPTOP_RESET = _choice("laptop_reset", "VARSAYILANLAR", 0, [("Varsayılanlara dön", 1, None)],
                       confirm="“%s”: dizüstü ekranı kendi çözünürlüğüne, en yüksek yenileme hızına ve yatay "
                               "yöne döner. Onaylamak için tekrar tıkla.",
                       note="Çözünürlük, yenileme hızı ve ekran yönünü panelin kendi değerlerine döndürür.")
WINDOWS_KEYS |= {"acm", "orientation", "resolution", "laptop_reset"}


def laptop_pages(resolutions=()):
    """Dizüstü ekranının menüleri. resolutions: [(genişlik, yükseklik)] — ekran kapalıyken boş."""
    display = ([_choice("resolution", "ÇÖZÜNÜRLÜK", 0,
                        [("%d × %d" % r, "%dx%d" % r) for r in resolutions], inline=True)]
               if resolutions else []) + [ORIENTATION]
    return [
        Page("Hızlı", "Dizüstü ekranı", [LAPTOP_BRIGHTNESS, HDR_VIDEO, PROJECTION, SCREEN_TIMEOUT], []),
        Page("Görüntü", "Renk", [ACM], []),
        Page("Ekran", "Çözünürlük · Yön", display, []),
        Page("Sıfırla", "Varsayılanlar", [LAPTOP_RESET], []),
    ]


def pages(cfg):
    """[Page]: monitörün OSD menüsü sırasıyla. İlk sayfa "Hızlı"; panel buna profilleri ekler.

    missing: [(sebep, [ayar adı, ...])] — monitör menüsünde olup panelde çalışan karşılığı olmayanlar.
    """
    global CODES
    found, missing = learned()
    CODES = {key: code for key, code in _FIXED.items() if CAPS is None or code in CAPS}
    CODES.update({control.key: control.code for page, control in found})

    def extra(name):
        return [control for page, control in found if page == name]

    def absent(name):
        return [(text, names) for problem, text in _MISSING_TEXT
                for names in [[n for page, n in missing[problem] if page == name]] if names]

    if sys.platform == "win32":              # döngüsel içe aktarma olmasın diye burada
        import hotkeys
    else:
        import hotkeys_linux as hotkeys
    keep = config.hotkeys(cfg).get("keep_input")
    confirm = INPUT_CONFIRM % (config.INPUT_GUARD_SECONDS, hotkeys.pretty(keep) if keep else "kısayol")
    # config.json'da giriş listesi varsa o (kullanıcının adlarıyla), yoksa monitörün yetenek dizesinden.
    choices = cfg["inputs"] or caps_inputs()
    source = _choice("input", "GİRİŞ KAYNAĞI", 0x60, [(i["name"], i["value"]) for i in choices],
                     confirm=confirm)
    inputs = [source] if len(source.options) > 1 and "input" in CODES else []
    picture = extra("Görüntü")
    mode = [c for c in picture if c.label == "PICTURE MODE"]

    def standard(*controls):
        return [c for c in controls if c is not None and _supported(c)]

    return [
        Page("Hızlı", "Sık kullanılanlar", standard(BRIGHTNESS, CONTRAST) + inputs, []),
        Page("Oyun", "Gaming", extra("Oyun"), absent("Oyun")),
        Page("Görüntü", "Picture",
             mode + standard(BRIGHTNESS, CONTRAST, SHARPNESS, _color_temp(), RED, GREEN, BLUE)
             + [c for c in picture if c not in mode], absent("Görüntü")),
        Page("Ekran", "Display", inputs + extra("Ekran") + [ORIENTATION], absent("Ekran")),
        Page("Oyun Asistanı", "Game Assist", extra("Oyun Asistanı"), absent("Oyun Asistanı")),
        Page("Sistem", "System", standard(VOLUME, MUTE) + extra("Sistem"), absent("Sistem")),
        Page("Dil", "Language", standard(_language()), []),
        Page("Sıfırla", "Reset All", standard(RESET), []),
    ]

# ---- Linux (GNOME) ------------------------------------------------------------------------------
# Aynı menüler; sadece Windows'a özgü ayarlar (HDR video akışı, otomatik renk yönetimi) çıkarılır ve
# açıklamalar GNOME'daki karşılıklarını anlatır.
if sys.platform != "win32":
    PROJECTION = PROJECTION._replace(note="GNOME'daki Super+P (ekran düzeni) seçenekleri.")
    SCREEN_TIMEOUT = SCREEN_TIMEOUT._replace(
        note="Bilgisayar boştayken ekranların kararma süresi (GNOME: Ayarlar › Güç › Ekranı karart).")
    _WINDOWS_ONLY = {"hdr_video", "acm"}
    _laptop_pages = laptop_pages

    def laptop_pages(resolutions=()):
        return [page._replace(controls=[c for c in page.controls if c.key not in _WINDOWS_ONLY])
                for page in _laptop_pages(resolutions)]
