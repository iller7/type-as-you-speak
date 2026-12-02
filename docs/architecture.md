---
title: "Architecture"
parent: Developing
nav_order: 2
---

# How it works

The current implementation uses Python, faster-whisper/CTranslate2, Silero VAD and a PySide6 settings window. The decisions in [#21](https://github.com/iller7/type-as-you-speak/issues/21) and [#22](https://github.com/iller7/type-as-you-speak/issues/22) retain that stack; no Rust rewrite, Electron shell or Tauri port is currently planned. Desktop integration is Linux-specific. Keep capture, input, permissions and platform paths explicit when implementing the ports tracked in [#106](https://github.com/iller7/type-as-you-speak/issues/106).

{% include page-outline.md %}

## Dictation pipeline

{% include diagrams/architecture.html %}

1. **Capture** — the mic is read as ~0.3 s chunks (16 kHz mono) while a drainer thread keeps filling a buffer, so no early speech is lost.
2. **Listen** — each chunk is scored by Silero VAD (speech vs silence).
3. **Transcribe** — the audio you've heard but _not yet committed_ is re-transcribed about every 0.9 s, always primed with the last words you already said, so Whisper continues your sentence instead of restarting it.
4. **Commit at word granularity** — only words that ended more than `commit_lag_s` ago are typed. That's what makes words finalise with full sentence context and then never change — exactly the macOS feel.
5. **Polish** — hyphenated words are re-joined, the leading capital after a mid-sentence pause is lower-cased, and Whisper's end-of-speech hallucinations are stripped before anything is typed.
6. **Type** — keystrokes go to the focused window via ydotool (clipboard fallback if that fails). Background output is ducked while the session is active; setting duck_volume_pct to zero uses muting.

Recognition uses a compatible GPU when available or the CPU. Measure latency and contention on the target hardware; container checks do not establish real-time performance.

## Find the responsible module

Application code lives under [`src/type_as_you_speak/`](https://github.com/iller7/type-as-you-speak/tree/master/src/type_as_you_speak). `cli.py` and `engine.py` retain compatibility re-exports, but their focused modules own most behaviour:

| Boundary | Modules | Important contract |
| --- | --- | --- |
| Commands and process lifecycle | `cli.py`, `lifecycle.py`, `system.py`, `status.py`, `keybind.py` | One session/settings instance, stable status JSON, safe child environment, bounded logs and audio restoration |
| Capture | `audio.py` | Continuous draining and bounded pre-roll preserve speech onset; EOF preserves the final short chunk |
| Recognition and commit decisions | `session.py`, `models.py`, `text.py`, `runtime.py` | VAD/model loading, pending audio, word stability and append-only commits; actual resolved device/state is observable |
| Desktop output | `typing.py` and Linux helpers in `system.py` | Send dictated text over stdin, retain clipboard fallback and restore the previous audio state on exit/failure |
| Configuration | `config.py`, `config/default.toml` | Environment overrides user TOML, then defaults; runtime settings load for the session |
| Model setup/cache | `setup.py`, `model_cache.py`, `gui_download.py` | Explicit downloads/repair and local validation; cancellable Qt-owned download children |
| Settings UI | `gui.py`, `gui_settings.py`, `gui_data.py`, `gui_system.py` | Keep blocking work off the Qt event loop; use the CLI/state contracts and testable pure settings helpers |
| Privacy | `privacy.py`, `offline.py`, `engine.py` | Telemetry opt-outs before inference imports; Linux process network guard before model/helper execution |

The engine's normal commit path requires a word to survive re-decoding as well as meet the configured lag. Forced final/max-pending flushes have separate progress rules. Inspect `session.py` and its tests before changing streaming timing; the pipeline summary alone does not describe every commit gate. [#120](https://github.com/iller7/type-as-you-speak/issues/120) records the churn regression and [#124](https://github.com/iller7/type-as-you-speak/issues/124) the onset-preservation fixes.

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
| `applet/` | Separately installed first-party KDE Plasma QML integration using status JSON |
| `packaging/` | DEB/RPM/Arch/Flatpak definitions, container qualification and private input-helper build |
| `scripts/` | Installation, dependency audit, recognition, release verification and documentation tooling |
| `.github/` | CI/release/Pages workflows, dependency updates, labels and contribution templates |
| `docs/` | User and developer site sources; generated output stays ignored |

[#20](https://github.com/iller7/type-as-you-speak/issues/20) keeps these responsibility boundaries. Move or split code when a concrete ownership problem requires it; a new wrapper directory or framework is not needed to navigate the existing application. Start with [contributor setup](contributor-setup.md), then choose checks from [Testing and platforms](testing.md).
