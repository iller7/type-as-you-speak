---
lang: en
title: "Strict offline dictation"
parent: Privacy and security
nav_order: 1
---

# Strict offline dictation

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
