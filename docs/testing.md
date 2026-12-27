---
lang: en
title: "Testing and platforms"
parent: Developing
nav_order: 3
---

# Testing and platform targets

The product target is Linux across distributions and desktops. Current working desktop integration is Linux-specific. A portable-code CI pass does not mean desktop dictation or installers work on that operating system.

{% include page-outline.md %}

## Automated layers

| Layer | Environments | What it establishes |
| --- | --- | --- |
| Shared behaviour and installed wheel | Ubuntu 24.04 with Python 3.11, 3.12, 3.13 and 3.14 | Configuration/session/privacy regressions, installed help/version and inference/GUI dependency imports |
| Native DEB/RPM packages | Five x86-64 profiles listed below | Locked dependency build/audit, clean install, offscreen Qt and installed input-helper checks; verified predecessor upgrade, rejected archive, downgrade/re-upgrade and uninstall |
| Known-audio inference | Ubuntu Python 3.14, installed Ubuntu DEBs and Fedora 45 RPM | Public recordings, noisy and streamed variants, and silence on CPU. The network trace starts after model preparation and includes 15 seconds of idle time. |
| Arch | Digest-pinned Arch x86-64 image | [Offline metadata and build, package install, imports, CLI and offscreen Qt](install-arch.md) |
| Documentation | Locked Jekyll/Just the Docs build on Ubuntu 24.04 | Generated CLI/default references and rendered local links/fragments/HTML resource URLs; Pages publication after merge |
| Desktop, permissions and GPU | Target hardware or disposable graphical machines | Microphone, focused-window input, shortcuts, clipboard, permissions, acceleration and installer/update behaviour; manual acceptance remains open |

The shared suite also runs property-based tests (hypothesis, a dev-only dependency) over the pure text-cleaning functions in `text.py`: hallucination stripping, repetition-loop detection, whitespace collapsing and hotword-leak detection (#438). They generate synthetic inputs only, with deterministic seeds, and run inside the default fast suite.

### Native package environment matrix

| Distribution | Native Python ABI | ONNX Runtime profile | Qualification |
| --- | --- | --- | --- |
| Debian 12 | 3.11 | Locked bundled wheel | Clean install and full package lifecycle |
| Debian 13 | 3.13 | Locked bundled wheel | Clean install and full package lifecycle |
| Ubuntu 24.04 | 3.12 | Locked bundled wheel | Clean install, package lifecycle, installed CPU recognition and strict offline network trace |
| Ubuntu 26.04 | 3.14 | Locked bundled wheel | Clean install, package lifecycle, installed CPU recognition and strict offline network trace |
| Fedora 45 | 3.15 | Fedora's native `python3-onnxruntime` RPM | Clean install, package lifecycle, installed CPU recognition and strict offline network trace |

These are the native distro interpreters recorded by [package CI](https://github.com/iller7/type-as-you-speak/blob/master/.github/workflows/packages.yml), separate from the four-version shared-Python matrix. Patch versions move with distro security updates. Fedora 45's native ONNX profile does not establish Python 3.15 support for ordinary PyPI-only source installs; those currently use Python 3.11–3.14.

Every DEB/RPM lane verifies a signed stable predecessor strictly older than the candidate. The lifecycle harness runs as container root, checks installed package/CLI versions and preserves synthetic configuration/data/cache contents, permissions and ownership through the transactions. It rejects an invalid archive before unpacking; it does not simulate interrupted writes or power loss. The [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md#native-upgrade-qualification) owns the detailed process and local qualification instructions.

PR #157 verified v0.5.7 → the v0.6.0 candidate on all six profiles. This is evidence for that tested pair; future candidate builds select their own predecessor. Merging the checks does not publish a new app release or certify desktop-user behaviour/configuration migrations.

The Linux ARM64 workflow checks an experimental Ubuntu 24.04 DEB on a native ARM64 runner. It tests installation, Qt, offline CPU recognition and strict-mode network tracing. The locked PySide6 and Shiboken ARM64 wheels require glibc 2.39 or newer. Release packages still target x86-64. CPU checks do not certify GPU acceleration.

## CI validation scope

| Change or event                                                                   | Validation                                                                                                                                        |
| --------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| Pull request containing only recognized static documentation                      | Quality/security lint, CI policy regressions and wheel/source metadata checks; site build/link checks when site inputs change; no platform matrix, recognition downloads or native package builds |
| Other pull requests, including runtime, dependency, packaging or workflow changes | Full quality, platform/recognition and native-package validation; PRs qualify Ubuntu 26.04, Fedora 45 and Arch. Scheduled, manual and release builds run the full DEB matrix |
| Default manual and scheduled CI | Full application/package validation and documentation build |
| Manual CI with `validation=granite`, `validation=parakeet` or `validation=cohere` | Selected [CPU probe](test-evidence.md#granite-parakeet-and-cohere-cpu-probes) only |
| Release tag publisher | Full application/package qualification and release verification; Pages has a separate publication trigger |
| Master pushes | No duplicate application/package CI; relevant toolchain changes refresh shared caches without application qualification; CodeQL, release-please and Pages retain separate triggers |

The [selection policy](https://github.com/iller7/type-as-you-speak/blob/master/scripts/ci-policy.py) checks the actual PR merge against the event's base/head commits and considers both sides of a rename. Unknown paths, executable files, symlinks or ambiguous metadata select full validation. Failed selection, failed/cancelled jobs and unexpected skips cannot satisfy the required `passed` gate. Release checks default to full validation when called without selection inputs.

Required PR checks validate changes before merge. The tag-triggered publisher owns release qualification and artifact builds for the exact merged commit, followed by checksums, provenance, immutable publication and public-download verification. Full application/package CI does not also run on master pushes. Weekly and manual CI retain full validation. Native jobs restore the shared master toolchain cache and qualify the packages they build — the test suite itself is gated by the platform matrix; trusted cache refreshes and dependency invalidation are described in the [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md#shared-toolchain-cache). Direct or bypassed master pushes do not receive the application matrix automatically; use manual CI when necessary.

CodeQL retains its separate PR, master and weekly triggers. Release-please still updates the release PR after master merges, and Pages retains its documentation/publication triggers. These trigger boundaries do not change supported platforms or reduce the full checks required for runtime PRs and releases.

## Desktop acceptance matrix

The `desktop-probe` workflow checks the app’s clipboard fallback when the typing helper is unavailable. It seeds a known previous clipboard, sends synthetic text through Xvfb with xclip and headless Sway with wl-clipboard, checks the exact bytes, and verifies the save/restore path: the fallback snapshots the previous clipboard before overwriting it, and the detached restore helper puts it back while the clipboard still holds the dictation text — and leaves a changed clipboard alone. Strict mode must still reject an Internet socket. Run `timeout 60 bash scripts/check-desktop-clipboard.sh` as an ordinary Linux user with Python 3.11+, libseccomp, xvfb-run, xauth and those tools installed. The probe uses private displays. Focused typing, real clipboard managers and KDE/GNOME sessions still need desktop testing.

The audio job in `desktop-probe` uses a private PulseAudio server with two virtual outputs. It checks volume recovery across an output switch and a lost connection, then sends a generated tone through the live FFmpeg reader in strict offline mode and checks shutdown. Run `timeout 60 /usr/bin/python3 -I scripts/check-desktop-audio.py` as an ordinary Linux user with Python 3.11+, NumPy, libseccomp, PulseAudio, its client tools and FFmpeg. It uses no microphone or speakers. Physical devices, PipeWire and speech onset under load still need live testing.

| Platform target  | Coverage to establish before claiming support                                                                                                                                         |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Linux on Wayland | KDE Plasma, GNOME and representative wlroots compositors such as Sway; verify input/clipboard tools and permission paths independently                                                |
| Linux on X11     | KDE Plasma, GNOME and representative desktops such as Xfce, Cinnamon, MATE or LXQt; verify display-protocol behaviour rather than assuming a desktop name implies compatibility       |

Use a risk-based matrix rather than every distro × desktop × GPU × Python combination. Start with each distinct platform API, display protocol and package ABI; add regressions for reported combinations. Record versions and actual evidence in [#6](https://github.com/iller7/type-as-you-speak/issues/6), Linux desktop QA in [#7](https://github.com/iller7/type-as-you-speak/issues/7), and hardware-inference evidence in the issue tracking that run — [#8](https://github.com/iller7/type-as-you-speak/issues/8) collected the first recorded CPU/NVIDIA runs and is closed.

## Current gaps

Automated coverage is not a full platform certification. [#4](https://github.com/iller7/type-as-you-speak/issues/4) records the completed automated-suite work, including GUI/save/download, model-cache and lifecycle regressions. Real compositor/input/microphone acceptance remains in [#7](https://github.com/iller7/type-as-you-speak/issues/7), source installation/migration in [#18](https://github.com/iller7/type-as-you-speak/issues/18). Hardware-inference evidence is recorded per issue — [#8](https://github.com/iller7/type-as-you-speak/issues/8) collected the first recorded runs and is closed; [Test evidence](test-evidence.md) describes what was measured and what remains. Keep each gap open until its own acceptance criteria are met; one hosted runner does not certify a desktop platform.

## Where the detail lives

The recognition baselines, probes, hardware checks and lifecycle evidence live in [Test evidence](test-evidence.md); how to run the fast suite locally lives in [Contributor setup](contributor-setup.md#run-the-test-suite).

<a id="running-the-fast-suite"></a>
<a id="real-cpu-recognition-baseline"></a>
<a id="granite-cpu-probe"></a>
<a id="explicit-gpu-recognition"></a>
<a id="fedora-45-and-python-315"></a>
<a id="privacy-probe-diagnostics"></a>
<a id="model-download-lifecycle"></a>
<a id="desktop-lifecycle-regressions"></a>