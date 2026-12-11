"""Sends a message to the running MonitorOSD (the GNOME custom shortcuts run this).

    python3 -S osdctl.py hotkey brightness_up
    python3 -S osdctl.py show

Only the standard library so it starts fast; quits quietly if the app is not running.
"""

import os
import socket
import sys


def main():
    folder = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    path = os.path.join(folder, "monitorosd-%d.sock" % os.getuid())       # same as monitorosd.pyw
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(1)
            client.connect(path)
            client.sendall((" ".join(sys.argv[1:]) + "\n").encode("utf-8"))
    except OSError:
        return 1                           # MonitorOSD is not running
    return 0


if __name__ == "__main__":
    sys.exit(main())
