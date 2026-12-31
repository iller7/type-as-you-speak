---
lang: en
title: "Source-first wiring"
parent: Install from source
nav_order: 5
---

# Source-first wiring

A source checkout does not have to hand-edit desktop links to become the authoritative install. `tays use-checkout <path>` points every surface at the checkout — the tray autostart entry, the app-menu entry, the `tays` link on your PATH and, on a managed snapshot install, the environment link the snapshot launcher runs through — and `tays use-snapshot` reverts the same wiring. Both commands validate everything before they change anything: a legacy venv directory, an incomplete managed install or a foreign launcher standing in the way is refused rather than moved.

Every surface discloses where the install lives and which checkout a wiring points at: `tays status` prints the install path and the wiring (its `--json` snapshot carries the same keys for the applet, the GNOME extension and the tray), the tray tooltip and the Settings About panel show the install path, and the KDE applet corner appends a source-first label — in warning colour when the wiring disagrees with the running install. Drift is visible before a session misbehaves.

The installer takes an active wiring over with explicit disclosure: `./install.sh` prints `replacing source-first wiring at <path>`, restores the recorded links and wires the fresh snapshot — no refusal, no silent takeover. `--prune` and `--rollback` refuse over an active wiring; run `tays use-snapshot` first.
