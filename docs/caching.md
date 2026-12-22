---
lang: en
title: Caching
parent: Developing
nav_order: 8
---

# CI caching

Cache downloaded inputs and package toolchains while keeping source builds, tests and installed-package qualification fresh. [`packages.yml`](https://github.com/iller7/type-as-you-speak/blob/master/.github/workflows/packages.yml) and the container stages define the native cache boundary. [#178](https://github.com/iller7/type-as-you-speak/issues/178) records the move from full intermediate layers to toolchains, followed by shared master writers in [PR #171](https://github.com/iller7/type-as-you-speak/pull/171).

{% include page-outline.md %}

## Separate caches and artifacts

| Mechanism | Reused data | Scope and lifetime |
| --- | --- | --- |
| `setup-uv` with `enable-cache: true` | uv dependency/build inputs for shared quality/test jobs | Managed by the pinned setup action; `uv sync --locked` still selects the environment |
| `ruby/setup-ruby` with `bundler-cache: true` | Locked documentation gem installation | `docs/` working directory and its Gemfile/lockfile |
| Docker `type=gha` | Dedicated DEB/RPM system/toolchain stage | `tays-toolchain-v1-<distro>` per profile, subject to GitHub branch access and eviction |
| APT BuildKit cache mounts | Downloaded archives and package lists | Separate image/architecture-keyed, locked mounts on the builder; not installed-package databases |
| Actions artifacts | Qualified binaries/SBOMs or deployable site output | Explicit uploads and retention rules, separate from cache storage |

The Python release-assembly job disables the uv cache. Native uv environments, model files, source trees, audit/test outputs, installed qualification systems and package outputs are not exported to the remote toolchain cache. Arch has no `type=gha` export in the current workflow. No inference model or user speech belongs in these caches.

## Native toolchain boundary

The five DEB/RPM profiles share trusted master toolchains under `tays-toolchain-v1-<distro>`. The `toolchain` target contains system packages and build tools, including a small `/tools` environment for uv.

Application environments, source, tests, audits, model files, installed qualification systems and package outputs remain beyond that target. Docker exports only the toolchain with `mode=max` and a ten-minute timeout — the full chain, so restores never miss an unchanged middle layer; build-record artifact uploads remain disabled.

**Shared toolchains: trusted master writes, PRs and releases read**

```mermaid
flowchart TD
    subgraph WRITE["Trusted master writes"]
        PUSH["Master pushes<br/>refresh affected profiles"]
        WEEKLY["Weekly CI and manual cache<br/>refreshes rebuild all five profiles"]
        PUSH ~~~ WEEKLY
    end

    CACHE[("Shared cache<br/>full toolchain, mode=max<br/>application environments and<br/>test results stay outside")]

    subgraph READ["PR or release build"]
        RESTORE["Restore matching master layers"]
        BUILD["Build current source; run fresh<br/>tests, audits and install/upgrade<br/>checks. No Docker cache export."]
        RESTORE --> BUILD
    end

    PUSH --> CACHE
    WEEKLY --> CACHE
    CACHE --> RESTORE
    CACHE -.->|"missing cache"| REBUILD["Rebuild the required tools"]
    REBUILD --> BUILD
```

A missing cache rebuilds the required tools. Toolchain-only refresh does not qualify the application; Arch remains outside this cache.

| Event | Cache behaviour | Qualification |
| --- | --- | --- |
| Pull request | Restore matching master layers; no Docker cache export | Build current source and run selected package tests, audits and install/upgrade checks |
| Release tag | Restore matching master layers; no Docker cache export | Qualify the exact release source and produce package assets |
| Relevant master push | Rebuild and export only affected profiles | Skip verification-only changes after the Dockerfile toolchain stage |
| Weekly full CI on master | Force fresh toolchains and export them before application builds | Full current application/package qualification, including Arch |
| Manual cache refresh on master | Force all five toolchains to rebuild | No application qualification or package upload |
| Manual full CI on master | Restore/build and export toolchains; does not force a rebuild merely because it is manual | Full application/package qualification |

Only `push`, `schedule` and `workflow_dispatch` events on `refs/heads/master` can export. PRs and tags are readers. A scope name does not bypass GitHub's branch access rules; keeping the writer on master lets sibling PRs restore the default-branch cache instead of creating isolated PR exports.

The package builds run as plain `docker buildx build` steps, and buildx silently drops a `type=gha` cache import unless the cache-service token and URL are in its environment; GitHub injects those runtime variables only into actions that declare them, so each build job first exposes them with a pinned [`crazy-max/ghaction-github-runtime`](https://github.com/crazy-max/ghaction-github-runtime) step.

## Refresh and invalidation

[`toolchain-cache.yml`](https://github.com/iller7/type-as-you-speak/blob/master/.github/workflows/toolchain-cache.yml) compares the start and end of each relevant master push. A DEB image pin refreshes that profile. A change before `FROM toolchain AS build` refreshes the corresponding Dockerfile’s profiles. The Fedora spec refreshes Fedora. Changes confined to later stages need no cache writers.

Changes to either cache workflow, the selector or `.dockerignore` refresh all five profiles. So do manual cache runs and uncertain comparisons, including a missing push base or an unrecognised stage boundary. Each distro queues its own writes. The Monday full CI run still rebuilds all toolchains to pick up signed system updates.

Changing the source or `uv.lock` rebuilds/resolves the application against its current inputs without requiring a toolchain refresh. A cache miss, changed layer input or eviction rebuilds the needed tools. Source copying occurs after `FROM toolchain AS build`, so fresh hosted builders cannot restore old application test/audit/install results from the remote cache. A cache refresh passing is evidence for toolchain preparation, not application qualification or a release.

For a manual rebuild, select `toolchain-cache.yml` on master:

```sh
gh workflow run toolchain-cache.yml --ref master --repo iller7/type-as-you-speak
```

## Read the package summary

The **Toolchain cache** table separates explicit BuildKit `CACHED` hits from steps that unpack existing layers. It counts toolchain `RUN` and `COPY` instructions, excluding the base image. **Warm** means every observed step was cached or unpacked, **partial** combines reuse with new work, **cold** shows no reuse and **forced** marks an intentional refresh. Incomplete toolchain logs have no classification. The original **Cached** percentage covers all finished steps, including fresh validation.

**Manifest** measures cache metadata import. **Unpack** covers the full duration of steps that extract toolchain layers. **Setup** covers other timed toolchain work. Cache writers show **Save** in their own job summary without uploading a second report.

**Job to report** runs from the first workflow step through the build, excluding queues, uploads and cleanup. **Output** totals uncompressed package and SBOM file sizes, including on PRs where these files stay on the runner. Build, upgrade, clean installation and model preparation with recognition show the corresponding BuildKit command durations. On Fedora, the upgrade and clean install can run concurrently. Both must pass before CI exports the RPMs, so their durations can overlap. A dash means unavailable or inapplicable. Compare the same distribution and profile across runs.

## Verified behaviour

[PR #171's final CI](https://github.com/iller7/type-as-you-speak/actions/runs/46881940426) restored master toolchains across all six profiles, ran fresh qualification and exported no Docker caches. The [post-merge master refresh](https://github.com/iller7/type-as-you-speak/actions/runs/46884657954) then passed all six writer lanes; predecessor downloads, application qualification, Arch and package uploads were skipped as intended. These runs establish the reader/writer paths for the tested commits, not a performance guarantee or desktop/GPU certification. [#178](https://github.com/iller7/type-as-you-speak/issues/178) retains the detailed cold/warm and storage evidence. The small index sizes returned by `gh cache list` are not a measurement of all retained BuildKit layer bytes.

## APT mounts are a different cache

The DEB Dockerfile uses `sharing=locked` mounts for `/var/cache/apt/archives` and `/var/lib/apt/lists`, keyed by pinned image and architecture. It retains fresh metadata checks and separate clean installed-package state. Local candidate package bytes are not replaced by a same-version archive from the download cache. [#160](https://github.com/iller7/type-as-you-speak/issues/160) records the reuse, unavailable-repository and stale-candidate regression probes.

These mutable mounts live on the BuildKit builder. A fresh hosted builder does not automatically receive their contents from a `type=gha` layer export. The external layer cache and APT download mounts can therefore show different hit behaviour; see [Docker's GHA backend documentation](https://docs.docker.com/build/cache/backends/gha/).

## Diagnose a slow or missing cache

- Compare consecutive reader builds for the same commit/profile. Check that restored toolchain steps report actual hits without later `blob ... not found` errors, and that application tests/audits/lifecycle checks still execute. Forced refresh runs deliberately rebuild toolchains; toolchain-only refresh deliberately skips application qualification.
- Check the workflow ref as well as the visible `scope`. GitHub restricts cache access by branch; a PR merge-ref cache is available to reruns of that PR, not automatically to master or sibling PRs. A scope name does not override [GitHub's access restrictions](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching#restrictions-for-accessing-a-cache).
- Read the cache restore/export logs and inventory with `gh cache list --repo iller7/type-as-you-speak`. Missing or evicted blobs cannot be recovered by adding more scope hashes. A new toolchain scope deliberately starts cold.
- Keep cache failures visible. Do not skip fresh tests, reuse old pass markers, suppress download/audit failures, or broaden token permissions merely to make a cache hit.

The Buildx setup action is pinned to v4.4.1, which uses Node.js 24, resolving the Node.js 20 runtime warning tracked in [#177](https://github.com/iller7/type-as-you-speak/issues/177). Its `docker-container` default and `driver-opts` input remain supported. Any upgrade must retain the full SHA and readable version comment, then requalify cold/warm behaviour without reusing application pass results. Publishing a registry cache or changing storage policy would be a separate design decision, not a documentation repair.
