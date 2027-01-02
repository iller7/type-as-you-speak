---
lang: en
title: "Tray icon"
parent: Desktop integration
nav_order: 5
---

# Tray icon

The standard freedesktop **system tray icon** is the same surface on every desktop — the same grey/red mic pair, the same status line, the same quick controls — though whether it *appears* depends on your desktop's tray host; see [Desktop compatibility](desktop-compatibility.md#desktop-compatibility) below. On KDE you can additionally place the [panel applet](panel-applet.md#panel-applet-kde-plasma), and on GNOME Shell the [panel extension](panel-extension.md#panel-extension-gnome-shell), inside the panel; either can coexist with the tray:

```bash
tays tray
```

- **Grey mic icon** while stopped, **red** while the session is live — the same pair and the same status line the applet shows, read once per second in-process through `gui_status.py` (the same snapshot `tays status --json` reports; the line is also the icon's tooltip, which carries the app version and a source-first wiring disclosure when one is active).
- **Left-click** — the quick dictate control: while stopped it **starts dictation and opens the Monitor window**; while recording it **stops the dictation** and leaves the Monitor window open (it keeps the transcript after the session ends). A double-click counts as one click. There is deliberately no popup: a tray app cannot draw one that sits next to the icon — on Wayland the desktop, not the app, places windows — and one behaviour on every desktop beats two. The Monitor window is the visual surface everywhere.
- **Right-click** — Start/Stop, Cancel dictation (only while a session runs — it discards the session where Stop finalises it), Monitor, Settings, and **Quit tray icon**.

It is a passive surface exactly like the applet: it reads the state the engine already publishes and drives the CLI (`tays toggle`, `tays cancel`, `tays monitor --detach`) — it never touches the microphone or the keyboard, and one instance runs at a time (a second `tays tray` is a clean no-op).

It is on by default (`tray_visible = true`):

- **Packages and the source installer** install the standard autostart entry, so the icon is there from first install.
- **`tays setup`** writes the per-user autostart entry for pip/pipx installs. When a distro package's system entry already exists (the system autostart dir, or a menu entry under `XDG_DATA_DIRS`), setup skips the per-user copy instead of shadowing it, and says what it skipped and why (#585).
- **The settings window** has the switch (Settings → **Desktop** → "Show the system tray icon (and at login)"). It is a UI surface, not an engine setting: the change applies right away — starting or stopping the icon — and writes/removes the per-user autostart entry (unchecking hides it with `Hidden=true`, which also shadows the system-wide entry a package may have installed).

The tray defers to the panel add-on automatically: when the GNOME Shell [extension](panel-extension.md#panel-extension-gnome-shell) is enabled, or the KDE [applet](panel-applet.md#panel-applet-kde-plasma) is placed in the panel, `tays tray` exits before drawing its icon so the panel shows one icon, not two — no settings toggle needed. On a desktop with no tray host at all, `tays tray` says so and exits instead of running invisibly — use `tays monitor` or bind `tays toggle`.
