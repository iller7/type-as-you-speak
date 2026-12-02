---
title: Caching
parent: Developing
nav_order: 7
---

# CI caching

Cache downloaded inputs and package toolchains while keeping source builds, tests and installed-package qualification fresh. [`packages.yml`](https://github.com/iller7/type-as-you-speak/blob/master/.github/workflows/packages.yml) and the container stages define the native cache boundary. [#178](https://github.com/iller7/type-as-you-speak/issues/178) supersedes the earlier full-intermediate-layer cache approach from #172/#170.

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

Each of the six DEB/RPM lanes runs two Docker build steps on the same fresh builder:

1. Restore/build the `toolchain` target and export it with `mode=min`, a distro-specific scope and a three-minute export timeout. Docker's maintained build action supplies the cache-service authentication; no separate runtime-token exposure is required.
2. Build the application and run qualification using that toolchain already present on the builder. Export only the qualified package/SBOM files to the runner. The second step has no remote cache export.

The pinned base image and, for Fedora, expected distro/spec inputs invalidate toolchain layers when necessary. The application stage follows `COPY . .`, outside the exported target. Test execution, dependency auditing and native install/upgrade checks therefore rerun on a fresh hosted runner even when the toolchain is warm. `DOCKER_BUILD_RECORD_UPLOAD=false` avoids unrelated build-record artifacts.

The previous `mode=max` export included large intermediate environments and qualification results. #178 reproduced `CACHED` messages followed by missing-blob errors and rebuilds; exporting the full working set also took minutes. The revised boundary reduced the measured six-profile cache working set to about 1.9 GiB, with hosted warm exports of 0.4–1.6 seconds in that specific cold/warm comparison. Read the issue's logs for the tested commit and timings rather than treating those numbers as a future performance guarantee.

## APT mounts are a different cache

The DEB Dockerfile uses `sharing=locked` mounts for `/var/cache/apt/archives` and `/var/lib/apt/lists`, keyed by pinned image and architecture. It retains fresh metadata checks and separate clean installed-package state. Local candidate package bytes are not replaced by a same-version archive from the download cache. [#160](https://github.com/iller7/type-as-you-speak/issues/160) records the reuse, unavailable-repository and stale-candidate regression probes.

These mutable mounts live on the BuildKit builder. A fresh hosted builder does not automatically receive their contents from a `type=gha` layer export. The external layer cache and APT download mounts can therefore show different hit behaviour; see [Docker's GHA backend documentation](https://docs.docker.com/build/cache/backends/gha/).

## Diagnose a slow or missing cache

- Compare the same commit/profile on cold and warm runs. Check that toolchain steps report actual hits without later `blob ... not found` errors, and that application tests/audits/lifecycle checks still execute.
- Check the workflow ref as well as the visible `scope`. GitHub restricts cache access by branch; a PR merge-ref cache is available to reruns of that PR, not automatically to master or sibling PRs. A scope name does not override [GitHub's access restrictions](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching#restrictions-for-accessing-a-cache).
- Read the cache restore/export logs and inventory with `gh cache list --repo iller7/type-as-you-speak`. Missing or evicted blobs cannot be recovered by adding more scope hashes. A new toolchain scope deliberately starts cold.
- Keep cache failures visible. Do not skip fresh tests, reuse old pass markers, suppress download/audit failures, or broaden token permissions merely to make a cache hit.

The pinned Buildx action still has a tracked runtime-upgrade warning in [#177](https://github.com/iller7/type-as-you-speak/issues/177). Any upgrade must retain SHA pinning and requalify cold/warm behaviour. Publishing a registry cache or changing storage policy would be a separate design decision, not a documentation repair.
