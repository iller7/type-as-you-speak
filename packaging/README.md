# Linux distribution

KDE Plasma and GNOME are desktops; Debian/Ubuntu, Arch and Fedora are distributions. The app needs both distro package checks and desktop/session tests. We follow KDE's [build-before-publication approach](https://develop.kde.org/docs/packaging/flatpak/publishing/) and Python's [downstream packaging guidance](https://packaging.python.org/en/latest/discussions/downstream-packaging/): complete source archives, offline build inputs, declared dependencies and tests against installed artifacts.

| Channel                          | Build path                               | Automated scope                                                                                     | Publication                                                      |
| -------------------------------- | ---------------------------------------- | --------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| Debian 12/13, Ubuntu 24.04/26.04 | `packaging/containers/debian.Dockerfile` | Native ABI, audit, install, imports, offscreen Qt and installed CPU recognition on Ubuntu | Tagged GitHub release assets                                     |
| Fedora 45                        | `packaging/containers/fedora.Dockerfile` | Offline RPM/SRPM, native ABI, audit, install, imports, offscreen Qt and installed CPU recognition   | Tagged GitHub release assets; Copr is separate                   |
| Arch                             | `packaging/aur/PKGBUILD.in`              | Offline makepkg and .SRCINFO, pacman install, imports, CLI and offscreen Qt                                                    | Third-party AUR builds and submission remain separate |
| Flatpak                          | `packaging/flatpak/`                     | Prototype with pinned source commits and an offline dependency generator                            | Experimental; not a release asset or a Flathub-ready submission  |

Ubuntu DEB and Fedora RPM builds run the public CPU recordings once under the network tracer before export. The test stage prepares the pinned model before disabling networking. Only packages and dependency reports leave the build. Debian retains its installation and lifecycle checks without the recognition trace.

Release packages target x86-64. The separate Linux ARM64 qualification workflow builds the Ubuntu 24.04 DEB on a native runner when its workflow, DEB recipes, project metadata or dependency lock change, or on manual dispatch. It uses the same audit and clean installation stage, then exercises the installed package with the public CPU fixtures and network tracer. It exports no release assets or shared cache. To repeat on an ARM64 Linux host, run `docker buildx build --progress=plain --platform linux/arm64 --target arm64-check --output type=cacheonly -f packaging/containers/debian.Dockerfile .` from the checkout.

## Native upgrade qualification

PR, master and tagged-release CI require the DEB/RPM lifecycle checks on all five supported distro profiles before producing publishable artifacts. The checks reuse each built candidate inside the existing matrix job, alongside its separate clean-install checks. The source checkout and any supplied release commit must match the triggering workflow commit.

`scripts/prepare-upgrade-package.py` selects the newest published stable version strictly older than the candidate. It verifies GitHub's signed immutable release, the selected package's membership and its build provenance against the signed source commit, tag and publishing workflow. Only the verified package enters Docker through the `previous` named context; GitHub tokens remain outside the build. A predecessor release that published no package for the lane leaves the context empty, reports `require=0` and skips the upgrade check with a disclosure; a predecessor package that exists but is missing or unverifiable fails the selected lane rather than silently testing a different version.

The disposable upgrade stage installs the predecessor, seeds synthetic configuration/data/cache files, upgrades to the candidate, rejects an invalid archive, downgrades to the predecessor, upgrades again and removes the package. It checks installed package/CLI versions and help, plus existing file/directory contents, permissions and ownership after each transaction. No model, microphone, desktop input or personal configuration is used. These root-container checks do not certify desktop-user behaviour, configuration migrations, power-loss/interrupted transactions or GPU operation; those remain in #17/#18 and the desktop QA issues.

Ordinary local package builds keep their clean-install checks and skip upgrades when no predecessor context is provided. For explicit qualification, prepare a temporary directory with `python3 scripts/prepare-upgrade-package.py --distro ubuntu24.04 --output-dir PATH --repo iller7/type-as-you-speak`, then pass `--build-context previous=PATH --build-arg REQUIRE_UPGRADE=1` to the corresponding Docker build. Use the matching distro/base image and Linux x86-64 platform. Remove the temporary predecessor directory afterwards. The harness refuses direct host package changes; it runs only in the dedicated disposable container stage.

## Debian and Ubuntu

Ubuntu container builds use the [Azure Ubuntu archive mirror preferred by GitHub runner images](https://github.com/actions/runner-images/blob/main/images/ubuntu/scripts/build/configure-apt-sources.sh). This avoids the default archive connection failures observed in CI while preserving release/security suites, Ubuntu archive keyrings, signature/hash validation and fail-closed metadata refresh. Debian sources and Ubuntu ports sources are unchanged.

BuildKit shares APT archives and package lists across stages within one builder, with exclusive locks and IDs scoped to the base image and target architecture. When an APT command executes, it refreshes signed repository metadata and fails if a repository cannot refresh. These cache mounts remain local to the builder; installed-package databases are never shared.

## Shared toolchain cache

Package and toolchain jobs stream BuildKit progress in the Actions log. Expand the running build step to see the last active operation. The same output feeds the cache and timing report. A build or log capture failure fails the step. Cancelling a job can leave its summary incomplete.

Only trusted master runs write DEB/RPM toolchains (`mode=max`, ten-minute export timeout). PRs and release tags restore matching layers and run fresh package checks. The [selection rules](../docs/caching.md#refresh-and-invalidation) cover Dockerfile stages, Fedora build requirements and per-profile image pins. When adding a toolchain input, update `scripts/select-toolchains.py`, the path filter in `toolchain-cache.yml` and the tests together. Manual cache runs and weekly CI force a full refresh.

PRs that change toolchain inputs rebuild the affected layers locally; after merge, master publishes the updated shared cache. Python application dependency updates still resolve from the current `uv.lock`; installed Python environments are not restored from an older run. Package builds run their audits and install/upgrade transactions on the cached toolchain against the current application every time; the test suite is gated by the platform matrix instead. Previous pass results, models and package outputs are not cached. A missing or mismatched cache falls back to building the required layers. Cache export failures remain visible, and Docker build-record artifact uploads are disabled. Release assets, SBOMs and provenance retain the existing publication flow.

```sh
make package-deb
# Or build on another target distribution:
docker build --build-arg BASE_IMAGE=debian:13-slim -f packaging/containers/debian.Dockerfile --output type=local,dest=dist/packages/debian13 .
```

CI uses digest-pinned images. Artifacts include the distro and architecture in their filename. A `.deb` built for Ubuntu 24.04 is not a generic Debian/Ubuntu binary: the bundle contains native extensions and the launcher requires the exact Python minor it was built against. Dependencies include the system audio/clipboard tools and Qt libraries. The application and settings window are included; NVIDIA runtime wheels are not bundled. Debian 13 does not provide ydotool, so Debian/Ubuntu packages include a private fallback client/daemon built from a checksum-verified upstream commit. The wrapper uses the pinned private client/daemon, so an older distro ydotool cannot override the tested command-line interface. Existing daemons are reused only through the configured socket. Its AGPL licence, complete source archive and provenance are included under `/usr/share/doc/type-as-you-speak/ydotool/`. No service is enabled and no input-device permissions are granted by installing the package.

`scripts/prepare-wheelhouse.sh` exports hashed GUI/runtime requirements from `uv.lock`, downloads only compatible wheels and adds the locally built application wheel. `build-deb.sh` installs offline and audits the installed third-party versions before packaging. The JSON advisory report is included under `/usr/share/doc/type-as-you-speak/`. Model weights are downloaded separately on first use and are not part of the dependency audit. The deb is compressed with zstd level 3 (`dpkg-deb -Zzstd -z3`) — the same codec, level and speed-for-size trade as the RPM payload below. Every target dpkg reads zstd (1.21.18+). Pinning type and level avoids the per-distro `dpkg-deb` defaults, which are expensive on a release-sized tree: current Ubuntu dpkg defaults to zstd level 19 (the man page documents 19 for zstd, 9 for gzip, 6 for xz), measured at ~19s locally and ~65–85s in CI, versus seconds at level 3 — the level-3 deb is ~26% larger (147MB → 186MB on a 0.8.0-sized tree).

## Native audio dependencies

DEBs and RPMs use the existing system `ffmpeg` or Fedora `ffmpeg-free` package. Their offline wheelhouse, including the copy in the source RPM, excludes PyAV and its codec libraries. Live dictation passes NumPy samples directly to faster-whisper. The separate file helper accepts streamable local audio such as WAV. Formats requiring seeking may fail.

Upstream faster-whisper 1.2.1 imports PyAV even for array input. After pip verifies the locked hashes, `scripts/native-whisper.py` checks the reviewed wheel digest and replaces the decoder with `type_as_you_speak.file_audio.decode_audio`. It updates dependency metadata, retains the upstream licence, array helper and Silero asset, then repacks with build tag `1tays` and pins the new hash for offline installation. Never publish this private wheel separately.

On upgrades, first check whether upstream can run without PyAV. If the adaptation is still necessary, review the new audio module, dependencies, licence and assets before updating the script’s version, hash and timestamp. Run the installed audio and notice checks on every native target. Python installs and the experimental Flatpak build still use upstream wheels.

## Fedora

```sh
make package-rpm
```

The upstream RPM bundles native Python wheels under `/opt/type-as-you-speak/pydeps`. Its source RPM includes the exact offline wheelhouse; `rpmbuild` performs no dependency downloads. It requires the target distro's `python(abi)` and includes third-party distribution metadata/licences. The release gate audits the installed RPM bundle. RPM does not treat the private wheel libraries or optional Qt plugins as public system capabilities: their dependency scanning is scoped out for this private directory, with OS dependencies declared explicitly and checked by installing into a clean Fedora image.

The upstream container uses zstd level 3 for the binary RPM instead of Fedora's CPU-intensive level 19 default. This trades some package-size efficiency for much faster builds; the source RPM keeps the distribution default. The container reports the produced payload format and file size. Offline installation, installed imports/Qt, CPU recognition and the dependency audit remain required.

This is an upstream distribution RPM, not a claim of compliance for inclusion in Fedora's repositories. Fedora acceptance requires separately packaging the inference dependencies, removing the bundled wheels and satisfying its [Python packaging policy](https://docs.fedoraproject.org/en-US/packaging-guidelines/Python/). Copr publication also requires an owner/project and a reviewed source RPM.

### Copr source qualification

Run `bash scripts/check-copr.sh` with uv and Docker BuildKit on x86-64. The read-only Copr workflow runs the same check on recipe and source metadata changes or on demand; the release publisher runs it too as a ship-time gate on tagged releases, so a red qualification blocks publication (#536). It builds one SRPM from the checkout's sdist, then rebuilds it offline in Fedora 44 and 45 containers. These approximate `fedora-44-x86_64` and `fedora-45-x86_64`. Check that the target chroots are available before a real Copr build. The release matrix stays on Fedora 45.

The candidate uses Fedora setuptools 80+ and the full PySide6 package (6.11+ on 44, 6.12+ on 45) with tomlkit 0.13.2+. The staged settings tests exercise those overrides. Keep the generated Python dependencies visible. A missing provider in the inventory blocks installation even when the rebuild passes. Resolve the full dependency graph and test installation and offline recognition before promotion.

**Publication remains blocked.** Apply [Copr's upload rules](https://docs.copr.fedorainfracloud.org/user_documentation.html#what-i-can-build-in-copr) and [Fedora's licence list](https://docs.fedoraproject.org/en-US/legal/allowed-licenses/) to every input. Review the AGPL-3.0-only app, [CC-BY-4.0 test audio and attribution](../tests/fixtures/audio/README.md), assets and [third-party notices](third-party-notices/README.md) in the sdist. The recipe excludes the release wheelhouse, GPU libraries and model weights. Review any additional dependency SRPMs independently, including native libraries, codec choices, embedded models, modification rights and corresponding sources. Track the audit in #10, account and project ownership in #15 and qualification in #326.

## Arch

The PKGBUILD uses `python -m build` and `python -m installer`; Python runtime dependencies are supplied by Arch or AUR. Do not assume every inference dependency is available in the official repositories. Install/review those dependencies before building. The hand-enumerated `depends` list is guarded: `scripts/check-release.py` fails when a runtime dependency declared in `pyproject.toml` has no matching entry or recorded exemption (#484). The current supported interpreter range is 3.11–3.14; an Arch Python transition outside that range needs compatibility work first.

CI builds this checkout with a temporary local source archive and calculated checksum, so it cannot accidentally validate an old release. The checked-in `.in` template is not a published package recipe; CI supplies the archive and checksum before invoking makepkg. The non-root package-build check does not certify microphone, GPU or GUI runtime operation.

## Flatpak

The checked-in manifest is a local-build prototype. Third-party sources pin git commits; the app source uses the current checkout, excluding documentation, local state and credentials. Store submission requires a separately reviewed immutable app source and checksum. The prototype uses app-private configuration/cache and exposes only the host ydotool socket instead of all input devices. A host ydotool daemon is still required; users must not weaken socket permissions to share it across users.

Generate dependencies on Linux x86-64 with Python 3.13 (the Freedesktop 25.08 runtime's Python):

```sh
uv sync --locked --python 3.13 --extra gui
bash scripts/prepare-wheelhouse.sh --flatpak dist/flatpak-wheelhouse
uv run --locked python scripts/prepare-flatpak.py dist/flatpak-wheelhouse
flatpak-builder --user --force-clean _build/flatpak dist/flatpak/io.github.iller7.TypeAsYouSpeak.json
```

The generator verifies downloaded dependency hashes against PyPI and produces explicit source URLs/hashes. It packages the current local application wheel; build commands use `--no-index --no-deps` and cannot fetch missing dependencies. The ungenerated template is not a standalone build input.

The `--share=network` grant is deliberate (#584): the first-run flow downloads model weights inside the sandbox — the manifest's `HF_HUB_DISABLE_TELEMETRY=1` confirms in-sandbox HF hub usage — so without the grant a Flatpak user's first run could not fetch models at all. The network is for model acquisition; strict offline mode stays enforced by the process guard, not by the sandbox: a strict-offline session is denied network-dependent dictation features regardless of the grant.

Before shipping: supply and verify `ffmpeg`/`pactl` runtime tools, validate the generated manifest and AppStream identity with Flathub tooling, test the host socket integration on KDE/GNOME, and assess a RemoteDesktop-portal input backend. Native CLI access to `/dev/uinput` does not establish that a sandbox can use it. Flatpak is deliberately excluded from tagged publishing until these checks pass; removing that gate requires desktop evidence.

## Release evidence

Container checks cannot exercise a real microphone, compositor permissions, focus, global shortcuts or GPU inference. Complete the desktop checklist in CONTRIBUTING.md before describing a release as desktop-tested. The source archive carries packaging scripts, icons, metadata, configuration, tests and the lockfile so downstream packagers can reproduce the build inputs.

## CI artifacts

Pull requests still build, install and audit the native packages, but do not upload large binaries. To obtain test packages, run the CI workflow manually on the desired branch; those package artifacts expire after one day. Tag-triggered release builds also upload packages for the publish job, which attaches them to the GitHub release. This limits temporary storage on GitHub Free. Existing artifacts are not deleted by this policy change.

`packaging/aur/PKGBUILD.in` is an AGPL-3.0-only template, not an installable AUR release. Arch CI renders it using an archive of the current checkout and computes that archive's SHA-256 before running makepkg. It does not download an obsolete release or publish an AUR package. Downstream publication requires a new version and a verified source archive/checksum.

### Fedora 45 native ONNX provider

The default container is Fedora 45. `make package-rpm` writes to `dist/packages/fedora/`; RPM filenames distinguish their Fedora release. The expected-distro check in CI prevents a future base-image upgrade from being tested under an old lane name.

For Python 3.15, the build creates a system-site-enabled build environment and deliberately omits the ONNX wheel from the private wheelhouse. The spec declares `python3-onnxruntime >= 1.26` as a build/runtime dependency on Fedora 45+, and records the provider's build NEVRA under `/usr/share/doc/type-as-you-speak/native-onnx-build.txt`. Other dependencies stay in the locked offline wheelhouse. Standard bundles still select ONNX Runtime 1.32; the lower declared floor reflects the native API version now tested.

The build validates runtime-visible dependencies with `python -m pip check`; uv's own package check intentionally does not include inherited system packages. Audit the installed bundle plus the native ONNX Python dependency closure with `scripts/audit.py --system-package onnxruntime`; missing providers and native/bundled shadowing fail closed. The Python advisory scan remains separate from Fedora's OS-library update/advisory process.

The `recognition` stage inherits the clean RPM install and adds pytest and strace. It prepares the pinned public model, then runs recognition once under the network tracer with `--network=none`. The installed guard and engine must load from `/opt/type-as-you-speak/pydeps`. Only a success marker crosses into the export stage. The audit and native ONNX version comparison can run alongside recognition. RPM and SRPM export requires all checks, including the requested upgrade check. This upstream bundle does not establish Fedora repository acceptance.

### Strict offline runtime dependency

The default strict-offline process guard requires `libseccomp2` in DEB builds/runtime and `libseccomp` in Fedora builds/runtime. It fails closed if unavailable. The Arch template declares `libseccomp`; downstream runtime validation remains required. Experimental Flatpak must also verify the library and filter availability inside its sandbox before publication; its GUI model-download capability does not establish strict engine protection.

## Dependency SBOMs

See the [supplemental notices](third-party-notices/README.md) for installed paths, bundled components and the offline checks required when changing a dependency.

Minimal Debian/Ubuntu verification images explicitly retain this package's documentation tree during installation so the shipped notices can be checked. Other documentation filters remain active; this policy belongs to the disposable verification image.

Each native build uses the existing exact-version advisory audit to emit a CycloneDX JSON dependency SBOM, without an extra resolver or duplicate audit. DEBs contain `/usr/share/doc/type-as-you-speak/dependency-sbom.cdx.json`; both DEB and RPM container outputs also include a distro-named `*-dependencies.cdx.json` sidecar. Fedora 45's report includes the declared native ONNX Python provider and its Python dependency closure. Vulnerabilities, missing distributions and scanner failures still fail the build.

Tag/manual package artifacts retain these small reports alongside binaries with the existing one-day retention. Binary artifact uploads disable redundant ZIP compression. Future releases checksum and attest SBOM sidecars together with the other assets; existing immutable releases are unchanged.

These reports inventory the audited third-party Python distributions. They do not establish a complete native-library/OS/model inventory, dependency compatibility, source availability or licence compliance. Continue the component/source/notices review in [#10](https://github.com/iller7/type-as-you-speak/issues/10) and broader security work in [#11](https://github.com/iller7/type-as-you-speak/issues/11). To generate one for an installed dependency directory manually:

```sh
uv run --locked python scripts/audit.py PATH_TO_SITE_PACKAGES --format cyclonedx-json --output dependencies.cdx.json
```

The audit queries public advisory metadata during the build; it is separate from offline dictation and does not access speech or model audio. The application itself does not acquire an SBOM/network dependency.

## Retrying draft publication

A failed asset upload can leave a partial draft. Re-running the release publish job can resume it: the helper requires an existing stable tag and a draft, rejects remote assets outside the supplied local inventory, then replaces matching draft assets and publishes only after upload succeeds. Empty local inventories fail before any GitHub operation. Published or unknown releases are never resumed; existing immutable release assets remain untouched. Keep the verified local artifacts from the same release build when retrying. End-to-end failure/retry publication still needs an explicitly approved future release rehearsal under [#9](https://github.com/iller7/type-as-you-speak/issues/9).

The publisher receives the release tag, asset directory and verified source commit. It checks the current checkout and remote tag before touching a fresh or existing draft. Lightweight and annotated tags are supported. A manual `publish` run must execute on that tag, not on master with a different tag input; otherwise GitHub provenance would describe the wrong workflow source. The normal release-please tag-triggered path is unchanged.

The installed-package smoke stage also validates the generated per-user tray autostart command using `scripts/check-autostart.py`. Native entries use the package launcher so the private Python dependency path survives login; source-install entries prefer the stable installation launcher so upgrades and optional CUDA environment setup remain effective. The smoke substitutes `--version` for opening the tray and checks the `Hidden=true` opt-out in isolated configuration. It does not establish real desktop login behaviour.
