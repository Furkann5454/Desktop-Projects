# Live Desktop

Animated wallpapers for Linux (GNOME on X11). Windows is not supported. Plays videos, GIFs, images or live
scenes behind your windows, with a different wallpaper on each screen if you like,
and can match the quick settings panel colours to the wallpaper.

The interface is in English and Turkish (Settings → Language).

## Features

- Videos, GIFs and images as wallpaper, per screen or on all screens
- Playlist that changes the wallpaper on a timer, with shuffle
- Live scenes: a 3D solar system, an audio visualizer, any web page
- Brightness, contrast, saturation, blur and vignette effects; video sound
- Pauses by itself when a window covers the screen, on battery, while chosen apps
  are open, or while the screen is locked
- Panel colours from the wallpaper (needs the Open Bar GNOME extension)
- Saved looks: a wallpaper and panel colours stored together

The wallpaper list groups your files by how they compare with **your** screens
(sharp on all of them, on some, or lower resolution), so any file works on any
monitor.

## Solar system scene

`scenes/solar-system/` is a self-contained WebGL scene:

- Planets, Pluto and their moons with real maps, starting at their real positions
  of today, then moving in sped-up time
- Moon and planet shadows, eclipses, Saturn's ring shadows
- The Sun's corona and occasional flares; comet 2P/Encke
- 83,000 real stars (HYG catalogue) and a procedural nebula
- Click a planet or moon: the camera flies to it and an info panel opens

The settings are constants at the top of `scenes/solar-system/index.html`, each
with a comment. What is real data and what is illustrative is written in
`scenes/solar-system/SOURCES.md`.

## Requirements

- Linux with an **X11** session (Wayland is not supported: the wallpaper windows
  are set up through X11). On Ubuntu that means **Ubuntu 24.04 LTS**: Ubuntu
  25.10 and newer start GNOME only on Wayland, and 22.04 has no WebKitGTK 6.0. `echo $XDG_SESSION_TYPE` prints `x11` if you are in
  one. On Ubuntu, pick **Ubuntu on Xorg** with the gear button on the login screen.
- Python 3, GTK 4, libadwaita, WebKitGTK 6.0, GStreamer, python-xlib
- mpv (playback), ffmpeg (thumbnails, GIF conversion), yt-dlp (optional: adding
  videos from a link), git (optional: updating from the app)
- Optional: the [Open Bar](https://extensions.gnome.org/extension/6580/open-bar/)
  GNOME extension, only for the **Colors** tab (panel colours from the wallpaper).
  Install it from extensions.gnome.org or with the *Extension Manager* app. The
  rest of the app works without it.

## Install

```bash
git clone https://github.com/Furkann5454/Desktop-Projects.git
cd Desktop-Projects/Live-Desktop-Solar-System
./install.sh
```

`install.sh` installs the packages with apt, dnf or pacman (it asks for your
password), then adds Live Desktop to the application menu. On other systems
install the packages above yourself and run `./install.sh --no-deps`.
To remove it from the menu: `./install.sh --uninstall`.

You can also start it without installing: `python3 app/live_desktop.py`

Tested on Ubuntu 24.04 with GNOME. The package names for Fedora and Arch are
checked against their official repositories, but the app has not been run there.

## First start

Nothing changes on your desktop until you choose something. Pick the screen at
the top left, then click a thumbnail under **Videos** or **Images**, or open
**Live** for the solar system. When you close the window the app quits and your
old wallpaper and panel colours come back; to keep the wallpaper running, turn on
**Keep running when the window is closed** in Settings.

## Your own wallpapers

- **Add file** in the app adds videos and images from anywhere on your computer.
- Files you put into `examples/` are added to the list once. The six examples are
  only there to start with; delete them if you don't want them (sources and
  licenses: `examples/SOURCES.md`).
- **Add from link** uses yt-dlp for video sites. If downloads fail, your
  distribution's yt-dlp may be too old; install a newer one (for example with
  `pipx install yt-dlp`).
- Files downloaded with **Add from link** are kept in `~/.local/share/live-desktop/downloads`.
- Settings are stored in `~/.config/live-desktop/`.

## Updates

The current version is in `VERSION`; releases are tagged `live-desktop-vX.Y`.
When the app starts it checks GitHub for a newer release (this can be turned off in Settings). If you installed with
`git clone`, the **Update** button in Settings pulls the new version and restarts
the app; otherwise it opens the release page.

## Layout

```
app/        the app (Python, GTK 4)
scenes/     live scenes shipped with the app
examples/   example wallpapers
data/       desktop entry and icon
tests/      automated tests
```

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

They check the update version check, the wallpaper grouping for many screen
sizes, that every text has a Turkish translation, that the window opens in both
languages, and that the solar system scene loads in WebKitGTK without errors and
answers the music level. The window and scene tests need a graphical session
(they show a small window for a moment) and are skipped without one. Nothing on
your desktop changes: the window test uses its own settings folders.

## License

Code: free for noncommercial use; commercial use is not allowed (PolyForm
Noncommercial 1.0.0, `LICENSE`). The textures, star catalogue, library and example
wallpapers have their own licenses: `THIRD_PARTY.md`.
