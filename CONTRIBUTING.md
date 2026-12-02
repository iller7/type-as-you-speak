# Contributing

Read [AGENTS.md](AGENTS.md) for project-wide guidance. GitHub Issues owns priorities, acceptance criteria and live status. Record completion evidence and remaining verification gaps in the linked issue. Local agents can use the [Python desktop guide](.agents/guides/python-desktop.md) without a cloud LLM provider. If the local harness does not load AGENTS.md automatically, include it in the initial project context.

Use Python 3.14 for development. We test Python 3.11–3.14 in the shared CI matrix and Python 3.15 in the Fedora 45 RPM lane using Fedora's native ONNX Runtime. Standard PyPI-only environments still need Python 3.11–3.14 because ONNX Runtime has no cp315 wheels. Use uv for local syncs (CI pins uv 0.13.9), e.g. `uv sync --locked --extra gui`.

`make setup` is the editable contributor workflow. Normal user source installations use `./install.sh` with a locked, non-editable snapshot, staged validation and retained rollback environment; pulling the checkout does not update that installed copy. Installer regressions include synthetic failure/legacy/argument cases and a real Linux locked install/lock-drift recovery case on Python 3.11–3.14. Python 3.15/native Fedora ONNX, desktop services and GPU hardware acceptance remain separate in #18/#7/#8.

```sh
make setup
make check
make build
make package-deb
make package-rpm
```

`uv.lock` records exact dependency versions and hashes across supported interpreters and platforms. Use `uv lock --upgrade` for a deliberate refresh, then run the tests and native package checks. Do not hand-edit it. The release build backend is installed from the lockfile; builds run without fetching another backend in an isolated environment.

The K8s repository's practices are adapted here as pinned tools, dependency automation, ownership and explicit validation/rollback notes. Dependabot maintains uv, Actions and container dependencies without requiring a separate Renovate installation. Desktop release checks also need real installed packages, AppStream/desktop metadata, a GUI launch and microphone/input testing.

Use small pull requests with a Conventional Commit title and an associated GitHub issue. Use `Refs #123` for partial progress and `Closes #123` only when all acceptance criteria are met. Release notes are generated from the release-please changelog entry, so the PR title decides how the change is grouped; labels keep working for triage. Add regression tests for behaviour changes. Describe test results, compatibility, privacy implications and rollback in the PR template. Do not create agent plans or workflow state in the repository. Do not add transcript/audio fixtures from real users.

See the [testing matrix](docs/testing.md) for Linux desktop families, Windows/macOS targets, automated coverage and hardware-dependent gaps. The product target spans all three operating systems; current desktop support and future targets are different claims.

Application/package CI runs on pull requests, weekly and manual dispatch; it does not repeat on master pushes. The tag publisher runs full release qualification against the exact release commit before building and publishing. CodeQL, Pages and release-please keep their separate master triggers. See the [CI validation scope](docs/testing.md#ci-validation-scope).

The default-branch ruleset requires the `passed` CI gate and CodeQL results. CodeQL error-level alerts and medium-or-higher security alerts block merging; GitHub also blocks while required analysis is missing or in progress. Inspect the PR's Checks tab and Security → Code scanning for results. These are merge gates, not an extra reviewer approval.

## Verification boundaries

Unit tests use synthetic audio arrays and stub the model and input boundary; they never download speech models or type into the desktop. CI currently targets Linux; macOS/Windows runners remain paused until native deliverables are planned. Linux container jobs test native package build, installation, imports and an offscreen Qt launch. Arch currently has a package-build check; distro/AUR inference dependencies must be available before desktop validation.

Before a release, test on a real Linux desktop: KDE Plasma and GNOME; Wayland and X11; CPU inference; NVIDIA when GPU support changes. Check first-run download and offline restart, start/stop/toggle, focus changes, clipboard fallback, user shortcuts, volume restoration after failure, settings persistence and package removal. Use synthetic speech and a disposable text editor. Keep checks and gaps in the release/PR record.

## Platform direction

Keep transcription and configuration independent of desktop integrations. Future macOS/Windows support needs separate adapters for audio capture, input injection, permissions, shortcuts, application data paths and packaging/signing. Use the current PySide6 UI while [issue #22](https://github.com/iller7/type-as-you-speak/issues/22) evaluates desktop-shell alternatives; the framework choice remains open. Do not reuse Linux shell tools as a cross-platform abstraction. Introduce these adapters with behaviour tests when implementing the ports; a full Rust rewrite is not required for this boundary.

## PR workflow and documentation

Name branches `<type>/<short-kebab-name>` using a Conventional Commit type: `feat/`, `fix/`, `ci/`, `docs/`, `refactor/`, `test/`, `chore/`, `build/`, `security/`. The prefix is functional, not cosmetic: the labeler maps `fix/` to `bug` and `feat/` to `enhancement`, so it drives PR labelling. Examples: `fix/session-readiness`, `ci/relevant-change-validation`, `docs/branch-naming`.

Create a PR for completed work rather than leaving it only on a feature branch. When merging is authorised, squash-merge after required checks pass — the repository is squash-only, keeping history linear as release-please expects; auto-merge is disabled at the repository level, so a merge is always an explicit human act. Authors cannot approve their own PRs. Confirm the merged state and sync master before starting the next piece of work. Do not bypass protections or fabricate an approval.

Write Markdown paragraphs and list items on single source lines, with visual wrapping in the editor. The repository configures Prettier to avoid hard wrapping. Indent two spaces by default, four for Python, and use tabs in Makefiles. Focused user guides live in docs/; the README should remain a short entry point. GUI changes must keep the [accessibility requirements](docs/accessibility.md) intact — keyboard operability, visible focus, system colours, and announced state changes are not optional polish.

## Documentation site

The site uses Jekyll and the pinned Just the Docs theme. With Python 3.11+, Ruby 3.3.14 and Bundler 4.1.1 installed, run `make docs` from the repository root. The first build downloads Ruby dependencies; it does not install inference libraries or download speech models. To preview the generated site, run `make docs-serve` (wraps `cd docs && bundle exec jekyll serve`), then open `http://127.0.0.1:4000/type-as-you-speak/`.

Edit the Markdown guides in `docs/`; keep navigation order in their front matter. CLI help and configuration defaults are generated from the parser and sample configuration during each build. Generated files and caches are ignored. CI builds the site and checks local links when its sources or generated inputs change; the Pages workflow publishes master after relevant changes and refreshes the latest-release link after successful publication. Local builds use the stable latest-release URL without GitHub credentials. No external fonts, analytics or hosted search are required.

## Releases

Releases run on [release-please](https://github.com/googleapis/release-please), the standard GitHub release automation:

1. Merged pull requests with Conventional Commit titles accumulate releasable work. After each merge the `release-please` workflow opens or updates one release PR: the next Semantic Versioning number derived from the commit types (`fix` → patch, `feat` → minor, breaking → major), every version file bumped — `pyproject.toml`, `src/type_as_you_speak/__init__.py`, the Fedora spec, AUR recipe and AppStream metadata, plus `uv.lock` — and the new `CHANGELOG.md` section. Release commits carry a `Signed-off-by` line (DCO), the standard attribution for automated commits.
2. **The release PR stays open until you merge it** — merging it is the release decision, made by a human when ready — and it keeps accumulating work from further merged PRs. This is the standard release-please model: CI is the quality gate, a human is the release gate.
3. When you merge the release PR (its checks green), release-please creates the GitHub Release **as a draft** with the release notes (the same content as the new changelog section) and creates the `vX.Y.Z` tag — the config sets `force-tag-creation` because GitHub does not tag draft releases on its own.
4. The tag push triggers shared checks and wheel/sdist/`.deb`/`.rpm` builds. The assembled release must contain the expected Linux/Python assets with matching package versions and architectures; native tools read package headers, and the exact wheel runs its version/help commands in a clean environment without source imports or dependency downloads. These checks precede `SHA256SUMS` and GitHub build provenance. After upload, the publisher compares GitHub's complete asset list, upload states, sizes and SHA-256 digests against the local files, including `SHA256SUMS`, before sealing the draft. Any failed check leaves the release unpublished. A published release is never modified.

Every native DEB/RPM profile also requires verified predecessor upgrade, rejected-archive, downgrade/re-upgrade and uninstall qualification before artifact export. The [environment matrix](docs/testing.md#native-package-environment-matrix) separates this container coverage from desktop/GPU and source-installer acceptance.

After sealing, a separate read-only job downloads the public release and verifies GitHub's immutable-release signature, the complete checksum manifest and each asset's membership and build provenance. Provenance must identify the exact source commit, tag and `publish.yml` workflow on GitHub-hosted runners. Only then does the existing clean-venv wheel check run help/version with no dependency downloads. This is a distribution smoke test, not microphone, desktop or GPU acceptance.

If post-publication verification fails, the immutable release remains published; inspect the failed stage before taking action. For a transient download/API failure, re-run **failed jobs only** (`gh run rerun RUN_ID --failed`), which retries verification without re-entering publication. Do not rerun the whole publisher against an already published release. A confirmed bad artifact needs a new patch release; never replace published bytes. For a local read-only check from the matching release checkout, run `python3 scripts/verify-published-release.py vX.Y.Z FULL_SOURCE_SHA --repo iller7/type-as-you-speak` with a current authenticated GitHub CLI. This downloads the release assets temporarily, removes them afterwards, and needs no cloud inference account.

Release-please uses a repository-scoped GitHub App when `RELEASE_PLEASE_APP_CLIENT_ID` is configured, retaining the existing `RELEASE_PLEASE_TOKEN` only during migration. The default `GITHUB_TOKEN` stays read-only. A configured App must authenticate successfully; failures stop the job. App tokens request only this repository, Contents write and Pull requests write, and the action revokes them after the job. This preserves follow-up release-PR/tag workflows. The final publishing job uses the `release` environment, restricted to `v*` tags with no required reviewers or wait timer. Its deployment record links to the release; the existing source guard still requires an exact stable tag and matching commit. This adds no second human release decision.

### Release App setup

The owner registers a private [GitHub App](https://github.com/settings/apps/new), installs it only on `iller7/type-as-you-speak`, and grants repository **Contents: read/write** and **Pull requests: read/write** (Metadata read is implicit). Use the repository URL as the homepage; disable the webhook and request no user permissions, OAuth flow or event subscriptions. The App name must be globally unique, for example `iller7-type-as-you-speak-release`.

Create the `release-automation` environment with a custom deployment policy allowing only the `master` branch, no reviewers, and no wait timer. This restricts the App key to the trusted automation branch without adding a release approval gate. Generate a private key through the App settings and upload it directly to that environment secret; do not paste it into chat, source, issues or PRs:

```sh
gh secret set RELEASE_PLEASE_APP_PRIVATE_KEY --repo iller7/type-as-you-speak --env release-automation < /absolute/path/to/downloaded-app-key.pem
gh variable set RELEASE_PLEASE_APP_CLIENT_ID --repo iller7/type-as-you-speak --body 'THE_APP_CLIENT_ID'
```

Set the key before the Client ID variable. Run `release-please` on master and verify successful App token creation/cleanup and normal maintenance of the generated release PR. Verify downstream CI and tag-triggered publication on an approved release. Once App authentication is proven, remove the old repository PAT secret with `gh secret delete RELEASE_PLEASE_TOKEN --repo iller7/type-as-you-speak`; review its other uses before revoking the underlying account token. Keep the private key securely and rotate it through GitHub's documented process. Owner registration/key setup and live App validation are tracked in #134.

No version numbers, notes or tags are typed by hand. When you are ready to ship, merge the open release PR — its checks must be green. Actions → `release-please` → Run workflow re-runs the action against current master when you do not want to wait for the next push. To force a release at a specific version, temporarily set `"release-as": "X.Y.Z"` in `release-please-config.json` and merge: the next run opens the release PR at that version — then remove the entry again, because while it is present it pins **every** release to that version. (The workflow's `release-as` dispatch input is not honoured when release-please is driven by a config file — verified live against the action — so the config entry is the supported route.) To publish an already-tagged release whose publish run never started: Actions → `publish` → Run workflow on the selected release tag, with the same `tag` input (or `gh workflow run publish.yml --ref vX.Y.Z -f tag=vX.Y.Z`). Selecting master or a different tag fails before builds: the workflow context, checked-out code and provenance must all identify the same verified commit. Rollback policy: never replace a published artifact — ship a new patch. AUR publication (rendering `@SOURCE_SHA256@` from the published source archive and submitting the recipe) and Flathub/Copr/PyPI publication remain separate explicit steps after a release.

## Licensing contributions

The public core is AGPL-3.0-only; see [licensing scope](docs/licensing.md). Contributions under that licence do not automatically grant alternative commercial-licensing rights. Do not claim a CLA exists or include outside contributions in a proprietary edition without the copyright-holder permissions required for that use. The contributor-rights process remains part of issue #10.

## Community and triage

Follow the [Code of Conduct](CODE_OF_CONDUCT.md) and [support guidance](SUPPORT.md). GitHub Pages is the documentation home; the wiki is not a second source of truth. Issue forms assign a type label. Maintainers add one priority (`priority:P0`–`priority:P3`) and relevant `area:*` labels; use status labels only while active or awaiting a decision. PR labels are automated from branch names and changed paths, with manual corrections where needed.
