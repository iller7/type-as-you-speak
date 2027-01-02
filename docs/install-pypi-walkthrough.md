---
lang: en
title: "Walkthrough: the PyPI install"
parent: Installation
nav_order: 8
---

# Walkthrough: the PyPI install

A step-by-step pass over the new-user path on a clean machine, to verify the [PyPI](install-pypi.md) install end to end. Each step names what to run and what you should see; a mismatch is a defect to file, not to work around. Run the steps in order on a machine that has never had `tays` installed.

## 1. Install the package

```bash
pip install "tays[gui]"
tays --version
```

Expected: pip resolves and installs `tays` with its `[gui]` extra without errors, and `tays --version` prints the installed version (`tays Dictation X.Y.Z`). If the command is not found, the install's script directory is not on your `PATH`.

## 2. Check the environment

```bash
tays status
tays setup
```

Expected: `tays status` reports the install and engine state; `tays setup` lists what is missing and offers the consent-gated input fix, printing every command before it runs. Nothing is granted or changed silently. See [requirements](requirements.md) for the full component list.

## 3. First run and desktop integration

Open the application — the tray entry appears at your next login, or run `tays gui` now.

Expected: the Monitor window opens on the Settings tab, and its System tab reports the typing-input state. The tray icon renders only when a StatusNotifier host is on the session bus; without one it shows as a placeholder. See [First run and models](install-first-run.md).

## 4. Download and verify a model

In the settings window, choose an engine and model, press **Download**, then **Verify** — or run `tays download` for the saved configuration.

Expected: the model downloads and validates locally on CPU, and the model row shows the validated state. Strict offline processing stays enabled throughout; the download is the only network step.

## 5. Start dictation

Press **Start** (or bind the shortcut and use it from your focused application).

Expected: the microphone opens, speech is typed into the focused window, and the status line confirms the session. Stopping flushes the trailing phrase. See [Using dictation](usage.md).

## 6. Remove the installation

```bash
tays uninstall
```

Expected: `tays uninstall` detects the route, prints the exact plan and the commands for the steps it does not own, and removes the install with your consent. See [Remove the installation](remove.md).
