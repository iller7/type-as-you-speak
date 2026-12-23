---
lang: en
title: Releases
parent: Developing
nav_order: 6
---

# Release flow

The maintainer decides when to release by merging the generated release PR. CI qualifies the selected source and publishes immutable GitHub Release assets. A feature PR merge alone does not publish an application release.

{% include page-outline.md %}

## Release at a glance

**Two human merge decisions separate a feature from an immutable release**

```mermaid
flowchart LR
    subgraph MERGE["Merge to master"]
        direction TB
        F1["Feature PR<br/>required checks<br/>→ authorised merge"]
        F2["Release PR<br/>versions + notes;<br/>human decision"]
        F1 --> F2
    end
    subgraph DRAFT["Tag and draft"]
        direction TB
        F3["Release-PR merge<br/>→ tag and draft<br/>created"]
        F4["Qualify exact<br/>source: checks,<br/>packages, assets"]
        F3 --> F4
    end
    subgraph PUBLISH["Publish and verify"]
        direction TB
        F5["Seal release:<br/>checksums, signed<br/>assets, published"]
        F6["Verify public<br/>bytes; Pages<br/>rebuilds master"]
        F5 --> F6
    end
    MERGE --> DRAFT --> PUBLISH
    class F2 decision
```

A failed public verification leaves the release published. Retry failed verification for transient errors; ship a new patch for a confirmed bad artifact.

## From feature PR to release candidate

Use Conventional Commit PR titles. The repository uses squash merges, so the stored squash title/body becomes release-please's input. Review the actual merge message, preserve natural paragraph wrapping and retain co-author trailers.

[#74](https://github.com/iller7/type-as-you-speak/issues/74) records the linear-history decision; its historical auto-merge wording has since been superseded. Auto-merge is disabled: a human authorises each merge, with no self-approval or protection bypass.

On master pushes, `release-please.yml` updates one release PR as releasable work accumulates. Its Python release strategy derives the version and changelog from Conventional Commits. [`release-please-config.json`](https://github.com/iller7/type-as-you-speak/blob/master/release-please-config.json) also updates the Fedora spec, AUR template, AppStream metadata, applet metadata, GNOME extension metadata and editable-project version in `uv.lock`; the Python strategy updates project/package version files. Do not manually invent release notes, version numbers or tags as part of a normal feature change.

The latest AppStream entry links to the generated notes for its exact GitHub release tag. Keep the version and date marker on the release and the version marker on its details URL. `scripts/check-release.py` rejects a stale link or a static description on the moving entry. Historical descriptions stay with their original versions.

Keep the release PR open while working through the issue backlog. Wait for the maintainer to request a batch release. Merging it is the release decision; release-please then creates a draft and forces creation of its stable tag so the tag event can trigger publishing. The `Signed-off-by` line configured for automated release commits is DCO attribution, not a cryptographic commit signature.

## Qualification, publication and public verification

[`publish.yml`](https://github.com/iller7/type-as-you-speak/blob/master/.github/workflows/publish.yml) serialises runs for each tag and does not cancel an in-progress publication:

| Stage | Required result |
| --- | --- |
| `source` | `verify-release-tag.sh` matches the remote stable tag, checked-out commit, workflow SHA and tag ref; `check-release.py` matches package versions to the tag and cross-checks the AUR `depends` list against the declared runtime dependencies |
| `checks` and `packages` | Full shared Python/security/recognition checks and native build/install/audit/lifecycle qualification for that source |
| `copr` | Rebuild the candidate sdist as an SRPM under both Fedora profiles — the same qualification the path-filtered PR-time Copr job runs; a red qualification blocks `build` |
| `build` | Assemble Python distributions and native artifacts; validate versions, architectures, complete asset inventory and the installed wheel |
| `publish` | Produce and check `SHA256SUMS`, attest the assets, upload the complete inventory to a draft, compare remote sizes/digests and seal only after success |
| `verify` | Download the public immutable release, verify its signature, checksums, asset membership and workflow/source provenance, then smoke-test the installed wheel |

The Copr SRPM qualification is a ship-time hard gate: `build` needs the `copr` job, so a red qualification blocks `publish`. GitHub required checks are unconditional, so the PR-time `copr.yml` rebuild stays path-filtered and non-required — broadening its trigger would add the container rebuild to every PR; the ship-time gate is what keeps a broken Copr profile from shipping. Both publish triggers (tag push and dispatch on a tag) run it, in parallel with `checks`/`packages`, so the release critical path grows as little as possible. A PR cannot fully prove a tag-only gate; the full proof is the next real release run. Releases are human-only, so no throwaway tag is created to exercise it.

Native lanes select a verified stable predecessor strictly older than the candidate for upgrade checks. See [Testing and platforms](testing.md#native-package-environment-matrix) and the [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md#native-upgrade-qualification). Qualification does not certify actual desktop/GPU operation; complete the manual checks for affected environments before claiming that coverage.

The publisher runs in the tag-restricted `release` environment. Only its publication job requests contents/attestation/OIDC writes. Public verification uses read permissions. `pages.yml` reacts to successful publish completion because publishing with `GITHUB_TOKEN` does not trigger a normal downstream release event. Pages rebuilds fresh master; it does not reuse release or PR code/artifacts for deployment.

[#134](https://github.com/iller7/type-as-you-speak/issues/134) records the hardened flow and the successful v0.6.1 publication/public-verification milestone. Earlier issue text and earlier releases predate some of these checks. See [Distribution](distribution.md) for asset types and the separate package-manager channels.

## Release automation credentials

`release-please` uses the repository-scoped GitHub App when `RELEASE_PLEASE_APP_CLIENT_ID` is configured. Its temporary installation token requests Contents and Pull requests write only for this repository, and the action revokes it after use. This allows generated PR and tag events to trigger downstream workflows.

The workflow retains a legacy `RELEASE_PLEASE_TOKEN` fallback only when the App is unconfigured; a configured App that fails authentication stops the job. The owner removed the old PAT during the verified migration in #134.

For a new installation, the owner registers a private GitHub App, installs it only on `iller7/type-as-you-speak`, grants repository Contents and Pull requests read/write, and disables webhooks. No OAuth flow, user permissions or subscriptions are needed. Configure `release-automation` for master only, without reviewers or a wait timer, and `release` for `v*` tags. These environment policies do not add another human release approval.

Upload the App's private key directly from its downloaded file to the environment secret, then set the public Client ID. Do not put private keys or tokens in chat, source or issue text:

```sh
gh secret set RELEASE_PLEASE_APP_PRIVATE_KEY --repo iller7/type-as-you-speak --env release-automation < /absolute/path/to/downloaded-app-key.pem
gh variable set RELEASE_PLEASE_APP_CLIENT_ID --repo iller7/type-as-you-speak --body 'THE_APP_CLIENT_ID'
```

For key rotation, generate a replacement private key on the existing App and update only the environment secret. Verify token creation, release-please and cleanup before retiring the old key. The App installation and Client ID stay the same; changing them is an App replacement, not key rotation. Confirm the next authorised release's downstream checks/tag/publication. Ordinary contributors do not need release credentials to run tests or build documentation.

## Recover a failed run

Check the failed stage before retrying:

```sh
gh run view RUN_ID --repo iller7/type-as-you-speak --log-failed
```

- **Before publication:** a partial draft can be resumed with verified artifacts from the same release source. `publish-release.sh` rejects published/unknown releases, mismatched source and unexpected remote assets. It replaces matching draft assets, checks the complete remote inventory, then publishes. Do not change an immutable release to rehearse this path.
- **After publication:** a verification/download failure leaves the immutable release published. For a transient service error, use `gh run rerun RUN_ID --failed --repo iller7/type-as-you-speak` to retry failed jobs only. Re-running the whole publisher against a published release is not a repair. A confirmed bad artifact needs a new patch release.
- **Tag exists but publication never started:** after approval, dispatch `publish.yml` on that same tag, with the same `tag` input: `gh workflow run publish.yml --ref vX.Y.Z -f tag=vX.Y.Z --repo iller7/type-as-you-speak`. Dispatching on master or another tag fails before builds because provenance would otherwise identify the wrong source.
- **Release PR needs refreshing:** dispatch `release-please.yml` on master. An exceptional version override uses a temporary `release-as` entry in the release-please configuration; remove it after use because it keeps pinning subsequent releases. The workflow has no supported version-override dispatch input.

For a read-only public verification from the matching release checkout:

```sh
python3 scripts/verify-published-release.py vX.Y.Z FULL_SOURCE_SHA --repo iller7/type-as-you-speak
```

This needs a current authenticated GitHub CLI and network access, downloads assets temporarily, checks the expected `publish.yml` identity/source, runs wheel help/version without dependency downloads and cleans up. It does not use a microphone or certify desktop behaviour. Never replace published release bytes or move a published tag to fix an error.
