#!/usr/bin/env bash
# Installs Keyboard RGB on Linux. In the Keyboard-RGB folder:  bash install.sh
# Uninstall:  bash install.sh --uninstall
#
# Every file of the app stays in this folder and runs from here; settings are
# in ~/.config/keyboard-rgb. Outside this folder only these are created:
#   /etc/systemd/system/keyboard-rgb-gate.service  owned by root. It holds an
#       embedded copy of keyboard_gate.py: the small root gate that forwards
#       key presses and, on supported HP Victus laptops, writes the keyboard
#       color. Root runs nothing from your home folder.
#   ~/.local/share/applications/keyboard-rgb.desktop  menu entry
#   ~/.config/autostart/keyboard-rgb.desktop  while "Run in background" is on
#
# Run this again after changing keyboard_gate.py; other files need only the
# window to be reopened.
set -e
if [ "$(id -u)" = 0 ]; then
    echo "Run it without sudo: bash install.sh (it asks for sudo when needed)"; exit 1
fi
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UNIT=/etc/systemd/system/keyboard-rgb-gate.service
MENU="$HOME/.local/share/applications/keyboard-rgb.desktop"

if [ "$1" = "--uninstall" ]; then
    sudo systemctl disable --now keyboard-rgb-gate.service 2>/dev/null || true
    sudo rm -f "$UNIT"
    sudo systemctl daemon-reload
    rm -f "$MENU" "$HOME/.config/autostart/keyboard-rgb.desktop"
    pkill -f 'python3.*[k]eyboard_rgbd\.py' || true
    echo "Uninstalled. The files in this folder and ~/.config/keyboard-rgb were left alone."
    exit 0
fi

# The window needs GTK 3 for Python: install it if it is missing
has_gtk() { python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null; }
if ! has_gtk; then
    echo "Installing GTK 3 for Python..."
    if command -v apt-get >/dev/null; then
        sudo apt-get install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0
    elif command -v dnf >/dev/null; then
        sudo dnf install -y python3-gobject python3-cairo gtk3
    elif command -v pacman >/dev/null; then
        sudo pacman -S --needed --noconfirm python-gobject python-cairo gtk3
    fi
    if ! has_gtk; then
        echo "GTK 3 for Python is still missing. Install python3-gi and GTK 3 with your"
        echo "package manager, then run this script again."
        exit 1
    fi
fi

chmod +x "$DIR/keyboard_rgb.py" "$DIR/keyboard_rgbd.py"

GATE="$(base64 -w0 "$DIR/keyboard_gate.py")"
sudo tee "$UNIT" >/dev/null <<EOF
# Keyboard RGB gate. Source: $DIR/keyboard_gate.py
# (embedded below as base64; root runs nothing from the user's folder)
[Unit]
Description=Keyboard RGB gate (key presses, HP Victus keyboard color)
After=local-fs.target

[Service]
Environment=KEYBOARD_RGB_GID=$(id -g)
ExecStart=/usr/bin/python3 -I -c "import base64; exec(base64.b64decode('$GATE'))"
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF
sudo chmod 644 "$UNIT"
sudo systemctl daemon-reload
sudo systemctl enable keyboard-rgb-gate.service >/dev/null
sudo systemctl restart keyboard-rgb-gate.service

# A running window or service of an older copy: close it, the window starts
# the service itself on its next start
pkill -f 'python3.*[k]eyboard_rgbd\.py' || true
pkill -f 'python3.*[k]eyboard_rgb\.py' || true

mkdir -p "$(dirname "$MENU")"
cat > "$MENU" <<EOF
[Desktop Entry]
Name=Keyboard RGB
Name[tr]=Klavye RGB
Comment=Keyboard light effects
Comment[tr]=Klavye ışık efektleri
Exec="$DIR/keyboard_rgb.py"
Icon=$DIR/keyboard-rgb.png
StartupWMClass=keyboard_rgb.py
Type=Application
Categories=Settings;
EOF
# With "Run in background" on, point the autostart file to this folder too
if [ -f "$HOME/.config/autostart/keyboard-rgb.desktop" ]; then
    sed -i -e "s|^Exec=.*|Exec=\"$DIR/keyboard_rgb.py\" --background|" \
        -e "s|^Icon=.*|Icon=$DIR/keyboard-rgb.png|" "$HOME/.config/autostart/keyboard-rgb.desktop"
fi

echo "Installed. Find 'Keyboard RGB' in the app menu."
if [ "$(cat /sys/class/dmi/id/product_name 2>/dev/null)" != "Victus by HP Gaming Laptop 16-s0xxx" ] \
        && ! command -v openrgb >/dev/null; then
    echo
    echo "This computer is not a supported HP Victus, so the colors go through OpenRGB."
    echo "Install OpenRGB (https://openrgb.org) and start it with its SDK server on"
    echo "(openrgb --server, or SDK Server > Start Server in its window)."
fi
