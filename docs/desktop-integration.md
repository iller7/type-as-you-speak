---
lang: en
title: "Desktop integration"
parent: Using dictation
nav_order: 2
---

# Desktop integration

The app's desktop surfaces — the Monitor window, the floating pill, the KDE panel applet, the GNOME Shell panel extension and the system tray icon — and what varies per desktop.

{% include page-outline.md %}

## Floating pill

Opt in with `pill_mode` in the configuration (default off) — the **Show the floating dictation pill** checkbox under System → Desktop is its visible face (#1046): the checkbox and the pill never visibly disagree — checked means the pill is up, checking opens it right away, and clearing hides it. The pill is its own window: starting a dictation opens it when the setting is on, unless the Monitor's Live tab is already open — the two would render the same surface twice, so the Monitor's Show Pill button remains the manual path — and it stays up between dictations. To close it, use its ✕ (right-click and choose Quit does the same): closing asks whether to hide it just this time or turn it off. Just this time is the link's one deliberate exception — the pill goes down while the checkbox stays checked, and the next dictation opens it again. Turn off clears the setting — to show the pill again, turn "Show the floating dictation pill" back on in Settings (or press Show Pill). The Monitor carries the control from the other side too — the **Show Pill** button on its global bottom row (present on every tab, #993) is the switch's immediate hand: showing opens the pill and checks the setting, and the button becomes **Hide Pill** while the pill is up — hiding ends it and clears the setting (its position saves, as any close does). `tays pill` opens the pill by hand from the terminal and leaves the setting on. It is a compact card docked to a screen edge, carrying the desktop's own window decorations: the title bar moves the window — on Wayland the compositor is what moves windows, so the pill has no client-side drag of its own — and it shows the session phase (idle, preparing, ready, listening, processing — ready means the model is loaded and the session is waiting for speech), the same live waveform the Monitor draws, the full transcript (not just the last line), and an action row: Copy (the ◇ diamond) and Clear lead, and Cancel and Start/Stop sit at the row's right end with Start/Stop rightmost — the same session-control placement the Monitor's global bottom row uses (#991) — and Start is pressable while idle so a dictation can be started from the pill — down to the glyphs: both rows are styled from one shared table and place their session controls through one shared helper, so a change to one cannot leave the other behind. Double-clicking the waveform or the status line toggles dictation. Closing snaps the pill to the nearest screen edge and remembers the edge and offset for next time on X11; on Wayland the compositor places the window, so no placement is stored — pin it with a compositor window rule instead. The pill reads only the local state files the engine already publishes.

![The floating pill in its decorated window — the live waveform, the full transcript and its action row: Copy and Clear lead, Cancel and Start/Stop sit at the right end](assets/pill.png)

**Wayland stacking.** On Wayland the pill cannot keep itself above other windows: the Wayland protocols carry no client-side "stay on top" request, so stacking is entirely the compositor's decision. On X11 it stays on top. The app deliberately offers no switch for this — only the desktop can decide. To pin the pill on KDE Plasma, use a window rule: System Settings → Window Management → Window Rules → **New...**, match the pill (Detect Window Properties, or match the window title "Dictation pill"), then under **Arrangement & Access** set **Keep above** to **Force**. Other composites with per-window rules work the same way.

## Monitor window

The live capture surface is a separate, passive window: `tays monitor`, or the Monitor button on the applet or tray. It mirrors the session — a scrolling waveform of your voice activity (amplitude only, never audio content) plus the transcript of exactly what the engine committed — by reading the state files the engine already writes, so it never grabs keyboard focus (the engine types into whatever window you have focused, e.g. your editor).

Monitor refreshes the waveform and transcript as soon as Live becomes visible. Switching tabs, minimising or hiding the window pauses those updates and clears the text from the hidden view. Monitor still checks the transcript file’s age for expiry. The unified bottom row is present on every tab (#991/#993, reversing #682's Live-tab placement): its left group is the tab's context — Copy, Clear and Pin-on-top on the Live tab, Reset and Open config on the settings pages — and its right zone is always present: Show Pill, then Start/Stop rightmost (#686; #1031 unbusies the row — Cancel left it, and discarding a session stays on the pill's row and `tays cancel`). On KDE Plasma the Live row carries Copy and Clear instead (#1029): the pin is the desktop's job there, and the settings checkbox **Keep the window above others** (System → Desktop) records the choice and streams the steps into the Help panel. The Live card itself carries no action row (#671 drift accepted — the window's UI language outranks card-pill parity for the action row), and the shared status bar above every tab carries the status line, the save state (#1035) and the Help toggle.

**Copy** grabs the transcript when you're done (explicit — nothing is copied automatically); **Clear** wipes the displayed transcript by hand, and the pill's preview clears with it — every live surface reads the same state file. On the Live tab those two and Pin-on-top (#686) lead the row's contextual group on the left; the pill's Show/Hide button — a ◎, the word carrying the state: Show while the pill is down, Hide while it is up — joins the always-present right zone next to Start/Stop (Start/Stop rightmost, #991/#993). Every control carries its glyph as a real button icon, centred with its word (#688): the copy diamond keeps the scheme's accent, Clear, the pill button and Pin-on-top ride the text ink, and Start/Stop wears its state's colour — the scheme's accent for Start, the amber for Stop. Every raised action control in the window wears one styling language (#992) — the Live row, the settings family and the pill share a single designed look built from the theme's tokens: both schemes, every state (hover, focus, checked, pressed, disabled). The inline row glyphs (History's ◇/✕, the ‹ › pager) keep their flat inline form — row glyphs, not raised actions. Cancel — which the Monitor's unbusy row no longer carries (#1031) — lives on the pill's row and in `tays cancel`: enabled only while a session runs, it discards it (nothing typed) where Stop finalises it. Double-clicking the waveform or the status line toggles dictation, as it does on the pill. Pin-on-top is an X11 behaviour: on Wayland the desktop owns stacking (there is no client-side "stay on top" request), so there the button explains your desktop's own control instead. On KDE Plasma the button is gone from the row altogether (#1029): the desktop does the pinning — right-click the title bar and choose **Keep Above Others**, or give it a persistent window rule — and the settings checkbox **Keep the window above others** (System → Desktop) records the choice and restates both paths in the Help panel.

The window also hosts the settings — the tabs, the Help panel and how saving works are documented in [Settings window](settings-window.md) — with the shared status bar above every tab. It carries a fixed minimum width, measured from the content of every tab with the Help panel open: it never shrinks below a usable floor, and switching tabs never resizes it (#1023/#1037). It's for dictating while you watch what it heard, or reviewing what you dictated into a field.

The transcript stays visible and copyable after Stop for up to one hour from its last update, or until the next session starts. It uses a `0600` local state file; Monitor removes expired data when it reads it. If the app is closed, those bytes remain on disk until Monitor next accesses them or a new session clears them. This is a last-session convenience, not secure erasure or a background deletion service; nothing leaves the machine.

## Panel applet (KDE Plasma)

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

## Panel extension (GNOME Shell)

The GNOME Shell equivalent of the [panel applet](#panel-applet-kde-plasma): an always-present mic icon in the top bar. The extension is a pure control — it runs inside `gnome-shell` (no extra process) and drives `tays status --json` / `tays toggle` / `tays cancel` / `tays monitor` as short-lived commands:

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

## Tray icon

The standard freedesktop **system tray icon** is the same surface on every desktop — the same grey/red mic pair, the same status line, the same quick controls — though whether it *appears* depends on your desktop's tray host; see [Desktop compatibility](#desktop-compatibility) below. On KDE you can additionally place the [panel applet](#panel-applet-kde-plasma), and on GNOME Shell the [panel extension](#panel-extension-gnome-shell), inside the panel; either can coexist with the tray:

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

On KDE you may prefer the [applet](#panel-applet-kde-plasma) alone — an in-panel icon you can place anywhere — and turn the tray icon off in the settings window to avoid a double icon. On GNOME Shell the [panel extension](#panel-extension-gnome-shell) is the in-panel equivalent. On a desktop with no tray host at all, `tays tray` says so and exits instead of running invisibly — use `tays monitor` or bind `tays toggle`.

## Desktop compatibility

The GUI is plain Qt on freedesktop standards — ordinary windows, the StatusNotifierItem tray protocol, the XDG autostart spec — with no desktop-specific tooling required anywhere. What varies per desktop is the chrome around those standards:

| Desktop | Monitor / Settings windows | Tray icon | Dictation key | Login autostart |
| --- | --- | --- | --- | --- |
| KDE Plasma | yes | yes — native tray host (or the [panel applet](#panel-applet-kde-plasma)) | guided steps | yes |
| GNOME | yes | needs the AppIndicator extension¹ (or the [panel extension](#panel-extension-gnome-shell)) | guided steps (Custom Shortcut extension) | yes |
| XFCE | yes | yes — native tray host | applied by the app | yes |
| Cinnamon | yes | X11-era tray only² | generic guidance | yes |
| MATE | yes | X11-era tray only² | generic guidance | yes |
| Sway / Hyprland / other WMs | yes | via your bar's tray host (e.g. waybar) | Sway/Hyprland: written by the app; others: generic guidance | your compositor's own mechanism |

¹ GNOME Shell does not render tray icons itself: enable the *AppIndicator and KStatusNotifierItem Support* extension (Ubuntu enables it by default; most other distros ship it as the `gnome-shell-extension-appindicator` package). The Monitor window — the main visual surface — is unaffected.

² The tray icon is Qt's `QSystemTrayIcon`: on Linux it speaks the freedesktop **StatusNotifierItem** D-Bus protocol (Qt's documented hosts include KDE, GNOME, Xfce and LXQt) and, for X11 window managers, the older **XEmbed** protocol. KDE and XFCE host StatusNotifierItem natively; Cinnamon and MATE's trays predate it — they host X11-era XEmbed/xapp indicators instead ([linuxmint/cinnamon#9176](https://github.com/linuxmint/cinnamon/issues/9176)) — and Wayland sessions have no XEmbed to fall back to (Cinnamon's tray applet is X11-only, [linuxmint/cinnamon#14210](https://github.com/linuxmint/cinnamon/issues/14210); MATE 1.28's Wayland tray shows indicator-style applets only). Where no tray host answers, `tays tray` says so and exits with guidance instead of running invisibly.

Windows are unaffected by any of the above: the Monitor and Settings windows are ordinary application windows on any X11 window manager or Wayland compositor. Login autostart is the standard XDG entry (`~/.config/autostart/type-as-you-speak-tray.desktop`), which compliant desktops — GNOME, KDE, XFCE, Cinnamon, MATE, LXQt — run at login. One thing no desktop can do for the app: on Wayland the compositor, not the application, decides window stacking, so there is no client-side "keep above" request anywhere — the Monitor's Pin on top button explains your desktop's own control instead (X11 is the exception, where the flag works); on KDE Plasma the button is hidden altogether, and the settings checkbox carries the desktop's path (#1029).