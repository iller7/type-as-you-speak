---
lang: en
title: "Test evidence"
parent: Developing
nav_order: 4
has_children: true
has_toc: false
---

# Test evidence

The measurements and regressions behind the coverage claims on [Testing and platforms](testing.md): CPU baselines, probes, hardware checks and lifecycle evidence.

Each evidence track, one page each:

- [Real CPU recognition baseline](evidence-cpu-baseline.md) — the pinned tiny.en baseline the CPU matrix runs and verifies.
- [Linux performance benchmark](evidence-linux-bench.md) — the weekly performance benchmark and how to opt in.
- [Granite, Parakeet and Cohere CPU probes](evidence-cpu-probes.md) — the parakeet / granite / cohere validation probes.
- [Explicit GPU recognition](evidence-gpu.md) — the hash-verified recording suite on real GPU hardware.
- [Fedora 45 and Python 3.15](evidence-fedora315.md) — the Fedora 45 / Python 3.15 matrix build.
- [Privacy probe diagnostics](evidence-privacy-probe.md) — what the native-network probe exposes, and what it keeps private.
- [Model download lifecycle](evidence-download-lifecycle.md) — the download lifecycle tests: corrupt, empty and incomplete models.
- [Desktop lifecycle regressions](evidence-desktop-lifecycle.md) — the offscreen desktop lifecycle regressions.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="real-cpu-recognition-baseline"></a>
<a id="linux-performance-benchmark"></a>
<a id="granite-parakeet-and-cohere-cpu-probes"></a>
<a id="explicit-gpu-recognition"></a>
<a id="fedora-45-and-python-3-15"></a>
<a id="privacy-probe-diagnostics"></a>
<a id="model-download-lifecycle"></a>
<a id="desktop-lifecycle-regressions"></a>
