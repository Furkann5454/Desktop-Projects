"""Belirli modellere özel bilgiler. Monitörler EDID kimliğiyle (üretici + ürün kodu, ör. "GBT2748") anılır.

Burada olmayan bir monitörde her şey MCCS standardından ve monitörün kendi yetenek dizesinden gelir
(hangi ayarlar var, giriş kaynakları, renk sıcaklığı ve dil seçenekleri). Bir modelin standart dışı
davranışı ya da üretici bilgisi biliniyorsa buraya eklenir.
"""

_ON_OFF = ("ON", "OFF")

# Gigabyte G27Q20 / G27U ekran menüsü (kılavuzdaki menü ağacı). Öğrenme aracı (ogren.py) bu listedeki
# ayarların DDC/CI kodunu bulur: (menü, ayar, tür, menüdeki yeri, bilinen seçenekler)
#   tür: "toggle" (aç/kapa), "numeric" (sayı), "options" (seçenek listesi)
GIGABYTE_G27_MENU = [
    ("Gaming", "Aim Stabilizer Sync", "toggle", "Gaming", _ON_OFF),
    ("Gaming", "AI Black Equalizer", "numeric", "Gaming", ()),
    ("Gaming", "Super Resolution", "options", "Gaming", ()),
    ("Gaming", "Overdrive", "options", "Gaming", ()),
    ("Gaming", "VRR", "toggle", "Gaming", _ON_OFF),
    ("Picture", "Picture Mode", "options", "Picture", ()),
    ("Picture", "Color Vibrance", "numeric", "Picture", ()),
    ("Picture", "Gamma", "options", "Picture", ()),
    ("Picture", "Low Blue Light", "numeric", "Picture", ()),
    ("Display", "Overclock", "toggle", "Display (değiştirince ekran kısa süre kararabilir)", _ON_OFF),
    ("Display", "RGB Range", "options", "Display", ()),
    ("Display", "Apply Picture Mode", "options", "Display", ()),
    ("System", "OSD Display Time", "options", "System › OSD Settings", ()),
    ("System", "OSD Transparency", "options", "System › OSD Settings", ()),
    ("System", "OSD Lock", "toggle", "System › OSD Settings (kilitlersen joystick çalışmaz, hemen geri aç)",
     _ON_OFF),
    ("System", "Quick Switch Up", "options", "System › Quick Switch", ()),
    ("System", "Quick Switch Down", "options", "System › Quick Switch", ()),
    ("System", "Quick Switch Left", "options", "System › Quick Switch", ()),
    ("System", "Quick Switch Right", "options", "System › Quick Switch", ()),
    ("System", "Resolution Notice", "toggle", "System › Other Settings", _ON_OFF),
    ("System", "Input Auto Switch", "toggle", "System › Other Settings", _ON_OFF),
    ("System", "Auto Power OFF", "toggle", "System › Other Settings", _ON_OFF),
    ("System", "LED Indicator", "options", "System › Other Settings", ()),
    ("Game Assist", "Game Timer", "options", "Game Assist (joystick sağ)", ()),
    ("Game Assist", "Refresh Rate", "toggle", "Game Assist", _ON_OFF),
    ("Game Assist", "Info Location", "options", "Game Assist", ()),
    ("Game Assist", "Eagle Eye", "toggle", "Game Assist", _ON_OFF),
    ("Game Assist", "Night Vision", "toggle", "Game Assist", _ON_OFF),
]

MONITORS = {
    "GBT2748": {                                       # Gigabyte G27Q20
        # 0x14 bu monitörde standarda uymuyor: yazılan ve okunan değerler farklı (ölçülerek bulundu).
        # (etiket, yazılacak değer, okunan değer)
        "color_temp": [("5000K", 8, 4), ("6500K", 7, 5), ("7500K", 5, 7), ("8200K", 4, 8), ("9300K", 11, 11)],
        # Monitörün desteklediği ama bilgisayarın o anki bağlantıda sunmayabileceği hızlar (gigabyte.com):
        # 200 Hz, Overclock ile 210 Hz; HDMI 2.0'da 2560×1440 en fazla 144 Hz'dir.
        "extra_rates": (165, 200, 210),
        "rate_note": "HDMI 2.0, 2560×1440'ta en fazla 144 Hz taşır. Monitörü DisplayPort ile bağlayınca bu "
                     "düğme çalışır",
        "rate_notes": {210: "210 Hz için monitör menüsünde Display › Overclock da açık olmalı"},
        # HDR'de arka ışık kilitli: parlaklık komutu kabul edilip yok sayılıyor (gözle doğrulandı).
        "hdr_locks_brightness": True,
        "osd_menu": GIGABYTE_G27_MENU,
    },
}

# Dizüstü panelleri: panelde gösterilen bilgi satırı (LaptopMedia ölçümleri).
PANELS = {
    "CMN162E": "Innolux CMN162E · 16,1″ IPS · ~250 nit · %53 sRGB · PWM yok (titreşimsiz)",
}


def monitor(name):
    """Modelin bilinen özellikleri (sözlük); bilinmeyen modelde boş sözlük."""
    return MONITORS.get(name, {})
