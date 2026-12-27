---
lang: en
title: CI
parent: Developing
nav_order: 5
---

# How CI works

PR checks validate a proposed change; the tag publisher qualifies the exact release commit. Full application/package CI does not repeat on master pushes; relevant toolchain changes have a separate cache-only refresh. This event split follows [#166](https://github.com/iller7/type-as-you-speak/issues/166); older issues that mention a full master matrix predate that decision.

{% include page-outline.md %}

## Workflow and trigger matrix

The files under [`.github/workflows/`](https://github.com/iller7/type-as-you-speak/tree/master/.github/workflows) define these entry points:

| Workflow | Starts on | Work |
| --- | --- | --- |
| `ci.yml` | Pull requests; manual dispatch; Monday 06:23 UTC | Select validation, call shared checks/packages and docs, then enforce the aggregate `passed` gate |
| `checks.yml` | Reusable `workflow_call` from CI or publish | Quality checks, optional full Ubuntu/Python 3.11–3.14 matrix, recognition/network checks, installed wheel, inner aggregate gate |
| `packages.yml` | Reusable calls from full CI, publish or toolchain refresh | PRs schedule only Ubuntu 26.04, Fedora 45 and Arch. Scheduled, manual and release builds qualify all four DEB profiles. Master cache refreshes prepare toolchains only. |
| `toolchain-cache.yml` | Relevant master pushes or manual dispatch on master | Select affected profiles before scheduling cache writers. Manual runs refresh all five. No package builds or uploads. |
| `docs-build.yml` | Reusable `workflow_call` from CI or Pages | Generate references, build the locked Jekyll site, check rendered links and locale integrity, optionally upload a Pages artifact |
| `codeql.yml` | PRs targeting master; master pushes; manual dispatch; Monday 05:15 UTC | Separate Python and Actions analysis |
| `release-please.yml` | Master pushes; manual dispatch | Update the release PR or create its tag/draft after the authorised release merge |
| `publish.yml` | `v*` tag pushes; manual dispatch on that same tag | Verify source identity, run full checks/packages and the ship-time Copr SRPM qualification, assemble assets, attest, publish, verify public downloads |
| `pages.yml` | Relevant master paths; manual dispatch on master; successful same-repository publish completion | Build fresh trusted master and deploy GitHub Pages |
| `labels.yml` | `pull_request_target` opened, synchronised, reopened or edited; manual dispatch with a PR number | Label metadata from branch type and changed paths; never check out or execute PR code |
| `pull-request.yml` | `pull_request` opened, synchronised, reopened or edited | Validate the Conventional Commit title. For human-authored contributions, also check the template, issue references and branch name. Runs read-only without checking out PR code. |

Release Please can push a commit and edit the same PR together. Each metadata run on a local `release-please--` branch can finish independently. Other PRs still cancel superseded metadata checks. Editing the title or body alone does not start the package matrix.

Reusable workflows have no independent push or schedule trigger. Manual CI defaults to full validation. Selecting `granite`, `parakeet` or `cohere` for `validation` runs the corresponding [CPU probe](test-evidence.md#granite-parakeet-and-cohere-cpu-probes) alone in a separate concurrency group. Manual publication requires the selected tag and the workflow ref to match before checkout. Every job checks out the triggering commit directly. The source job verifies it against the remote tag and package versions before builds start. See [Releases](releases.md).

`labels.yml` depends on an explicit repository policy: since 2 December 2026, [GitHub blocks `pull_request_target` by default in public repositories](https://github.blog/changelog/2026-12-02-github-actions-will-block-pull-request-target-by-default-in-affected-public-repo/), and labeling pull requests from forks needs that event (a `pull_request` token is read-only).

An active Actions policy permits `pull_request_target` and `workflow_dispatch` for `.github/workflows/labels.yml` (Settings → Actions → Policies). The workflow stays metadata-only and never checks out or executes pull request code. If label runs start failing with `startup_failure` and no logs, check that the policy still exists.

On Ubuntu 24.04 runners, `scripts/ci-apt.sh` uses only the image’s `ubuntu.sources` for both index refresh and installation. APT keeps signature verification and retries transient downloads up to three times. An index failure stops the job. Only the manual desktop probes tolerate missing packages. Container builds manage their own sources.

## Change selection and merge gates

**PR validation: selected work must succeed before the aggregate gate passes**

```mermaid
flowchart TD
    PR["Pull request"] --> CLASSIFY["Classify changes<br/>scripts/ci-policy.py validates the event/merge<br/>identities, then selects application work and<br/>site validation independently"]
    CLASSIFY --> APP{"Application selection"}
    CLASSIFY --> DOC{"Documentation selection"}

    APP -->|"known static docs only"| REDUCED["reduced work"]
    APP -->|"other or uncertain changes"| FULL["full work"]

    REDUCED --> PARALLEL
    FULL --> PARALLEL["run selected checks in parallel<br/>quality / security / distribution checks"]
    FULL -->|"when full"| MATRIX["Python / recognition matrix<br/>native DEB / RPM / Arch qualification"]
    MATRIX --> PARALLEL

    DOC -->|"site sources or generated inputs changed"| SITE["generate references,<br/>build Jekyll and verify links"]
    DOC -->|"uncertain selection"| SITE
    DOC -->|"unrelated changes"| SKIP["skip"]

    PARALLEL --> GATE["required passed gate<br/>reject failed, cancelled or<br/>unexpectedly skipped selected work"]
    SITE --> GATE
    class APP,DOC decision
```

CodeQL runs separately and is also required for merging. Weekly/manual CI runs full work; release tags use the separate publication flow.

[`scripts/ci-policy.py`](https://github.com/iller7/type-as-you-speak/blob/master/scripts/ci-policy.py) inspects the PR merge and its event-provided base/head identities, including both sides of renames. A recognised static-documentation-only change skips the Python platform/recognition matrix and native package jobs. Quality/security lint, policy regressions and distribution metadata checks still run; site validation follows the separate docs-input flag. Unknown paths, executable or symlink changes, invalid metadata and selection errors select full validation. The selection decision from [#13](https://github.com/iller7/type-as-you-speak/issues/13) is deliberately conservative.

The docs build waits for change selection and runs when site sources or generated inputs change: `docs/`, application package sources, shipped configuration/icon inputs, documentation scripts or docs/Pages workflows. Unrelated changes can skip it. The `docs` flag is independent of `full`: a root-documentation-only change can skip both heavier work and the site build, while an application source change selects both. Default manual runs, scheduled runs and ambiguous selection run both conservatively.

The DEB matrix selects targets before GitHub allocates runners. [DEB profiles](https://github.com/iller7/type-as-you-speak/blob/master/packaging/containers/deb-profiles.json) supply the pinned images and the display names shared by the build and package summary. Per-target build reports expire after one day.

The inner `checks / passed` gate requires quality and the selected test matrix. The outer `passed` gate requires selection, shared checks and exactly the selected docs/package outcomes. A selected job that fails, is cancelled or skips unexpectedly fails the gate. Release calls leave `full_tests` at its default `true`. See the [validation scope](testing.md#ci-validation-scope) and [native matrix](testing.md#native-package-environment-matrix) for the environments and evidence limits.

The repository requires `passed` and CodeQL before merging. Missing/in-progress analysis and the configured CodeQL alert thresholds can block a merge even if another workflow is green. Check the PR's Checks tab and Security → Code scanning. A direct or bypassed master push does not receive full application CI automatically; dispatch `ci.yml` manually when that validation is needed.

## Why the actions use commit SHAs

The decision in [#176](https://github.com/iller7/type-as-you-speak/issues/176) is to retain full commit-SHA pins with a readable version comment. A moved or compromised tag cannot silently change the selected action code. Relative same-repository reusable workflows remain tied to the caller's commit. Keep both the SHA and its version comment current when upgrading an external action; [GitHub's security guidance](https://docs.github.com/en/actions/reference/security/secure-use#using-third-party-actions) explains the immutable-pin rationale.

Dependabot is configured for weekly uv, GitHub Actions, Docker and Bundler updates with a seven-day cooldown; compatible Python and Actions/Bundler updates have groups. Dependabot supports updating both the pinned SHA and its adjacent version comment, as [GitHub documents](https://github.blog/changelog/2022-10-31-dependabot-now-updates-comments-in-github-actions-workflows-referencing-action-versions/). Review generated changes and their checks rather than replacing pins with floating tags. Runtime upgrades must also requalify the [cache boundary](caching.md#native-toolchain-boundary).

## Credentials, outputs and diagnosis

Workflows default to read-only contents access and disable persisted checkout credentials. Individual jobs request the extra permissions they need: CodeQL security-event writes, publisher contents/attestations/OIDC, or Pages deployment/OIDC. Release automation uses a repository-scoped App token; PR execution does not gain its environment secret. Pages rebuilds master and does not deploy untrusted PR artifacts.

PR package jobs qualify packages without uploading large binary artifacts. Manual/tag package artifacts expire after one day; Python release distributions use seven days, and Pages artifacts one day. [#14](https://github.com/iller7/type-as-you-speak/issues/14) records the storage decision. Build caches are separate from these artifacts; see [Caching](caching.md).

Start with the failed job rather than re-running unrelated jobs:

```sh
gh pr checks PR_NUMBER --repo iller7/type-as-you-speak
gh run view RUN_ID --repo iller7/type-as-you-speak --log-failed
```

Resolve missing tools, unavailable downloads or credentials without weakening the gate. Report actual desktop/GPU gaps separately. For release retries, use the [release recovery procedure](releases.md#recover-a-failed-run); a published immutable release needs different handling from failed PR CI.
