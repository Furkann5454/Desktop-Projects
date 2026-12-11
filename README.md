# Desktop Projects

Desktop projects by Furkann5454, one folder each.

| Project | What it is |
|---|---|
| [Live-Desktop-Solar-System](Live-Desktop-Solar-System/) | Animated wallpapers for GNOME on X11, with a 3D solar system scene |
| [MonitorOSD](MonitorOSD/) | A panel for the external monitor's own settings (DDC/CI), laptop brightness and screen layout |
| [Keyboard-RGB](Keyboard-RGB/) | Light effects for RGB keyboards (through OpenRGB, or directly on the HP Victus 16 on Linux), with a live keyboard preview |

## Which systems

| Project | Ubuntu | Windows |
|---|---|---|
| Live Desktop | 24.04 LTS (tested) | no |
| MonitorOSD | 24.04 LTS (tested); 22.04 and newer expected | 10 and 11 |
| Keyboard RGB | 24.04 LTS (tested); 22.04 and newer expected | 10 and 11 (64-bit) |

- **Live Desktop** puts its wallpaper windows under the desktop through X11, and
  its live scenes run in WebKitGTK. Ubuntu 25.10 and newer (26.04 LTS included)
  start GNOME only on Wayland, where an app cannot place windows that way;
  Ubuntu 22.04 has no WebKitGTK 6.0. That leaves Ubuntu 24.04 LTS with the
  *Ubuntu on Xorg* session. WebKitGTK does not exist for Windows and Windows
  needs another way to draw under the desktop icons, so a Windows version
  would be a new app rather than a port.
- **MonitorOSD** was first written for Windows and then brought to Ubuntu.
  Since then its shared code has changed; the Windows build is checked on every
  change by an automatic test on Windows (it starts and runs; there is no
  monitor to talk to there), not yet again on a PC with a monitor.
- **Keyboard RGB**: on Ubuntu 25.10 and newer (Wayland) everything works except
  the screen color mode, which needs X11. Its music mode needs PipeWire
  (Ubuntu 22.10 and newer).
- On Fedora and Arch, Live Desktop's installer and tests were run in
  containers, not on a real desktop.

Every app has an English and a Turkish interface. Each project's README has its
install steps. Ready-made Windows packages are attached to the
[releases](https://github.com/Furkann5454/Desktop-Projects/releases).

## License

The projects are free for personal and other noncommercial use; **commercial
use is not allowed**. Each project's code is under the
[PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0)
(`LICENSE`, the same in each project folder). Keyboard RGB's mode icons
are Google's Noto Animated Emoji (CC BY 4.0), see its
[icons/LICENSE.md](Keyboard-RGB/icons/LICENSE.md). Live Desktop also ships
textures, star data and example wallpapers made by others, under their own
licenses: see its [THIRD_PARTY.md](Live-Desktop-Solar-System/THIRD_PARTY.md).
