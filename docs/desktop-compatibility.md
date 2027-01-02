---
lang: en
title: "Desktop compatibility"
parent: Desktop integration
nav_order: 6
---

# Desktop compatibility

The GUI is plain Qt on freedesktop standards — ordinary windows, the StatusNotifierItem tray protocol, the XDG autostart spec — with no desktop-specific tooling required anywhere. What varies per desktop is the chrome around those standards:

| Desktop | Monitor / Settings windows | Tray icon | Dictation key | Login autostart |
| --- | --- | --- | --- | --- |
| KDE Plasma | yes | yes — native tray host (or the [panel applet](panel-applet.md#panel-applet-kde-plasma)) | guided steps | yes |
| GNOME | yes | needs the AppIndicator extension¹ (or the [panel extension](panel-extension.md#panel-extension-gnome-shell)) | guided steps (Custom Shortcut extension) | yes |
| XFCE | yes | yes — native tray host | applied by the app | yes |
| Cinnamon | yes | X11-era tray only² | generic guidance | yes |
| MATE | yes | X11-era tray only² | generic guidance | yes |
| Sway / Hyprland / other WMs | yes | via your bar's tray host (e.g. waybar) | Sway/Hyprland: written by the app; others: generic guidance | your compositor's own mechanism |

¹ GNOME Shell does not render tray icons itself: enable the *AppIndicator and KStatusNotifierItem Support* extension (Ubuntu enables it by default; most other distros ship it as the `gnome-shell-extension-appindicator` package). The Monitor window — the main visual surface — is unaffected.

² The tray icon is Qt's `QSystemTrayIcon`: on Linux it speaks the freedesktop **StatusNotifierItem** D-Bus protocol (Qt's documented hosts include KDE, GNOME, Xfce and LXQt) and, for X11 window managers, the older **XEmbed** protocol. KDE and XFCE host StatusNotifierItem natively; Cinnamon and MATE's trays predate it — they host X11-era XEmbed/xapp indicators instead ([linuxmint/cinnamon#9176](https://github.com/linuxmint/cinnamon/issues/9176)) — and Wayland sessions have no XEmbed to fall back to (Cinnamon's tray applet is X11-only, [linuxmint/cinnamon#14210](https://github.com/linuxmint/cinnamon/issues/14210); MATE 1.28's Wayland tray shows indicator-style applets only). Where no tray host answers, `tays tray` says so and exits with guidance instead of running invisibly. The tray installs the grey/red pair into the user's icon theme at startup, so hosts that render by theme name show the real icon and swap it in place even on a fresh checkout or after an uninstall emptied the theme.

Windows are unaffected by any of the above: the Monitor and Settings windows are ordinary application windows on any X11 window manager or Wayland compositor. Login autostart is the standard XDG entry (`~/.config/autostart/type-as-you-speak-tray.desktop`), which compliant desktops — GNOME, KDE, XFCE, Cinnamon, MATE, LXQt — run at login. One thing no desktop can do for the app: on Wayland the compositor, not the application, decides window stacking, so there is no client-side "keep above" request anywhere — the Monitor's Pin on top button explains your desktop's own control instead (X11 is the exception, where the flag works); on KDE Plasma the button is hidden altogether, and the settings checkbox carries the desktop's path (#1029).
