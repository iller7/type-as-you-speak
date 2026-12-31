---
lang: en
title: "Find the responsible module"
parent: Architecture
nav_order: 4
---

# Find the responsible module

Application code lives under [`src/type_as_you_speak/`](https://github.com/iller7/type-as-you-speak/tree/master/src/type_as_you_speak). `cli.py` and `engine.py` retain compatibility re-exports, but their focused modules own most behaviour:

**The `src/type_as_you_speak` package, grouped by responsibility**

```mermaid
flowchart TD
    subgraph ENTRY["Entry and dispatch"]
        MAIN["__main__.py"] --> CLI["cli.py<br/>dispatch to owner modules"]
        CLI ~~~ FACADE["engine.py<br/>compatibility re-exports"]
    end

    subgraph CONTROL["Control and lifecycle"]
        CTL["lifecycle.py, system.py,<br/>status.py, keybind.py,<br/>autostart.py, tray.py"]
    end

    subgraph CAPREC["Capture and recognition"]
        AUDIO["audio.py, file_audio.py"]
        ENGINES["torch_backend.py,<br/>granite_asr.py,<br/>parakeet_asr.py,<br/>cohere_asr.py"]
        AUDIO ~~~ ENGINES
        CORE["session.py, models.py,<br/>engines.py, runtime.py,<br/>text.py"]
        AUDIO --> CORE
        ENGINES -.-> CORE
    end

    subgraph OUTPUT["Output"]
        TYPE["typing.py<br/>with the system.py helpers"]
    end

    subgraph SETUPCFG["Setup and configuration"]
        SETUPM["setup.py,<br/>model_cache.py,<br/>input_tools.py"]
        SETUPM ~~~ CFGM["config.py,<br/>settings_store.py,<br/>config/default.toml"]
    end

    subgraph SETTINGSUI["Settings UI and monitor"]
        GUIF["gui.py family:<br/>settings, pages,<br/>downloads, status"]
        GUIF ~~~ MONITOR["monitor.py,<br/>monitor_state.py"]
    end

    subgraph PRIVACY["Privacy and offline"]
        PRIV["privacy.py, offline.py"]
    end

    CLI --> CONTROL
    CLI --> SETUPCFG
    CLI --> SETTINGSUI
    CONTROL --> CAPREC
    CONTROL --> PRIVACY
    PRIV -.->|"guard before inference<br/>and capture"| CAPREC
    CAPREC --> OUTPUT
```

Inference imports and microphone capture stay after offline enforcement. Configuration files, locks, status JSON and the model cache are shared contracts between processes, not shared Python memory. The KDE applet and GNOME extension ship as package data under `src/type_as_you_speak/data/` and are installed by `tays setup` for the detected desktop.

| Boundary | Modules | Important contract |
| --- | --- | --- |
| Commands and process lifecycle | `cli.py`, `lifecycle.py`, `system.py`, `status.py`, `keybind.py` | One session/settings instance, stable status JSON, safe child environment, bounded logs and audio restoration |
| Capture | `audio.py` | Continuous draining and bounded pre-roll preserve speech onset; EOF preserves the final short chunk |
| Recognition and commit decisions | `session.py`, `models.py`, `text.py`, `runtime.py` | VAD/model loading, pending audio, word stability and append-only commits; actual resolved device/state is observable |
| Desktop output | `typing.py` and Linux helpers in `system.py` | Send dictated text over stdin, retain clipboard fallback and restore the previous audio state on exit/failure |
| Configuration | `config.py`, `config/default.toml` | Environment overrides user TOML, then defaults. Runtime settings load for the session. |
| Settings persistence | `settings_store.py` | Save checks for duplicate destinations and snapshots changed originals before writing corrections, then TOML. In-place writes preserve existing permissions and links. New files and recovery copies are owner-only. |
| Optional engines | `torch_backend.py`, `granite_asr.py`, `parakeet_asr.py`, `cohere_asr.py` | Settings checks dependencies without importing PyTorch. All three workers share local validation, device selection and offline loading. Each registry adapter owns its decoder. |
| Model setup/cache | `setup.py`, `model_cache.py`, `granite_asr.py`, `parakeet_asr.py`, `cohere_asr.py`, `gui_download.py` | Shared download errors, local file checks and CPU load validation. Qt workers report prefetch and tool failures separately. The CLI maps these to exit codes 0 and 4 respectively. |
| Settings UI | `gui_settings.py`, `gui_lifecycle.py`, `gui_settings_pages.py`, `gui_pages.py`, `gui_help.py`, `gui_download.py` | The window shell holds a lifecycle controller (which captures its widget references at construction) and composes page widgets. Settings and Monitor share the About and Help views. Downloads and tool installs share Qt process handling. Each attempt filters its own progress output. |
| Level display | `monitor_state.py`, `monitor.py` | Level validation and six seconds of sample history run independently of Qt. The window owns timers and QML rendering. |
| Privacy | `privacy.py`, `offline.py`, `engine.py` | Telemetry opt-outs before inference imports; Linux process network guard before model/helper execution |

Settings can roll back ordinary write failures across directories. Concurrent edits, a crash or a power loss can still leave partial changes. On the next start after an interruption, check for private recovery copies in the [configuration directory](configuration.md#edit-settings).

Whisper, Parakeet and Cohere confirm words in order against the previous reading of the uncommitted audio. Each occurrence must match and pass the configured lag. A change in punctuation or word order stops the prefix, while a case change is allowed. Committing words removes them from the next comparison. Pauses, final reads and forced flushes use the current reading. [#120](https://github.com/iller7/type-as-you-speak/issues/120) records the churn regression and [#124](https://github.com/iller7/type-as-you-speak/issues/124) the onset-preservation fixes.
