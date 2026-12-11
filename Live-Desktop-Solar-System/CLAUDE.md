# Notes for Claude

Live Desktop: a GTK 4 app (`app/`) that shows animated wallpapers on GNOME/X11, and
a WebGL solar system scene (`scenes/solar-system/index.html`, single file).

## Rules

- Everything in the repository is in English (code, comments, file names, docs).
  User-facing app text is English in the code and translated in `app/i18n.py`;
  scene text is in `TEXT`, `PLANET_INFO` and `MOON_INFO` in `index.html` (`?lang=tr`).
- Nothing may depend on one machine: no fixed screen sizes, no personal paths.
- New textures, data or example files: add their source and license to the
  matching `SOURCES.md`.
- Never open the scene in a browser to test it; test it in the app (WebKitGTK).
- This folder is one project in the Desktop-Projects repository. The version is in
  `VERSION`; its releases are tagged `live-desktop-vX.Y` on GitHub.

## Testing

- Run the tests with `python3 -m unittest discover -s tests -t .` (the window and
  scene tests show a small window for a moment; nothing on the desktop changes).
- Start the app with `setsid nohup python3 app/live_desktop.py < /dev/null &`.
- Find running copies with `ps -eo pid,args | grep -E "[l]ive_desktop.py|[w]ebbg.py"`
  and stop them by PID; `pgrep -f` matches the shell's own command line.
- Which screen shows what: `~/.config/live-desktop/config.json`.
