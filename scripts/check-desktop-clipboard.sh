#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Use only disposable servers. Never send keystrokes or touch a login clipboard.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
compositor=
cleanup() {
  if [[ -n "$compositor" ]]; then
    kill "$compositor" 2>/dev/null || true
    wait "$compositor" 2>/dev/null || true
  fi
  rm -rf "$work"
}
trap cleanup EXIT
unset DISPLAY WAYLAND_DISPLAY WAYLAND_SOCKET SWAYSOCK DBUS_SESSION_BUS_ADDRESS
export HOME="$work" XDG_RUNTIME_DIR="$work" XDG_CONFIG_HOME="$work/config"
export XDG_STATE_HOME="$work/state" PYTHONPATH="$PWD/src" PYTHONNOUSERSITE=1
unset DICTATE_DRY_RUN

check_clipboard() {
  local backend=$1
  shift
  "$@" python3 - "$backend" <<'PY'
import errno
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile

from type_as_you_speak import _cliprestore, offline, typing

offline.enforce()
try:
    with socket.socket(socket.AF_INET):
        raise SystemExit("Strict mode allowed an Internet socket")
except PermissionError as error:
    if error.errno != errno.EPERM:
        raise

if sys.argv[1] == "X11":
    writer, reader_name = "xclip", "xclip"
    reader = ["xclip", "-selection", "clipboard", "-o"]
else:
    writer, reader_name = "wl-copy", "wl-paste"
    reader = ["wl-paste", "--no-newline"]

# Only expose the clipboard client and its required helper. An installed
# ydotool must never be able to type into a real window during this test.
reader[0] = shutil.which(reader[0]) or sys.exit("Missing clipboard reader")
with tempfile.TemporaryDirectory() as tools:
    Path(tools, writer).symlink_to(shutil.which(writer) or sys.exit("Missing clipboard writer"))
    if reader_name != writer:
        # The snapshot read and the restore helper call the reader too (#429).
        Path(tools, reader_name).symlink_to(reader[0])
    if writer == "wl-copy":
        # wl-clipboard 2.2 uses cat to read piped input.
        Path(tools, "cat").symlink_to(shutil.which("cat") or sys.exit("Missing cat"))
    os.environ["PATH"] = tools
    previous = " previous clipboard — synthetic probe"
    expected = " café — synthetic probe"
    # Seed a known previous clipboard: the fallback must snapshot it before
    # overwriting it (#429).
    subprocess.run(typing._clipboard_args(), input=previous.encode(), timeout=5,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    if not typing.make_type()(expected):
        raise SystemExit("Clipboard fallback failed")
    if typing._clip_saved != previous.encode():
        raise SystemExit("Clipboard snapshot mismatch")
    result = subprocess.run(reader, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=True)
    if result.stdout != expected.encode():
        raise SystemExit("Clipboard round trip mismatch")
    # The detached helper (#429): the clipboard still holds the dictation
    # text, so the guard matches and the previous clipboard goes back.
    if not _cliprestore.restore(previous.encode(), expected.encode()):
        raise SystemExit("Clipboard restore did not fire")
    result = subprocess.run(reader, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=True)
    if result.stdout != previous.encode():
        raise SystemExit("Clipboard restore mismatch")
    # Guard mismatch: the dictation text is no longer on the clipboard, so
    # nothing may overwrite what is there now.
    if _cliprestore.restore(b"older snapshot", expected.encode()):
        raise SystemExit("Clipboard restore fired despite a changed clipboard")
    result = subprocess.run(reader, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=True)
    if result.stdout != previous.encode():
        raise SystemExit("Clipboard restore overwrote a changed clipboard")
    print(f"{sys.argv[1]} clipboard round trip and restore passed under strict offline mode")
PY
}

check_clipboard X11 xvfb-run -a -s "-nolisten tcp"

# Sway provides the data-control protocol needed by a headless wl-clipboard client.
printf 'xwayland disable\n' > "$work/sway.conf"
WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 \
  sway -c "$work/sway.conf" > "$work/sway.log" 2>&1 &
compositor=$!
for _ in {1..100}; do
  kill -0 "$compositor" || { echo "Headless Sway exited early" >&2; exit 1; }
  for display in "$work"/wayland-*; do
    if [[ -S "$display" ]]; then
      export WAYLAND_DISPLAY="${display##*/}"
      break 2
    fi
  done
  sleep 0.1
done
: "${WAYLAND_DISPLAY:?Headless Wayland socket unavailable}"
check_clipboard Wayland
