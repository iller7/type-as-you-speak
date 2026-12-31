---
lang: en
title: "Speech readback"
parent: Privacy and security
nav_order: 5
---

# Speech readback

The optional speech readback (`speech_readback`, off by default) speaks the **last delivered segment** of a session after dictation ends — a confirmation of what was captured, not the whole transcript. What the app guarantees around it:

- **Local speech only, over a stdin pipe.** The text is handed to the desktop's speech-dispatcher stack (`spd-say` pipe mode) on the child's stdin — never in arguments, never as an environment variable, never in a file. The child is detached and fire-and-forget; nothing is logged but a character count. A machine without `spd-say` simply does not speak.
- **Runs under strict offline — the deliberate deviation from the text hook.** The hook runs arbitrary user code and is refused under strict mode; the readback runs a fixed local toolchain: the inherited process guard denies the child's network sockets, so network synthesis is structurally impossible, while local speech-dispatcher IPC stays. Turning strict offline off does not add a cloud service — the app ships none.
- **Never fights your audio.** The readback fires after the duck is fully restored, at your normal volume, and only on the delivered path: a cancelled or silent session never speaks.
