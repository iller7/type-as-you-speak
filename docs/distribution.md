---
title: Distribution
parent: Developing
nav_order: 6
---

# Distribution and provenance

GitHub Releases is the current publication source. The publisher assembles verified artifacts from one release commit and seals the draft only after the uploaded inventory matches. Package-manager promotion is separate work; a checked-in recipe or a successful container build does not establish a public registry listing.

{% include page-outline.md %}

## Release assets and channel boundaries

| Target | Current repository behaviour | Remaining boundary |
| --- | --- | --- |
| Python wheel and sdist | Build, validate and attach to GitHub Releases | PyPI ownership/trusted-publisher setup and publication are tracked in [#15](https://github.com/iller7/type-as-you-speak/issues/15) / [#16](https://github.com/iller7/type-as-you-speak/issues/16) |
| Debian 12/13 and Ubuntu 24.04/26.04 | Publish four distro-specific x86-64 DEBs with matching Python ABIs | Desktop, input and migration acceptance remains separate from container package qualification |
| Fedora 44/45 | Publish x86-64 binary RPMs and source RPMs, including Fedora 45's native ONNX provider profile | These upstream bundled packages are not Fedora-repository or Copr acceptance; Copr promotion remains #16 |
| Arch/AUR | CI renders the template from this checkout and builds it as a non-root package user | No AUR submission step in the publisher; dependency/runtime qualification, source/hash updates and `.SRCINFO` remain #15/#16 |
| Flatpak/Flathub | Experimental local manifest and dependency-generation tooling | Excluded from tagged publication; sandbox, desktop/runtime and human-authored submission requirements remain [#25](https://github.com/iller7/type-as-you-speak/issues/25) |
| macOS / Windows / ARM native packages | No current tagged native distribution pipeline | Ports and architecture qualification remain [#23](https://github.com/iller7/type-as-you-speak/issues/23), [#24](https://github.com/iller7/type-as-you-speak/issues/24), [#28](https://github.com/iller7/type-as-you-speak/issues/28) and [#106](https://github.com/iller7/type-as-you-speak/issues/106) |

The maintainer approved GitHub Releases, PyPI, AUR, Copr and Flathub as destinations in #16. Approval does not skip channel ownership, registry rules or installed-artifact qualification. The Flathub research in #25 also records its human-authorship/submission policy; this guide does not supply a submission manifest or automate one.

Use the [native environment matrix](testing.md#native-package-environment-matrix) to select the exact distro/Python combination. The [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md) owns build commands, wheelhouse construction, private input-helper sources/licences, Fedora's native provider and upgrade qualification. Debian/Ubuntu packages include compatible private ydotool tools; installation does not enable services or grant input-device access. Model weights are separate downloads.

## Evidence shipped with the artifacts

| Evidence | What it checks | Limit |
| --- | --- | --- |
| `SHA256SUMS` | SHA-256 digests of Python/native/SBOM release assets | A checksum alone does not identify the publisher |
| GitHub build-provenance attestation | Artifact digest bound to the hosted workflow, repository and source commit | This is provenance, not proof that the application is bug-free or a claimed SLSA level |
| Immutable-release signature and asset verification | Signed release identity and membership of downloaded bytes | Does not establish native desktop compatibility |
| Six distro-named CycloneDX `*-dependencies.cdx.json` sidecars | Exact audited third-party Python distributions; Fedora 45 includes its native ONNX Python closure | Not a complete OS/native-library/model inventory or licence-compliance certification |

The native builds audit installed dependency versions and generate SBOMs from the same inventory. DEBs also include their audit/SBOM material in the package. The publisher checksums and attests sidecars with binaries. GitHub's automatically generated source archives are distinct from the built Python sdist: use the intended artifact and its own verified digest when preparing a downstream recipe.

## Verify downloaded artifacts

Use a current authenticated GitHub CLI. From an empty temporary download directory, select one tag and verify the complete checksum manifest:

```sh
gh release download vX.Y.Z --repo iller7/type-as-you-speak
sha256sum --check SHA256SUMS
gh release verify vX.Y.Z --repo iller7/type-as-you-speak
gh release verify-asset vX.Y.Z ./EXACT_ASSET_FILENAME --repo iller7/type-as-you-speak
gh attestation verify ./EXACT_ASSET_FILENAME --repo iller7/type-as-you-speak --signer-workflow iller7/type-as-you-speak/.github/workflows/publish.yml --source-ref refs/tags/vX.Y.Z --source-digest FULL_SOURCE_SHA --deny-self-hosted-runners
```

`sha256sum` is available on the Linux verification host; use an equivalent SHA-256 checker on other hosts. Replace placeholders with an actual stable release and asset. Check the attestation's source SHA/tag as well as the workflow name; an attestation from another commit is not the desired release. The [automated public verifier](releases.md#recover-a-failed-run) adds exact source identity, full asset membership and installed-wheel checks, and avoids leaving release downloads in the checkout.

Future channel automation must consume the verified immutable release inputs, retain per-channel receipts/hashes and permit independent retries. It must not rebuild unidentified bytes and present them as the verified upstream asset. Follow #15/#16 for channel status and [#10](https://github.com/iller7/type-as-you-speak/issues/10) for component rights/source/notices; do not infer those approvals from a green package job.
