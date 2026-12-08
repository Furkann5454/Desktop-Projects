#!/bin/sh
# Installs Live Desktop for the current user:
#   ./install.sh              installs the dependencies (asks for sudo) and adds
#                             the app to the application menu
#   ./install.sh --no-deps    only adds the app to the menu
#   ./install.sh --uninstall  removes it from the menu (settings are kept)
set -e
root=$(cd "$(dirname "$0")" && pwd)
id=io.github.furkann5454.LiveDesktop
data="${XDG_DATA_HOME:-$HOME/.local/share}"
apps="$data/applications"
icons="$data/icons/hicolor/scalable/apps"

if [ "$1" = "--uninstall" ]; then
    rm -f "$apps/$id.desktop" "$icons/live-desktop.svg"
    update-desktop-database "$apps" 2>/dev/null || true
    echo "Removed from the application menu. Settings are in ~/.config/live-desktop,"
    echo "downloads in $data/live-desktop; delete them by hand if you like."
    exit 0
fi

if [ "$1" != "--no-deps" ]; then
    if command -v apt-get >/dev/null; then
        sudo apt-get install -y python3-gi python3-gi-cairo python3-xlib \
            gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-webkit-6.0 \
            gir1.2-gst-plugins-base-1.0 gstreamer1.0-plugins-good \
            mpv ffmpeg yt-dlp git
    elif command -v dnf >/dev/null; then
        # mpv comes from RPM Fusion on Fedora.
        sudo dnf install -y python3-gobject python3-xlib gtk4 libadwaita \
            webkitgtk6.0 gstreamer1-plugins-base gstreamer1-plugins-good \
            mpv ffmpeg-free yt-dlp git
    elif command -v pacman >/dev/null; then
        sudo pacman -S --needed --noconfirm python-gobject python-xlib gtk4 \
            libadwaita webkitgtk-6.0 gst-plugins-base gst-plugins-good \
            mpv ffmpeg yt-dlp git
    else
        echo "Unknown package manager: install the packages listed in README.md," \
             "then run ./install.sh --no-deps" >&2
        exit 1
    fi
fi

mkdir -p "$apps" "$icons"
sed "s|@APP_DIR@|$root/app|" "$root/data/$id.desktop" > "$apps/$id.desktop"
cp "$root/data/live-desktop.svg" "$icons/live-desktop.svg"
update-desktop-database "$apps" 2>/dev/null || true
gtk-update-icon-cache -q -t "$data/icons/hicolor" 2>/dev/null || true
echo "Installed. Open “Live Desktop” from the application menu."
