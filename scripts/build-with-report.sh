#!/usr/bin/env bash
# Usage: bash scripts/build-with-report.sh OS ENTRY DOCKERFILE [buildx options...]
set -euo pipefail
os=$1
entry=$2
dockerfile=$3
shift 3

start=$SECONDS
rc=0
if docker buildx build --progress=plain -f "$dockerfile" "$@" . 2>&1 | tee build.log; then
  status=completed
else
  # Prefer Buildx's exit code if both the build and log capture failed.
  rc=$(( PIPESTATUS[0] != 0 ? PIPESTATUS[0] : PIPESTATUS[1] ))
  status=failed
fi

report_rc=0
python3 scripts/docker-build-report.py --log build.log --os "$os" \
  --entry "$entry" --dockerfile "$dockerfile" --status "$status" \
  --duration "$((SECONDS - start))" || report_rc=$?
if [[ "$entry" == toolchain && "$report_rc" == 0 ]]; then
  python3 scripts/package-summary.py --toolchain-report build-report.json || report_rc=$?
fi
exit "$((rc != 0 ? rc : report_rc))"
