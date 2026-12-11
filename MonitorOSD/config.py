"""config.json: profiller, giriş kaynakları, kısayollar. Dosya yoksa varsayılanlarla oluşturulur."""

import json
import os
import sys

DEFAULTS = {
    # Panel başlığında görünen ad. Boş bırakılırsa monitörün donanım kodu (ör. GBT2748) gösterilir.
    "display_name": "",
    # Kısayolla parlaklık değişim adımı
    "brightness_step": 10,
    # Giriş kaynakları: [{"name": "HDMI 1", "value": 17}, ...] (VCP 0x60 değerleri). Boş bırakılırsa
    # monitörün kendi bildirdiği girişler (yetenek dizesi) MCCS adlarıyla gösterilir.
    "inputs": [],
    # Linux'ta "Uzat" seçilince dizüstü ekranı monitörün hangi yanında: "left" ya da "right".
    # (Windows kendi hatırladığı düzeni kullanır.)
    "laptop_side": "left",
    "profiles": [
        {"name": "Gündüz", "brightness": 70, "contrast": 50},
        {"name": "Gece", "brightness": 15, "contrast": 45},
        {"name": "Film", "brightness": 40, "contrast": 55},
    ],
    # Biçim: "ctrl+alt+up". Boş bırakılan kısayol kaydedilmez.
    "hotkeys": {
        "brightness_up": "ctrl+alt+up",
        "brightness_down": "ctrl+alt+down",
        "next_profile": "ctrl+alt+p",
        # Giriş değiştirildikten sonra yeni girişte görüntü varsa bununla onaylanır; onaylanmazsa
        # INPUT_GUARD_SECONDS sonra eski girişe dönülür (boş girişte ekran kararıp kalmasın).
        "keep_input": "ctrl+alt+enter",
    },
}

INPUT_GUARD_SECONDS = 10


def hotkeys(cfg):
    """Kullanıcının kısayolları + dosyasında olmayan yeni varsayılanlar (ör. keep_input)."""
    return dict(DEFAULTS["hotkeys"], **cfg["hotkeys"])


def app_dir():
    if getattr(sys, "frozen", False):          # PyInstaller exe
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def data_dir():
    """config.json, ogrenilen.json ve günlüğün yeri. Windows'ta uygulama klasörü (eskisi gibi);
    Linux'ta ~/.config/monitorosd. Linux'ta ilk açılışta uygulama klasöründeki (Windows'tan kopyalanan)
    config.json ve ogrenilen.json buraya alınır; iki sistemde aynı ayarlarla başlanır."""
    if sys.platform == "win32":
        return app_dir()
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    folder = os.path.join(base, "monitorosd")
    if not os.path.isdir(folder):
        import shutil
        os.makedirs(folder, exist_ok=True)
        for name in ("config.json", "ogrenilen.json"):
            source = os.path.join(app_dir(), name)
            if os.path.exists(source):
                shutil.copyfile(source, os.path.join(folder, name))
    return folder


def path():
    return os.path.join(data_dir(), "config.json")


def _check(cfg):
    """Biçim hatası varsa açıklamasını, yoksa None döndürür."""
    if not isinstance(cfg, dict):
        return "en dışta { } bekleniyor"
    if not isinstance(cfg.get("brightness_step"), int) or not 1 <= cfg["brightness_step"] <= 100:
        return '"brightness_step" 1-100 arası tam sayı olmalı'
    for item in cfg.get("inputs"):
        if not (isinstance(item, dict) and isinstance(item.get("name"), str) and isinstance(item.get("value"), int)):
            return '"inputs" öğeleri {"name": yazı, "value": tam sayı} olmalı'
    for item in cfg.get("profiles"):
        if not (isinstance(item, dict) and isinstance(item.get("name"), str)):
            return '"profiles" öğelerinde "name" olmalı'
        for key in ("brightness", "contrast"):
            if key in item and not (isinstance(item[key], int) and 0 <= item[key] <= 100):
                return 'profil "%s": "%s" 0-100 arası tam sayı olmalı' % (item["name"], key)
    if cfg.get("laptop_side") not in ("left", "right"):
        return '"laptop_side" "left" ya da "right" olmalı'
    if not isinstance(cfg.get("hotkeys"), dict):
        return '"hotkeys" { } olmalı'
    return None


def load():
    """(config, hata_mesajı|None). Hata varsa varsayılanlar döner; kullanıcının dosyasına dokunulmaz."""
    file = path()
    if not os.path.exists(file):
        try:
            with open(file, "w", encoding="utf-8") as fh:
                json.dump(DEFAULTS, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            return dict(DEFAULTS), "config.json oluşturulamadı: %s" % exc
        return dict(DEFAULTS), None
    try:
        with open(file, encoding="utf-8-sig") as fh:
            user = json.load(fh)
        cfg = dict(DEFAULTS)
        if isinstance(user, dict):
            cfg.update(user)
        else:
            cfg = user
        problem = _check(cfg)
    except (OSError, ValueError, TypeError) as exc:
        problem = str(exc)
    if problem:
        return dict(DEFAULTS), "config.json okunamadı, varsayılan ayarlar kullanılıyor: %s" % problem
    return cfg, None
