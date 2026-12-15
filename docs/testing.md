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
| Known-audio inference | Ubuntu Python 3.14; installed Fedora 45 package | Pinned public recordings, noisy/streamed variants and silence through real CPU inference; explicit model download followed by offline loading |
| Arch | Current digest-pinned Arch image, x86-64 package build | Recipe/build validation; separate from installed desktop acceptance or AUR publication |
| Documentation | Locked Jekyll/Just the Docs build on Ubuntu 24.04 | Generated CLI/default references and rendered local links/fragments/HTML resource URLs; Pages publication after merge |
| Desktop, permissions and GPU | Target hardware or disposable graphical machines | Microphone, focused-window input, shortcuts, clipboard, permissions, acceleration and installer/update behaviour; manual acceptance remains open |

### Native package environment matrix

| Distribution | Native Python ABI | ONNX Runtime profile | Qualification |
| --- | --- | --- | --- |
| Debian 12 | 3.11 | Locked bundled wheel | Clean install and full package lifecycle |
| Debian 13 | 3.13 | Locked bundled wheel | Clean install and full package lifecycle |
| Ubuntu 24.04 | 3.12 | Locked bundled wheel | Clean install and full package lifecycle |
| Ubuntu 26.04 | 3.14 | Locked bundled wheel | Clean install and full package lifecycle |
| Fedora 45 | 3.15 | Fedora's native `python3-onnxruntime` RPM | Clean install, full package lifecycle and installed CPU recognition |

These are the native distro interpreters recorded by [package CI](https://github.com/iller7/type-as-you-speak/blob/master/.github/workflows/packages.yml), separate from the four-version shared-Python matrix. Patch versions move with distro security updates. Fedora 45's native ONNX profile does not establish Python 3.15 support for ordinary PyPI-only source installs; those currently use Python 3.11–3.14.

Every DEB/RPM lane verifies a signed stable predecessor strictly older than the candidate. The lifecycle harness runs as container root, checks installed package/CLI versions and preserves synthetic configuration/data/cache contents, permissions and ownership through the transactions. It rejects an invalid archive before unpacking; it does not simulate interrupted writes or power loss. The [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md#native-upgrade-qualification) owns the detailed process and local qualification instructions.

PR #157 verified v0.5.7 → the v0.6.0 candidate on all six profiles. This is evidence for that tested pair; future candidate builds select their own predecessor. Merging the checks does not publish a new app release or certify desktop-user behaviour/configuration migrations.

CPU-hosted tests do not certify NVIDIA, AMD/ROCm or Apple acceleration. The ARM64 tooling used for small harness fixtures is not ARM64 application/package certification; native release assets currently target x86-64.

## CI validation scope

| Change or event                                                                   | Validation                                                                                                                                        |
| --------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| Pull request containing only recognized static documentation                      | Quality/security lint, CI policy regressions and wheel/source metadata checks; site build/link checks when site inputs change; no platform matrix, recognition downloads or native package builds |
| Other pull requests, including runtime, dependency, packaging or workflow changes | Full quality, platform/recognition and native-package validation; PRs qualify Ubuntu 26.04, Fedora 45 and Arch. Scheduled, manual and release builds run the full DEB matrix |
| Default manual and scheduled CI | Full application/package validation and documentation build |
| Manual CI with `granite_only` selected | Isolated [Granite CPU probe](#granite-cpu-probe) only |
| Release tag publisher | Full application/package qualification and release verification; Pages has a separate publication trigger |
| Master pushes | No duplicate application/package CI; relevant toolchain changes refresh shared caches without application qualification; CodeQL, release-please and Pages retain separate triggers |

The [selection policy](https://github.com/iller7/type-as-you-speak/blob/master/scripts/ci-policy.py) checks the actual PR merge against the event's base/head commits and considers both sides of a rename. Unknown paths, executable files, symlinks or ambiguous metadata select full validation. Failed selection, failed/cancelled jobs and unexpected skips cannot satisfy the required `passed` gate. Release checks default to full validation when called without selection inputs.

Required PR checks validate changes before merge. The tag-triggered publisher owns release qualification and artifact builds for the exact merged commit, followed by checksums, provenance, immutable publication and public-download verification. Full application/package CI does not also run on master pushes. Weekly and manual CI retain full validation. Native jobs restore the shared master toolchain cache and qualify the packages they build — the test suite itself is gated by the platform matrix; trusted cache refreshes and dependency invalidation are described in the [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md#shared-toolchain-cache). Direct or bypassed master pushes do not receive the application matrix automatically; use manual CI when necessary.

CodeQL retains its separate PR, master and weekly triggers. Release-please still updates the release PR after master merges, and Pages retains its documentation/publication triggers. These trigger boundaries do not change supported platforms or reduce the full checks required for runtime PRs and releases.

## Desktop acceptance matrix

| Platform target  | Coverage to establish before claiming support                                                                                                                                         |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Linux on Wayland | KDE Plasma, GNOME and representative wlroots compositors such as Sway; verify input/clipboard tools and permission paths independently                                                |
| Linux on X11     | KDE Plasma, GNOME and representative desktops such as Xfce, Cinnamon, MATE or LXQt; verify display-protocol behaviour rather than assuming a desktop name implies compatibility       |

Use a risk-based matrix rather than every distro × desktop × GPU × Python combination. Start with each distinct platform API, display protocol and package ABI; add regressions for reported combinations. Record versions and actual evidence in [#6](https://github.com/iller7/type-as-you-speak/issues/6), Linux desktop QA in [#7](https://github.com/iller7/type-as-you-speak/issues/7), and hardware inference in [#8](https://github.com/iller7/type-as-you-speak/issues/8).

## Running the fast suite

```sh
uv sync --locked --extra gui
uv run --locked pytest
```

A full suite run leaves several gigabytes of scratch under `/tmp`: the source-install tests build real virtual environments, and the heaviest single test builds three of them. pytest keeps the scratch directories of the last three runs by default (`tmp_path_retention_count`), so repeated runs multiply the footprint. On machines where `/tmp` is a small RAM-backed tmpfs that can fill the filesystem and fail unrelated tests with `No space left on device` — a disk-pressure artifact, not a code defect. Remove `/tmp/pytest-of-<user>` between runs, or pass `--basetemp` pointing at a disk-backed directory (pytest removes that directory when it exists, so do not point it at anything valuable).

`make test` and the hosted Python 3.14 job enforce the branch coverage floor in `pyproject.toml`. Keep the floor at or below reproducible results across supported development environments and raise it as coverage improves. Python 3.11–3.13 run the suite with informational coverage.

The Python 3.14 job renders the coverage table directly from its own JSON report. GitHub keeps every Python version’s JSON and the 3.14 HTML report for seven days. To inspect the same summary locally, run `uv run --locked pytest --cov=type_as_you_speak --cov-report=json` followed by `uv run --locked python scripts/coverage-summary.py coverage.json`.

Use `make check` for the complete local code/workflow checks. On Windows without Make or the POSIX linters, run the pytest command directly; the hosted quality job supplies those tools. No local cloud LLM account is required.

`make check` also runs the offline supplemental-notice verifier (`scripts/check-third-party-notices.py`), which rejects missing, corrupt or version-drifted upstream licence texts and manifest hashes without downloading anything. Native package checks also verify the bundled Silero VAD model hash. Distribution checks compare the licence declarations and notice bytes in both Python archives with the checkout. See the [notices README](https://github.com/iller7/type-as-you-speak/tree/master/packaging/third-party-notices) for the manifest layout and upgrade review.

Tests exercise the real configuration and session code. Decoder, audio-source, clock, notification and OS-command boundaries are controlled where real execution would download models, require hardware or type into the desktop. Synthetic sample arrays test control flow, not speech accuracy. Fast tests must not use a microphone, launch input tools, download models or consume private audio. New inference fixtures need reviewed provenance, pinned model settings and documented accuracy/latency tolerances.

Run `uv run --locked pytest tests/gui tests/privacy --cov=type_as_you_speak --cov-report=term-missing --cov-fail-under=0` for a focused coverage report. The offscreen Settings tests use temporary files, simulated GPU detection and substitutes for native dialogs, the clipboard and external editors. They exercise recovery after read errors, model selection, cancellation and download log handling. Save tests inject failures at each file, check byte-for-byte restoration and verify what the dialog reports when recovery or cleanup also fails. Only the full suite enforces the project coverage floor.

## Current gaps

Automated coverage is not a full platform certification. [#4](https://github.com/iller7/type-as-you-speak/issues/4) records the completed automated-suite work, including GUI/save/download, model-cache and lifecycle regressions. Real compositor/input/microphone acceptance remains in [#7](https://github.com/iller7/type-as-you-speak/issues/7), hardware inference in [#8](https://github.com/iller7/type-as-you-speak/issues/8), source installation/migration in [#18](https://github.com/iller7/type-as-you-speak/issues/18), and platform ports in [#106](https://github.com/iller7/type-as-you-speak/issues/106). Keep each gap open until its own acceptance criteria are met; one hosted runner does not certify a desktop platform.

## Real CPU recognition baseline

The Python 3.14 matrix job explicitly downloads a pinned public tiny.en model, verifies every model-file hash, then runs the recognition marker with offline loading and Python socket guards. Recognition runs only on Linux jobs — the policy is to test the OSes we ship releases for — without uploading weights/audio as artifacts. Public model downloads need no token or cloud inference account.

Run the same two stages locally on Linux, Windows or macOS, using a writable model directory:

```sh
uv run --locked python scripts/prepare-test-model.py --output PATH_TO_MODEL_DIRECTORY
uv run --locked pytest -m recognition tests/recognition/test_recognition.py --recognition-model PATH_TO_MODEL_DIRECTORY -q -s
```

The first command deliberately uses the network to obtain and verify model files. The second requires those local files, blocks Python network connections and desktop commands, and does not use a microphone. Normal pytest runs exclude recognition tests and never download models. A missing or corrupt model fails an explicitly requested recognition run; it is not silently skipped.

The [fixture provenance and thresholds](https://github.com/iller7/type-as-you-speak/blob/master/tests/fixtures/audio/README.md) record each reference transcript, CC-BY-4.0 attribution, WAV conversion, corpus ID, per-entry WER/CER limits and hashes. The suite covers three speakers (6930, 121, 260), a 10.9 s long utterance, an explicit internal pause (generated composite: speech + 2 s silence + speech), two deterministic noise profiles at the same SNR (seeded Gaussian and a 1/f colored profile), and a deterministic streaming replay (the long utterance delivered in 0.3 s chunks, with session time advanced by samples consumed so decoder speed and tracing overhead cannot change the partial audio windows; bounded by a dedicated streaming limit band because words commit over growing partial context). The session clock is controlled only in the streaming replay; elapsed inference time and the native-network probe’s 15-second idle window still use real time. This replay checks streaming correctness, while live microphone pacing and hardware latency need desktop QA. Every accuracy run asserts the latency budget (≤ 30× real time — a catastrophe ceiling, not a speed target). WER/CER normalize case/punctuation and the baseline permits the documented Concord/Concorde homophone. Silence must commit no text. The decoder and Silero VAD are real; only input, notifications and the audio source boundary are controlled.

Known gaps in the recognition suite: broad non-US accent coverage (LibriSpeech is predominantly US English) and GPU inference (see below). OS-level network isolation is separate. The Python network guard is not a substitute for an OS firewall or a complete privacy audit. Live dictation and the recognition suite use float32 arrays.

DEB and RPM install tests run `scripts/check-native-audio.py`. It rejects bundled PyAV and codec libraries, then decodes a synthetic stereo WAV from memory and a local path with system FFmpeg. It checks exact channel samples and mono resampling. [#42](https://github.com/iller7/type-as-you-speak/issues/42) tracks file decoding with unmodified Python dependencies.

## Granite CPU probe

Choose **Actions → ci → Run workflow** and select the Granite-only option, or run the following command against a reviewed branch.

```sh
gh workflow run ci.yml --ref master -f granite_only=true
```

Use this after changing Granite, torch, torchaudio, transformers or the Hub client. The Ubuntu runner uses a non-virtual Python interpreter with the app on a private import path, matching the native launchers. It runs the CPU command from Settings with constraints exported from `uv.lock` and checks where all three tools loaded. The regular DEB and RPM smoke tests check the command against the installed package without downloading optional wheels. Preparation downloads the six pinned [Granite Speech 470m files](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc/tree/b8e0718e5b6d70b2e079add8a07c7689c95b89f1) into temporary storage and verifies SHA-256 hashes. Keep Granite and Whisper in separate directories when running the preparation script locally.

The Linux probe applies the network guard before loading the model. It checks the four public recordings against their existing word and character error limits, verifies silence produces no output and expects an actionable error for an uncached model. The existing tracer checks inference and 15 seconds of idle time. The job summary includes versions, timing, errors and temporary disk use. No recordings, transcripts, weights or dependency caches are uploaded.

The probe is manual and independent of the standard PR and release gates. It covers CPU recognition through the session commit path. GPU acceleration and live desktop input need separate testing.

## Explicit GPU recognition

Hardware validation uses the same hash-verified recording suite, noise profiles, silence case and accuracy thresholds as the CPU baseline. Run it manually on a Linux machine with a supported GPU and a compatible installed backend; standard hosted CI continues to run CPU tests. This does not require a GitHub self-hosted runner or expose a personal machine to public PR jobs.

Prepare the public model once, then select the GPU explicitly:

```sh
uv run --locked python scripts/prepare-test-model.py --output PATH_TO_MODEL_DIRECTORY
uv run --locked pytest -m recognition tests/recognition/test_recognition.py --recognition-model PATH_TO_MODEL_DIRECTORY --recognition-device cuda -q -s
```

The test requests float16 inference and checks the loaded CTranslate2 model's actual device and compute type before recognition. Unsupported hardware, missing GPU libraries, a CPU/precision fallback or any attempt to load a session fallback model fails the run; none is treated as a skip or a GPU pass. Without `--recognition-device cuda`, the existing default remains CPU int8. An int8 CPU model may report its resolved type as `int8_float32`.

For NVIDIA, check the [faster-whisper GPU prerequisites](https://github.com/SYSTRAN/faster-whisper#gpu) and the [pinned CTranslate2 4.9.1 hardware guidance](https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/docs/hardware_support.md). A detected graphics card or a successful `nvidia-smi` command alone does not prove inference works. No GPU drivers, alternate wheels or system libraries are installed by the recognition command.

AMD acceleration remains experimental and unverified for this app. It requires a separate ROCm-enabled CTranslate2 build; the normal PyPI CUDA/CPU wheel does not establish AMD support. Upstream exposes both NVIDIA CUDA and AMD HIP through `device="cuda"`, so the reported device string cannot identify the GPU vendor. Validate the origin/version of any alternate build separately, and record the actual hardware alongside results; do not treat an ordinary locked-environment CPU pass as ROCm evidence. See [upstream backend support](https://github.com/OpenNMT/CTranslate2/blob/v4.9.1/docs/hardware_support.md). Apple GPU acceleration is outside this app's current device selection; current hosted CI runs Ubuntu x86-64, not Apple Silicon.

The JSON output records the actual backend/precision, OS family, architecture, Python and inference-library versions, pinned model revision, WER/CER and elapsed inference time. It contains no hostname, GPU serial number, personal audio or dictated transcript. For [#8](https://github.com/iller7/type-as-you-speak/issues/8), attach these public-fixture metrics with the tested commit, distro/version, GPU model, driver/runtime versions, backend package origin and installation channel. Record failures too. NVIDIA, AMD and packaged GPU results remain pending until run on their respective hardware; no hardware validation is inferred from unit tests.

This recognition harness controls capture/input/notification boundaries and blocks Python network connections. It does not certify microphone capture, desktop input, strict Linux kernel enforcement on GPU drivers, GPU out-of-memory recovery or concurrent GPU workloads. Those require separate target-hardware runs under #7/#8/#45. Do not add a strict GPU speed threshold from a CPU-only baseline.

## Fedora 45 and Python 3.15

The Fedora matrix builds Fedora 45, which uses its system Python 3.15 and `python3-onnxruntime` RPM rather than a nonexistent cp315 PyPI wheel. The ONNX Runtime API floor is 1.26; ordinary wheel bundles remain locked to 1.32. A Fedora build records its native ONNX provider NEVRA, validates the combined environment, and audits the actual provider plus its installed Python dependency closure. It rejects a bundled ONNX copy shadowing the declared native provider.

Both RPM lanes build and install into a clean runtime image, launch Qt offscreen, and run the recognition suite against code copied from the installed RPM, with an assertion that the app is imported from that installed path. Model download and inference remain separate. This verifies packaged CPU inference rather than a microphone, compositor or GPU. Fedora 45 therefore adds Python 3.15 evidence without claiming that PyPI-only Python 3.15 installs on other platforms work.

The CI lane using the default image checks its expected Fedora version, so a future Dependabot major-image change cannot silently test or label a different distro. Native OS libraries are serviced by Fedora; the Python advisory scan is not a complete OS vulnerability scan.


## Privacy probe diagnostics

The Linux native-network probe captures subprocess output privately and exposes only the failing stage, numeric exit/signal status and bounded recognition counts/case numbers. Tracer warnings and timeouts still fail closed. A case number is its one-based position in this collection, using the same checkout and locked dependencies:

```sh
uv run --locked pytest --collect-only -q -m recognition tests/recognition/test_recognition.py
```

Collection does not download a model or use a microphone. Reports omit node IDs, parameters, paths, transcripts, assertion payloads and raw stdout/stderr. The standalone recognition step retains its accuracy/latency acceptance; the traced probe runs the same cases and thresholds plus its telemetry attempt and 15-second idle window. A skipped, deselected, empty or incomplete probe cannot report success. An ARM64 pause-composite accuracy failure was reproduced with and without tracing under #45; that does not establish the cause of the earlier intermittent x86 CI failure or certify ARM packages.


## Model download lifecycle

Ordinary tests use temporary snapshots and synthetic model files to reject incomplete, empty, corrupt-JSON and broken-link caches; public downloads must suppress implicit credentials, while custom repositories preserve configured Hub authentication. Real Qt child-process tests exercise cancellation, timeout, launch failure, window close and metadata-only logging without accessing a microphone or downloading a model. The opt-in recorded-audio suite reuses its pinned model to exercise local-only CPU validation under the same native network check; it adds no extra model download.

Issue #27 records explicit public-model integration checks for partial-cache resume, corrupt-weight rejection and force repair, disk-full handling in a bounded tmpfs, unavailable repositories, and cached CPU/VAD/inference with the Linux process guard plus container networking disabled. These checks do not certify real desktop input/GPU behavior or private-repository account access. Cache presence is distinct from successful model loading and from a cryptographic verification of every local file.

## Desktop lifecycle regressions

The ordinary offscreen suite covers shortcut recording/failed-application retry and final transcript publication followed by stop before the next Monitor poll, reopening Monitor, expiry and next-session clearing. These tests use synthetic text and do not capture microphone input or inject keystrokes. Linux libseccomp and `/proc` tests run only on Linux; local development on another OS does not establish desktop support.

Native DEB/RPM smoke stages run `scripts/check-autostart.py` after clean installation. It generates an isolated login entry using the installed application, invokes that entry’s launcher with `--version` from a clean working directory without inherited Python import settings, and verifies the opt-out. The ordinary release suite exercises the same check with the built wheel and native launcher template. These checks verify startup/import contracts; a real desktop login, tray visibility, focus and GPU acceptance remain separate work in #7 and #6.
