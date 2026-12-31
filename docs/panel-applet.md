---
lang: en
title: "Panel applet (KDE Plasma)"
parent: Desktop integration
nav_order: 3
---

# Panel applet (KDE Plasma)

For an always-present mic icon in your panel. The applet is a pure control — it runs inside `plasmashell` (no extra process) and drives `tays status --json` / `tays toggle` / `tays cancel` / `tays monitor` as short-lived commands:

- **Grey mic icon** while stopped, **red** while the session is live.
- **Left-click** — a compact control: the status (model + where it runs — GPU name, or the CPU name on CPU), Start/Stop plus **Cancel** while the session is live, a **Monitor** button, and a Settings gear (the app version is in the corner — beside a source-first label when a checkout is wired, in warning colour when the wiring disagrees with the running install; see [source-first wiring](install-source.md#source-first-wiring)); if an action fails, the popup says why instead of doing nothing.
- **Right-click** — Start/Stop (flips with the live state), Cancel dictation (only while a session runs — it discards the session where Stop finalises it), Monitor, Settings.

The status poll is adaptive (#440): every two seconds while a session runs, every fifteen while stopped. An action issued from the applet refreshes the status immediately, so only changes made elsewhere (e.g. a session stopped from another terminal) wait for the next poll.

`tays setup` installs it automatically on KDE Plasma — the desktop is detected from `XDG_CURRENT_DESKTOP` / `XDG_SESSION_DESKTOP`, falling back to `plasmashell` presence — alongside the tray autostart and menu entries. The applet sources ship with the package, so this works from pipx, distro packages and checkouts alike; `./install.sh` does the same, and `--applet` forces the applet even when detection says otherwise. Opt out of the setup-time install with `tays setup --no-addons`. The applet finds `tays` in your usual locations, and the mic icons go into your icon theme, where Plasma looks for applet icons:

```bash
tays setup   # installs the applet (plus the tray autostart and menu entry)
# or, manually (from a checkout):
#   mkdir -p ~/.local/share/icons/hicolor/scalable/apps
#   cp src/type_as_you_speak/icons/type-as-you-speak-idle.svg ~/.local/share/icons/hicolor/scalable/apps/
#   cp src/type_as_you_speak/icons/type-as-you-speak-active.svg ~/.local/share/icons/hicolor/scalable/apps/
#   cp -r src/type_as_you_speak/data/applet ~/.local/share/plasma/plasmoids/org.iller7.tays
```

Then right-click your panel → **Add Widgets…** → search "type-as-you-speak" → add.

**Updating the applet:** remove it from the panel, re-run the install step, re-add. Plasma keeps the version it first loaded in memory for the life of the session — if the applet still misbehaves after remove/re-add, the running session itself is holding the old code, and a desktop logout (or restarting `plasmashell`) is the one-time fix.

**Removing the applet:** remove the widget from the panel first, then `rm -rf "${XDG_DATA_HOME:-~/.local/share}/plasma/plasmoids/org.iller7.tays"`. `tays uninstall` prints these exact commands but never runs them — the applet is outside what the app removes itself.
