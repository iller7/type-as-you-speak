---
lang: en
title: "Verification and diagnostics"
parent: Privacy and security
nav_order: 7
---

# Verification and diagnostics

Linux CI uses `strace` during real recognition/VAD with pinned public assets, including a deliberate Hub telemetry call and a 15-second idle window. A positive control must observe sockets in a thread and child process first. Any networking syscall, tracer warning, missing control or probe failure fails the check; trace arguments are raw and temporary files are removed. This is a regression check for the exercised configuration, not proof about every future execution, model, device or platform. Broader native-build, desktop and GPU verification remains tracked in [issue #45](https://github.com/iller7/type-as-you-speak/issues/45).

Probe failures distinguish positive-control/inference stages, exit or signal status, tracer diagnostics and timeouts. Recognition reports contain only bounded counts, collection-order case numbers and setup/call/teardown phases; raw subprocess output, assertion payloads, paths and transcripts remain suppressed. The tracer requires exactly one complete recognition report even when the subprocess exits successfully. Missing reports, empty suites, failures, skips and deselected cases fail the check. Accuracy thresholds and the 15-second idle window are unchanged. See the [test evidence guide](evidence-privacy-probe.md) to map a case number to the public suite.

Monitor keeps only the most recent session transcript in an owner-only `0600` state file for Copy after Stop. A new session clears it before inference starts; Monitor stops displaying it and removes the file when its last update is at least one hour old. Expiry cleanup happens on access: if the app is closed, bytes can remain on disk until the next Monitor read or session start. Backups and filesystem recovery are outside this cleanup policy; this is not secure erasure.

Normal diagnostics contain model/device, timing and character counts rather than dictated text. Review existing logs before sharing them, especially logs from older releases. Audio capture and typing cross local trust boundaries: dictation goes to whichever application has focus, and input helpers must be restricted to your user. See [security guidance](https://github.com/iller7/type-as-you-speak/blob/master/SECURITY.md).

End-of-session replacement (`replace_at_end`, on by default) additionally reads the focused field's text through the desktop accessibility interface (AT-SPI) over the session Unix bus — local IPC only, never the network — to locate the dictated span and verify the replacement. The read-back stays in the dictation process: it is not logged, not written to disk and not sent anywhere. If the field cannot be read or verified, nothing is replaced and the final text stays in the capture panel. Strict offline mode is unaffected: AT-SPI is Unix-domain IPC, which the process guard allows.

The app classifies backend failures without copying exception messages into diagnostics. An unhandled session crash additionally records a payload-free fingerprint in the private log — the exception type and the code positions of its frames, never message text or arguments. Human-readable `tays status` reads the current session metadata and never prints the log. `tays status --json` keeps its existing fields.

Third-party programs and libraries can write directly to `live.log`, `tray.log` and `monitor.log`. The app cannot sanitise those writes. Treat the files as private and share only reviewed excerpts. `model-download.log` records a fixed outcome and an exit code.

Regression tests pin the char-count-only session contract, the silent readable hotword/tail/cleanup/replacement/voice-command loaders, the user text hook's stdin-only payload and facts-only logging, and an end-to-end sentinel sweep across `live.log` and session stderr.
