---
lang: en
title: "Lifecycle and privacy boundaries"
parent: Architecture
nav_order: 5
---

# Lifecycle and privacy boundaries

`tays start` holds a session lock and runs the engine in the foreground. `toggle` starts a detached session or stops the existing one. Status JSON lets the settings UI and Plasma applet report preparation, readiness and the actual active device. Treat locking and cleanup as lifecycle contracts: tests cover stale state, repeated starts and shutdown/start handover ([#115](https://github.com/iller7/type-as-you-speak/issues/115), [#136](https://github.com/iller7/type-as-you-speak/issues/136)).

Strict offline dictation applies an irreversible process-local Linux network restriction before inference and helpers. Model downloads run separately and remain explicit. Telemetry stays disabled even when strict mode is off. Keep speech out of command arguments and diagnostics; [#135](https://github.com/iller7/type-as-you-speak/issues/135) records the stdin input-helper change. The [privacy guide](privacy.md) owns the security model and its limits.
