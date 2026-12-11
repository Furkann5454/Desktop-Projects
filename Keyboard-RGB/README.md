# Keyboard RGB

Light effects for an RGB keyboard on Linux and Windows: 18 modes (static, breathing,
rainbow, fire, music, screen color, key-reactive effects and more), a live
preview of the keyboard that lights up the keys you press, and a glass-style
window with moving backgrounds. The effects color the whole keyboard at once.

The interface is in English and Turkish (**Settings > Language**).

## Which keyboards

The app does not talk to keyboards itself; it sends each frame's color to one
of these:

- **OpenRGB**, for every keyboard [OpenRGB](https://openrgb.org) supports:
  hundreds of USB keyboards and many laptops. OpenRGB must be installed and
  running with its SDK server on. The app finds it by itself and paints every
  device OpenRGB lists as a keyboard.
- **HP Victus 16 (16-s0xxx)** laptops directly, without OpenRGB (Linux only). Its single-zone
  keyboard light is written to the laptop's embedded controller (EC). This is
  done only on that exact model: on other laptops the same EC address controls
  other things, so the app never writes it there.

**Settings > Keyboards** lists every keyboard plugged into the computer, for
example a laptop's own keyboard and a USB keyboard next to it:

- Keyboards the app can light have a switch: turn off the ones that should not
  show the effects. A keyboard turned off is set to the default color once and
  then left alone.
- Keyboards with no known way to change their color are shown dimmed as *No
  light control*. If such a keyboard has RGB lighting, OpenRGB may support it.
- When OpenRGB is not running, the card says so, with a link to openrgb.org.

On Windows the card lists the keyboards OpenRGB knows; other keyboards are not
listed there. USB keyboards are matched to their OpenRGB device by USB vendor
and product ID.
Mice whose side buttons act as keys, and virtual keyboards (such as keyd's), are
not listed. Key presses for the reactive effects come from every keyboard.

If no keyboard can be lit, the window says *No RGB keyboard found*.

The preview has Turkish Q and US layouts, with or without a numpad
(**Settings > Layout**); the first start picks one from your keyboard layout.

## Requirements (Linux)

- Linux with systemd and Python 3 with GTK 3 (`python3-gi`, `gir1.2-gtk-3.0` on
  Ubuntu). Tested on Ubuntu 24.04 (GNOME, X11).
- For most keyboards: OpenRGB 0.5 or newer, with the SDK server started
  (`openrgb --server`, or **SDK Server > Start Server** in its window).
  OpenRGB needs its udev rules to reach keyboards without root; see
  https://openrgb.org/udev.
- Music mode: PipeWire (`pw-record`), the default on Ubuntu 22.10 and later.
- Screen color mode: an X11 session (Wayland does not let apps read the screen
  this way). Ubuntu 25.10 and newer have only Wayland, so this mode stays dark
  there; the other modes work.

## Install on Linux

```bash
git clone https://github.com/Furkann5454/Desktop-Projects.git
cd Desktop-Projects/Keyboard-RGB
bash install.sh
```

The script asks for your password once. It installs GTK 3 for Python if it is
missing (apt, dnf or pacman) and a small systemd service,
the *gate*, that runs as root: it forwards key presses (key codes only, never
text) for the reactive effects and the preview, and on the HP Victus 16 writes
the keyboard color. Its socket is open only to your user's group. Everything
else runs as your user from this folder; settings are saved in
`~/.config/keyboard-rgb/settings.json`.

Then open **Keyboard RGB** from the app menu.

- Uninstall: `bash install.sh --uninstall`
- After moving the folder or changing `keyboard_gate.py`, run `bash install.sh`
  again.

## Install on Windows

1. Install [OpenRGB](https://openrgb.org) and start its SDK server
   (**SDK Server > Start Server**; to have it on at every start, turn on its
   automatic start with the server in OpenRGB's settings).
2. Download `KeyboardRGB-windows.zip` from this repository's Releases (a
   `keyboard-rgb-v…` release), unpack it anywhere and open
   `KeyboardRGB\KeyboardRGB.exe`. Nothing else needs to be installed; GTK is
   inside the folder.

Settings are saved in `%APPDATA%\keyboard-rgb`. *Run in background* adds the
app to your user's startup programs (the registry's Run key). Key presses for
the reactive effects come from a keyboard hook that needs no admin rights.
The same commands as on Linux work with `KeyboardRGB.exe status`, and so on.

On Windows:

- The music mode follows Windows' own level meter of the default speakers
  (nothing is recorded); with no speakers it says *No sound output found*.
- The screen color mode has not been tested.
- The package is checked on every change by an automatic test on Windows
  (GitHub Actions): the app starts, its service answers, a key press reaches
  the window, and a picture of the window is saved. It has not yet been used
  with a real keyboard through OpenRGB on Windows.

## Use

- Click a mode card, or press 1-9 and 0 for the first ten modes.
- **Colors**: the main and second color (used by the modes that show them),
  presets, and solid colors that switch to *Static*.
- **Settings**: light on/off (Space), speed, brightness, the default color the
  keyboard returns to when the window closes, run in background, language,
  layout, which keyboards show the effects, and the window background.
- **App** switch at the top: when off, the app writes the default color once
  and then leaves the keyboard alone.
- *Run in background*: closing the window keeps the effects running, and the
  app starts hidden at login.

Command line (with the app installed):

```bash
./keyboard_rgb.py status
./keyboard_rgb.py mode rainbow
./keyboard_rgb.py next
./keyboard_rgb.py color ff0078 00c8ff
./keyboard_rgb.py speed 70
./keyboard_rgb.py brightness 40
```

## How it works

| File | Runs as | Does |
| --- | --- | --- |
| `keyboard_rgb.py` | you | the window and the command line |
| `keyboard_rgbd.py` | you | makes the effects (30 frames a second) and sends the color to OpenRGB and the gate |
| `keyboard_gate.py` | root | forwards key presses; writes the color on the HP Victus 16 |
| `install.sh` | you (asks for sudo) | embeds the gate in a systemd unit, adds the menu entry |

On Windows `KeyboardRGB.exe` is the window, and `KeyboardRGB.exe --service` the
service; there is no gate. The package is built by
[`.github/workflows/keyboard-rgb-windows.yml`](../.github/workflows/keyboard-rgb-windows.yml)
with MSYS2's GTK and PyInstaller.

The effects run only while the window is open (or hidden with *Run in
background*); when it closes, the keyboard returns to the default color.

## Adding another HP laptop

If your laptop keeps its keyboard color at the same EC addresses (0x08, 0x09,
0x0A for red, green, blue), its model name (from
`/sys/class/dmi/id/product_name`) can be added to `EC_MODELS` in
`keyboard_gate.py`. Do this only after checking it on that model: writing the
wrong EC address can change fan or battery settings.

## Known limits

- The OpenRGB connection was tested with OpenRGB 1.1 and its debug (simulated)
  keyboards, not yet with a real keyboard through OpenRGB.
- One color for the whole keyboard; no per-key effects.
- The OpenRGB connection uses OpenRGB's SDK protocol version 0 and puts each
  keyboard into its custom (direct) mode. While the app runs, OpenRGB's own
  effects on those keyboards are overridden.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

They need no keyboard, no OpenRGB and no window: every text has a Turkish
translation, the window and the service list the same modes, backgrounds and
layouts, the preview keys do not overlap, keyboards are found in
`/proc/bus/input/devices` (a laptop's own and a USB keyboard; not a mouse with
keys or a virtual keyboard), and the music mode's level and beats. They run on
Ubuntu and Windows on every change (GitHub Actions); the Windows build also
runs the packaged app's self-test.

The version is in `VERSION`; releases are tagged `keyboard-rgb-vX.Y`.

## License

Free for noncommercial use; commercial use is not allowed. PolyForm
Noncommercial 1.0.0, see [LICENSE](LICENSE). The mode icons are Google's Noto Animated Emoji
under CC BY 4.0, see [icons/LICENSE.md](icons/LICENSE.md).
