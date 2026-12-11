#!/usr/bin/env bash
# MonitorOSD'yi Ubuntu'dan kaldırır.
#
#   bash uninstall.sh            uygulamayı, menü kaydını, GNOME kısayollarını ve i2c kuralını kaldırır;
#                                GNOME'un Ctrl+Alt+↑/↓ kısayolunu eski haline getirir. Ayarlar kalır.
#   bash uninstall.sh --purge    ayrıca ~/.config/monitorosd (config.json, ogrenilen.json, günlük) silinir.
set -euo pipefail

PURGE=0
[ "${1:-}" = "--purge" ] && PURGE=1

ROOT="$HOME/.local/share/monitorosd"
APP="$ROOT/app"
DATA="${XDG_CONFIG_HOME:-$HOME/.config}/monitorosd"

pkill -f "$APP/monitorosd.pyw" 2>/dev/null || true

if [ -x "$ROOT/venv/bin/python" ] && [ -e "$APP/hotkeys_linux.py" ]; then
    "$ROOT/venv/bin/python" -c "import sys; sys.path.insert(0, '$APP'); import hotkeys_linux; hotkeys_linux.remove_all()" \
        && echo "GNOME'daki MonitorOSD kısayolları silindi."
fi

BACKUP="$DATA/gnome-kisayol-yedek.txt"
if [ -e "$BACKUP" ]; then
    while read -r key value; do
        gsettings set org.gnome.desktop.wm.keybindings "$key" "$value" && echo "$key geri yüklendi: $value"
    done < "$BACKUP"
    rm -f "$BACKUP"
fi

rm -f "$HOME/.local/share/applications/monitorosd.desktop" "$HOME/.config/autostart/monitorosd.desktop"
rm -rf "$ROOT"
echo "Uygulama dosyaları silindi."

sudo rm -f /etc/udev/rules.d/60-monitorosd-i2c.rules /etc/modules-load.d/monitorosd-i2c.conf
sudo udevadm control --reload-rules
if [ -e /etc/modprobe.d/monitorosd-nvidia-i2c.conf ]; then
    sudo rm -f /etc/modprobe.d/monitorosd-nvidia-i2c.conf
    sudo update-initramfs -u
fi
echo "i2c kuralı kaldırıldı (kurulan Ubuntu paketleri yerinde bırakıldı)."

if [ "$PURGE" -eq 1 ]; then
    rm -rf "$DATA"
    echo "Ayarlar silindi: $DATA"
else
    echo "Ayarlar korundu: $DATA"
fi
