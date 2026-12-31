---
lang: en
title: "Python entry points and processes"
parent: Architecture
nav_order: 1
---

# Python entry points and processes

The installable package is `src/type_as_you_speak`, using the `src` layout declared in `pyproject.toml`. The installed `tays` command calls `cli.main`; `python -m type_as_you_speak` reaches the same parser through `__main__.py`. Run through the editable environment (`uv run tays …`) so imports resolve to this checkout. Files in `scripts/` support development, installation and releases; they are not a second application package.

**Python package and process boundaries**

```mermaid
flowchart TD
    subgraph ENTRY["Entry points → cli.main"]
        TAYS["tays"] --> CLI["cli.main<br/>shared command parser"]
        PYMOD["python -m type_as_you_speak"] --> CLI
    end

    subgraph DICTATION["Dictation process"]
        LIFE["lifecycle.py<br/>offline guard, session lock, audio ducking"]
        ENGINE["engine.py → session.py<br/>prepare models, capture audio,<br/>recognise and commit stable words"]
        INPUT["typing.py / system.py<br/>desktop input helpers and cleanup"]
        STATUS["status.py<br/>exposes runtime state"]
        LIFE --> ENGINE --> INPUT
    end

    subgraph SETTINGS["Settings process and setup children"]
        GUI["gui.py — owns Qt"]
        FOCUSED["focused GUI modules<br/>edit configuration and drive<br/>CLI commands / status JSON"]
        DOWNLOAD["gui_download.py<br/>owns the download child"]
        CACHE["model_cache.py"]
        GUI --> FOCUSED
        GUI --> DOWNLOAD --> CACHE
    end

    CFG["config.py<br/>loads preferences for each process"]
    CONTRACT["Shared contracts: configuration files, locks,<br/>status JSON and model cache —<br/>not shared Python memory"]
    APPLET["Plasma applet"]

    CLI -->|"start / toggle"| LIFE
    FOCUSED -.->|"drive CLI commands / status JSON"| CLI
    APPLET -.->|"can drive dictation<br/>without the settings window"| CLI
    DICTATION -.-> CONTRACT
    SETTINGS -.-> CONTRACT
```

`config.py` loads preferences for each process; configuration files, locks, status JSON and model cache are shared contracts, not shared Python memory. CLI start/toggle and the Plasma applet can drive dictation without the settings window.

`cli.py` parses commands and dispatches to the owner modules below. `lifecycle.cmd_start` fixes the offline policy, prepares the environment, acquires the session lock and applies audio ducking before importing `engine`. `engine.main` installs signal handling and passes an audio reader to `session.run_session`. Both modes load the selected model and voice activity detector before opening the reader. A preparation failure exits with code 2.

On Linux, Toggle applies the offline policy before preflight. Only the session holding the lock can start the typing helper after preflight succeeds. Stop verifies the exclusive lock against /proc/locks and signals the owner through a process file descriptor — SIGTERM to finalise, and Cancel's SIGUSR1 over the same pinned path to discard the session's pending audio and held text without typing anything. A stale PID alone cannot stop a process. Only the session lifecycle restores audio changes it recorded. Dry runs leave the sink alone.

Only application-authored setup hints and exception types belong in startup diagnostics. The session coordinates capture, recognition, stable words and output; it does not own the settings window.

`tays toggle` launches a detached `python -m type_as_you_speak start` process when idle, or requests a stop when a session already exists. `tays monitor` (`tays gui` is an alias that opens it on the Settings tab) owns the Qt event loop in a separate process from dictation. The tray and Settings read session state once per second through `gui_status.py`. A Qt worker reads the same snapshot as `tays status --json`. Hardware names load separately and stay cached until the session or device changes. A failed lookup retries after a minute. Start and stop still use the CLI. Model downloads use a Qt-owned `QProcess` with explicit cancellation and completion states; they remain outside the restricted dictation process. The Plasma applet still uses the CLI and status JSON.

The input meter keeps only amplitude and time in private snapshots under `$XDG_STATE_HOME/type-as-you-speak` (default `~/.local/state/type-as-you-speak`). The engine updates `level.json` at most four times per second for status clients and about 33 times per second while Monitor displays Live. An open Plasma popup requests `level.ini` through its adaptive status poll (#440): every two seconds while a session runs, every fifteen while stopped. The popup meter only matters while a session runs, so the back-off never delays it. Qt reads it directly every 50 ms. An empty marker for each viewer expires after five seconds without renewal, so a crashed viewer cannot keep fast writes running. Session cleanup removes both snapshots.

**Control plane: how commands drive the session**

```mermaid
sequenceDiagram
    autonumber
    actor KEY as Dictation key / user
    participant CLI as tays CLI
    participant PROC as Dictation process

    KEY->>CLI: tays toggle (or keybind)
    alt session idle
        CLI->>PROC: spawn a detached session
    else session running
        CLI->>PROC: request a stop
    end

    PROC->>PROC: offline policy prep
    PROC->>PROC: acquire the session lock
    PROC->>PROC: duck audio
    PROC->>PROC: engine / session

    KEY->>CLI: tays stop (or toggle)
    CLI->>CLI: verify lock (/proc/locks)
    CLI->>PROC: signal the owner via fd (SIGTERM to finalise, SIGUSR1 to cancel)
    Note over CLI,PROC: keybind prints the setup steps.<br/>Start, stop and cancel always go<br/>through the CLI, never the GUI or applet
```

**How state reaches the UI: status and level files**

```mermaid
sequenceDiagram
    autonumber
    participant PROC as Dictation process
    participant FILES as Status / level files
    participant UI as Qt monitor / GUI / tray / applet

    loop while the session runs
        PROC->>FILES: status JSON: readiness, device
        PROC->>FILES: level.json (≤4/s, 33/s Live)
        PROC->>FILES: level.ini (Plasma popup)
        UI->>FILES: status ~1/s via gui_status.py
        UI->>FILES: level read directly (50 ms)
    end

    PROC->>FILES: cleanup removes snapshots
```
