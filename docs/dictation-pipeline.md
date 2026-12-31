---
lang: en
title: "Dictation pipeline"
parent: Architecture
nav_order: 3
---

# Dictation pipeline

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
6. **Type** — keystrokes go to the focused window via ydotool (clipboard fallback if that fails). Some utterances are commands, not dictation: a segment that equals a command phrase exactly (whole-utterance match, #430) sends the matching keystrokes through the same backend instead of typing text — see [Voice commands](voice-commands.md). The optional user text hook (`text_hook`, #456) then rewrites the final dictation text in a child process outside the dictation process before injection — refused under strict offline, and any hook failure injects the original text; see [Text hook](text-hook.md). Background output is ducked while the session is active; setting duck_volume_pct to zero uses muting.
7. **Finalise at session end** — when dictation ends, one last whole-text pass re-runs the hallucination cleaner over the full committed transcript: artifacts that span a commit boundary (a repetition loop split across two commits, a stock phrase cut mid-phrase, a trailing repeat broken at the boundary) are invisible per segment but visible in the joined text, and are removed there. When the finalised text differs from the typed span, the app can silently replace the dictated span in the focused field — verified against the field, span-only, toggle `replace_at_end` (on by default), see [Replace at end](replace-at-end.md).

Before decoding, the session rejects silence and checks the detected region’s minimum duration, then retains up to 400 ms of already-captured audio on each side, following [faster-whisper’s VAD padding convention](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/vad.py). Bounded context avoids recognition changes from tight crops without adding capture delay or synthetic audio. Duration eligibility is checked before padding, and the onset search and silence guards remain active.

When Whisper commits a prefix and leaves more words pending, the next decode starts up to 100 ms before the estimated boundary. This protects short words that start earlier than the timestamp suggests. Only audio already in memory overlaps. The confirmation history advances by the number of committed words.

Recognition uses a compatible GPU when available or the CPU. Measure latency and contention on the target hardware; container checks do not establish real-time performance.
