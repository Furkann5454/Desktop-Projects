"""Çalışan MonitorOSD'ye mesaj gönderir (GNOME özel kısayolları bunu çalıştırır).

    python3 -S osdctl.py hotkey brightness_up
    python3 -S osdctl.py show

Hızlı açılsın diye sadece standart kütüphane; uygulama çalışmıyorsa sessizce çıkar.
"""

import os
import socket
import sys


def main():
    folder = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    path = os.path.join(folder, "monitorosd-%d.sock" % os.getuid())       # monitorosd.pyw ile aynı
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(1)
            client.connect(path)
            client.sendall((" ".join(sys.argv[1:]) + "\n").encode("utf-8"))
    except OSError:
        return 1                           # MonitorOSD çalışmıyor
    return 0


if __name__ == "__main__":
    sys.exit(main())
