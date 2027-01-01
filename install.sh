#!/usr/bin/env bash
# type-as-you-speak — installer
# -----------------------------
# Sets up everything you need to run `tays` on this machine:
#   1. checks the OS prerequisites (and offers to install what's missing, with consent)
#   2. creates a venv and installs the Python package (faster-whisper, …)
#   3. puts `tays` on your PATH (~/.local/bin/tays)
#   4. makes sure the ydotool daemon (a systemd *user* service) is running
#   5. writes a sample config
#   6. writes the desktop entries: the tray icon's autostart entry and the
#      app-menu entry (opens the Monitor window) plus the icon it resolves
#   7. installs the panel add-on for the detected desktop (the KDE Plasma
#      applet, or the GNOME Shell extension); --applet / --gnome-extension
#      force a specific one instead of auto-detecting
#
# Re-run after fetching code to install a validated, non-editable source snapshot.
# sudo is used only where you approved it, never silently: the distro package
# manager for missing OS packages (the y/N prompt, or --install-deps for
# unattended runs), and — inside the delegated input fixer (issue #548) — the
# narrowly scoped /dev/uinput udev rule and its reload/trigger. The fixer
# prints every command before asking; everything else stays user-level.
#
# Usage:
#   ./install.sh              # everything
#   ./install.sh --no-daemon  # skip enabling the ydotool daemon (I'll do it myself)
#   ./install.sh --applet     # force the KDE Plasma panel applet (+ its icon)
#   ./install.sh --gnome-extension  # force the GNOME Shell panel extension
#   ./install.sh --install-deps  # install missing OS packages without prompting
#
# One-step install (no checkout needed — installs the latest release):
#   curl -fsSL https://github.com/iller7/type-as-you-speak/releases/latest/download/install.sh | bash
set -euo pipefail

if [ "$(uname -s)" != Linux ]; then
  echo "This installer requires Linux. macOS and Windows desktop support is not planned before v1." >&2
  exit 1
fi

# Only a script opened by filename has a checkout. Never run a helper from
# the caller's working directory when the installer arrives over stdin.
SCRIPT_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ]; then
  SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
fi
INSTALL_ROOT="${TAYS_HOME:-$HOME/.local/share/type-as-you-speak}"
VENV="$INSTALL_ROOT/venv"
BIN_DIR="$HOME/.local/bin"
BIN_LINK="$BIN_DIR/tays"
ENABLE_DAEMON=1
ENABLE_APPLET=0
ENABLE_GNOME_EXT=0
PROFILE=auto
ROLLBACK=0
PRUNE=0
APPLY=0
INSTALL_DEPS=0
for argument in "$@"; do
  case "$argument" in
    --no-daemon) ENABLE_DAEMON=0 ;;
    --applet) ENABLE_APPLET=1 ;;
    --gnome-extension) ENABLE_GNOME_EXT=1 ;;
    --install-deps) INSTALL_DEPS=1 ;;
    --cpu|--cuda)
      if [ "$PROFILE" != auto ]; then
        echo "Choose only one of --cpu or --cuda" >&2
        exit 2
      fi
      PROFILE="${argument#--}"
      ;;
    --rollback)
      if [ "$#" -ne 1 ]; then
        echo "Use --rollback alone" >&2
        exit 2
      fi
      ROLLBACK=1 ;;
    --prune) PRUNE=1 ;;
    --apply) APPLY=1 ;;
    --help)
      echo "Usage: ./install.sh [--cpu|--cuda] [--no-daemon] [--applet] [--gnome-extension] [--install-deps]"
      echo "       ./install.sh --rollback"
      echo "       ./install.sh --prune [--apply]  # preview old environments or remove them with --apply"
      echo "Missing OS packages are offered for install (y/N prompt); --install-deps consents for unattended runs."
      echo "Requires Python 3.11–3.14 and uv 0.9 or later; rollback does not download dependencies."
      exit 0
      ;;
    *) echo "Unknown option: $argument (use --help)" >&2; exit 2 ;;
  esac
done

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m  ok\033[0m  %s\n' "$*"; }
warn() { printf '\033[1;33m  !!\033[0m  %s\n' "$*"; }
fail() { printf '\033[1;31m  x\033[0m  %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

# The XDG base directory specification ignores empty and relative values.
[[ "${XDG_CONFIG_HOME:-}" = /* ]] || XDG_CONFIG_HOME="$HOME/.config"
[[ "${XDG_DATA_HOME:-}" = /* ]] || XDG_DATA_HOME="$HOME/.local/share"
[[ "${XDG_STATE_HOME:-}" = /* ]] || XDG_STATE_HOME="$HOME/.local/state"
export XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME
# Source-first wiring state (issue #469) — the same file `tays use-checkout`
# writes; wiring.py validates XDG_STATE_HOME exactly this way, so the two
# never disagree on where the wiring lives.
WIRING_FILE="$XDG_STATE_HOME/type-as-you-speak/wiring.json"

if [ "$PRUNE" -eq 1 ]; then
  if [ "$#" -ne "$((1 + APPLY))" ]; then
    fail "Use --prune alone or with --apply"
    exit 2
  fi
  if [ -z "$SCRIPT_DIR" ] || [ ! -f "$SCRIPT_DIR/scripts/install-source.py" ]; then
    fail "Run --prune from a source checkout"
    exit 1
  fi
elif [ "$APPLY" -eq 1 ]; then
  fail "--apply requires --prune"
  exit 2
fi

# ---- 0. self-bootstrap (issue #270): no repo tree beside this script — e.g.
# `curl … | bash`, or a copy run from anywhere — installs the latest release.
# GitHub's releases/latest redirect names the newest tag without an API call;
# the installer asset and the source tarball both come from github.com, and
# every flag is forwarded to the run from the extracted tree.
if [ -z "$SCRIPT_DIR" ] || [ ! -f "$SCRIPT_DIR/scripts/install-source.py" ]; then
  REPO="iller7/type-as-you-speak"
  if ! have curl; then
    fail "curl is required to bootstrap the installer — clone the repo and run ./install.sh from the checkout instead"
    exit 1
  fi
  say "No repo tree beside this script — bootstrapping the latest release"
  tag_url="$(curl --proto "=https" -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/$REPO/releases/latest")" || {
    fail "Could not reach github.com to resolve the latest release"
    exit 1
  }
  TAG="${tag_url##*/}"
  if [[ "$tag_url" != "https://github.com/$REPO/releases/tag/$TAG" || ! "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    fail "Could not resolve the latest release tag"
    exit 1
  fi
  BOOT_DIR="$(mktemp -d)"
  trap 'rm -rf "$BOOT_DIR"' EXIT
  curl --proto "=https" -fsSL "https://github.com/$REPO/archive/refs/tags/$TAG.tar.gz" | tar -xz --strip-components=1 -C "$BOOT_DIR" || {
    fail "Could not download the $TAG source tarball"
    exit 1
  }
  if [ ! -f "$BOOT_DIR/install.sh" ] || [ ! -f "$BOOT_DIR/scripts/install-source.py" ]; then
    fail "The $TAG source archive is missing installer files"
    exit 1
  fi
  ok "fetched $TAG"
  status=0
  TAYS_BOOTSTRAP=1 bash "$BOOT_DIR/install.sh" "$@" || status=$?
  exit "$status"
fi

echo "type-as-you-speak — installer"
echo "  repo:        $SCRIPT_DIR"
echo "  install dir: $INSTALL_ROOT"
echo

# ---- 1. OS prerequisites ------------------------------------------------------
say "Checking system prerequisites"

# Python 3.11+ (needed for tomllib in the config reader)
PY="$(command -v python3.14 2>/dev/null || command -v python3.13 2>/dev/null || command -v python3.12 2>/dev/null || command -v python3.11 2>/dev/null || command -v python3 2>/dev/null || true)"
if [ -z "$PY" ]; then
  fail "python3 not found — install Python 3.11+ and re-run"
  exit 1
fi

# ---- source-first wiring (issue #469) ---------------------------------------
# Read the wiring state with the host python's stdlib only — the package is
# not importable from a bare checkout. --prune and --rollback refuse over an
# active wiring (the installer lock rejects a re-pointed venv); a plain
# install takes the wiring over explicitly, below.
WIRING_ACTIVE=0
WIRING_CHECKOUT=""
WIRING_VENV_LINK=""
WIRING_VENV_ORIGINAL=""
WIRING_PATH_LINK_CREATED=0
WIRING_PATH_LINK_TARGET=""
wiring_state="$("$PY" - "$WIRING_FILE" <<'EOF'
import json
import shlex
import sys
from pathlib import Path

state = None
try:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if isinstance(data, dict) and data.get("checkout"):
        state = data
except (OSError, ValueError):
    state = None
if state is None:
    print("WIRING_ACTIVE=0")
    sys.exit(0)


def emit(name, value):
    print(f"{name}={shlex.quote('' if value is None else str(value))}")


emit("WIRING_ACTIVE", 1)
emit("WIRING_CHECKOUT", state.get("checkout"))
emit("WIRING_VENV_LINK", state.get("venv_link"))
emit("WIRING_VENV_ORIGINAL", state.get("venv_original"))
emit("WIRING_PATH_LINK_CREATED", 1 if state.get("path_link_created") else 0)
emit("WIRING_PATH_LINK_TARGET", state.get("path_link_target"))
EOF
)" || wiring_state=""
if [ -n "$wiring_state" ]; then
  eval "$wiring_state"
fi
if [ "$WIRING_ACTIVE" -eq 1 ]; then
  if [ "$PRUNE" -eq 1 ] || [ "$ROLLBACK" -eq 1 ]; then
    fail "source-first wiring is active at $WIRING_CHECKOUT"
    echo "    revert the wiring first with: tays use-snapshot"
    echo "    (or run a plain ./install.sh to take the wiring over explicitly)"
    exit 1
  fi
fi

if [ "$PRUNE" -eq 1 ]; then
  exec "$PY" "$SCRIPT_DIR/scripts/install-source.py" --install-root "$INSTALL_ROOT" "$@"
fi
if [ "$ROLLBACK" -eq 1 ]; then
  "$PY" "$SCRIPT_DIR/scripts/install-source.py" --install-root "$INSTALL_ROOT" --rollback
  echo "Previous source environment restored. Existing configuration and models are unchanged."
  exit 0
fi
# Only take over links created by this source installation, including its legacy layout.
if [[ "$INSTALL_ROOT" != /* ]]; then
  fail "Use an absolute path for TAYS_HOME"
  exit 2
fi
# A plain install takes an active source-first wiring over — explicitly, never
# silently (issue #469): say what is being replaced, restore the snapshot's
# venv link (the installer lock rejects a re-pointed one), drop the wiring's
# own PATH link and the wiring state. The normal flow below re-links the
# snapshot launcher and rewrites the desktop entries.
if [ "$WIRING_ACTIVE" -eq 1 ]; then
  say "replacing source-first wiring at $WIRING_CHECKOUT"
  if [ -n "$WIRING_VENV_LINK" ]; then
    if [ -n "$WIRING_VENV_ORIGINAL" ]; then
      ln -sfn "$WIRING_VENV_ORIGINAL" "$WIRING_VENV_LINK"
    else
      rm -f "$WIRING_VENV_LINK"
    fi
  fi
  if [ "$WIRING_PATH_LINK_CREATED" -eq 1 ] && [ -L "$BIN_LINK" ]; then
    wired_target="$(readlink "$BIN_LINK" || true)"
    if [ "$wired_target" = "$WIRING_PATH_LINK_TARGET" ]; then
      rm -f "$BIN_LINK"
    fi
  fi
  rm -f "$WIRING_FILE"
  WIRING_ACTIVE=0
fi
if [ -e "$BIN_LINK" ] || [ -L "$BIN_LINK" ]; then
  target="$(readlink "$BIN_LINK" || true)"
  if [ "$target" != "$INSTALL_ROOT/tays" ] && [ "$target" != "$VENV/bin/tays" ]; then
    fail "$BIN_LINK already exists. Check which program owns it and move it aside before installing."
    exit 1
  fi
fi
# Fail fast on a forced add-on whose destination is already occupied by
# something that is not ours — before spending a build cycle on it. The
# same guard lives in type_as_you_speak.addons for `tays setup` and for
# auto-detected installs.
PKG_DST="$XDG_DATA_HOME/plasma/plasmoids/org.iller7.tays"
if [ "$ENABLE_APPLET" = 1 ] && [ -e "$PKG_DST" ] && [ ! -f "$PKG_DST/metadata.json" ]; then
  fail "Unexpected existing applet path at $PKG_DST. Check its contents before installing."
  exit 1
fi
EXT_DST="$XDG_DATA_HOME/gnome-shell/extensions/tays@iller7-github"
if [ "$ENABLE_GNOME_EXT" = 1 ] && [ -e "$EXT_DST" ] && [ ! -f "$EXT_DST/metadata.json" ]; then
  fail "Unexpected existing GNOME extension path at $EXT_DST. Check its contents before installing."
  exit 1
fi
PYVER="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo 0)"
PYNUM="$(echo "$PYVER" | awk -F. '{print $1*100+$2}')"
if [ "${PYNUM:-0}" -ge 311 ] && [ "${PYNUM:-0}" -lt 315 ]; then
  ok "Python $PYVER ($PY)"
else
  if [ "${PYNUM:-0}" -ge 315 ]; then
    fail "Python $PYVER is too new for a source install (needs Python 3.11–3.14)."
    fail "On Fedora 45, install the native RPM instead — see the Fedora install page."
  else
    fail "Python $PYVER is too old for a source install (needs Python 3.11–3.14)."
  fi
  exit 1
fi

# CUDA GPU present? (decides whether we pull the NVIDIA runtime libraries)
HAVE_GPU=0
if [ "$PROFILE" = cuda ]; then
  HAVE_GPU=1
  say "Explicit locked CUDA profile selected; compatible drivers and GPU verification are still required"
elif [ "$PROFILE" = cpu ]; then
  say "CPU profile selected; NVIDIA runtime downloads skipped"
elif [ "$(uname -m)" != x86_64 ]; then
  say "CPU profile selected; automatic CUDA runtime setup currently targets Linux x86-64"
elif command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
  HAVE_GPU=1
  ok "NVIDIA GPU detected ($(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1))"
elif [ -d /proc/driver/nvidia ]; then
  HAVE_GPU=1
  ok "NVIDIA GPU driver present"
else
  say "no CUDA GPU detected — transcription will run on CPU (slower, works anywhere)"
fi

# A GUI session (Wayland or X11). ydotool types into the focused window on
# both; only the clipboard-fallback tool (checked below) differs.
RT="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
if [ -n "${WAYLAND_DISPLAY:-}" ] || ls "$RT"/wayland-* >/dev/null 2>&1 \
   || [ "${XDG_SESSION_TYPE:-}" = "wayland" ]; then
  ok "Wayland session detected"
  CLIP_EXE="wl-copy"
elif [ -n "${DISPLAY:-}" ] || [ "${XDG_SESSION_TYPE:-}" = "x11" ]; then
  ok "X11 session detected"
  CLIP_EXE="xclip"
else
  warn "no GUI session found (Wayland or X11) — this types into the focused window,"
  warn "so run it from inside your desktop session."
  CLIP_EXE="wl-copy"
fi

# Required commands. Anything missing is recorded together with the distro
# package that provides it; after the checks the installer offers to install
# the lot through the distro's own package manager (issue #17 decision,
# 2026-12-21: the source path resolves OS dependencies with explicit consent).
# Package names verified 2026-12-21 — Fedora: dnf repo metadata; Debian:
# pactl ships in pulseaudio-utils, ydotool in ydotool (see the compatibility
# notes in docs/install-source.md).
MISSING_EXES=()
MISSING_PACKAGES=()
PM=""
if have dnf; then PM=dnf
elif have apt-get; then PM=apt-get
fi

dep_package() {
  case "$1:$PM" in
    ffmpeg:dnf) echo ffmpeg-free ;;
    ffmpeg:apt-get) echo ffmpeg ;;
    pactl:dnf|pactl:apt-get) echo pulseaudio-utils ;;
    ydotool:dnf|ydotool:apt-get) echo ydotool ;;
    wl-copy:dnf|wl-copy:apt-get) echo wl-clipboard ;;
    xclip:dnf|xclip:apt-get) echo xclip ;;
    *) echo "" ;;
  esac
}

record_missing_dep() {
  MISSING_EXES+=("$1")
  local pkg
  pkg="$(dep_package "$1")"
  if [ -n "$pkg" ]; then MISSING_PACKAGES+=("$pkg"); fi
}

# uv reports a version ("uv X.Y.Z"); the source install needs 0.9 or later.
# Prints one of: missing / old / ok / unknown. A uv that cannot report a
# version is not rejected — the locked build exercises it (issue #997).
uv_status() {
  have uv || { echo missing; return; }
  local ver maj min
  ver="$(uv --version 2>/dev/null | awk '{print $2}' || true)"
  [ -n "$ver" ] || { echo unknown; return; }
  maj="${ver%%.*}"
  min="${ver#*.}"
  min="${min%%.*}"
  case "$maj" in '' | *[!0-9]*) echo unknown; return ;; esac
  case "$min" in '' | *[!0-9]*) min=0 ;; esac
  if [ "$maj" -eq 0 ] && [ "$min" -lt 9 ]; then echo old; else echo ok; fi
}

# Does this machine's apt archive actually package uv? Empirical, never
# hardcoded (issue #1006): Ubuntu's LTS archives have no uv while 26.10
# does, and an archive gaining the package must not need a code change.
# apt-cache show exits 0 when the archive knows the name and 100 when it
# does not (verified on Ubuntu 26.10, 2026-12-30); a missing apt-cache or
# any other failure counts as "not packaged" — the fallback route works.
apt_has_uv() {
  have apt-cache && apt-cache show uv >/dev/null 2>&1
}

# Runs the uv offer's chosen command (issue #1006) — one place, so the
# consent paths and the PATH refresh cannot drift. A fallback install
# (pipx, the standalone installer) lands uv in ~/.local/bin, which may not
# be on this script's PATH: prepend it so the post-offer re-check and
# install-source.py see the new uv (the #994 resolver reads the same
# directory on the GUI side).
uv_attempt_install() {
  if "${uv_argv[@]}"; then
    case ":$PATH:" in
      *":$HOME/.local/bin:"*) : ;;
      *) PATH="$HOME/.local/bin:$PATH" ;;
    esac
  else
    warn "uv install failed — rerun it yourself: $uv_display"
  fi
}

for exe in ffmpeg pactl ydotool; do
  if have "$exe"; then ok "$exe"
  else fail "$exe missing"; record_missing_dep "$exe"; fi
done

if have "$CLIP_EXE"; then ok "$CLIP_EXE (clipboard fallback)"
else warn "$CLIP_EXE missing — clipboard fallback won't work"; record_missing_dep "$CLIP_EXE"; fi
if have notify-send; then ok "notify-send (notifications)"
else warn "notify-send missing — you just won't get notifications"; fi

# uv is a build prerequisite with a version floor (issue #997): report it
# like every other tool, and let the consent offer below fix a missing/old one.
UV_NEED=""
UV_VER="$(uv --version 2>/dev/null | awk '{print $2}' || true)"
UV_STATE="$(uv_status || true)"
case "$UV_STATE" in
  ok) ok "uv $UV_VER" ;;
  unknown) ok "uv (present; version not reported)" ;;
  old)
    fail "uv $UV_VER is too old — the source install needs uv 0.9 or later"
    UV_NEED="old" ;;
  missing)
    fail "uv missing — the source install needs uv 0.9 or later"
    UV_NEED="missing" ;;
  *) UV_NEED="" ;;
esac

# Offer the missing OS packages to the distro package manager — with consent.
# Never installs unprompted: --install-deps is explicit consent for unattended
# runs, a terminal gets a y/N question (default no), and anything
# non-interactive only learns the exact command. sudo drives the package
# manager here; the input fixer delegated below (#548) additionally uses it
# for the scoped /dev/uinput udev rule, printing every command before it asks.
if [ "${#MISSING_EXES[@]}" -gt 0 ]; then
  if [ -z "$PM" ] || [ "${#MISSING_PACKAGES[@]}" -eq 0 ]; then
    warn "No known package manager for ${MISSING_EXES[*]} — see docs/install-source.md for compatible packages."
  else
    install_argv=()
    if [ "$(id -u)" -ne 0 ]; then install_argv+=(sudo); fi
    install_argv+=("$PM" install -y "${MISSING_PACKAGES[@]}")
    deps_attempted=0
    if [ "$INSTALL_DEPS" -eq 1 ]; then
      say "Installing with --install-deps: ${install_argv[*]}"
      deps_attempted=1
      "${install_argv[@]}" || warn "Package manager failed — rerun the command yourself: ${install_argv[*]}"
    elif [ -t 0 ] && [ -t 1 ]; then
      echo "Install the missing system packages now?"
      echo "  ${install_argv[*]}"
      reply=""
      read -r -p "Install? [y/N] " reply || reply=""
      case "$reply" in
        [yY] | [yY][eE][sS])
          deps_attempted=1
          "${install_argv[@]}" || warn "Package manager failed — rerun the command yourself: ${install_argv[*]}" ;;
        *) say "Skipped — install later with: ${install_argv[*]}" ;;
      esac
    else
      warn "Install the missing packages with: ${install_argv[*]}"
    fi
    # Re-check what the system offers now, so the steps below see the real state.
    if [ "$deps_attempted" -eq 1 ]; then
      for exe in "${MISSING_EXES[@]}"; do
        if have "$exe"; then ok "$exe is now available"
        else warn "$exe is still missing — install it, then re-run ./install.sh"; fi
      done
    fi
  fi
fi

# uv itself gets the same consent-based offer (issue #997): the exact command
# is printed before anything runs; --install-deps consents. The route is
# distro-aware (issue #1006): Fedora packages uv, so the package-manager
# command works there — but Ubuntu's LTS archives do not (26.10 does), so an
# apt-based system checks the archive empirically and, when it has no uv,
# offers the routes that work: pipx where it exists, otherwise uv's official
# standalone installer. Both fallbacks land uv in ~/.local/bin, which the
# attempt helper puts on PATH so the re-check and the locked build see it.
if [ -n "$UV_NEED" ]; then
  uv_route=""
  uv_argv=()
  uv_display=""
  if [ -n "$PM" ] && { [ "$PM" != apt-get ] || apt_has_uv; }; then
    uv_route="pm"
    if [ "$(id -u)" -ne 0 ]; then uv_argv+=(sudo); fi
    uv_argv+=("$PM" install -y uv)
  elif have pipx; then
    uv_route="pipx"
    uv_argv+=(pipx install uv)
  else
    uv_route="standalone"
    # A pipeline, so the display keeps the exact command uv's docs publish
    # and the run goes through sh -c.
    uv_display="curl -LsSf https://astral.sh/uv/install.sh | sh"
    uv_argv=(sh -c "$uv_display")
  fi
  [ -n "$uv_display" ] || uv_display="${uv_argv[*]}"
  if [ "$INSTALL_DEPS" -eq 1 ]; then
    say "Installing uv with --install-deps: $uv_display"
    uv_attempt_install
  elif [ -t 0 ] && [ -t 1 ]; then
    if [ "$UV_NEED" = "old" ]; then
      echo "uv is older than 0.9 — reinstall a current uv now?"
    else
      echo "Install uv 0.9 or later now?"
    fi
    echo "  $uv_display"
    reply=""
    read -r -p "Install? [y/N] " reply || reply=""
    case "$reply" in
      [yY] | [yY][eE][sS]) uv_attempt_install ;;
      *) say "Skipped — install uv later with: $uv_display" ;;
    esac
  else
    uv_hint=""
    if [ "$uv_route" = pm ]; then uv_hint=" (pipx install uv also works)"; fi
    warn "Install uv with: $uv_display$uv_hint"
  fi
  # uv is a hard build requirement: re-check, and stop if it is still unusable.
  case "$(uv_status || true)" in
    ok | unknown) : ;;
    *)
      fail "uv 0.9 or later is still required — install it, then re-run ./install.sh"
      exit 1 ;;
  esac
fi

# ---- 2. locked environment + installed snapshot -------------------------------
if ! "$PY" -c 'import ctypes.util, sys; sys.exit(not ctypes.util.find_library("seccomp"))'; then
  fail "strict offline dictation needs libseccomp2 (Debian/Ubuntu) or libseccomp (Fedora/Arch)"
  exit 1
fi
say "Building and validating a locked source environment"
install_args=(--project "$SCRIPT_DIR" --install-root "$INSTALL_ROOT" --python "$PY")
if [ "$HAVE_GPU" -eq 1 ]; then
  install_args+=(--cuda)
fi
"$PY" "$SCRIPT_DIR/scripts/install-source.py" "${install_args[@]}" || {
  fail "source installation failed; inspect the error above before retrying"
  exit 1
}
ok "installed locked source snapshot ($("$VENV/bin/python" -I -m type_as_you_speak --version))"

# ---- 3. put `tays` on PATH ----------------------------------------------------
mkdir -p "$BIN_DIR"
if [ -L "$BIN_LINK" ] && [ "$(readlink "$BIN_LINK")" = "$INSTALL_ROOT/tays" ]; then
  ok "tays already linked at $BIN_LINK"
else
  if [ -L "$BIN_LINK" ] && [ "$(readlink "$BIN_LINK")" = "$VENV/bin/tays" ]; then
    ln -sfn "$INSTALL_ROOT/tays" "$BIN_LINK"
  else
    ln -s "$INSTALL_ROOT/tays" "$BIN_LINK"
  fi
  ok "linked $BIN_LINK -> $INSTALL_ROOT/tays"
  case ":$PATH:" in
    *":$BIN_DIR:"*) : ;;
    *) warn "$BIN_DIR is not on your PATH — add it to your shell profile.";;
  esac
fi
# The link must actually run, not merely exist: a dangling or stale link is
# the `tays: command not found` / dead-launcher failure users hit (#619).
if ! "$BIN_LINK" --version >/dev/null 2>&1; then
  fail "$BIN_LINK does not run — the install did not produce a working tays; inspect the error above and retry"
  exit 1
fi

# ---- 4. Check the input client and the current session's daemon ----------------
check_input() {
  "$VENV/bin/python" -I -m type_as_you_speak.input_tools "$1"
}

if ! have ydotool; then
  warn "ydotool is missing — see the install command above, or docs/install-source.md for compatible input tools."
elif ! check_input client; then
  warn "Could not verify ydotool type support for --file, --escape, --key-delay and --key-hold. Check docs/install-source.md."
else
  ok "ydotool client supports the required typing options"
  if [ "$ENABLE_DAEMON" -eq 1 ]; then
    if check_input socket; then
      ok "ydotool daemon socket is reachable"
    elif [ -n "${YDOTOOL_SOCKET:-}" ]; then
      warn "Configured YDOTOOL_SOCKET is unreachable. Check your custom daemon."
    else
      # The shared fixer (#548) completes the input stack: the scoped uinput
      # udev rule, the user daemon unit and the socket wait. The packages were
      # already offered above, so the fixer skips that step here; it prints
      # every command and asks before changing anything.
      if "$VENV/bin/python" -I -m type_as_you_speak.input_setup --ensure --no-packages; then
        :
      else
        warn "Input stack incomplete — run tays setup for the guided fix."
      fi
    fi
  fi
fi

# ---- 5. config ----------------------------------------------------------------
say "Installing config"
CFG_DIR="$XDG_CONFIG_HOME/type-as-you-speak"
CFG_FILE="$CFG_DIR/config.toml"
if [ ! -f "$CFG_FILE" ] && [ -f "$SCRIPT_DIR/config/default.toml" ]; then
  install -d -m 700 "$CFG_DIR"
  install -m 600 "$SCRIPT_DIR/config/default.toml" "$CFG_FILE"
  ok "wrote sample config -> $CFG_FILE"
else
  ok "config present at $CFG_FILE (left untouched)"
fi

# ---- 6. panel add-on: KDE applet / GNOME extension ----------------------------
# Auto-detected from the desktop session; --applet / --gnome-extension force
# a specific one. The installed Python owns the copy logic (the sources
# ship as package data), so this works from a checkout and from the
# one-step download alike.
addon_args=()
[ "$ENABLE_APPLET" = "1" ] && addon_args+=(--kde)
[ "$ENABLE_GNOME_EXT" = "1" ] && addon_args+=(--gnome)
if ! "$VENV/bin/python" -I -m type_as_you_speak.addons "${addon_args[@]}"; then
  fail "desktop add-on install failed"
  exit 1
fi

# Use the installed app's desktop writer, including the same tray opt-out as Settings.
"$VENV/bin/python" -I -m type_as_you_speak.autostart

# ---- done ---------------------------------------------------------------------
echo
say "Done. Start here:"
echo
echo "  Open tays Dictation from your app menu — the window walks you through"
echo "  the model download and the first session, and your dictation key binds"
echo "  in Settings once the model is ready."
echo
echo "  Or from a terminal:"
echo "    tays download     # download the selected model before strict offline dictation"
echo "    tays start        # run a live session (ducks output; Ctrl-C to stop)"
echo "    tays status       # is it running, on which model?"
echo "    tays setup        # re-check requirements and the daemon socket"
echo
echo "  Bind your Dictation key to run:   tays toggle"
echo "    OpenLogi: KeyDictation action -> run command: tays toggle"
echo "    KDE:     System Settings > Keyboard > Custom shortcut > 'tays toggle'"
echo
if [ "${TAYS_BOOTSTRAP:-0}" = 1 ]; then
  echo "  To update: stop dictation, then re-run the one-line install command with the same profile."
else
  echo "  To update: stop dictation, git pull, then re-run ./install.sh with the same profile."
fi
echo "  Code changes apply only after the new locked environment passes validation."
echo "  To restore the retained environment without downloads: ./install.sh --rollback"
