---
lang: en
title: "Privacy probe diagnostics"
parent: Test evidence
nav_order: 6
---

# Privacy probe diagnostics

The Linux native-network probe captures subprocess output privately and exposes only the failing stage, numeric exit/signal status and bounded recognition counts/case numbers. Tracer warnings and timeouts still fail closed. A case number is its one-based position in this collection, using the same checkout and locked dependencies:

```sh
uv run --locked pytest --collect-only -q -m recognition tests/recognition/test_recognition.py
```

Collection does not download a model or use a microphone. Reports omit node IDs, parameters, paths, transcripts, assertion payloads and raw stdout/stderr. The standalone recognition step retains its accuracy/latency acceptance; the traced probe runs the same cases and thresholds plus its telemetry attempt and 15-second idle window. A skipped, deselected, empty or incomplete probe cannot report success. An ARM64 pause-composite accuracy failure was reproduced with and without tracing under #45; that does not establish the cause of the earlier intermittent x86 CI failure or certify ARM packages.
