#!/usr/bin/env bash
# Install Ubuntu runner dependencies without refreshing third-party feeds on the image.
set -euo pipefail

sources=/etc/apt/sources.list.d/ubuntu.sources
if [[ ! -s "$sources" ]]; then
  echo "Missing Ubuntu runner sources: $sources" >&2
  exit 1
fi

apt=(
  sudo apt-get
  -o "Dir::Etc::sourcelist=$sources"
  -o Dir::Etc::sourceparts=-
  -o Acquire::Retries=3
)

"${apt[@]}" -o APT::Update::Error-Mode=any update --no-list-cleanup
if [[ "$1" == --probe ]]; then
  # Desktop probes still report what works when an optional package is unavailable.
  shift
  "${apt[@]}" install -y -qq "$@" || echo "Some desktop probe packages are unavailable."
else
  "${apt[@]}" install -y --no-install-recommends "$@"
fi
