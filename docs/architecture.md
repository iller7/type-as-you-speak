---
lang: en
title: "Architecture"
parent: Developing
nav_order: 2
---

# How it works

The Python app uses Silero VAD and PySide6. Whisper runs through faster-whisper and CTranslate2. The optional Granite Speech, Parakeet and Cohere Transcribe adapters load torch and transformers on demand, sharing one tools directory. Native installations keep [optional wheels](engines-and-devices.md#granite-speech) separate by Python version. Only the engine workers add that directory to their import path, ahead of ambient site packages. Settings checks package metadata without importing torch.

The decisions in [#21](https://github.com/iller7/type-as-you-speak/issues/21) and [#22](https://github.com/iller7/type-as-you-speak/issues/22) retain that stack; no Rust rewrite, Electron shell or Tauri port is currently planned. Desktop integration is Linux-specific. Keep capture, input, permissions and platform paths explicit when implementing the ports tracked in [#106](https://github.com/iller7/type-as-you-speak/issues/106).

{% include page-outline.md %}

## Python entry points and processes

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

## Reading and changing the source

Start at the command in `cli.build_parser`, follow its handler, then read the focused module and its tests. `cli.py` and `engine.py` deliberately re-export older names for compatibility with existing callers and tests; finding a name there does not make the facade its implementation owner.

| If the change affects… | Start with… | Verify with… |
| --- | --- | --- |
| A setting, default or override | `config.py`, `config/default.toml`, then its consumer | `tests/core/test_config.py`; GUI save/data tests when exposed in settings |
| Speech onset, latency or when words become final | `audio.py`, `session.py`, `text.py` | Core audio/session/readiness tests, then explicit recognition qualification |
| Device selection or model availability | `engines.py`, `models.py`, `torch_backend.py`, `granite_asr.py`, `parakeet_asr.py`, `cohere_asr.py`, `model_cache.py`, `runtime.py` | Core model/cache tests; real hardware for GPU behaviour |
| Start/stop, status or cleanup | `lifecycle.py`, `status.py`, `system.py` | Platform single-instance, daemon and log-retention tests |
| Settings interactions or downloads | `gui.py`, `gui_settings.py`, `gui_lifecycle.py`, `gui_settings_pages.py`, `gui_pages.py`, `gui_help.py`, `gui_data.py`, `gui_system.py`, `gui_download.py` | `tests/gui/`; real desktop QA for focus and accessibility |
| Input helpers or privacy | `typing.py`, `system.py`, `privacy.py`, `offline.py` | Core input and privacy tests; Linux integration for enforcement/input |

Keep pure configuration/text transformations independent of Qt and device access. Put desktop subprocess, permission and environment handling behind the existing system/input boundaries. Inference imports and microphone capture must remain after offline enforcement; moving imports can change that guarantee even if the public command is unchanged. See [Testing and platforms](testing.md) for selecting checks and recording hardware limits.

## Dictation pipeline

**A dictation session: explicit setup downloads the model before the offline processing path**

```mermaid
flowchart TD
    subgraph SETUP["Setup — network access is explicit"]
        SRC["CLI or settings UI"] --> DL["model download / validation"] --> CACHE["local model cache"]
    end

    subgraph OFFLINE["Strict offline dictation — Linux process network guard active"]
        CAP["Capture<br/>microphone → ffmpeg → audio drainer and pre-roll"]
        REC["Recognise<br/>Silero VAD + locally loaded faster-whisper model"]
        STAB["Stabilise<br/>pending audio → re-decode → word commit gates"]
        OUT["Output<br/>ydotool stdin → focused app; clipboard fallback"]
        CAP --> REC --> STAB --> OUT
    end

    CACHE -->|"model loaded locally only"| REC
    SURROUND["Lifecycle and configuration surround the session"] -.-> OFFLINE
    OFFLINE -.->|"status JSON: readiness and resolved device"| UI["UI and Plasma applet"]
```

1. **Capture** — the microphone produces 16 kHz mono audio in chunks of about 0.3 seconds. If recognition falls behind and the buffer fills, dictation stops with a warning. Check the last sentence and repeat any missing words. File playback waits for space instead.
2. **Listen** — each chunk is scored by Silero VAD (speech vs silence).
3. **Transcribe** — the selected engine decodes pending speech about every 0.9 seconds. Whisper uses committed words for context. Parakeet's adapter returns word-timestamped words from its TDT decode. Granite returns one reading without word timestamps.
4. **Commit stable text** — Whisper uses word timestamps and `commit_lag_s`; Parakeet's and Cohere's adapter words commit through the same word-level gate. Granite (wordless) waits for the previous reading to persist as a prefix of a new reading. A pause or the pending-audio limit can settle the current reading. `commit_lag_s` is clamped to a per-engine floor (Whisper and Parakeet 2.5 s, Cohere 1.5 s, Granite 0.5 s) so a short configured lag can never commit words before readings settle; the settings spin offers no value below the selected engine's floor.
5. **Polish** — hyphenated words are re-joined, the leading capital after a mid-sentence pause is lower-cased, and Whisper's end-of-speech hallucinations are stripped before anything is typed.
6. **Type** — keystrokes go to the focused window via ydotool (clipboard fallback if that fails). Some utterances are commands, not dictation: a segment that equals a command phrase exactly (whole-utterance match, #430) sends the matching keystrokes through the same backend instead of typing text — see [Voice commands](text-processing.md#voice-commands). The optional user text hook (`text_hook`, #456) then rewrites the final dictation text in a child process outside the dictation process before injection — refused under strict offline, and any hook failure injects the original text; see [Text hook](text-processing.md#text-hook). Background output is ducked while the session is active; setting duck_volume_pct to zero uses muting.
7. **Finalise at session end** — when dictation ends, one last whole-text pass re-runs the hallucination cleaner over the full committed transcript: artifacts that span a commit boundary (a repetition loop split across two commits, a stock phrase cut mid-phrase, a trailing repeat broken at the boundary) are invisible per segment but visible in the joined text, and are removed there. When the finalised text differs from the typed span, the app can silently replace the dictated span in the focused field — verified against the field, span-only, toggle `replace_at_end` (on by default), see [Replace at end](text-processing.md#replace-at-end).

Before decoding, the session rejects silence and checks the detected region’s minimum duration, then retains up to 400 ms of already-captured audio on each side, following [faster-whisper’s VAD padding convention](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/vad.py). Bounded context avoids recognition changes from tight crops without adding capture delay or synthetic audio. Duration eligibility is checked before padding, and the onset search and silence guards remain active.

When Whisper commits a prefix and leaves more words pending, the next decode starts up to 100 ms before the estimated boundary. This protects short words that start earlier than the timestamp suggests. Only audio already in memory overlaps. The confirmation history advances by the number of committed words.

Recognition uses a compatible GPU when available or the CPU. Measure latency and contention on the target hardware; container checks do not establish real-time performance.

## Find the responsible module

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

## Lifecycle and privacy boundaries

`tays start` holds a session lock and runs the engine in the foreground. `toggle` starts a detached session or stops the existing one. Status JSON lets the settings UI and Plasma applet report preparation, readiness and the actual active device. Treat locking and cleanup as lifecycle contracts: tests cover stale state, repeated starts and shutdown/start handover ([#115](https://github.com/iller7/type-as-you-speak/issues/115), [#136](https://github.com/iller7/type-as-you-speak/issues/136)).

Strict offline dictation applies an irreversible process-local Linux network restriction before inference and helpers. Model downloads run separately and remain explicit. Telemetry stays disabled even when strict mode is off. Keep speech out of command arguments and diagnostics; [#135](https://github.com/iller7/type-as-you-speak/issues/135) records the stdin input-helper change. The [privacy guide](privacy.md) owns the security model and its limits.

## Repository layout

| Directory | Contents |
| --- | --- |
| `src/` | Python package and `tays` CLI entry point |
| `tests/` | Core, GUI, platform, privacy, recognition, installation, release, CI-policy and site regressions |
| `config/` | Shipped defaults and example hotwords; not private user configuration |
| `data/` | Runtime icons, desktop entry and AppStream identity shared with packaging |
| `src/type_as_you_speak/data/applet/` and `data/gnome-extension/` | First-party KDE Plasma QML / GNOME Shell integrations, shipped as package data and installed by `tays setup` for the detected desktop |
| `packaging/` | DEB/RPM/Arch/Flatpak definitions, container qualification and private input-helper build |
| `packaging/third-party-notices/` | Supplemental upstream licence texts and manifest (exact versions, immutable release commits, SHA256) preserved in native packages |
| `scripts/` | Installation, dependency audit, recognition, release verification, offline third-party-notice verification and documentation tooling |
| `.github/` | CI/release/Pages workflows, dependency updates, labels and contribution templates |
| `docs/` | User and developer site sources; generated output stays ignored |

[#20](https://github.com/iller7/type-as-you-speak/issues/20) keeps these responsibility boundaries. Move or split code when a concrete ownership problem requires it; a new wrapper directory or framework is not needed to navigate the existing application. Start with [contributor setup](contributor-setup.md), then choose checks from [Testing and platforms](testing.md).

Tray login entries select the installation launcher rather than assuming the interpreter can import private native-package modules.

Monitor consumes the last committed transcript independently of live process metadata: Stop removes live PID/level state, a new session clears the previous capture state under the session lock, and transcript readers enforce a one-hour display lifetime with deletion on access. See [privacy](privacy.md) for disk-retention limits.
