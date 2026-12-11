"""Interface language. Texts are written in English in the code; t() returns the Turkish text when the
language is Turkish. The language comes from config.json ("language": "auto" | "en" | "tr") and is read
once at import, so a change takes effect after a restart."""

import json
import locale
import os
import sys

import config


def system_language():
    """ "tr" if the system language is Turkish, otherwise "en"."""
    if sys.platform == "win32":
        import ctypes
        return "tr" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x1F else "en"
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name)
        if value:
            return "tr" if value.lower().startswith("tr") else "en"
    return "tr" if (locale.getlocale()[0] or "").lower().startswith("tr") else "en"


def _configured():
    try:
        with open(config.path(), encoding="utf-8-sig") as fh:
            choice = json.load(fh).get("language", "auto")
    except (OSError, ValueError, AttributeError):
        choice = "auto"
    return choice if choice in ("en", "tr") else system_language()


LANGUAGE = _configured()

# English -> Turkish. Missing entries fall back to English.
TR = {
    # config.py
    "expected { } at the top level": "en dışta { } bekleniyor",
    '"brightness_step" must be a whole number from 1 to 100': '"brightness_step" 1-100 arası tam sayı olmalı',
    '"laptop_side" must be "left" or "right"': '"laptop_side" "left" ya da "right" olmalı',
    '"language" must be "auto", "en" or "tr"': '"language" "auto", "en" ya da "tr" olmalı',
    '"hotkeys" must be { }': '"hotkeys" { } olmalı',
    '"inputs" items must be {"name": text, "value": whole number}': '"inputs" öğeleri {"name": yazı, "value": tam sayı} olmalı',
    '"profiles" items need a "name"': '"profiles" öğelerinde "name" olmalı',
    "config.json could not be read, using the default settings: %s":
        "config.json okunamadı, varsayılan ayarlar kullanılıyor: %s",
    'profile "%s": "%s" must be a whole number from 0 to 100': 'profil "%s": "%s" 0-100 arası tam sayı olmalı',
    "config.json could not be created: %s": "config.json oluşturulamadı: %s",
    "Day": "Gündüz",
    "Night": "Gece",
    "Film": "Film",

    # controller.py
    "Could not reach the monitor. Check that DDC/CI is on in the monitor's own menu and that the cable is "
    "connected directly (no adapter or dock).":
        "Monitöre ulaşılamadı. Monitörün kendi menüsünde DDC/CI açık mı ve kablo doğrudan (adaptör/dock "
        "olmadan) bağlı mı kontrol et.",
    "Could not send the command to the monitor. Press “Retry” to try again.":
        "Monitöre komut gönderilemedi. Tekrar denemek için “Yeniden dene”ye bas.",
    "Could not read the settings from the monitor. Press “Retry” to try again.":
        "Monitörden ayarlar okunamadı. Tekrar denemek için “Yeniden dene”ye bas.",

    # controls.py
    "The screen will switch to %%s. If there is a picture there, keep it with %s within %d s; otherwise the "
    "input counts as empty and the screen switches back. Click again to switch.":
        "Ekran %%s girişine geçecek. Orada görüntü varsa %s ile %d sn içinde koru; basılmazsa giriş boş "
        "sayılır ve bu girişe geri dönülür. Geçmek için tekrar tıkla.",
    "BRIGHTNESS": "PARLAKLIK",
    "CONTRAST": "KONTRAST",
    "SHARPNESS": "KESKİNLİK",
    "Native": "Doğal",
    "User 1": "Kullanıcı 1",
    "User 2": "Kullanıcı 2",
    "User 3": "Kullanıcı 3",
    "COLOR TEMPERATURE": "RENK SICAKLIĞI",
    "RED": "KIRMIZI",
    "GREEN": "YEŞİL",
    "BLUE": "MAVİ",
    "VOLUME": "SES DÜZEYİ",
    "SOUND": "SES",
    "English": "İngilizce",
    "Turkish": "Türkçe",
    "French": "Fransızca",
    "German": "Almanca",
    "Italian": "İtalyanca",
    "Spanish": "İspanyolca",
    "Portuguese": "Portekizce",
    "Portuguese (Brazil)": "Portekizce (Brezilya)",
    "Russian": "Rusça",
    "Japanese": "Japonca",
    "Korean": "Korece",
    "Chinese (trad.)": "Çince (geleneksel)",
    "Chinese (simpl.)": "Çince (basitleştirilmiş)",
    "Arabic": "Arapça",
    "Swedish": "İsveççe",
    "Bulgarian": "Bulgarca",
    "Croatian": "Hırvatça",
    "Czech": "Çekçe",
    "Danish": "Danca",
    "Dutch": "Felemenkçe",
    "Estonian": "Estonca",
    "Finnish": "Fince",
    "Greek": "Yunanca",
    "Hebrew": "İbranice",
    "Hindi": "Hintçe",
    "Hungarian": "Macarca",
    "Latvian": "Letonca",
    "Lithuanian": "Litvanca",
    "Norwegian": "Norveççe",
    "Polish": "Lehçe",
    "Romanian": "Rumence",
    "Serbian": "Sırpça",
    "Slovak": "Slovakça",
    "Slovenian": "Slovence",
    "Thai": "Tayca",
    "Ukrainian": "Ukraynaca",
    "Vietnamese": "Vietnamca",
    "OSD LANGUAGE": "OSD DİLİ",
    "FACTORY SETTINGS": "FABRİKA AYARLARI",
    "HDR VIDEO STREAMING": "HDR VİDEO AKIŞI",
    "SCREEN TIMEOUT": "EKRANI KAPATMA SÜRESİ",
    "SCREEN LAYOUT": "EKRAN DÜZENİ",
    "AUTO COLOR MANAGEMENT": "OTOMATİK RENK YÖNETİMİ",
    "ORIENTATION": "EKRAN YÖNÜ",
    "DEFAULTS": "VARSAYILANLAR",
    "RESOLUTION": "ÇÖZÜNÜRLÜK",
    "REFRESH RATE": "YENİLEME HIZI",
    "INPUT SOURCE": "GİRİŞ KAYNAĞI",
    "User colour: moving any of these three switches the monitor to its user colour mode.":
        "Kullanıcı rengi: bu üçünden biri oynatılınca monitör kullanıcı renk moduna geçer.",
    "The language of the monitor's own on-screen menu.": "Monitörün kendi ekran menüsünün dili.",
    "“%s”: all of the monitor's settings will be erased. Click again to confirm.":
        "“%s”: monitörün bütün ayarları silinir. Onaylamak için tekrar tıkla.",
    "Returns all of the monitor's settings to their factory values.":
        "Monitörün bütün ayarlarını fabrika değerlerine döndürür.",
    "DDC/CI code not known yet": "DDC/CI kodu henüz bilinmiyor",
    "The monitor does not expose this setting over DDC/CI": "Monitör bu ayarı DDC/CI üzerinden vermiyor",
    "Code could not be told apart (several codes changed together)":
        "Kodu ayırt edilemedi (birden fazla kod birlikte değişti)",
    "Not in this monitor's menu": "Bu monitörün menüsünde yok",
    "This panel does not fully support HDR, but it can play HDR videos (YouTube, Netflix, Films) improved on "
    "this screen.":
        "Bu panel tam HDR desteklemiyor ama HDR videoları (YouTube, Netflix, Filmler) bu ekranda "
        "iyileştirerek oynatabilir.",
    "How long the computer stays idle before the screens turn off (Windows power plan; plugged in and on "
    "battery).":
        "Bilgisayar boştayken ekranların kapanma süresi (Windows güç planı; prizde ve pilde).",
    "The Win+P (Project) menu in Windows.": "Windows'taki Win+P (Yansıt) menüsü.",
    "Windows 11 colour management: applies the colour profile system-wide so colours look more accurate. "
    "When off, apps treat the screen as sRGB.":
        "Windows 11'in renk yönetimi: renk profilini sistem genelinde uygular, renkler daha doğru görünür. "
        "Kapalıyken uygulamalar ekranı sRGB sayar.",
    "“%s”: the laptop screen returns to its own resolution, the highest refresh rate and landscape "
    "orientation. Click again to confirm.":
        "“%s”: dizüstü ekranı kendi çözünürlüğüne, en yüksek yenileme hızına ve yatay yöne döner. "
        "Onaylamak için tekrar tıkla.",
    "Returns resolution, refresh rate and orientation to the panel's own values.":
        "Çözünürlük, yenileme hızı ve ekran yönünü panelin kendi değerlerine döndürür.",
    "On": "Açık",
    "Muted": "Sessiz",
    "Restore factory settings": "Fabrika ayarlarına dön",
    "Never": "Hiçbir zaman",
    "5 min": "5 dk",
    "10 min": "10 dk",
    "15 min": "15 dk",
    "30 min": "30 dk",
    "PC screen only": "Sadece bilgisayar ekranı",
    "Duplicate": "Yinele",
    "Extend": "Genişlet",
    "Second screen only": "Sadece ikinci ekran",
    "“%s”: the monitor turns off and the picture is only on the laptop screen. Click again to confirm.":
        "“%s”: monitör kapanır, görüntü sadece dizüstü ekranında olur. Onaylamak için tekrar tıkla.",
    "Landscape": "Yatay",
    "Portrait": "Dikey",
    "Landscape (flipped)": "Yatay (ters)",
    "Portrait (flipped)": "Dikey (ters)",
    "Restore defaults": "Varsayılanlara dön",
    "Quick": "Hızlı",
    "Laptop screen": "Dizüstü ekranı",
    "Picture": "Görüntü",
    "Colour": "Renk",
    "Display": "Ekran",
    "Resolution · Orientation": "Çözünürlük · Yön",
    "Reset": "Sıfırla",
    "Defaults": "Varsayılanlar",
    "Frequently used": "Sık kullanılanlar",
    "Gaming": "Oyun",
    "Game Assist": "Oyun Asistanı",
    "System": "Sistem",
    "Language": "Dil",
    "The Super+P (display layout) choices in GNOME.": "GNOME'daki Super+P (ekran düzeni) seçenekleri.",
    "How long the computer stays idle before the screens go blank (GNOME: Settings › Power › Screen Blank).":
        "Bilgisayar boştayken ekranların kararma süresi (GNOME: Ayarlar › Güç › Ekranı karart).",
    "Input 0x%02X": "Giriş 0x%02X",
    "the hotkey": "kısayol",

    # hotkeys_linux.py
    "brightness +": "parlaklık +",
    "brightness -": "parlaklık -",
    "next profile": "sonraki profil",
    "keep new input": "yeni girişi koru",
    "GNOME shortcut settings not found": "GNOME kısayol ayarları bulunamadı",
    "Clashes with a GNOME shortcut: ": "GNOME'un kendi kısayoluyla çakışıyor: ",

    # learn.py
    "Turn this setting off and on once with the joystick (or on and off). Leave it the way you want, then "
    "pick its final state below.":
        "Joystick ile bu ayarı bir kez kapat-aç (ya da aç-kapat). İstediğin halde bırak, sonra aşağıdan son "
        "halini seç.",
    "Change the value a few steps with the joystick. Leave it at the value you want, type the number shown "
    "in the menu below and press Save.":
        "Joystick ile değeri birkaç kademe değiştir. İstediğin değerde bırak, menüde görünen sayıyı aşağıya "
        "yaz ve Kaydet'e bas.",
    "First go to the FIRST option in the list, then step one by one to the LAST; at each option wait until a "
    "new value shows in the green box (~3 s). The box below must list the options in menu order, separated "
    "by commas (correct unknown ones as you see them in the menu). Then press Save.":
        "Önce listedeki İLK seçeneğe getir, sonra sırayla SONUNCUYA kadar tek tek ilerle; her seçenekte yeşil "
        "kutuda yeni değer görünene kadar (~3 sn) bekle. Aşağıdaki kutuda seçeneklerin adları menüdeki "
        "sırayla virgülle yazılı olmalı (bilinmeyenleri menüde gördüğün gibi düzelt). Sonra Kaydet'e bas.",
    "MonitorOSD – learn settings": "MonitorOSD – ayar öğrenme",
    "Number shown in the menu now:": "Menüde şu an görünen sayı:",
    "Options (in menu order):": "Seçenekler (menüdeki sırayla):",
    "No code changed. If you really changed the setting in the menu, it is not on DDC/CI.":
        "Hiçbir kod değişmedi. Ayarı menüde gerçekten değiştirdiysen bu ayar DDC/CI'da yok.",
    "Number in the menu = code value (checked).": "Menüdeki sayı = kod değeri (doğrulandı).",
    "Not in my menu": "Bu ayar menümde yok",
    "Start this setting over": "Bu ayarı baştan al",
    "Next ›": "Sonraki ›",
    "%d / %d settings found   ·   ✓ found   ? unclear   – not in menu   ·   %s":
        "%d / %d ayar bulundu   ·   ✓ bulundu   ? belirsiz   – menüde yok   ·   %s",
    "In the monitor's menu:  ": "Monitör menüsünde:  ",
    "No monitor found (DDC/CI). Close the tool and open it again.":
        "Monitör bulunamadı (DDC/CI). Aracı kapatıp tekrar aç.",
    "Reading the monitor…": "Monitör okunuyor…",
    "Watching… Now change the setting in the monitor's menu.":
        "İzleniyor… Şimdi ayarı monitörün menüsünde değiştir.",
    "Several codes changed the same way (%s). Start over and change the setting a bit more.":
        "Birden fazla kod aynı şekilde değişti (%s). Baştan alıp ayarı biraz daha değiştir.",
    "Saved, but the code could not be told apart; start over and try again.":
        "Kaydedildi ama kod ayırt edilemedi; baştan alıp tekrar dene.",
    "Type the option names in menu order, separated by commas.":
        "Seçeneklerin adlarını menüdeki sırayla virgülle yaz.",
    "Final state ON": "Son hali AÇIK (ON)",
    "Final state OFF": "Son hali KAPALI (OFF)",
    "Save": "Kaydet",
    'This monitor\'s (%s) menu list is not known; it has to be added to models.py as "osd_menu".':
        'Bu monitörün (%s) menü listesi bilinmiyor; models.py\'de "osd_menu" olarak eklenmeli.',
    "Changed code(s):": "Değişen kod(lar):",
    "✓ %s → 0x%s saved. %s": "✓ %s → 0x%s kaydedildi. %s",
    "0x%s took more than two values (%s); this does not look like an on/off setting.":
        "0x%s ikiden fazla değer aldı (%s); bu bir aç/kapa ayarı gibi değil.",
    "Type the number shown in the menu (e.g. 12).": "Menüde görünen sayıyı yaz (ör. 12).",
    "You typed %d options but the monitor showed %d different values in order (%s). Start over: go to the "
    "first option, then step one by one to the last.":
        "%d seçenek yazdın ama monitörde sırayla %d farklı değer görüldü (%s). Baştan al: ilk seçeneğe getir, "
        "sonra tek tek sonuncuya ilerle.",
    "The state you left it in:": "Bıraktığın son hali:",
    "The number in the menu (%s) is not the value the monitor reports (%d); check the number you typed.":
        "Menüdeki sayı (%s) ile monitörün bildirdiği değer (%d) aynı değil; yazdığın sayıyı kontrol et.",

    # models.py
    "Innolux CMN162E · 16.1″ IPS · ~250 nits · 53% sRGB · no PWM (flicker-free)":
        "Innolux CMN162E · 16,1″ IPS · ~250 nit · %53 sRGB · PWM yok (titreşimsiz)",
    "Display (the screen may go black briefly when changed)":
        "Display (değiştirince ekran kısa süre kararabilir)",
    "System › OSD Settings (when locked the joystick stops working; unlock it right away)":
        "System › OSD Settings (kilitlersen joystick çalışmaz, hemen geri aç)",
    "Game Assist (joystick right)": "Game Assist (joystick sağ)",
    "HDMI 2.0 carries 2560×1440 at 144 Hz at most. This button works when the monitor is connected over "
    "DisplayPort":
        "HDMI 2.0, 2560×1440'ta en fazla 144 Hz taşır. Monitörü DisplayPort ile bağlayınca bu düğme çalışır",
    "210 Hz also needs Display › Overclock turned on in the monitor's menu":
        "210 Hz için monitör menüsünde Display › Overclock da açık olmalı",

    # monitorosd.pyw
    "Show / hide panel": "Paneli aç / kapat",
    "Open settings file (config.json)": "Ayar dosyasını aç (config.json)",
    "Reload settings": "Ayarları yeniden yükle",
    "Quit": "Çıkış",
    "Automatic": "Otomatik",
    "Profiles": "Profiller",
    "Learn monitor settings…": "Monitör ayarlarını öğren…",
    "Full HDR not supported": "Tam HDR desteklenmiyor",
    "MONITOR": "MONİTÖR",
    "Not answering": "Cevap vermiyor",
    "PROFILE": "PROFİL",
    "INPUT": "GİRİŞ",
    "Hotkey: ": "Kısayol: ",
    "%s / %s  brightness": "%s / %s  parlaklık",
    "%s  next profile": "%s  sonraki profil",
    "%s  keep new input": "%s  yeni girişi koru",
    "Hotkeys": "Kısayollar",
    "Laptop": "Dizüstü",
    "Monitor": "Monitör",
    "Screen off": "Ekran kapalı",
    "screen off": "ekran kapalı",
    "While HDR is on the monitor's brightness is locked, and Linux cannot set SDR content brightness. To "
    "change brightness, turn HDR off in GNOME Settings › Displays.":
        "HDR açıkken monitör parlaklığı kilitli ve Linux'ta SDR içerik parlaklığı ayarlanamıyor. Parlaklık "
        "için GNOME Ayarlar › Ekranlar'dan HDR'yi kapat.",
    "Cannot be set while HDR is on": "HDR açıkken ayarlanamıyor",
    "No picture on %s (not kept within %d s); switched back to %s.":
        "%s girişinde görüntü yok (%d sn içinde korunmadı); %s girişine geri dönüldü.",
    "%s empty · back to %s": "%s boş · %s girişine dönüldü",
    "A required package is missing: %s\n\nTo install it:\n    python -m pip install pystray Pillow":
        "Gerekli paket eksik: %s\n\nKurmak için:\n    python -m pip install pystray Pillow",
    "A required package is missing: %s\n\nRun the install script:\n    bash install.sh":
        "Gerekli paket eksik: %s\n\nKurulum betiğini çalıştır:\n    bash install.sh",
    "Hotkey could not be registered (another program may be using it): ":
        "Kısayol kaydedilemedi (başka bir program kullanıyor olabilir): ",
    "HDR could not be changed.": "HDR değiştirilemedi.",
    "%d Hz is not offered by %s on the current connection (%s).":
        "%d Hz şu anki bağlantıda %s tarafından sunulmuyor (%s).",
    "%s Hz could not be selected on this screen right now.": "%s Hz bu ekranda şu an seçilemedi.",
    "The laptop screen is off. First pick Extend or Duplicate in Quick › Screen layout.":
        "Dizüstü ekranı kapalı. Önce Hızlı › Ekran düzeni'nden Genişlet ya da Yinele seç.",
    "The monitor cannot be reached right now.": "Monitöre şu an ulaşılamıyor.",
    "HDR video streaming could not be changed.": "HDR video akışı değiştirilemedi.",
    "Auto colour management could not be changed.": "Otomatik renk yönetimi değiştirilemedi.",
    "This setting could not be applied right now.": "Bu ayar şu an uygulanamadı.",
    "The screen-off delay could not be changed.": "Ekranı kapatma süresi değiştirilemedi.",
    "The screen layout could not be changed.": "Ekran düzeni değiştirilemedi.",

    # ui.py
    "Connected": "Bağlı",
    "Not connected": "Bağlantı yok",
    "Retry": "Yeniden dene",
    "Profile": "Profil",
    "Display mode": "Ekran modu",
    "Connecting to the monitor…": "Monitöre bağlanılıyor…",
}

# Each language named in its own language (tray menu).
NAMES = {"en": "English", "tr": "Türkçe"}


def t(text):
    return TR.get(text, text) if LANGUAGE == "tr" else text
