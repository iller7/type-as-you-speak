#!/usr/bin/env bash
# type-as-you-speak — installer
# -----------------------------
# Sets up everything you need to run `tays` on this machine:
#   1. checks the OS prerequisites (and prints the exact fix if one is missing)
#   2. creates a venv and installs the Python package (faster-whisper, …)
#   3. puts `tays` on your PATH (~/.local/bin/tays)
#   4. makes sure the ydotool daemon (a systemd *user* service) is running
#   5. writes a sample config
#   6. writes the desktop entries: the tray icon's autostart entry and the
#      app-menu entry (opens the Monitor window) plus the icon it resolves
#   7. (optional, --applet) installs the KDE Plasma panel applet + its icon
#
# Re-run after fetching code to install a validated, non-editable source snapshot.
# It does NOT use sudo: OS packages are reported, not installed.
#
# Usage:
#   ./install.sh              # everything
#   ./install.sh --no-daemon  # skip enabling the ydotool daemon (I'll do it myself)
#   ./install.sh --applet     # also install the KDE Plasma panel applet (+ its icon)
#
# One-step install (no checkout needed — installs the latest release):
#   curl -fsSL https://github.com/iller7/type-as-you-speak/releases/latest/download/install.sh | bash
set -euo pipefail

if [ "$(uname -s)" != Linux ]; then
  echo "This installer requires Linux. macOS and Windows desktop support is not available yet." >&2
  exit 1
fi

# Piped runs (curl … | bash) have no BASH_SOURCE[0]; fall back to the working
# directory, where the tree check in the bootstrap below decides the route.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-}")" && pwd)"
INSTALL_ROOT="${TAYS_HOME:-$HOME/.local/share/type-as-you-speak}"
VENV="$INSTALL_ROOT/venv"
BIN_DIR="$HOME/.local/bin"
BIN_LINK="$BIN_DIR/tays"
ENABLE_DAEMON=1
ENABLE_APPLET=0
PROFILE=auto
ROLLBACK=0
PRUNE=0
APPLY=0
for argument in "$@"; do
  case "$argument" in
    --no-daemon) ENABLE_DAEMON=0 ;;
    --applet) ENABLE_APPLET=1 ;;
    --cpu|--cuda)
      if [ "$PROFILE" != auto ]; then
        echo "Choose only one of --cpu or --cuda" >&2
        exit 2
      fi
      PROFILE="${argument#--}"
      ;;
    --rollback) ROLLBACK=1 ;;
    --prune) PRUNE=1 ;;
    --apply) APPLY=1 ;;
    --help)
      echo "Usage: ./install.sh [--cpu|--cuda] [--no-daemon] [--applet] [--rollback]"
      echo "       ./install.sh --prune [--apply]  # preview old environments or remove them with --apply"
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

# Icon lookup tools only see a hicolor theme's directories through its
# index.theme — write a standard one (listing every directory already there)
# when the user doesn't have it, then refresh the cache when the tool is
# available. Both the desktop menu icon and the optional panel applet
# resolve their icons through the theme.
hicolor_theme_ready() {
  THEME_DIR="$HOME/.local/share/icons/hicolor"
  if [ ! -f "$THEME_DIR/index.theme" ]; then
    dirs=""
    for d in "$THEME_DIR"/*/; do
      [ -d "$d" ] || continue
      dirs="${dirs:+$dirs,}$(basename "$d"):$(basename "$d")"
    done
    { printf '[Icon Theme Directory]\nName=hicolor\n'
      [ -n "$dirs" ] && printf 'Directories=%s\n' "$dirs"
    } > "$THEME_DIR/index.theme"
    ok "wrote $THEME_DIR/index.theme (was missing)"
  fi
  if have gtk-update-icon-cache; then
    gtk-update-icon-cache -f "$THEME_DIR" 2>/dev/null || true
  fi
}

if [ "$PRUNE" -eq 1 ]; then
  if [ "$#" -ne "$((1 + APPLY))" ]; then
    fail "Use --prune alone or with --apply"
    exit 2
  fi
  if [ ! -f "$SCRIPT_DIR/scripts/install-source.py" ]; then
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
if [ ! -f "$SCRIPT_DIR/scripts/install-source.py" ]; then
  REPO="iller7/type-as-you-speak"
  if ! have curl; then
    fail "curl is required to bootstrap the installer — clone the repo and run ./install.sh from the checkout instead"
    exit 1
  fi
  say "No repo tree beside this script — bootstrapping the latest release"
  tag_url="$(curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/$REPO/releases/latest")" || {
    fail "Could not reach github.com to resolve the latest release"
    exit 1
  }
  case "$tag_url" in
    */tag/v[0-9]*) TAG="${tag_url##*/tag/}" ;;
    *) fail "Could not resolve the latest release tag (got: $tag_url)"; exit 1 ;;
  esac
  BOOT_DIR="$(mktemp -d)"
  trap 'rm -rf "$BOOT_DIR"' EXIT
  curl -fsSL "https://github.com/$REPO/archive/refs/tags/$TAG.tar.gz" | tar -xz --strip-components=1 -C "$BOOT_DIR" || {
    fail "Could not download the $TAG source tarball"
    exit 1
  }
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
if [ "$PRUNE" -eq 1 ]; then
  exec "$PY" "$SCRIPT_DIR/scripts/install-source.py" --install-root "$INSTALL_ROOT" "$@"
fi
if [ "$ROLLBACK" -eq 1 ]; then
  "$PY" "$SCRIPT_DIR/scripts/install-source.py" --install-root "$INSTALL_ROOT" --rollback
  echo "Previous source environment restored. Existing configuration and models are unchanged."
  exit 0
fi
if ! have uv; then
  fail "uv 0.9 or later is required — see the source install docs (docs/install-source.md) for setup"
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
  CLIP_EXE="wl-copy"; CLIP_PKG="wl-clipboard"
elif [ -n "${DISPLAY:-}" ] || [ "${XDG_SESSION_TYPE:-}" = "x11" ]; then
  ok "X11 session detected"
  CLIP_EXE="xclip"; CLIP_PKG="xclip"
else
  warn "no GUI session found (Wayland or X11) — this types into the focused window,"
  warn "so run it from inside your desktop session."
  CLIP_EXE="wl-copy"; CLIP_PKG="wl-clipboard"
fi

# Required commands
for exe in ffmpeg pactl; do
  if have "$exe"; then ok "$exe"
  else fail "$exe missing"; case "$exe" in
    ffmpeg) echo "         install:  apt install ffmpeg   |   dnf install ffmpeg";;
    pactl)  echo "         install:  apt install pipewire-pulse   |   pulseaudio";;
  esac; fi
done

if have "$CLIP_EXE"; then ok "$CLIP_EXE (clipboard fallback)"
else warn "$CLIP_EXE missing — clipboard fallback won't work (apt install $CLIP_PKG)"; fi
if have notify-send; then ok "notify-send (notifications)"
else warn "notify-send missing — you just won't get notifications"; fi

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
if [ -e "$BIN_LINK" ] && [ "$BIN_LINK" -ef "$INSTALL_ROOT/tays" ]; then
  ok "tays already linked at $BIN_LINK"
else
  ln -sf "$INSTALL_ROOT/tays" "$BIN_LINK"
  ok "linked $BIN_LINK -> $INSTALL_ROOT/tays"
  case ":$PATH:" in
    *":$BIN_DIR:"*) : ;;
    *) warn "$BIN_DIR is not on your PATH — add it to your shell profile.";;
  esac
fi

# ---- 4. Check the input client and the current session's daemon ----------------
check_input() {
  "$VENV/bin/python" -I -m type_as_you_speak.input_tools "$1"
}

enable_input_service() {
  local unit unit_dir ydd state
  for unit in ydotoold.service ydotool.service; do
    state="$(systemctl --user show --property=LoadState --value "$unit")" || return 1
    case "$state" in
      loaded) systemctl --user enable --now "$unit"; return $? ;;
      not-found) continue ;;
      *) return 1 ;;
    esac
  done

  # Generate a fallback only when the user manager confirms both units are absent.
  unit_dir="$HOME/.config/systemd/user"
  ydd="$(command -v ydotoold)" || return 1
  [[ "$ydd" =~ ^/[-.a-zA-Z0-9_+/]+$ ]] || return 1
  mkdir -p "$unit_dir" || return 1
  [ ! -L "$unit_dir/ydotoold.service" ] || return 1
  (set -C; cat > "$unit_dir/ydotoold.service" <<EOF
[Unit]
Description=ydotool daemon (virtual input device)
After=graphical.target

[Service]
ExecStart=${ydd}
Restart=on-failure

[Install]
WantedBy=graphical.target
EOF
  ) || return 1
  systemctl --user daemon-reload && systemctl --user enable --now ydotoold.service
}

wait_for_input_socket() {
  local attempt
  for ((attempt=0; attempt<5; attempt++)); do
    if check_input socket; then return 0; fi
    sleep 0.2
  done
  check_input socket
}

if ! have ydotool; then
  warn "ydotool missing — see docs/install-source.md for compatible input tools."
elif ! check_input client; then
  warn "Could not verify ydotool type support for --file, --escape, --key-delay and --key-hold. Check docs/install-source.md."
else
  ok "ydotool client supports the required typing options"
  if [ "$ENABLE_DAEMON" -eq 1 ]; then
    if check_input socket; then
      ok "ydotool daemon socket is reachable"
    elif [ -n "${YDOTOOL_SOCKET:-}" ]; then
      warn "Configured YDOTOOL_SOCKET is unreachable. Check your custom daemon."
    elif ! have systemctl; then
      warn "Start ydotoold in your desktop session and run tays setup."
    elif enable_input_service >/dev/null 2>&1 && wait_for_input_socket; then
      ok "ydotool daemon socket is reachable"
    else
      warn "Could not verify the daemon socket. Check the user service and /dev/uinput permissions, then run tays setup."
    fi
  fi
fi

# ---- 5. config ----------------------------------------------------------------
say "Installing config"
CFG_DIR="$HOME/.config/type-as-you-speak"
CFG_FILE="$CFG_DIR/config.toml"
if [ ! -f "$CFG_FILE" ] && [ -f "$SCRIPT_DIR/config/default.toml" ]; then
  install -d -m 700 "$CFG_DIR"
  install -m 600 "$SCRIPT_DIR/config/default.toml" "$CFG_FILE"
  ok "wrote sample config -> $CFG_FILE"
else
  ok "config present at $CFG_FILE (left untouched)"
fi

# The tray icon (tays tray) is the always-present surface on every desktop
# (issue #207): make it there from first install via the standard freedesktop
# autostart entry. Respect a tray_visible = false in an existing config.
AUTO_DIR="$HOME/.config/autostart"
AUTO_FILE="$AUTO_DIR/type-as-you-speak-tray.desktop"
if grep -qE '^[[:space:]]*tray_visible[[:space:]]*=[[:space:]]*false' "$CFG_FILE" 2>/dev/null; then
  ok "tray icon left off (tray_visible = false in config)"
else
  install -d -m 700 "$AUTO_DIR"
  cat > "$AUTO_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=type-as-you-speak (tray icon)
Comment=The type-as-you-speak system tray icon: live voice-level meter, start/stop, monitor and settings.
Exec="$BIN_LINK" tray --detach
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
  ok "tray icon autostart -> $AUTO_FILE (turn it off in the settings window)"
fi

# ---- 5b. desktop menu entry (issue #269) --------------------------------------
# The menu entry opens the Monitor window — the tray icon already offers
# start/stop, and users who turn the tray off still need a way to start the
# application. It is written from the shared data/ entry so Name, Comment,
# Keywords and Icon never drift from the package routes; only Exec (the
# absolute launcher path) is route-specific. The icon is the canonical coral
# app icon under the bare "type-as-you-speak" theme name — the same name the
# packages install their PNGs under. The optional panel applet's grey/red
# state icons carry -idle/-active names, so the two never collide.
APPS_DIR="$HOME/.local/share/applications"
APP_FILE="$APPS_DIR/type-as-you-speak.desktop"
APP_ICON="type-as-you-speak"
install -d -m 700 "$APPS_DIR"
sed -e "s|^Exec=.*|Exec=$BIN_LINK monitor|" \
    "$SCRIPT_DIR/data/type-as-you-speak.desktop" > "$APP_FILE"
ok "desktop menu entry -> $APP_FILE (opens the Monitor window)"

ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
install -d -m 755 "$ICON_DIR"
install -m 644 "$SCRIPT_DIR/src/type_as_you_speak/icons/type-as-you-speak.svg" \
               "$ICON_DIR/$APP_ICON.svg"
hicolor_theme_ready
ok "app icon -> $ICON_DIR/$APP_ICON.svg"

# ---- 6. optional: KDE Plasma panel applet (./install.sh --applet) -------------
if [ "$ENABLE_APPLET" = "1" ] && [ -d "$SCRIPT_DIR/applet" ]; then
  say "Installing the KDE panel applet"
  # The icon must resolve through the icon theme (that's how applet icons are
  # looked up) — the standard place for an app icon is the hicolor theme.
  # The applet bundles no icons of its own: the canonical grey/red status
  # pair lives in the package's icons folder (the same files the Qt tray
  # reads), and its theme names match the file names.
  ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
  mkdir -p "$ICON_DIR"
  install -m 644 "$SCRIPT_DIR/src/type_as_you_speak/icons/type-as-you-speak-idle.svg" \
                 "$SCRIPT_DIR/src/type_as_you_speak/icons/type-as-you-speak-active.svg" \
                 "$ICON_DIR/"
  hicolor_theme_ready
  ok "installed icons -> $ICON_DIR"

  PKG_ID="$(sed -n 's/.*"Id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
             "$SCRIPT_DIR/applet/metadata.json" | head -1)"
  [ -z "$PKG_ID" ] && PKG_ID="org.iller7.tays"
  PKG_DST="$HOME/.local/share/plasma/plasmoids/$PKG_ID"
  rm -rf "$PKG_DST"
  cp -r "$SCRIPT_DIR/applet" "$PKG_DST"
  ok "installed applet -> $PKG_DST"
  echo
  echo "  Now: right-click the panel -> Add Widgets -> 'type-as-you-speak' -> add."
  echo "  (If an old copy is on the panel, remove it first — Plasma keeps the"
  echo "   version it first loaded in memory for the life of the session.)"
fi

# ---- done ---------------------------------------------------------------------
echo
say "Done. Try it now:"
echo
echo "    tays download     # download the selected model before strict offline dictation"
echo "    tays start        # run a live session (mutes output; Ctrl-C to stop)"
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
