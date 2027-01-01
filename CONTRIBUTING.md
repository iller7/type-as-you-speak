# Contributing

The [Developing section](docs/developing.md) is the maintained guide to setup, architecture, tests, CI, releases, distribution and caching. Start with [contributor setup](docs/contributor-setup.md) for required tools, the editable environment, focused checks and the local docs preview. Read [AGENTS.md](AGENTS.md) for project-wide guidance.

## Local workflow

Use Python 3.14 and uv 0.9 or later — CI pins a specific current uv for reproducibility, so a different-but-recent local uv is fine. Standard source/wheel environments support Python 3.11–3.14; Fedora 45's native ONNX/Python 3.15 packaging is a separate profile. `make setup` is editable development; user source installations use a locked, non-editable snapshot through `install.sh`.

```sh
make setup
uv run --locked pytest tests/core/test_config.py
make check
make build
```

Choose the focused test for your change. Run `make check` for code changes, `make build` for packaging/source-distribution changes, and `make docs` for documentation. Native packaging changes also need the affected container qualifications. [Testing and platforms](docs/testing.md) separates fast tests, real-model recognition, native lifecycle checks and manual desktop/GPU acceptance. No cloud LLM account or microphone is required for the ordinary suite.

An optional local mirror of the `make lint` gates is available with `uv run --locked pre-commit install`; the hooks in `.pre-commit-config.yaml` reuse the locked dev environment so local and CI versions cannot drift. See the [setup guide](docs/contributor-setup.md).

## CLI help surfaces

The parser in `src/type_as_you_speak/cli.py` is the single source of truth for the command line. The About page's command table is generated from it (`cli.iter_subcommands()`), as is the docs reference, so those stay current automatically. The hand-maintained copies — `man/tays.1` and `completions/_tays` / `completions/tays.bash` — are pinned against the parser by tests (`tests/release/test_man_page.py`, `tests/release/test_shell_completion.py`): adding a command or flag, or changing a summary, must update those files in the same change, and `make check` fails until they match. When a command's behaviour changes, re-read its one-line summary too — the flag-level help is not enough.

## CLI output

The text CLI's visual language has one home: `src/type_as_you_speak/console.py` — the marks, the colour policy and the report formats (`check_lines`, `note`, `fail_note`, `kv`), the plan dialect (`plan_line`, `plan_detail`, `command_echo`) and the fact lines (`ok_line`, `miss_line`, `warn_line`, `info_line`), with a byte-identical plain mode that logs, scripts and the test suite keep reading. A change to CLI output reads that module first; `tests/core/test_console.py` pins the colour policy and the historical markers.

Streams: a command's result rides stdout; its failures ride stderr as `tays: <message>` — `console.fail` is the one home for it, so no failure path hand-rolls the prefix or the stream. One exception is documented where it lives: the blocked-start hint rides stdout because the Monitor's status bar reads it (`lifecycle`'s start path). JSON surfaces print machine-readable output on stdout and never go through the console module. Raw `print` remains for structural spacing and verbatim output — a new report surface uses the console helpers rather than inventing a second chrome.

## GUI help surfaces

The Help panel is the help surface of the windows (#688, #230): every interactive control streams its explanation on hover or focus, and a registered control carries no native tooltip. Coverage is enforced by CI, not by memory — `tests/gui/test_help_coverage.py` builds both windows offscreen, enumerates every interactive widget and fails on any control that is not registered in one of the three help registries (the window's own, its embedded settings window's, the shared status panel's) or listed on the reviewed exemption list in that file. Adding a control means giving it a tip (`gui_data.TIPS`, snake_case keys) or recording the exemption with its reason; the About page's text rows stream the same way and are pinned in `tests/gui/test_about_view.py`.

## Pull requests

GitHub Issues owns priorities, decisions, acceptance criteria and live status. Record verification evidence and remaining gaps in the linked issue. Do not add agent plans, transcripts or workflow state to the repository.

End the PR body with **Linked issue** and list only issue references there, one per line. Put partial references first and closing lines last. Keep this order in the squash message. Release Please can turn a single-word footer such as `Refs #123` into an unintended closure. In this example #123 stays open and #456 is complete.

```text
Part of #123
Closes #456
```

Name branches `<type>/<short-kebab-name>`, using `feat/`, `fix/`, `ci/`, `docs/`, `refactor/`, `test/`, `chore/`, `build/` or `security/`; the `branch` check enforces this and branch prefixes drive PR labels ([#87](https://github.com/iller7/type-as-you-speak/issues/87)). Use a Conventional Commit PR title, enforced by the `title` check (the standard semantic-pull-request action): the squash title determines release-note grouping. Individual commit subjects follow the same format; only the squash title survives merge. Follow the PR template — its sections are required by the `body` check — for purpose, validation, compatibility/rollback and privacy. Release-please PRs are exempt from the `body` and `branch` checks.

Add regression tests for behaviour changes. Keep tests deterministic and safe: use synthetic arrays or licensed public recordings with provenance, stub microphone/input boundaries and never commit private dictation, hotwords, credentials or models. GUI changes must preserve the [accessibility requirements](docs/accessibility.md). [Architecture](docs/architecture.md) identifies the responsible modules and the chosen Python/PySide6 stack.

Create one PR for related work. Required `passed`, the `pull-request` checks (`title`, `body`, `branch`) and CodeQL gate merging; inspect Checks and Code scanning for failures or missing analysis. See [CI](docs/ci.md) for event selection and why some jobs skip. Do not self-approve or bypass protection. The maintainer authorises merges; use squash merge after checks pass. Auto-merge is disabled. Confirm the merged state before starting the next task.

## Documentation and formatting

Write each Markdown paragraph, list item, commit-message paragraph and squash-summary paragraph on one source line. Preserve code blocks, tables and other intentional structure. Prettier uses visual wrapping for prose; it does not control GitHub-generated merge messages, so inspect the actual message before and after an authorised merge. Use two-space indentation by default, four for Python and tabs in Makefiles; use Ruff's configured Python formatting.

Update the matching [developer guide](docs/developing.md) in the same PR when setup, architecture, tests, CI, packaging or release behaviour changes. Edit site sources under `docs/`, not generated output. Run `make docs` for the strict Jekyll build/link checks and `make docs-serve` for a local preview. The [setup guide](docs/contributor-setup.md#build-and-preview-the-documentation) lists the pinned Ruby/Bundler versions.

## Releases and distribution

A feature merge updates the release-please PR; merging that release PR is a separate human release decision. The tag publisher qualifies the exact commit, validates/checksums/attests assets, seals the draft and verifies public downloads. Follow [Releases](docs/releases.md) for the sequence, App credential setup and safe recovery. Published releases are immutable: ship a new patch for a bad artifact rather than replacing bytes or tags.

[Distribution](docs/distribution.md) distinguishes GitHub Release assets from the pending PyPI/AUR/Copr/Flathub channels. [Caching](docs/caching.md) explains toolchain/dependency reuse and why test/audit/lifecycle results stay fresh. The [packaging guide](packaging/README.md) owns native build and predecessor qualification details. Complete affected real-desktop/GPU checks before claiming those environments work; a container pass is narrower evidence.

## Licensing and community

The public core is AGPL-3.0-only; see [licensing scope](docs/licensing.md). Contributions are made under the public licence: the project requires no contributor licence agreement, a contribution's copyright stays with its contributor, and the project claims no relicense rights over contributions. A sign-off, a commit signature or contributor credit alone grants no additional rights. Alternative commercial terms beyond AGPL are discussed with the maintainer for code he controls (see [COMMERCIAL.md](COMMERCIAL.md)); including outside code in an alternatively licensed edition requires documented permissions from the rights holders. [Issue #10](https://github.com/iller7/type-as-you-speak/issues/10) tracks the outstanding component/model/contributor-rights audit.

Dependency upgrades that change the locked CTranslate2, Qt for Python, PyAV or faster-whisper distributions require reviewing the affected upstream notice record and refreshing the [supplemental notices manifest](https://github.com/iller7/type-as-you-speak/tree/master/packaging/third-party-notices); an upgrade cannot silently inherit the previous version's review.

Follow the [Code of Conduct](CODE_OF_CONDUCT.md), [security policy](SECURITY.md) and [support guidance](SUPPORT.md). GitHub Pages is the documentation home; the wiki is not a second source of truth. Maintainers add one priority and relevant area labels; use status labels while work is active or awaiting a decision. Record actual coverage and unresolved follow-ups rather than treating a closed historical issue as a new support claim.
