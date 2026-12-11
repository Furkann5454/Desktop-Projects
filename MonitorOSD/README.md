# MonitorOSD

A desktop panel for your external monitor's own settings: brightness, contrast,
input source, colour temperature, RGB gain, sharpness, volume, OSD language and
more, without reaching for the buttons on the back of the monitor. It talks to
the monitor over DDC/CI. It also covers the laptop screen, the refresh rate and
the screen layout (laptop only, duplicate, extend, external only).

Runs on Ubuntu (GNOME) and Windows 10 and 11. It was first written for
Windows and then brought to Ubuntu; this version is checked on Windows by an
automatic test (see *Tested*). The
interface is in English and Turkish (tray menu **Language**).

## Features

- Monitor settings over DDC/CI. The app reads the monitor's capabilities string
  and shows only the settings, input sources, colour temperatures and languages
  that monitor reports. Refresh rates and resolutions come from the OS, so any
  resolution and refresh rate works.
- Several monitors: each monitor that answers over DDC/CI gets its own tab in
  the panel title. The hotkeys and profiles work on the monitor selected there.
- Laptop screen brightness
- Refresh rate and screen layout (GNOME's Super+P / Windows' Win+P choices; the
  layout choices show for a laptop with one monitor)
- Profiles: saved sets of values (for example Day, Night, Film), one click or a
  hotkey to switch
- Hotkeys: Ctrl+Alt+↑/↓ brightness, Ctrl+Alt+P next profile
- Tray icon; the panel opens and closes from it
- Safe input switching: after switching to an input with no picture, the app
  switches back by itself unless you press Ctrl+Alt+Enter to keep it

## Requirements

- A monitor with DDC/CI turned on (usually in the monitor's own menu, often on by
  default). Laptop panels do not use DDC/CI; the app controls them through the OS.
- Python 3 with Tk
- **Ubuntu**: GNOME (tested on Ubuntu 24.04, GNOME 46, X11). The tray icon needs
  the *AppIndicator* extension, which Ubuntu enables by default.
- **Windows**: Windows 10 or 11 (Python 3 from python.org only when you run it
  from the source code)

## Install

```bash
git clone https://github.com/Furkann5454/Desktop-Projects.git
cd Desktop-Projects/MonitorOSD
```

**Ubuntu**

```bash
bash install.sh
```

The script asks for your password once: it installs the packages with apt, turns
on the `i2c-dev` module and adds a udev rule so your user can talk to the
monitor without root. It copies the app to `~/.local/share/monitorosd`, adds it
to the application menu and registers the hotkeys. GNOME uses Ctrl+Alt+↑/↓ for
switching workspaces; the script frees them and saves the old binding in
`~/.config/monitorosd/gnome-shortcut-backup.txt`.

- `bash install.sh --autostart` also starts it in the background when you log in.
- `bash install.sh --nvidia-i2c` is for NVIDIA's proprietary driver when DDC/CI does
  not answer.
- To remove it: `bash ~/.local/share/monitorosd/app/linux/uninstall.sh`
  (add `--purge` to delete the settings too).

**Windows**

The easiest way: download `MonitorOSD-windows.zip` from this repository's
Releases (a `monitorosd-v…` release), unpack it into a folder of your own (for
example Documents) and open `MonitorOSD\MonitorOSD.exe`. No Python is needed;
the settings and the log are kept in that folder.

From the source code instead: double-click `windows\install.bat`, or run it from
a terminal. It needs Python 3 from python.org, installs pystray and
Pillow with pip and adds MonitorOSD to the Start menu.
`windows\install.bat --autostart` also starts it at login;
`windows\install.bat --uninstall` removes the shortcuts.

## Settings

The tray menu has **Open settings file (config.json)**. The file is at
`~/.config/monitorosd/config.json` on Ubuntu and next to `monitorosd.pyw` on
Windows. It holds the profiles, hotkeys and panel options. Each key has a comment
in `config.py`.

- `inputs`: empty by default, so the input sources come from the monitor. To
  name them yourself: `[{"name": "PC", "value": 15}, {"name": "Console", "value": 17}]`
  (MCCS values: 15 DisplayPort 1, 16 DisplayPort 2, 17 HDMI 1, 18 HDMI 2).
- `language`: `"auto"` (follows the system language), `"en"` or `"tr"`. The tray
  menu **Language** sets it and restarts the app.
- `laptop_side`: on Ubuntu, which side of the monitor the laptop screen goes when
  you pick *Extend* (`"left"` or `"right"`).

## Monitor-specific data

Everything a monitor reports about itself is read at run time. `models.py` holds
the few things a monitor cannot report: a colour temperature table that does not
follow the standard, refresh rates the current cable may not offer, and the
monitor's own OSD menu for the learning tool. It has an entry for the Gigabyte
G27Q20; add your model there if it needs one.

The learning tool (`learn.py`, tray menu **Learn monitor settings…**) finds the
DDC/CI codes for menu settings that are not in the MCCS standard, such as
Overdrive or Black Equalizer. It only reads from the monitor while you change the
setting with the monitor's own buttons. It appears only for models whose menu is
listed in `models.py`.

## Tested

- Ubuntu 24.04, GNOME 46, X11, with a Gigabyte G27Q20 over HDMI and a laptop
  with an AMD GPU: all settings read, brightness and hotkeys, refresh rate,
  laptop brightness, tray menu, capabilities string, English and Turkish
  interface and switching between them.
- **Not tested:** Wayland, other monitor models, more than one monitor on real
  hardware (checked with simulated monitors only), the learning tool on Linux,
  switching the screen layout for real (the layouts were only checked with
  GNOME's verify-only mode), switching inputs.
- **Windows:** the app was first written for Windows and ran there; the shared
  code changed since (capabilities, models) and this version has not yet been
  used again on a PC with a monitor. On every change an automatic test on Windows
  (GitHub Actions, `.github/workflows/monitorosd-windows.yml`, no DDC/CI
  monitor there) runs the tests and checks that the app and the packaged exe
  start and keep running.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

They need no monitor and do not touch your settings: the capabilities string
parser and the pages built from it, config.json checks, hotkey names, that every
text has a Turkish translation, and the controller with several simulated
monitors (each found, selected and written to on its own).

## Problems

Open an issue on GitHub with your monitor model, your system and the log file
`monitorosd.log` (in `~/.config/monitorosd` on Ubuntu, next to `monitorosd.pyw`
on Windows). The log holds monitor models and settings; error lines can contain
folder paths with your user name, so look it over before you share it.

## License

Free for noncommercial use; commercial use is not allowed. PolyForm
Noncommercial 1.0.0, see [LICENSE](LICENSE).
