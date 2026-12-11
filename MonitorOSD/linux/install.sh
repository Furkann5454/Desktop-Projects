#!/usr/bin/env bash
# MonitorOSD — Ubuntu (GNOME) kurulumu.
#
#   bash install.sh                 kur / güncelle
#   bash install.sh --autostart     ayrıca oturum açılınca arka planda başlat
#   bash install.sh --nvidia-i2c    NVIDIA kapalı sürücüde DDC/CI çalışmıyorsa i2c ayarını da ekle
#
# Ne yapar:
#   1. Gerekli Ubuntu paketlerini kurar (Tk, Pillow, GTK/AppIndicator, python3-venv).
#   2. DDC/CI için i2c-dev modülünü açar ve oturumdaki kullanıcıya sadece ekran kartlarının i2c
#      hatlarında izin veren bir udev kuralı ekler (root olmadan monitörle konuşabilmek için).
#   3. Uygulamayı ~/.local/share/monitorosd altına kopyalar, pystray'i kendi sanal ortamına kurar.
#   4. Uygulama menüsüne MonitorOSD'yi ekler. Ayarlar: ~/.config/monitorosd (ilk açılışta varsayılanlarla
#      oluşturulur).
#   5. GNOME'un Ctrl+Alt+↑/↓ (çalışma alanı değiştir) kısayolunu, MonitorOSD'nin parlaklık kısayolu
#      çalışabilsin diye kaldırır; eskisi ~/.config/monitorosd/gnome-kisayol-yedek.txt'ye yazılır,
#      uninstall.sh geri yükler.
set -euo pipefail

AUTOSTART=0
NVIDIA_FIX=0
for arg in "$@"; do
    case "$arg" in
        --autostart) AUTOSTART=1 ;;
        --nvidia-i2c) NVIDIA_FIX=1 ;;
        *) echo "Bilinmeyen seçenek: $arg"; exit 2 ;;
    esac
done

if [ "$(id -u)" -eq 0 ]; then
    echo "Bu betiği sudo ile değil, kendi kullanıcınla çalıştır (gerektiğinde kendisi sudo ister)."
    exit 1
fi

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"          # MonitorOSD klasörü
ROOT="$HOME/.local/share/monitorosd"
APP="$ROOT/app"
VENV="$ROOT/venv"
DATA="${XDG_CONFIG_HOME:-$HOME/.config}/monitorosd"

step() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }

step "Ubuntu paketleri"
sudo apt-get update -qq
sudo apt-get install -y python3 python3-venv python3-tk python3-pil python3-pil.imagetk python3-gi \
    gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 gnome-shell-extension-appindicator pulseaudio-utils

step "DDC/CI erişimi (i2c)"
echo i2c-dev | sudo tee /etc/modules-load.d/monitorosd-i2c.conf >/dev/null
sudo modprobe i2c-dev
# Sadece ekran kartlarının (PCI sınıfı 0x0300xx / 0x0302xx / 0x0380xx) i2c hatları; RAM, sensör vb.
# başka i2c aygıtlarına izin verilmez. "uaccess": o an oturum açmış kullanıcıya erişim.
sudo tee /etc/udev/rules.d/60-monitorosd-i2c.rules >/dev/null <<'RULES'
SUBSYSTEM=="i2c-dev", KERNEL=="i2c-[0-9]*", ATTRS{class}=="0x0300*", TAG+="uaccess"
SUBSYSTEM=="i2c-dev", KERNEL=="i2c-[0-9]*", ATTRS{class}=="0x0302*", TAG+="uaccess"
SUBSYSTEM=="i2c-dev", KERNEL=="i2c-[0-9]*", ATTRS{class}=="0x0380*", TAG+="uaccess"
RULES
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=i2c-dev --action=add
sudo udevadm settle || true

if [ "$NVIDIA_FIX" -eq 1 ]; then
    step "NVIDIA i2c ayarı"
    # NVIDIA kapalı sürücüsünde bilinen DDC/CI sorunu için yazılımsal i2c. Yeniden başlatınca geçerli olur.
    echo 'options nvidia NVreg_RegistryDwords=RMUseSwI2c=0x01;RMI2cSpeed=100' \
        | sudo tee /etc/modprobe.d/monitorosd-nvidia-i2c.conf >/dev/null
    sudo update-initramfs -u
    echo "Bilgisayarı yeniden başlatınca geçerli olur."
fi

step "Uygulama dosyaları -> $APP"
# Güncellemede çalışan kopya eski kodla kalmasın ve monitör testiyle aynı anda i2c'ye konuşmasın.
WAS_RUNNING=0
if pgrep -f "^$VENV/bin/python $APP/monitorosd.pyw" >/dev/null 2>&1; then
    WAS_RUNNING=1
    pkill -f "^$VENV/bin/python $APP/monitorosd.pyw" || true
    sleep 1
    echo "Çalışan MonitorOSD durduruldu; kurulumdan sonra yeniden başlatılacak."
fi
mkdir -p "$APP/linux"
for file in "$SRC"/*.py "$SRC"/monitorosd.pyw "$SRC"/*.ico; do
    cp -f "$file" "$APP/"
done
cp -f "$SRC/linux/osdctl.py" "$SRC/linux/monitorosd.png" "$SRC/linux/uninstall.sh" "$APP/linux/"
rm -rf "$APP/__pycache__"

step "Python ortamı (pystray)"
if [ ! -x "$VENV/bin/python" ]; then
    python3 -m venv --system-site-packages "$VENV"
fi
"$VENV/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade pystray

step "Ayarlar -> $DATA"
mkdir -p "$DATA"
if [ -e "$DATA/config.json" ]; then
    echo "Var olan ayarlar korunuyor."
else
    echo "İlk açılışta varsayılan ayarlarla oluşturulacak."
fi

step "GNOME çalışma alanı kısayolu (Ctrl+Alt+↑/↓)"
if gsettings list-schemas 2>/dev/null | grep -qx org.gnome.desktop.wm.keybindings; then
    BACKUP="$DATA/gnome-kisayol-yedek.txt"
    for key in switch-to-workspace-up switch-to-workspace-down; do
        current="$(gsettings get org.gnome.desktop.wm.keybindings "$key")"
        updated="$(python3 - "$current" <<'PY'
import sys
from gi.repository import GLib
values = GLib.Variant.parse(GLib.VariantType.new("as"), sys.argv[1], None, None).unpack()
keep = [v for v in values if v.replace("<Ctrl>", "<Control>").replace("<Primary>", "<Control>")
        not in ("<Control><Alt>Up", "<Control><Alt>Down")]
print(GLib.Variant("as", keep).print_(False) if keep != values else "")
PY
)"
        if [ -n "$updated" ]; then
            grep -q "^$key " "$BACKUP" 2>/dev/null || echo "$key $current" >> "$BACKUP"
            gsettings set org.gnome.desktop.wm.keybindings "$key" "$updated"
            echo "$key: $current -> $updated"
        fi
    done
else
    echo "GNOME bulunamadı; kısayollar GNOME dışında kendiliğinden kaydedilemez (README.md'ye bak)."
fi

step "Uygulama menüsü"
mkdir -p "$HOME/.local/share/applications"
DESKTOP="$HOME/.local/share/applications/monitorosd.desktop"
cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=MonitorOSD
Comment=Monitörün OSD ayarları (DDC/CI)
Exec="$VENV/bin/python" "$APP/monitorosd.pyw"
Icon=$APP/linux/monitorosd.png
Terminal=false
Categories=Settings;HardwareSettings;
StartupNotify=false
EOF
if [ "$AUTOSTART" -eq 1 ]; then
    mkdir -p "$HOME/.config/autostart"
    sed 's|monitorosd.pyw"$|monitorosd.pyw" --hidden|' "$DESKTOP" > "$HOME/.config/autostart/monitorosd.desktop"
    echo "Oturum açılınca arka planda başlayacak."
fi
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

step "Monitör testi (sadece okuma)"
"$VENV/bin/python" - "$APP" <<'PY' || true
import sys
sys.path.insert(0, sys.argv[1])
import ddc_linux
from display import DisplayError
displays = ddc_linux.find_displays()
ok = False
for d in displays:
    try:
        value, top = d.read("brightness")
        print("  i2c-%d  %s (%s, ekran %s): parlaklık %d/%d  -> DDC/CI çalışıyor"
              % (d.bus, d.name, d.description, d.device, value, top))
        ok = True
    except DisplayError as exc:
        print("  i2c-%d  %s: cevap yok (%s)" % (d.bus, d.name, exc))
    d.close()
if not displays:
    print("  Hiç harici monitör i2c hattı bulunamadı.")
if not ok:
    print("\n  DDC/CI'ya ulaşılamadı. Kontrol et: monitör menüsünde DDC/CI açık mı, kablo doğrudan mı?")
    import os
    if os.path.exists("/proc/driver/nvidia/version"):
        print("  NVIDIA kapalı sürücü var: 'bash install.sh --nvidia-i2c' ile kurup bilgisayarı yeniden başlat.")
PY

if [ "$WAS_RUNNING" -eq 1 ]; then
    (cd "$HOME" && setsid "$VENV/bin/python" "$APP/monitorosd.pyw" --hidden >/dev/null 2>&1 </dev/null &)
    echo
    echo "MonitorOSD yeni sürümle arka planda yeniden başlatıldı."
fi

echo
echo "Kuruldu. Başlatmak için uygulama menüsünden MonitorOSD'yi aç ya da:"
echo "  \"$VENV/bin/python\" \"$APP/monitorosd.pyw\""
