# To do

Open work on Live Desktop, roughly in the order we plan to do it. Tick an item
when it is done and write what was found next to it.

- [ ] **Test with two real screens.** Plug in the external monitor and check the
  wallpaper groups ("sharp on all / some of your screens"), the screen menus, the
  solar system on the chosen screen and the "may look soft" notice. So far this
  was only tried with a simulated second screen.
- [x] **Review the Turkish texts.** Done: a few wordings fixed (Dizüstü ekranı, Kırparak doldur, the covered-screen pause, Ariel); `tests/test_i18n.py` checks every text has a translation. The app's Turkish translations
  (`app/i18n.py`, ~150 texts) and the Turkish info panel of the solar system
  (`PLANET_INFO` / `MOON_INFO` in `scenes/solar-system/index.html`).
- [x] **Test the Sun's music pulse.** `tests/test_scene.py` checks that the scene asks for the level on the "music" channel and that a level moves the pulse, and that the audio level pipeline reports levels. Not yet watched with real music playing. Play music and check that the Sun pulses;
  the message names between the app and the scene were fixed but never tried.
- [x] **Mention Open Bar in the README.** Done (Requirements). The Colors tab needs the Open Bar GNOME
  extension; say where to get it and that the rest of the app works without it.
- [ ] **Test the Update button end to end.** Needs a newer release than the
  installed one, and the repository must be reachable (see "make public").
- [ ] **Make the repository public** when it is ready to share. Ready since 2026-12-11: no personal data or secrets in the files or history, noncommercial license, no file over 100 MB; waiting for the owner. Until then nobody
  else can install it and the update check finds nothing. Only when the owner says so.
- [x] **Run it on Fedora and Arch.** Done in containers (Fedora 45, Arch): the install.sh package lists install, `WebKit-6.0.typelib` is there, and the tests pass, including the window in both languages and the scene in WebKitGTK on a virtual X display. Not run on a real Fedora/Arch desktop. The package names in `install.sh` are checked,
  but the app has only been run on Ubuntu 24.04 (GNOME, X11). A virtual machine
  is enough. Check that Fedora's `webkitgtk6.0` provides `WebKit-6.0.typelib`.
- [x] **Add automated tests.** Done: `tests/` (see README, Tests); they run on Ubuntu 24.04 on every change (`.github/workflows/tests-ubuntu.yml`, window and scene on a virtual X display). At least: the app window builds in both languages,
  wallpaper grouping for several screen sizes, the update version check, and the
  scene loads without errors in WebKitGTK.
- [ ] **Keep the repository small.** Now about 50 MB in all; the largest file is an 11 MB example video. Files stay in git history even after they are
  deleted; decide how large files (videos, textures) are added from now on, for
  example with Git LFS or as release downloads.
- [ ] **Wayland support.** More urgent now: Ubuntu 25.10 and newer (26.04 LTS included) start GNOME only on Wayland, so the app runs only on Ubuntu 24.04 LTS. The wallpaper windows are set up through X11, so the app
  needs an X11 session; Ubuntu and Fedora start with Wayland by default. Large
  piece of work; only if the app should reach more people.
