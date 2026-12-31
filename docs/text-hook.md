---
lang: en
title: "Text hook"
parent: Text processing
nav_order: 4
---

# Text hook

For everything the built-in corrections cannot express — your own formatting conventions, a glossary pass, an external tool you already trust — there is an opt-in **text hook**: your own executable, set as `text_hook = "/path/to/your/script"`. It is off by default (`text_hook = ""`) and there is no settings-window control in this first release: it is a TOML-only knob, per-run overrides `DICTATE_TEXT_HOOK` and `DICTATE_TEXT_HOOK_TIMEOUT_S`.

The contract is deliberately small. For every committed segment — the final dictation text, after guards, cleanup, replacements and voice-command matching — the app runs your executable as a child process, writes the text to its **stdin** and reads the rewritten text from its **stdout** (one trailing newline is ignored). The path is the only argument; the dictation text itself never travels in arguments, as an environment variable or in a file. Your script's exit code, runtime and output are yours: a timeout, a non-zero exit, an oversized reply (> 64 KiB), undecodable bytes or an empty one all inject the **original** text — a broken hook never costs you the dictation, and the failing segment is never retried: a script that timed out will not succeed on retry, so the next segment simply runs the hook again. The timeout bound is `text_hook_timeout_s` — seconds allowed per committed segment, 30 by default; a value that is not a positive number keeps the default, because the bound never disappears (a hung hook must not block injection). What the child sees: the text on stdin, plus a minimal documented environment allowlist — `PATH`, `HOME`, `LANG`, every `LC_*` locale variable and the hook's own `DICTATE_TEXT_HOOK*` overrides; the rest of the application's environment stays with the application. It is not run through a shell, so no shell profile applies; use absolute paths for anything the script calls itself.

```mermaid
sequenceDiagram
    participant A as App
    participant H as Your script
    A->>H: spawn the child, the segment on stdin
    alt in time and exit 0
        H-->>A: rewritten text on stdout
    else timeout, non-zero exit, oversized, undecodable or empty
        A->>A: inject the original text instead
    end
```

Two safety rails apply. The path is validated at configuration time: it must exist and carry the executable bit, or `tays` warns at session start (the warning names the key, never the path — paths can be private). And **strict offline mode refuses the hook** (the #456 decision): a user script's network behaviour is unverifiable, so under strict offline the hook is never run and the original text is typed. Turning strict offline off is your explicit choice — the app itself ships no cloud service either way.

The hook sees your dictation text: that is the point, and it is why the disclosure matters. It runs outside the dictation process, as a short-lived child — the same shape as the clipboard-restore helper — and the spawn gate fails closed: under strict mode the guard is already installed and the hook is refused before it can spawn. Nothing is logged but facts: exception types, exit codes and counts — never the dictated text, the script's output or the configured path. See [privacy](privacy.md#user-text-hook) for the full disclosure.
