---
lang: en
title: Contributor setup
parent: Developing
nav_order: 1
---

# Contributor setup

Use an editable checkout to develop the application. The user-facing `install.sh` creates a locked, non-editable installation with staged activation and rollback; pulling its source checkout does not update that installed copy. Run from a clone, `install.sh` installs that checkout's source; the one-step `curl` route instead installs the latest published release — [Install from source](install-source.md) compares the routes. See [installation](install.md) and [issue #18](https://github.com/iller7/type-as-you-speak/issues/18) for that separate workflow.

{% include page-outline.md %}

## Tools and supported hosts

Develop with Python 3.14 and uv 0.9 or later — CI pins a specific current uv for reproducibility, so a different-but-recent local uv is fine. Standard wheel-based environments support Python 3.11–3.14. Fedora 45 packages use Python 3.15 with the distro's native ONNX Runtime; that exception does not make a normal Python 3.15 `uv sync` supported. The lockfile pins the resolved Python dependencies and build tools.

Install Git and Make, plus `actionlint` and ShellCheck for `make check`. CI pins actionlint 1.7.12; the lint commands also use Ruff, mypy and Zizmor from the locked development group. Native package builds need Docker with Buildx and Linux x86-64 execution. 

Documentation builds separately need Ruby and Bundler on `PATH` — the reproducible pins are Ruby 3.3.14 (`docs/.ruby-version`) and Bundler 4.1.1 (`docs/Gemfile.lock`), and the docs CI job installs the same Ruby with `ruby/setup-ruby`. `tays setup` from this checkout checks for the toolchain and offers a consent-gated install of the distro packages (every command printed first; declining changes nothing) — the same offer as the input and GPU fixers. `.ruby-version` records the pin, but not every version manager reads it automatically, so confirm the selected version with `ruby --version` before building.

Development and verification target Linux. Desktop dictation depends on Linux audio, input and process-isolation facilities; portable checks may pass elsewhere with Linux-only skips, but that does not establish desktop support on other operating systems. macOS and Windows are out of scope before v1; see the [platform matrix](testing.md).

## Create the development environment

```sh
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
uv sync --locked --python 3.14 --extra gui
uv run --locked tays --help
uv run --locked tays --version
```

`make setup` runs `uv sync --locked --extra gui` using the selected interpreter. 

If the venv already carries the locked cu12 GPU runtime family — installed by `tays setup --fix-gpu` or an explicit `--extra cuda` sync — `make setup` detects it and syncs with `--extra cuda` as well, so a later re-sync never strips a runtime you already have (#855). The same detection preserves an installed engine chain: when the venv carries the engine chain an earlier product-path install added (the GUI's **Install system tools** button, or an explicit extra sync), `make setup` detects it and syncs with the matching engine extra, so a later re-sync never strips an engine you already have (#859). With the chain absent or partially installed, nothing changes — the product's install path re-runs. With the runtime family absent or partially installed, the command stays exactly the light sync it always was: detection installs nothing new, and a partial family is never preserved — the consent-gated fixer re-runs to reinstall and re-prove the whole family. 

uv installs the project as editable and includes the `dev` dependency group by default; the `gui` extra adds PySide6 and TOML editing support. No cloud LLM account or private audio is required. 

Then run `uv run --locked tays setup` once: `make setup` only synchronises the environment, and the second step is what diagnoses the system tools and writes the desktop entries (tray autostart and app-menu entry) for this checkout, plus the panel add-on for the detected desktop (KDE applet or GNOME extension; `--no-addons` opts out). It also detects the GPU: on a machine with an NVIDIA card but no CUDA runtime, it offers the consent-gated fix — every command is printed before it runs and nothing is installed before you agree; decline and dictation keeps working on CPU. In a source checkout it also checks the docs-build toolchain (Ruby and Bundler for `make docs`) and offers the same consent-gated install when they are missing. `tays doctor` states which device a session will use and why. 

Setup also writes the stable launcher `~/.local/bin/tays` pointing at this checkout's venv — the same path `./install.sh` writes — so bare `tays` works afterwards and the panel add-on and keybind resolve through it. Use `uv run --locked tays …` to guarantee this checkout when another install is present.

Use `uv run --locked` so commands run against this checkout rather than a separately installed `tays`. Keep `uv.lock` committed. A deliberate dependency refresh uses `uv lock --upgrade`, followed by appropriate tests, dependency audits and package checks; do not hand-edit the lockfile.

An explicit `uv sync` that does not include the engine extras removes a previously installed engine chain from the venv — uv's precise sync prunes packages outside the lock and the requested extras. If dictation later reports missing engine tools after such a sync, re-add the chain with `uv sync --locked --extra gui --extra granite` (or `--extra parakeet` / `--extra cohere`), or use the GUI's **Install system tools** button.

## Run the app on Linux

Follow the [system requirements](install-source.md#requirements) for ffmpeg, `pactl`, compatible ydotool/client-daemon input access, clipboard tools, notifications and libseccomp. `tays setup` diagnoses tools and creates sample configuration; with your consent it can install the missing system packages (input stack, GPU runtime, docs toolchain), but it does not grant device permissions.

```sh
uv run --locked tays setup
uv run --locked tays download
uv run --locked tays start
```

The download command fetches the model your configuration selects — `small.en` by default, the same model `tays setup` reports as missing — deliberately accesses the public model service and validates the local model. No environment overrides are needed: strict offline processing and the automatic device choice are already the configuration defaults; pass a model name to `tays download` only to fetch an extra model without changing the selection. 

The start command then captures your microphone and types into the focused window: use a disposable text editor and synthetic test phrases. Stop with Ctrl+C. Strict offline processing remains enabled; keep it enabled while developing the dictation path. See [privacy](privacy.md) for the process guard and [configuration](configuration.md) for override precedence and file locations.

To inspect the settings UI, run `uv run --locked tays gui` (an alias that opens the Monitor window on the Settings tab). Use the GUI tests for automated checks; do not let ordinary tests capture a microphone or send input to the desktop. 

The development environment ships without the CUDA runtime libraries, so a machine with an NVIDIA GPU starts dictation on CPU (int8) — the slow first load is that fallback, not a stall. The `tays setup` offer above is the product path; the unattended alternative is one `uv sync --locked --extra gui --extra cuda`, after which `tays` runs as documented above. Real hardware validation is described under [explicit GPU recognition](test-evidence.md#explicit-gpu-recognition).

## Select checks for the change

| Command | Purpose |
| --- | --- |
| `uv run --locked pytest tests/core/test_config.py` | Example focused regression run; choose the test module for your change |
| `uv run --locked pytest` | Fast suite; recognition cases are excluded by default |
| `uv run --locked mypy` | Incremental type check over the checked modules; also part of `make check` |
| `make check` | Python/workflow/shell lint, fast tests, release metadata and lock consistency |
| `make build` | Wheel/sdist build and Twine metadata validation |
| `uv run --locked python scripts/check-dist.py` | Distribution content and installed-wheel smoke checks after building |
| `make audit` | Explicit network-backed dependency security audit |
| `make package-deb` / `make package-rpm` | Native container builds; read the packaging guide for full predecessor qualification |

The mypy check is an incremental ratchet (#435): the checked-module list lives in `pyproject.toml`, every checked module must stay error-free, and the list grows module by module — a targeted `# type: ignore[code]` needs its reason commented on the line, never a blanket ignore.

An optional local mirror of the `make lint` gates is available per clone: `uv run --locked pre-commit install` installs the hooks defined in `.pre-commit-config.yaml`, which check staged changes with the same tools `make check` runs — Ruff, mypy and Zizmor from the locked dev group, plus `actionlint` and ShellCheck from `PATH`. Run them on demand with `uv run --locked pre-commit run --all-files`; `make check` remains the full local gate.

The hooks deliberately reuse the synced dev environment rather than isolated pre-commit environments, so their versions cannot drift from `uv.lock` and the CI pins; the tradeoff is the usual `make setup` plus system-tool prerequisites, shared with `make check`.

Use [Testing and platforms](testing.md) for what is tested, and [Test evidence](test-evidence.md) for the pinned-model recognition commands, the Linux native-network probe and the baselines. Container package checks cover more than `make check`, but neither certifies microphone, focus, permissions or GPU behaviour. Native packaging details live in the [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md).

## Run the test suite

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

## Build and preview the documentation

From the repository root, with the docs toolchain available on `PATH` (`tays setup` checks for it and offers to install it):

```sh
make docs
make docs-serve
```

`make docs` generates CLI help, configuration defaults and public assets from source, installs the locked Ruby bundle, builds Jekyll with strict front matter, and checks rendered local links/fragments/resources. The first Ruby bundle installation needs network access. Documentation generation requires Python 3.11+ but no ML dependencies, model downloads or GitHub credentials. `make docs-serve` starts an incremental preview at `http://127.0.0.1:4000/type-as-you-speak/`; stop it with Ctrl+C and run `make docs` again for the link check.

Edit Markdown under `docs/`. Set `parent: Developing` and a unique `nav_order` for a developer guide. Generated `_site/`, `_includes/generated/`, `_data/build.json` and `assets/generated/` files are ignored: edit their source inputs rather than committing generated copies. The reference generator uses the latest-release URL locally; CI supplies public release metadata. The site uses Jekyll 4.4.1 and Just the Docs 0.12.0, with no remote fonts or site analytics ([#19](https://github.com/iller7/type-as-you-speak/issues/19), [#31](https://github.com/iller7/type-as-you-speak/issues/31)).

## Propose a change

Read [CONTRIBUTING.md](https://github.com/iller7/type-as-you-speak/blob/master/CONTRIBUTING.md) and [AGENTS.md](https://github.com/iller7/type-as-you-speak/blob/master/AGENTS.md). Use an issue-linked branch such as `docs/developer-setup` or `fix/session-readiness`; branch prefixes drive labels. Describe tests, remaining gaps, compatibility, privacy and rollback in the PR template. List partial links (`Part of #123`) before closing lines (`Closes #456`), one per line. Keep prose naturally wrapped in source, including commit and squash messages.

The maintainer authorises merges and releases separately. Use a Conventional Commit PR title and squash-merge after required checks pass; do not bypass protections or self-approve. See [Releases](releases.md) for what a merge does and does not publish.
