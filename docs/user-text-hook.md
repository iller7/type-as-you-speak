---
lang: en
title: "User text hook"
parent: Privacy and security
nav_order: 4
---

# User text hook

The optional text hook (`text_hook`, off by default) is the one feature that deliberately hands your dictation text to a program you choose: the hook is your own executable, and rewriting the text is its job. What the app guarantees around it:

- **Separate child process, outside the restricted dictation process.** The hook runs as a short-lived child of the dictation process — the same shape as the clipboard-restore helper — and the spawn gate fails closed before it runs: under strict mode the guard is installed at session start and the hook is refused instead (next bullet). The dictation text travels on the child's stdin pipe only: never in arguments, never as an environment variable, never in a file. The reply comes back on stdout. What the child does inherit: a minimal documented environment allowlist — `PATH`, `HOME`, `LANG`, every `LC_*` locale variable and the hook's own `DICTATE_TEXT_HOOK*` overrides; the rest of the application's environment stays with the application. It is not run through a shell, so no shell profile applies; use absolute paths for anything the script calls itself.
- **Refused under strict offline** (the #456 decision). A user script's network behaviour is unverifiable, so strict mode never runs the hook: the original text is typed instead. Turning strict offline off is an explicit user choice — and it does not add a cloud service: the app ships none. The hook's own code is a trust boundary the app cannot police; that is exactly why it is refused where network access is denied.
- **Never at the cost of your dictation.** A timeout, a non-zero exit, an oversized or undecodable reply, or an empty one injects the original text, and a timed-out segment is never retried. The timeout bound is configurable (`text_hook_timeout_s`, 30 by default); a value that is not a positive number keeps the default, because the bound never disappears. The path is validated at configuration time (exists + executable), and a warning names the key — never the path.
- **Facts only in the logs.** Exception types, exit codes and counts — never the dictated text, the hook's output or the configured path. The regression tests pin this contract, including the strict-offline refusal.
