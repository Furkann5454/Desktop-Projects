#!/usr/bin/env bash
# MonitorOSD — install on Ubuntu (GNOME).
#
#   bash install.sh                 install / update
#   bash install.sh --autostart     also start in the background at login
#   bash install.sh --nvidia-i2c    also add the i2c setting if DDC/CI does not work with NVIDIA's driver
#
# What it does:
#   1. Installs the Ubuntu packages it needs (Tk, Pillow, GTK/AppIndicator, python3-venv).
#   2. Turns on the i2c-dev module for DDC/CI and adds a udev rule that gives the logged-in user access
#      to the graphics cards' i2c buses only (so the monitor can be reached without root).
#   3. Copies the app to ~/.local/share/monitorosd and installs pystray into its own virtual environment.
#   4. Adds MonitorOSD to the application menu. Settings: ~/.config/monitorosd (created with the
#      defaults at first start).
#   5. Removes GNOME's Ctrl+Alt+↑/↓ (switch workspace) shortcut so MonitorOSD's brightness hotkey can
#      work; the old one is saved to ~/.config/monitorosd/gnome-shortcut-backup.txt and uninstall.sh
#      puts it back.
set -euo pipefail

AUTOSTART=0
NVIDIA_FIX=0
for arg in "$@"; do
    case "$arg" in
        --autostart) AUTOSTART=1 ;;
        --nvidia-i2c) NVIDIA_FIX=1 ;;
        *) echo "Unknown option: $arg"; exit 2 ;;
    esac
done

if [ "$(id -u)" -eq 0 ]; then
    echo "Run this script as your own user, not with sudo (it asks for sudo when it needs it)."
    exit 1
fi

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"          # the MonitorOSD folder
ROOT="$HOME/.local/share/monitorosd"
APP="$ROOT/app"
VENV="$ROOT/venv"
DATA="${XDG_CONFIG_HOME:-$HOME/.config}/monitorosd"

step() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }

step "Ubuntu packages"
sudo apt-get update -qq
sudo apt-get install -y python3 python3-venv python3-tk python3-pil python3-pil.imagetk python3-gi \
    gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 gnome-shell-extension-appindicator pulseaudio-utils

step "DDC/CI access (i2c)"
echo i2c-dev | sudo tee /etc/modules-load.d/monitorosd-i2c.conf >/dev/null
sudo modprobe i2c-dev
# Only the i2c buses of graphics cards (PCI class 0x0300xx / 0x0302xx / 0x0380xx); other i2c devices
# such as RAM or sensors get no access. "uaccess": access for the user logged in at the time.
sudo tee /etc/udev/rules.d/60-monitorosd-i2c.rules >/dev/null <<'RULES'
SUBSYSTEM=="i2c-dev", KERNEL=="i2c-[0-9]*", ATTRS{class}=="0x0300*", TAG+="uaccess"
SUBSYSTEM=="i2c-dev", KERNEL=="i2c-[0-9]*", ATTRS{class}=="0x0302*", TAG+="uaccess"
SUBSYSTEM=="i2c-dev", KERNEL=="i2c-[0-9]*", ATTRS{class}=="0x0380*", TAG+="uaccess"
RULES
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=i2c-dev --action=add
sudo udevadm settle || true

if [ "$NVIDIA_FIX" -eq 1 ]; then
    step "NVIDIA i2c setting"
    # Software i2c for a known DDC/CI problem with NVIDIA's proprietary driver. Takes effect after a restart.
    echo 'options nvidia NVreg_RegistryDwords=RMUseSwI2c=0x01;RMI2cSpeed=100' \
        | sudo tee /etc/modprobe.d/monitorosd-nvidia-i2c.conf >/dev/null
    sudo update-initramfs -u
    echo "Takes effect after you restart the computer."
fi

step "App files -> $APP"
# On an update the running copy must not keep the old code or talk on i2c during the monitor test.
WAS_RUNNING=0
if pgrep -f "^$VENV/bin/python $APP/monitorosd.pyw" >/dev/null 2>&1; then
    WAS_RUNNING=1
    pkill -f "^$VENV/bin/python $APP/monitorosd.pyw" || true
    sleep 1
    echo "Stopped the running MonitorOSD; it starts again after the install."
fi
mkdir -p "$APP/linux"
for file in "$SRC"/*.py "$SRC"/monitorosd.pyw "$SRC"/*.ico; do
    cp -f "$file" "$APP/"
done
cp -f "$SRC/linux/osdctl.py" "$SRC/linux/monitorosd.png" "$SRC/linux/uninstall.sh" "$APP/linux/"
rm -rf "$APP/__pycache__"

step "Python environment (pystray)"
if [ ! -x "$VENV/bin/python" ]; then
    python3 -m venv --system-site-packages "$VENV"
fi
"$VENV/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade pystray

step "Settings -> $DATA"
mkdir -p "$DATA"
if [ -e "$DATA/config.json" ]; then
    echo "Keeping the existing settings."
else
    echo "Created with the default settings at first start."
fi

step "GNOME workspace shortcut (Ctrl+Alt+↑/↓)"
if gsettings list-schemas 2>/dev/null | grep -qx org.gnome.desktop.wm.keybindings; then
    BACKUP="$DATA/gnome-shortcut-backup.txt"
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
    echo "GNOME not found; outside GNOME the hotkeys cannot be registered automatically (see README.md)."
fi

step "Application menu"
mkdir -p "$HOME/.local/share/applications"
DESKTOP="$HOME/.local/share/applications/monitorosd.desktop"
cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=MonitorOSD
Comment=The monitor's OSD settings (DDC/CI)
Exec="$VENV/bin/python" "$APP/monitorosd.pyw"
Icon=$APP/linux/monitorosd.png
Terminal=false
Categories=Settings;HardwareSettings;
StartupNotify=false
EOF
if [ "$AUTOSTART" -eq 1 ]; then
    mkdir -p "$HOME/.config/autostart"
    sed 's|monitorosd.pyw"$|monitorosd.pyw" --hidden|' "$DESKTOP" > "$HOME/.config/autostart/monitorosd.desktop"
    echo "Starts in the background at login."
fi
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

step "Monitor test (read only)"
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
        print("  i2c-%d  %s (%s, screen %s): brightness %d/%d  -> DDC/CI works"
              % (d.bus, d.name, d.description, d.device, value, top))
        ok = True
    except DisplayError as exc:
        print("  i2c-%d  %s: no answer (%s)" % (d.bus, d.name, exc))
    d.close()
if not displays:
    print("  No i2c bus with an external monitor found.")
if not ok:
    print("\n  Could not reach DDC/CI. Check: is DDC/CI on in the monitor's menu, is the cable connected directly?")
    import os
    if os.path.exists("/proc/driver/nvidia/version"):
        print("  NVIDIA's proprietary driver is in use: install with 'bash install.sh --nvidia-i2c' and restart.")
PY

if [ "$WAS_RUNNING" -eq 1 ]; then
    (cd "$HOME" && setsid "$VENV/bin/python" "$APP/monitorosd.pyw" --hidden >/dev/null 2>&1 </dev/null &)
    echo
    echo "MonitorOSD was started again in the background with the new version."
fi

echo
echo "Installed. To start it, open MonitorOSD from the application menu, or run:"
echo "  \"$VENV/bin/python\" \"$APP/monitorosd.pyw\""
