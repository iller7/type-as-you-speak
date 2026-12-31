---
lang: en
title: "Fedora 45 and Python 3.15"
parent: Test evidence
nav_order: 5
---

# Fedora 45 and Python 3.15

The Fedora matrix builds Fedora 45, which uses its system Python 3.15 and `python3-onnxruntime` RPM rather than a nonexistent cp315 PyPI wheel. The ONNX Runtime API floor is 1.26; ordinary wheel bundles remain locked to 1.32. A Fedora build records its native ONNX provider NEVRA, validates the combined environment, and audits the actual provider plus its installed Python dependency closure. It rejects a bundled ONNX copy shadowing the declared native provider.

After a clean Fedora 45 RPM install and an offscreen Qt check, CI runs CPU recognition with system Python in a separate test stage. It downloads and verifies the pinned model first. With external networking disabled, it then traces the public recognition suite and 15 seconds of idle time. The offline guard and recognition engine must load from the RPM. The test reports counts, without exposing transcripts. This covers the packaged CPU path. Microphone, desktop, GPU and PyPI-only Python 3.15 installations need separate checks.

The CI lane using the default image checks its expected Fedora version, so a future Dependabot major-image change cannot silently test or label a different distro. Native OS libraries are serviced by Fedora; the Python advisory scan is not a complete OS vulnerability scan.
