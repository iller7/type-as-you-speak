#!/usr/bin/env bash
# Build the candidate once and rebuild the same SRPM under both Fedora profiles.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
recipe=packaging/containers/copr.Dockerfile
version=$(uv version --short)
uv build --sdist --out-dir "$work/source"
tar -tzf "$work/source/type_as_you_speak-$version.tar.gz" > "$work/contents"
if grep -E '/wheelhouse/|\.(whl|onnx|so|safetensors)(\.|$)' "$work/contents"; then
  echo "Unexpected bundled runtime in the source archive" >&2
  exit 1
fi
sed "s/@VERSION@/$version/" packaging/fedora/copr.spec > "$work/source/type-as-you-speak.spec"
docker build --progress=plain --platform linux/amd64 -f "$recipe" --target srpm \
  --output "type=local,dest=$work/rebuild" "$work/source"
for release in 44 45; do
  echo "Rebuilding for fedora-$release-x86_64"
  docker build --progress=plain --platform linux/amd64 -f "$recipe" --target verify \
    --build-arg "FEDORA=$release" "$work/rebuild"
done
