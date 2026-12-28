---
lang: en
title: "Privacy and security"
nav_order: 8
---

# Privacy and network access

This guide describes the current source checkout. Download binaries from [the latest published release](https://github.com/iller7/type-as-you-speak/releases/latest); unreleased source changes may differ. Desktop/GPU acceptance remains in progress.

{% include page-outline.md %}

## Strict offline dictation

**Strict offline dictation is enabled by default.** In the GUI, use Settings → **Strict offline dictation**, save, then stop and restart dictation. The status panel shows the active session's protection separately from your saved preference. An older session with no protection status is shown as unknown; restart it.

Download the selected model with the GUI's **Download** button, `tays download`, or `tays setup --download-model` before dictating. `tays download tiny.en` downloads a particular model; it does not change your selected model. Setup/download processes can contact upstream hosting services, exposing ordinary connection metadata such as your IP address. They do not send your dictation. Model download access remains available when strict mode is selected.

Cache-availability checks make no network requests. Explicit setup/GUI downloads of standard public models use anonymous requests, without forwarding a saved Hub token; custom Hub repositories retain the Hub client’s configured authentication. Model downloads contain no dictation.

The GUI discards child stdout/stderr and records only a fixed outcome/exit code in an owner-only bounded log; older logs may still contain raw downloader output. Cancellation, timeout and window close stop the managed download child.

Strict dictation uses cached/local model files only, including GPU and CPU fallbacks. Models are initialized before microphone capture. If a model is missing, or Linux network protection cannot be installed, dictation stops with an error. It never silently downgrades to an online session. Invalid `strict_offline` values retain strict mode; `DICTATE_STRICT_OFFLINE` is an explicit per-process override. The GUI shows that override and disables the checkbox while it is present; saving other settings does not overwrite the stored privacy preference.

Linux applies a process-local seccomp filter before starting session helpers or importing inference code. Only Unix-domain sockets are allowed, preserving local audio/input/desktop IPC. Other socket families and io_uring are blocked; the restriction covers existing threads and inherited child processes. Inherited non-Unix sockets and io_uring descriptors cause startup to fail. This needs `libseccomp2` on Debian/Ubuntu or `libseccomp` on Fedora/Arch; native DEB/RPM packages declare it. No root access or system firewall changes are needed.

**Strict dictation enforces privacy before the first inference import**

```mermaid
flowchart TD
    BOOT["Dictation process startup"] --> TEL["Telemetry opt-outs<br/>privacy.configure_environment() sets the ORT, Hub, Xet<br/>and DO_NOT_TRACK overrides before inference imports;<br/>ONNX events are disabled via its API.<br/>Enforced even when strict mode is off."]
    TEL --> STRICT{"strict_offline enabled?<br/>(strict is the default)"}
    STRICT -->|"on"| GUARD["offline.enforce() installs a<br/>process-local seccomp filter before<br/>session helpers or inference imports"]
    GUARD --> SOCK["Only Unix-domain sockets are allowed;<br/>other socket families and io_uring are blocked;<br/>inherited non-Unix/io_uring descriptors fail startup"]
    STRICT -->|"off"| MODEL
    SOCK --> MODEL{"Model available from<br/>cached/local files?"}
    MODEL -->|"yes"| INIT["Models initialize from cached/local files<br/>before microphone capture"]
    MODEL -->|"no"| ERR["Stop dictation with an error —<br/>never a silent online downgrade"]
    INIT --> DICTATE["Microphone capture begins; dictation<br/>stays in the restricted process"]

    subgraph DOWNLOADS["Explicit exception: downloads"]
        CMD["tays setup --download-model, tays download<br/>or the GUI Download button"] --> DL["Setup and model downloads may use the network —<br/>anonymously for standard public models, with no dictation —<br/>in a separate process outside the restricted<br/>dictation process"]
    end
    class STRICT,MODEL decision
```

The restriction covers the dictation process and its children. Existing desktop services, privileged drivers, the OS and applications receiving typed text remain separate trust boundaries. Allowed Unix IPC could be used by deliberately hostile code to ask another service to make connections; this is not a malware sandbox. macOS and Windows desktop ports are out of scope before v1.

Disabling strict mode permits automatic model retrieval again; it does not enable a cloud transcription service or telemetry. No cloud dictation service exists today. Future cloud features must be rejected in strict mode and require their own explicit opt-in otherwise.

## Transcript history (opt-in)

Dictated text is kept in the local history by default (turn it off in the Settings History tab). When `transcript_history` is on, the final text of each completed dictation session is appended to a SQLite database you own at `$XDG_DATA_HOME/type-as-you-speak/history.db` (file `0600`, directory `0700`): a timestamp and the text, nothing else — never audio, never which application received it, and nothing leaves your machine. A pre-migration plain JSONL file is imported once on first access. The settings History tab lists the entries, deletes single entries or everything, and sets an automatic retention period (off / 7 days / 30 days); purging happens the next time the history is read or written — no timer, no background process. The feature is on by default, purely local, and strict offline mode is unaffected.

## Clipboard fallback

When ydotool is unavailable, dictated text is delivered on the clipboard instead of being typed. The clipboard is a privacy-relevant surface: clipboard managers keep a history of everything that passes through, and other applications can read it. The fallback therefore treats the dictated text as something to put back, not to keep:

- The previous clipboard is read once, before the session's first overwrite, and only while a restore is scheduled (`clipboard_restore_s` > 0). The snapshot lives in the session's memory for the session's duration — never written to disk.
- At session end the snapshot is handed to a short-lived detached restore helper over a pipe — never in arguments, the environment, a file or the logs. Logs carry exception types only, never clipboard content.
- The helper restores the snapshot only while the clipboard still holds the dictation text; anything the user (or another application) copied in the meantime wins. It fires `clipboard_restore_s` seconds (30 by default) after the session ends; `0` disables the restore and the dictation text stays on the clipboard, as before.
- The helper inherits the strict-offline guard and never touches the network. Nothing about this path leaves the machine.

## User text hook

The optional text hook (`text_hook`, off by default) is the one feature that deliberately hands your dictation text to a program you choose: the hook is your own executable, and rewriting the text is its job. What the app guarantees around it:

- **Separate child process, outside the restricted dictation process.** The hook runs as a short-lived child of the dictation process — the same shape as the clipboard-restore helper — and the spawn gate fails closed before it runs: under strict mode the guard is installed at session start and the hook is refused instead (next bullet). The dictation text travels on the child's stdin pipe only: never in arguments, never as an environment variable, never in a file. The reply comes back on stdout. What the child does inherit: a minimal documented environment allowlist — `PATH`, `HOME`, `LANG`, every `LC_*` locale variable and the hook's own `DICTATE_TEXT_HOOK*` overrides; the rest of the application's environment stays with the application. It is not run through a shell, so no shell profile applies; use absolute paths for anything the script calls itself.
- **Refused under strict offline** (the #456 decision). A user script's network behaviour is unverifiable, so strict mode never runs the hook: the original text is typed instead. Turning strict offline off is an explicit user choice — and it does not add a cloud service: the app ships none. The hook's own code is a trust boundary the app cannot police; that is exactly why it is refused where network access is denied.
- **Never at the cost of your dictation.** A timeout, a non-zero exit, an oversized or undecodable reply, or an empty one injects the original text, and a timed-out segment is never retried. The timeout bound is configurable (`text_hook_timeout_s`, 30 by default); a value that is not a positive number keeps the default, because the bound never disappears. The path is validated at configuration time (exists + executable), and a warning names the key — never the path.
- **Facts only in the logs.** Exception types, exit codes and counts — never the dictated text, the hook's output or the configured path. The regression tests pin this contract, including the strict-offline refusal.

## Speech readback

The optional speech readback (`speech_readback`, off by default) speaks the **last delivered segment** of a session after dictation ends — a confirmation of what was captured, not the whole transcript. What the app guarantees around it:

- **Local speech only, over a stdin pipe.** The text is handed to the desktop's speech-dispatcher stack (`spd-say` pipe mode) on the child's stdin — never in arguments, never as an environment variable, never in a file. The child is detached and fire-and-forget; nothing is logged but a character count. A machine without `spd-say` simply does not speak.
- **Runs under strict offline — the deliberate deviation from the text hook.** The hook runs arbitrary user code and is refused under strict mode; the readback runs a fixed local toolchain: the inherited process guard denies the child's network sockets, so network synthesis is structurally impossible, while local speech-dispatcher IPC stays. Turning strict offline off does not add a cloud service — the app ships none.
- **Never fights your audio.** The readback fires after the duck is fully restored, at your normal volume, and only on the delivered path: a cancelled or silent session never speaks.

## Telemetry controls

The app enforces these before inference imports, including in setup/model-download children and the public test-model preparation tool:

| Dependency                                              | Control and reviewed scope                                                                                                                                                                                                    |
| ------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| ONNX Runtime (locked 1.32; Fedora-native 1.26)          | `ORT_DISABLE_TELEMETRY=1` before import, plus the API event opt-out before model/VAD construction. The early setting prevents 1DS initialization; the API additionally covers legacy Windows events.                          |
| Hugging Face Hub 1.16.1                                 | `HF_HUB_DISABLE_TELEMETRY=1` and `DO_NOT_TRACK=1`; these suppress its telemetry helper without disabling explicit model downloads.                                                                                            |
| Native hf-xet 1.8.0 downloader                          | The Hub opt-out also applies; `HF_XET_TELEMETRY_ENABLED=0` is set explicitly.                                                                                                                                                 |
| HTTPX/httpcore/anyio and HTTP/TLS support               | Used for explicit Hub transfers, not a separate analytics integration. Download requests still disclose connection metadata; disabling telemetry does not make downloads anonymous.                                           |
| faster-whisper, CTranslate2, tokenizers, NumPy and PyAV (Python installs) | Live dictation passes samples directly to the model. The DEB and RPM file helper sends local audio to system FFmpeg over a pipe, restricts input protocols to pipes and disables FFmpeg reports.        |
| PySide6 Essentials / Qt                                 | The app does not integrate Qt Insight, a crash uploader or an analytics SDK. GUI model downloads have the same telemetry policy. User-requested documentation links open in your browser, which has its own privacy settings. |

These opt-outs override inherited telemetry-enabling values and remain enforced when strict mode is off. CLI help/version do not load inference libraries. Importing the app into a process that already initialized dependencies cannot undo earlier activity; use the normal `tays` entry point in a fresh process. See [ONNX privacy documentation](https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md), [Hub controls](https://huggingface.co/docs/huggingface_hub/package_reference/environment_variables#hfhubdisabletelemetry) and [Xet telemetry](https://huggingface.co/docs/hub/main/en/xet/telemetry).

## Verification and diagnostics

Linux CI uses `strace` during real recognition/VAD with pinned public assets, including a deliberate Hub telemetry call and a 15-second idle window. A positive control must observe sockets in a thread and child process first. Any networking syscall, tracer warning, missing control or probe failure fails the check; trace arguments are raw and temporary files are removed. This is a regression check for the exercised configuration, not proof about every future execution, model, device or platform. Broader native-build, desktop and GPU verification remains tracked in [issue #45](https://github.com/iller7/type-as-you-speak/issues/45).

Probe failures distinguish positive-control/inference stages, exit or signal status, tracer diagnostics and timeouts. Recognition reports contain only bounded counts, collection-order case numbers and setup/call/teardown phases; raw subprocess output, assertion payloads, paths and transcripts remain suppressed. The tracer requires exactly one complete recognition report even when the subprocess exits successfully. Missing reports, empty suites, failures, skips and deselected cases fail the check. Accuracy thresholds and the 15-second idle window are unchanged. See the [test evidence guide](test-evidence.md#privacy-probe-diagnostics) to map a case number to the public suite.

Monitor keeps only the most recent session transcript in an owner-only `0600` state file for Copy after Stop. A new session clears it before inference starts; Monitor stops displaying it and removes the file when its last update is at least one hour old. Expiry cleanup happens on access: if the app is closed, bytes can remain on disk until the next Monitor read or session start. Backups and filesystem recovery are outside this cleanup policy; this is not secure erasure.

Normal diagnostics contain model/device, timing and character counts rather than dictated text. Review existing logs before sharing them, especially logs from older releases. Audio capture and typing cross local trust boundaries: dictation goes to whichever application has focus, and input helpers must be restricted to your user. See [security guidance](https://github.com/iller7/type-as-you-speak/blob/master/SECURITY.md).

End-of-session replacement (`replace_at_end`, on by default) additionally reads the focused field's text through the desktop accessibility interface (AT-SPI) over the session Unix bus — local IPC only, never the network — to locate the dictated span and verify the replacement. The read-back stays in the dictation process: it is not logged, not written to disk and not sent anywhere. If the field cannot be read or verified, nothing is replaced and the final text stays in the capture panel. Strict offline mode is unaffected: AT-SPI is Unix-domain IPC, which the process guard allows.

The app classifies backend failures without copying exception messages into diagnostics. An unhandled session crash additionally records a payload-free fingerprint in the private log — the exception type and the code positions of its frames, never message text or arguments. Human-readable `tays status` reads the current session metadata and never prints the log. `tays status --json` keeps its existing fields.

Third-party programs and libraries can write directly to `live.log`, `tray.log` and `monitor.log`. The app cannot sanitise those writes. Treat the files as private and share only reviewed excerpts. `model-download.log` records a fixed outcome and an exit code.

Regression tests pin the char-count-only session contract, the silent readable hotword/tail/cleanup/replacement/voice-command loaders, the user text hook's stdin-only payload and facts-only logging, and an end-to-end sentinel sweep across `live.log` and session stderr.

## Documentation website

The documentation site uses no cookies, analytics or tracking identifiers. Choosing light or dark mode saves only a `tays-theme` preference in this browser's local storage; it is not sent as a cookie or analytics event. If storage is unavailable, the site follows your system's colour preference. Search uses a local index, with system fonts and site-hosted scripts/styles rather than third-party services.
