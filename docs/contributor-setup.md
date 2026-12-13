---
title: Contributor setup
parent: Developing
nav_order: 1
---

# Contributor setup

Use an editable checkout to develop the application. The user-facing `install.sh` creates a locked, non-editable installation with staged activation and rollback; pulling its source checkout does not update that installed copy. See [installation](install.md) and [issue #18](https://github.com/iller7/type-as-you-speak/issues/18) for that separate workflow.

{% include page-outline.md %}

## Tools and supported hosts

Develop with Python 3.14 and uv 0.9 or later — CI pins a specific current uv for reproducibility, so a different-but-recent local uv is fine. Standard wheel-based environments support Python 3.11–3.14. Fedora 45 packages use Python 3.15 with the distro's native ONNX Runtime; that exception does not make a normal Python 3.15 `uv sync` supported. The lockfile pins the resolved Python dependencies and build tools.

Install Git and Make, plus `actionlint` and ShellCheck for `make check`. CI pins actionlint 1.7.12; the lint commands also use Ruff and Zizmor from the locked development group. Native package builds need Docker with Buildx and Linux x86-64 execution. Documentation builds separately need Ruby 3.3.14 and Bundler 4.1.1, matching `docs/.ruby-version` and `docs/Gemfile.lock`.

You can inspect code, build the site and run portable tests on a Mac. Desktop dictation currently depends on Linux audio, input and process-isolation facilities. A passing Mac test run with Linux-only skips does not establish a macOS desktop port; see the [platform matrix](testing.md).

## Create the development environment

```sh
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
uv sync --locked --python 3.14 --extra gui
uv run --locked tays --help
uv run --locked tays --version
```

`make setup` runs `uv sync --locked --extra gui` using the selected interpreter. uv installs the project as editable and includes the `dev` dependency group by default; the `gui` extra adds PySide6 and TOML editing support. The optional extra named `dev` is a legacy online gTTS dependency, not the development tool group. It is unnecessary for setup, tests and docs. No cloud LLM account or private audio is required.

Use `uv run --locked` so commands run against this checkout rather than a separately installed `tays`. Keep `uv.lock` committed. A deliberate dependency refresh uses `uv lock --upgrade`, followed by appropriate tests, dependency audits and package checks; do not hand-edit the lockfile.

## Run the app on Linux

Follow the [system requirements](install-source.md#requirements) for ffmpeg, `pactl`, compatible ydotool/client-daemon input access, clipboard tools, notifications and libseccomp. `tays setup` diagnoses tools and creates sample configuration; it does not grant device permissions or install the system packages for you.

```sh
uv run --locked tays setup
uv run --locked tays download tiny.en
DICTATE_STRICT_OFFLINE=1 DICTATE_DEVICE=cpu DICTATE_MODEL=tiny.en uv run --locked tays start
```

The download command deliberately accesses the public model service and validates the local model. The start command then captures your microphone and types into the focused window: use a disposable text editor and synthetic test phrases. Stop with Ctrl+C. Strict offline processing remains enabled; keep it enabled while developing the dictation path. See [privacy](privacy.md) for the process guard and [configuration](configuration.md) for override precedence and file locations.

To inspect the settings UI, run `uv run --locked tays gui` (an alias that opens the Monitor window on the Settings tab). Use the GUI tests for automated checks; do not let ordinary tests capture a microphone or send input to the desktop. GPU development additionally needs a compatible backend and real hardware validation, described under [explicit GPU recognition](testing.md#explicit-gpu-recognition).

## Select checks for the change

| Command | Purpose |
| --- | --- |
| `uv run --locked pytest tests/core/test_config.py` | Example focused regression run; choose the test module for your change |
| `uv run --locked pytest` | Fast suite; recognition cases are excluded by default |
| `make check` | Python/workflow/shell lint, fast tests, release metadata and lock consistency |
| `make build` | Wheel/sdist build and Twine metadata validation |
| `uv run --locked python scripts/check-dist.py` | Distribution content and installed-wheel smoke checks after building |
| `make audit` | Explicit network-backed dependency security audit |
| `make package-deb` / `make package-rpm` | Native container builds; read the packaging guide for full predecessor qualification |

Use [Testing and platforms](testing.md) for the separate pinned-model recognition commands, Linux native-network probe and desktop acceptance. Container package checks cover more than `make check`, but neither certifies microphone, focus, permissions or GPU behaviour. Native packaging details live in the [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md).

## Build and preview the documentation

From the repository root, with the Ruby/Bundler versions above available on `PATH`:

```sh
make docs
make docs-serve
```

`make docs` generates CLI help, configuration defaults and public assets from source, installs the locked Ruby bundle, builds Jekyll with strict front matter, and checks rendered local links/fragments/resources. The first Ruby bundle installation needs network access. Documentation generation requires Python 3.11+ but no ML dependencies, model downloads or GitHub credentials. `make docs-serve` starts an incremental preview at `http://127.0.0.1:4000/type-as-you-speak/`; stop it with Ctrl+C and run `make docs` again for the link check.

Edit Markdown under `docs/`. Set `parent: Developing` and a unique `nav_order` for a developer guide. Generated `_site/`, `_includes/generated/`, `_data/build.json` and `assets/generated/` files are ignored: edit their source inputs rather than committing generated copies. The reference generator uses the latest-release URL locally; CI supplies public release metadata. The site uses Jekyll 4.4.1 and Just the Docs 0.12.0, with no remote fonts or site analytics ([#19](https://github.com/iller7/type-as-you-speak/issues/19), [#31](https://github.com/iller7/type-as-you-speak/issues/31)).

## Propose a change

Read [CONTRIBUTING.md](https://github.com/iller7/type-as-you-speak/blob/master/CONTRIBUTING.md) and [AGENTS.md](https://github.com/iller7/type-as-you-speak/blob/master/AGENTS.md). Use an issue-linked branch such as `docs/developer-setup` or `fix/session-readiness`; branch prefixes drive labels. Describe tests, remaining gaps, compatibility, privacy and rollback in the PR template. Use `Refs #123` for partial work and `Closes #123` only when the acceptance criteria are complete. Keep prose naturally wrapped in source, including commit and squash messages.

The maintainer authorises merges and releases separately. Use a Conventional Commit PR title and squash-merge after required checks pass; do not bypass protections or self-approve. See [Releases](releases.md) for what a merge does and does not publish.
