#!/usr/bin/env bash
# Bind release artifacts and provenance to the workflow's exact tag commit.
set -euo pipefail
cd "$(dirname "$0")/.."
tag="${1:?stable release tag required}"
sha="${2:?verified source commit required}"
ref="${3:-refs/tags/$tag}"
[[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo 'Expected a stable vX.Y.Z tag' >&2; exit 1; }
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo 'Expected a full source commit SHA' >&2; exit 1; }
[ "$ref" = "refs/tags/$tag" ] || { echo 'Run publish on the selected tag, not a branch or another tag' >&2; exit 1; }
[ "$(git rev-parse HEAD)" = "$sha" ] || { echo 'Checkout does not match the release commit' >&2; exit 1; }
refs="$(git ls-remote --exit-code origin "refs/tags/$tag" "refs/tags/$tag^{}")"
resolved="$(printf '%s\n' "$refs" | awk -v ref="refs/tags/$tag" '
  $2 == ref { direct = $1 }
  $2 == ref "^{}" { peeled = $1 }
  END { print peeled ? peeled : direct }
')"
[ "$resolved" = "$sha" ] || { echo 'Remote release tag does not match the verified commit' >&2; exit 1; }
printf '%s\n' "$resolved"
