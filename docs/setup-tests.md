---
lang: en
title: "Run the test suite"
parent: Contributor setup
nav_order: 5
---

# Run the test suite

```sh
uv sync --locked --extra gui
uv run --locked pytest
```

A full suite run leaves several gigabytes of scratch under `/tmp`: the source-install tests build real virtual environments, and the heaviest single test builds three of them. pytest keeps the scratch directories of the last three runs by default (`tmp_path_retention_count`), so repeated runs multiply the footprint. On machines where `/tmp` is a small RAM-backed tmpfs that can fill the filesystem and fail unrelated tests with `No space left on device` — a disk-pressure artifact, not a code defect. 

Remove `/tmp/pytest-of-<user>` between runs, or pass `--basetemp` pointing at a disk-backed directory (pytest removes that directory when it exists, so do not point it at anything valuable).

`make test` and the hosted Python 3.14 job enforce the branch coverage floor in `pyproject.toml`. Keep the floor at or below reproducible results across supported development environments and raise it as coverage improves. Python 3.11–3.13 run the same suite without coverage and install a wheel built directly from the checkout. Python 3.14 installs a wheel built from the source archive.

The Python 3.14 job renders the coverage summary — the overall figure and the floor verdict — directly from its own JSON report; the per-module breakdown lives in the HTML artifact (#775). GitHub keeps the Python 3.14 JSON and HTML reports for seven days. To inspect the same summary locally, run `uv run --locked pytest --cov=type_as_you_speak --cov-report=json` followed by `uv run --locked python scripts/coverage-summary.py coverage.json`.

Use `make check` for the complete local code/workflow checks. No local cloud LLM account is required.

`make check` also runs the offline supplemental-notice verifier (`scripts/check-third-party-notices.py`), which rejects missing, corrupt or version-drifted upstream licence texts and manifest hashes without downloading anything. Native package checks also verify the bundled Silero VAD model hash. Distribution checks compare the licence declarations and notice bytes in both Python archives with the checkout. See the [notices README](https://github.com/iller7/type-as-you-speak/tree/master/packaging/third-party-notices) for the manifest layout and upgrade review.

Tests exercise the real configuration and session code. Decoder, audio-source, clock, notification and OS-command boundaries are controlled where real execution would download models, require hardware or type into the desktop. Synthetic sample arrays test control flow, not speech accuracy. Fast tests must not use a microphone, launch input tools, download models or consume private audio. New inference fixtures need reviewed provenance, pinned model settings and documented accuracy/latency tolerances.

Run `uv run --locked pytest tests/gui tests/privacy --cov=type_as_you_speak --cov-report=term-missing --cov-fail-under=0` for a focused coverage report. The offscreen Settings tests use temporary files, simulated GPU detection and substitutes for native dialogs, the clipboard and external editors. They exercise recovery after read errors, model selection, cancellation and download log handling. Save tests inject failures at each file, check byte-for-byte restoration and verify what the dialog reports when recovery or cleanup also fails. Only the full suite enforces the project coverage floor.
