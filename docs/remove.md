---
lang: en
title: "Remove the installation"
parent: Installation
nav_order: 6
---

# Remove the installation

`tays uninstall` is the removal command for every install route — the Debian/Ubuntu package, the Fedora RPM, the Arch package, the snapshot tree, the source-first wiring, pipx. This page is the cross-route removal contract: the [package guides](install.md) carry the update steps for your distribution and point here for removal.

{% include page-outline.md %}

## The removal command

Uninstall is terminal-only by design — it needs terminal consent, and it runs after dictation, the Monitor and the tray have stopped. Stop dictation, close the monitor and quit the tray first, then run it from a terminal.

`tays uninstall` detects the route and every desktop surface the app may have placed, prints the exact plan — what will be removed, what is kept (configuration, model cache and session history by default) — and applies only the steps you approve. A running tray icon is stopped as part of the approved plan, before its theme icons go, so its icon and its tray registration do not outlive the removal. Declining, or a non-interactive run, leaves the system unchanged; nothing is removed partially. A running dictation session blocks removal until it is stopped, and the session history is offered a copy before the install tree takes it, so it is never silently lost.

## What goes, what stays, what is yours

- **Kept by default** — the configuration, the model cache and the session history, so a reinstall preserves your settings. The history is offered a copy before removal.
- **Printed, never run** — the steps the app cannot or must not own: the distro package manager (`sudo apt remove type-as-you-speak` on Debian/Ubuntu, `sudo dnf remove type-as-you-speak` on Fedora, `sudo pacman -R type-as-you-speak` on Arch) and pipx (`pipx uninstall type-as-you-speak`, or delete your venv, then remove the same desktop entries — the pipx/pip alternative needs no install tree).
- **Offered with consent** — the add-ons the app placed; see [the add-ons](#the-add-ons-the-app-placed) below.
- **Left to you** — the dictation-key binding. When the plan removes the PATH launcher it carries a reminder: a binding made from the command `tays keybind` printed names that launcher and does nothing once it is removed — take it out of your desktop's shortcut settings.

A source checkout you run from is your own code and is left untouched.

## The add-ons the app placed

Optional add-ons live in their own places: the KDE panel applet (`${XDG_DATA_HOME:-~/.local/share}/plasma/plasmoids/org.iller7.tays`) and the GNOME Shell extension (`~/.local/share/gnome-shell/extensions/tays@iller7-github`). `tays uninstall` offers to remove both with consent: for the KDE applet, if your panel layout still references it you are guided to remove the widget from the panel first (right-click the widget → Remove Panel Widget) — the app cannot do that shell operation for you; the GNOME extension is disabled before its files are removed. Decline — or a non-interactive run — and the exact commands are printed instead; add-ons the app did not place are never touched. Their install steps are in [desktop integration](desktop-integration.md).

## Manual fallback

The manual procedure stays as the fallback — for example when the app itself is broken — and covers the same surfaces: the install tree, the PATH link, the desktop entries and icons, the staged manual page, the shell completions, the app's Qt caches and the wiring state.

```bash
# The install tree: environments, launcher, links and the install lock.
rm -rf "${TAYS_HOME:-$HOME/.local/share/type-as-you-speak}"

# The stable launcher on your PATH (rm -f is a no-op if it is absent).
rm -f "$HOME/.local/bin/tays"

# The tray autostart entry and the app-menu entry.
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/type-as-you-speak-tray.desktop"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/type-as-you-speak.desktop"

# The icons the installer placed in your hicolor theme: the app-menu icon,
# plus the grey/red status pair when the KDE applet was installed.
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/type-as-you-speak.svg" \
      "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/type-as-you-speak-idle.svg" \
      "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/type-as-you-speak-active.svg"

# The manual page and the shell completions the source installer staged.
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/man/man1/tays.1"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/bash-completion/completions/tays"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/zsh/site-functions/_tays"

# The app's Qt cache directories — the current and the legacy name. They
# are regenerable scratch, so removing them is always safe.
rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/type-as-you-speak" \
       "${XDG_CACHE_HOME:-$HOME/.cache}/tays"

# The source-first wiring state: without it, `tays` resolves to the
# snapshot install (or your PATH) again instead of the checkout.
rm -f "${XDG_STATE_HOME:-$HOME/.local/state}/type-as-you-speak/wiring.json"
```

The session history is the one user file inside the default tree: the `history.db` store lives under `$XDG_DATA_HOME/type-as-you-speak/`, which is the install-tree root when `TAYS_HOME` is unset. `tays uninstall` offers to copy it out before removal (as `type-as-you-speak-history.db` beside the data directory); the manual procedure removes the tree without asking — copy it out yourself if you want to keep it.

## After removal

`tays setup` re-creates the tray autostart and app-menu entries — and the app-menu icon — from whatever environment runs it; it never removes an installation. After removing, do not run `tays setup` from a checkout unless you intend to wire a fresh install. The desktop menu and icon caches refresh at the next login; `gtk-update-icon-cache -f --ignore-theme-index` on the hicolor directory refreshes the icons immediately when that tool is installed.
