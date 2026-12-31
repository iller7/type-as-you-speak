---
lang: en
title: "Panel extension (GNOME Shell)"
parent: Desktop integration
nav_order: 4
---

# Panel extension (GNOME Shell)

The GNOME Shell equivalent of the [panel applet](panel-applet.md#panel-applet-kde-plasma): an always-present mic icon in the top bar. The extension is a pure control — it runs inside `gnome-shell` (no extra process) and drives `tays status --json` / `tays toggle` / `tays cancel` / `tays monitor` as short-lived commands:

- **Grey mic icon** while stopped, **red** while the session is live.
- **Click** — the menu shows the status (model + where it runs — GPU name, or the CPU name on CPU — plus a source-first wiring disclosure when one is active), a live voice-level meter while the session is live, Start/Stop, Cancel dictation (only while the session is live), **Monitor** and **Settings**; if an action fails, the menu says why instead of doing nothing.
- **Without the app installed** — the menu reads "● Not installed" and offers a single **Install tays Dictation…** entry that opens the [installation page](install.md) in your browser. Start/Stop, **Monitor** and **Settings** take their place again as soon as the app is installed — no logout needed; the panel re-checks on its own.

The status poll is adaptive (#440): every two seconds while a session runs, every fifteen while stopped. An action issued from the menu refreshes the status immediately, so only changes made elsewhere (e.g. a session stopped from another terminal) wait for the next poll.

The meter reads the local level file the runtime publishes while a session is live; nothing leaves the machine. The extension declares support for GNOME Shell 45 through 51 in its metadata.

`tays setup` installs and enables it automatically on GNOME, detected the same way; `./install.sh` does the same, and `--gnome-extension` forces the extension. Opt out of the setup-time install with `tays setup --no-addons`. The extension finds `tays` in your usual locations:

```bash
tays setup   # installs and enables the extension
# or, manually (from a checkout):
#   mkdir -p ~/.local/share/gnome-shell/extensions
#   cp -r src/type_as_you_speak/data/gnome-extension ~/.local/share/gnome-shell/extensions/tays@iller7-github
#   gnome-extensions enable tays@iller7-github
```

The button appears in the top bar right away; if it does not, log out and back in (the shell caches the extension list).

**Updating the extension:** re-run the install step — it replaces the files and re-enables the extension. If the panel button still misbehaves afterwards, the running shell is holding the old code, and a desktop logout is the one-time fix.

**Removing the extension:** disable it first (`gnome-extensions disable tays@iller7-github`), then `rm -rf ~/.local/share/gnome-shell/extensions/tays@iller7-github`. `tays uninstall` prints these exact commands but never runs them — the extension is outside what the app removes itself.
