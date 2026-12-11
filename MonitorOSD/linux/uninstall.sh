#!/usr/bin/env bash
# Removes MonitorOSD from Ubuntu.
#
#   bash uninstall.sh            removes the app, the menu entry, the GNOME hotkeys and the i2c rule;
#                                puts GNOME's Ctrl+Alt+↑/↓ shortcut back. The settings stay.
#   bash uninstall.sh --purge    also deletes ~/.config/monitorosd (config.json, learned.json, log).
set -euo pipefail

PURGE=0
[ "${1:-}" = "--purge" ] && PURGE=1

ROOT="$HOME/.local/share/monitorosd"
APP="$ROOT/app"
DATA="${XDG_CONFIG_HOME:-$HOME/.config}/monitorosd"

pkill -f "$APP/monitorosd.pyw" 2>/dev/null || true

if [ -x "$ROOT/venv/bin/python" ] && [ -e "$APP/hotkeys_linux.py" ]; then
    "$ROOT/venv/bin/python" -c "import sys; sys.path.insert(0, '$APP'); import hotkeys_linux; hotkeys_linux.remove_all()" \
        && echo "Deleted the MonitorOSD hotkeys in GNOME."
fi

BACKUP="$DATA/gnome-shortcut-backup.txt"
if [ -e "$BACKUP" ]; then
    while read -r key value; do
        gsettings set org.gnome.desktop.wm.keybindings "$key" "$value" && echo "$key restored: $value"
    done < "$BACKUP"
    rm -f "$BACKUP"
fi

rm -f "$HOME/.local/share/applications/monitorosd.desktop" "$HOME/.config/autostart/monitorosd.desktop"
rm -rf "$ROOT"
echo "Deleted the app files."

sudo rm -f /etc/udev/rules.d/60-monitorosd-i2c.rules /etc/modules-load.d/monitorosd-i2c.conf
sudo udevadm control --reload-rules
if [ -e /etc/modprobe.d/monitorosd-nvidia-i2c.conf ]; then
    sudo rm -f /etc/modprobe.d/monitorosd-nvidia-i2c.conf
    sudo update-initramfs -u
fi
echo "Removed the i2c rule (the Ubuntu packages that were installed are left in place)."

if [ "$PURGE" -eq 1 ]; then
    rm -rf "$DATA"
    echo "Deleted the settings: $DATA"
else
    echo "Kept the settings: $DATA"
fi
