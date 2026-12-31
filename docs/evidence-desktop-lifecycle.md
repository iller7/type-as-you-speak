---
lang: en
title: "Desktop lifecycle regressions"
parent: Test evidence
nav_order: 8
---

# Desktop lifecycle regressions

The ordinary offscreen suite covers shortcut recording/failed-application retry and final transcript publication followed by stop before the next Monitor poll, reopening Monitor, expiry and next-session clearing. These tests use synthetic text and do not capture microphone input or inject keystrokes. Linux libseccomp and `/proc` tests run only on Linux; local development on another OS does not establish desktop support.

Native DEB/RPM smoke stages run `scripts/check-autostart.py` after clean installation. It generates an isolated login entry using the installed application, invokes that entry’s launcher with `--version` from a clean working directory without inherited Python import settings, and verifies the opt-out. When a distro package's system autostart entry exists, the check verifies that entry instead of the per-user copy setup skips, and the opt-out remains the user-side `Hidden=true` entry that shadows it (#585). The ordinary release suite exercises the same check with the built wheel and native launcher template. These checks verify startup/import contracts; a real desktop login, tray visibility, focus and GPU acceptance remain separate work in #7 and #6.
