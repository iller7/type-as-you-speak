---
lang: en
title: Distribution
parent: Developing
nav_order: 7
---

# Distribution and provenance

GitHub Releases is the current publication source. The publisher assembles verified artifacts from one release commit and seals the draft only after the uploaded inventory matches. Package-manager promotion is separate work; a checked-in recipe or a successful container build does not establish a public registry listing.

{% include page-outline.md %}

## Release assets and channel boundaries

| Target | Current repository behaviour | Remaining boundary |
| --- | --- | --- |
| Python wheel and sdist | Build, validate and attach to GitHub Releases | PyPI ownership/trusted-publisher setup and publication are tracked in [#15](https://github.com/iller7/type-as-you-speak/issues/15) / [#327](https://github.com/iller7/type-as-you-speak/issues/327) |
| Debian 12/13 and Ubuntu 24.04/26.04 | Publish four distro-specific x86-64 DEBs with matching Python ABIs | Desktop, input and migration acceptance remains separate from container package qualification |
| Fedora 45 | Publish x86-64 binary RPMs and source RPMs with Fedora 45's native ONNX provider profile | [Copr qualification](https://github.com/iller7/type-as-you-speak/issues/326) separately rebuilds one source-only recipe on Fedora 44 and 45. It publishes no packages. |
| Arch/AUR | Offline non-root recipe and metadata build, pacman installation and runtime checks | [Build guide](install-arch.md) covers the test dependencies. AUR submission remains in #15. |
| Flatpak/Flathub | Experimental local manifest and dependency-generation tooling | Excluded from tagged publication; sandbox, desktop/runtime and human-authored submission requirements remain [#25](https://github.com/iller7/type-as-you-speak/issues/25) / [#328](https://github.com/iller7/type-as-you-speak/issues/328) |

The maintainer approved GitHub Releases, PyPI, AUR, Copr and Flathub as destinations in #16. Approval does not skip channel ownership, registry rules or installed-artifact qualification. The Flathub research in #25 also records its human-authorship/submission policy; this guide does not supply a submission manifest or automate one.

Use the [native environment matrix](testing.md#native-package-environment-matrix) to select the exact distro/Python combination. The [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md) owns build commands, wheelhouse construction, private input-helper sources/licences, Fedora's native provider and upgrade qualification.

Debian/Ubuntu packages include compatible private ydotool tools; installation does not enable services or grant input-device access. Whisper, Granite, Parakeet and Cohere weights are separate downloads. The [licensing guide](licensing.md) distinguishes them from the bundled voice activity detector.

## Evidence shipped with the artifacts

| Evidence | What it checks | Limit |
| --- | --- | --- |
| `SHA256SUMS` | SHA-256 digests of the installer, Python and native packages, and dependency reports | A checksum alone does not identify the publisher |
| GitHub build-provenance attestation | Artifact digest bound to the hosted workflow, repository and source commit | This is provenance, not proof that the application is bug-free or a claimed SLSA level |
| Immutable-release signature and asset verification | Signed release identity and membership of downloaded bytes | Does not establish native desktop compatibility |
| One CycloneDX `*-dependencies.cdx.json` per native distro build | Exact audited third-party Python distributions; Fedora 45 includes its native ONNX Python closure | Not a complete OS/native-library/model inventory or licence-compliance certification |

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

Future channel automation must consume the verified immutable release inputs, retain per-channel receipts/hashes and permit independent retries. It must not rebuild unidentified bytes and present them as the verified upstream asset. Follow #15 for channel status (the [install guide](install.md) lists each channel's tracking issue) and [#10](https://github.com/iller7/type-as-you-speak/issues/10) for component rights/source/notices; do not infer those approvals from a green package job.

## Cleanup model artifact

The optional session-end cleanup model (#455) is a runtime fetch, not a release asset: `tays download --cleanup` (or the settings window's **Download**) brings it to the machine once. The download first looks for a pre-converted CTranslate2 artifact hosted on the Hub (#481) — a lean system then downloads straight to the inference format and skips the torch conversion entirely. When that artifact is not available — the repository does not exist yet, files are missing, or the Hub cannot be reached — the download falls back to converting the source weights locally, which is today's behaviour and remains the guaranteed path. The lookup target is the `HOSTED_CT2_REPO` constant in `src/type_as_you_speak/cleanup_model.py`; uploading it is a maintainer action, taken only after the provenance and licence record in #10.

### Reproducing the conversion

The hosted artifact must be reproducible from pinned inputs. Every input is a constant in `src/type_as_you_speak/cleanup_model.py`:

| Input | Value |
| --- | --- |
| Source repository | `hemlo231/halo-dictation-cleanup-qwen2.5-0.5b` (`MODEL_REPO`) |
| Source revision | Not pinned in code — the conversion follows the repository's current revision. Record the resolved commit SHA in the provenance record before uploading |
| Quantization | `int8_float32` (`QUANTIZATION`; plain `int8` leaves bfloat16 leftovers the CPU backend cannot load — #488) |
| Files copied out for the runtime | `tokenizer.json` (`CONVERT_COPY_FILES`) |
| Prompt envelope | Rendered from the repository's `chat_template.jinja` and the verbatim `SYSTEM_PROMPT` constant, then proven equal to plain-tokenizer encoding on probe texts |
| Toolchain | The versions `uv.lock` pins at conversion time (ctranslate2, transformers, torch); record the resolved versions |

The conversion itself is the app's own command — there is no separate script to keep in sync:

1. From a clean checkout, provide the conversion toolchain (the `[granite]` extra — e.g. `uv sync --locked --extra granite` — or the settings window's system tools) and run `tays download --cleanup`. While the hosted repository is empty the command takes the local path: it fetches the pinned source files, converts to CTranslate2 `int8_float32`, renders and verifies the prompt envelope, then calibrates on this machine. Once an artifact is hosted the same command fetches it instead — for a re-conversion (e.g. after a source revision update), retire the hosted repository first or run the module's conversion functions directly.
2. Record the source revision (the commit SHA the conversion resolved to — visible in the model cache path `models--…/snapshots/<sha>`) and the resolved toolchain versions in the provenance record (#10).
3. The converted directory (the module's `cleanup_model_dir()`) then holds the artifact's contents: `model.bin`, `config.json`, `tokenizer.json` and `prompt-envelope.json`. `cleanup-metadata.json` is machine-local — this machine's calibration numbers — and must not be uploaded.
4. Upload those four files to `HOSTED_CT2_REPO` on the project's Hub account. The download verifies the uploaded envelope against the pinned system prompt before installing anything, and runs the local calibration on either path.

Until the upload lands, the hosted lookup finds nothing and every download takes the fallback — the behaviour is unchanged.
