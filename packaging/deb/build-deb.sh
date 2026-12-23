#!/usr/bin/env bash
# Build on the target distribution: bundled native extensions require its Python ABI.
set -euo pipefail
cd "$(dirname "$0")/../.."
PY="${PYTHON:-python3}"
VER="$("$PY" -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
PYVER="$("$PY" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
ARCH="$(dpkg --print-architecture)"
# shellcheck source=/dev/null
. /etc/os-release
DISTRO="${ID}${VERSION_ID}"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
PYDEPS="opt/type-as-you-speak/pydeps"
WHEELHOUSE="${1:-dist/wheelhouse}"
if [ ! -d "$WHEELHOUSE" ]; then
  bash scripts/prepare-wheelhouse.sh "$WHEELHOUSE"
fi
mkdir -p "$STAGE/$PYDEPS" "$STAGE/usr/bin" "$STAGE/usr/share/doc/type-as-you-speak"
"$PY" -m pip install --no-compile --no-index --no-deps --require-hashes \
  --target "$STAGE/$PYDEPS" --find-links "$WHEELHOUSE" -r "$WHEELHOUSE/requirements.txt"
shopt -s nullglob
wheels=("$WHEELHOUSE"/type_as_you_speak-*.whl)
[ "${#wheels[@]}" -eq 1 ] || { echo 'Expected exactly one application wheel' >&2; exit 1; }
"$PY" -m pip install --no-compile --no-index --no-deps --target "$STAGE/$PYDEPS" "${wheels[0]}"
rm -rf "${STAGE:?}/${PYDEPS:?}/bin"
"$PY" scripts/audit.py "$STAGE/$PYDEPS" --format cyclonedx-json \
  --output "$STAGE/usr/share/doc/type-as-you-speak/dependency-sbom.cdx.json"
# The import smoke must not leave bytecode in the staged tree: shipped .pyc
# are stale from install and make post-install file checks order-dependent.
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$STAGE/$PYDEPS" "$PY" -c 'import numpy, onnxruntime, faster_whisper; from PySide6 import QtWidgets; from type_as_you_speak.cli import main; main(["--version"])'
bash packaging/build-ydotool.sh "$STAGE"
cat > "$STAGE/usr/bin/tays" <<EOF
#!/usr/bin/python${PYVER}
import os
import sys
os.environ["PATH"] = "/opt/type-as-you-speak/bin:" + os.environ.get("PATH", "/usr/bin:/bin")
sys.path.insert(0, "/opt/type-as-you-speak/pydeps")
from type_as_you_speak.cli import main
sys.exit(main())
EOF
chmod 755 "$STAGE/usr/bin/tays"
install -Dm644 data/type-as-you-speak.desktop "$STAGE/usr/share/applications/type-as-you-speak.desktop"
# The tray icon (issue #207): the standard system-wide autostart default. A
# per-user entry (settings window / `tays setup` / install.sh) shadows this —
# Hidden=true disables it.
install -Dm644 data/type-as-you-speak-tray.desktop "$STAGE/etc/xdg/autostart/type-as-you-speak-tray.desktop"
install -Dm644 data/type-as-you-speak.metainfo.xml "$STAGE/usr/share/metainfo/type-as-you-speak.metainfo.xml"
install -Dm644 man/tays.1 "$STAGE/usr/share/man/man1/tays.1"
# Opt-in shell completions (issue #531): the standard system locations -
# bash-completion reads the exact command name, and Debian's zsh reads
# vendor-completions by default (see zsh-common's README.Debian).
install -Dm644 completions/tays.bash "$STAGE/usr/share/bash-completion/completions/tays"
install -Dm644 completions/_tays "$STAGE/usr/share/zsh/vendor-completions/_tays"
for size in 512 256 128 64 32; do
  install -Dm644 "data/icons/type-as-you-speak-$size.png" "$STAGE/usr/share/icons/hicolor/${size}x${size}/apps/type-as-you-speak.png"
done
install -m644 README.md LICENSE NOTICE COMMERCIAL.md "$STAGE/usr/share/doc/type-as-you-speak/"
cp -R packaging/third-party-notices "$STAGE/usr/share/doc/type-as-you-speak/third-party"
"$PY" scripts/check-third-party-notices.py --installed "$STAGE/$PYDEPS" \
  --notices "$STAGE/usr/share/doc/type-as-you-speak/third-party"
mkdir -p "$STAGE/DEBIAN" dist
# Belt and braces: never ship build-time bytecode, whatever created it.
find "$STAGE" -name __pycache__ -type d -prune -exec rm -rf {} +
INSTALLED_SIZE="$(du -sk "$STAGE" | cut -f1)"
{
  printf 'Version: %s\nArchitecture: %s\nInstalled-Size: %s\n' "$VER" "$ARCH" "$INSTALLED_SIZE"
  sed "s/@PYTHON@/python${PYVER}/g" packaging/deb/control
} > "$STAGE/DEBIAN/control"
OUT="dist/type-as-you-speak_${VER}_${DISTRO}_${ARCH}.deb"
# zstd level 3 like the RPM side (see packaging/README.md): every target dpkg
# reads it (>= 1.21.18), and pinning type and level avoids the expensive
# dpkg-deb defaults (level 19 zstd on current Ubuntu, gzip elsewhere) —
# measured ~19s locally and ~65-85s in CI on a release-sized tree versus
# seconds at level 3, for ~26% more payload size.
dpkg-deb -Zzstd -z3 --build --root-owner-group "$STAGE" "$OUT"
cp "$STAGE/usr/share/doc/type-as-you-speak/dependency-sbom.cdx.json" "dist/${DISTRO}-dependencies.cdx.json"
echo "Built $OUT (requires Python $PYVER on $DISTRO)"
