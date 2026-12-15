# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""System setup and model management: the `setup` requirement check (and
sample-config drop), `download` (cached model for strict-offline dictation),
and `models` (the model/size tables the GUI also lists). All three are
engine-aware: they act on the configured engine (or `--engine`), so
whisper and granite share one command surface (issue #274 step 5).

The shared config / privacy aliases are read through the base layer
(system), so a patch on ``cli.system._config`` / ``cli.system._privacy``
reaches every command here.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__
from . import system


def _session() -> str:
    """'wayland', 'x11', or 'none' — which display server we're in (if any).

    ydotool types into the focused window on both, so this only drives the
    clipboard-fallback tool (wl-copy vs xclip) and the wording of the check."""
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return "wayland"
    rt = os.environ.get("XDG_RUNTIME_DIR", "")
    if rt and any(p.is_socket() for p in Path(rt).glob("wayland-*")):
        return "wayland"
    if os.environ.get("DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "x11":
        return "x11"
    return "none"


def cmd_setup(_args) -> int:
    print(f"type-as-you-speak {__version__} - setup check\n")

    sess = _session()
    checks: list[tuple[str, bool, str]] = []
    import ctypes.util
    checks.append(("Strict offline protection (libseccomp)", bool(ctypes.util.find_library("seccomp")),
                   "libseccomp2 on Debian/Ubuntu; libseccomp on Fedora/Arch"))
    checks.append(("GUI session (Wayland or X11)", sess != "none",
                   "run this inside a desktop session (Wayland or X11)"))
    for name, exe, hint in (
        ("ffmpeg", "ffmpeg", "apt install ffmpeg / dnf install ffmpeg"),
        ("PulseAudio (pactl)", "pactl", "pipewire-pulse or pulseaudio"),
        ("ydotool (key typing)", "ydotool", "apt install ydotool / dnf install ydotool"),
    ):
        path = shutil.which(exe)
        checks.append((name, bool(path), hint if not path else ""))
    # The clipboard-fallback tool depends on the desktop session.
    if sess == "wayland":
        clip_name, clip_exe, clip_hint = ("wl-copy (clipboard fallback)", "wl-copy",
                                          "apt install wl-clipboard")
    elif sess == "x11":
        clip_name, clip_exe, clip_hint = ("xclip (clipboard fallback)", "xclip",
                                          "apt install xclip")
    else:
        clip_name, clip_exe, clip_hint = ("clipboard (wl-copy or xclip)", "wl-copy",
                                          "wl-clipboard (Wayland) or xclip (X11)")
    clip_ok = bool(shutil.which(clip_exe)) or (sess == "none" and bool(shutil.which("xclip")))
    checks.append((clip_name, clip_ok, clip_hint if not clip_ok else ""))
    checks.append(("notify-send (desktop notifications)", bool(shutil.which("notify-send")),
                   "part of most desktops (libnotify)"))

    for label, ok, hint in checks:
        mark = "ok  " if ok else "MISS"
        line = f"  [{mark}] {label}"
        if hint:
            line += f"  -  {hint}"
        print(line)

    # GPU / model info (informational) — for the configured engine
    print()
    cfg = system._config.load_config()
    engine = cfg.get("engine", "whisper")
    if engine == "granite":
        from . import granite_asr
        label = granite_asr.model_label(cfg)
        cached = granite_asr.cached_granite(cfg.get("granite_model", "470m"))
        if cached is not None:
            print(f"  [ok  ] Granite model '{label}' is cached")
        else:
            print(f"  [--  ] Granite model '{label}' not cached yet "
                  f"(use `tays download` or the GUI Download button)")
    else:
        model = cfg["model_name"]
        hub = Path(os.environ.get("HF_HOME",
                                  os.path.expanduser("~/.cache/huggingface"))) / "hub"
        mdir = hub / f"models--Systran--faster-whisper-{model}"
        if mdir.exists():
            print(f"  [ok  ] Whisper model '{model}' is cached")
        else:
            print(f"  [--  ] Whisper model '{model}' not cached yet "
                  f"(use `tays download` or the GUI Download button)")

    # ydotool daemon — required for key injection. It may be a systemd *user*
    # service or started by your compositor/login; all we need is that it's
    # RUNNING (and that we're in the 'input' group).
    print()
    daemon_running = False
    try:
        p = subprocess.run(["pgrep", "-x", "ydotoold"],
                           capture_output=True, text=True, timeout=5)
        daemon_running = (p.returncode == 0)
    except Exception:
        daemon_running = False
    in_input = False
    try:
        in_input = "input" in subprocess.run(
            ["id", "-nG"], capture_output=True, text=True,
            timeout=5).stdout.split()
    except Exception:
        in_input = False

    if daemon_running:
        print("  [ok  ] ydotool daemon (ydotoold) is running")
    else:
        print("  [MISS] ydotool daemon (ydotoold) is not running")
        print("         start it however your setup does (a systemd user service,")
        print("         a compositor autostart, …), or enable one:")
        print("           systemctl --user enable --now ydotoold")
    if not in_input:
        print("         check /dev/uinput permissions and the distro ydotool service.")
        print("         Prefer a narrowly scoped udev rule; see SECURITY.md before granting input access.")
    else:
        print("  [ok  ] user is in the 'input' group")

    # Drop a sample config file if the user doesn't have one yet
    ucfg = system._config.user_config_path()
    if not ucfg.is_file():
        sample = Path(__file__).resolve().parents[2] / "config" / "default.toml"
        try:
            ucfg.parent.mkdir(parents=True, exist_ok=True)
            ucfg.write_text(sample.read_text(encoding="utf-8") if sample.is_file()
                            else _sample_config_text(), encoding="utf-8")
            print(f"\n  [ok  ] wrote sample config -> {ucfg}\n"
                  f"          (edit it to change model, device, lag, phrases, …)")
        except OSError as e:
            print(f"\n  [--  ] could not write sample config: {e}")
    else:
        print(f"\n  [ok  ] config present -> {ucfg}")

    # Drop a starter hotwords file next to the config if the user has none
    hotwords_path = ucfg.parent / "hotwords.txt"
    if not hotwords_path.is_file():
        sample = Path(__file__).resolve().parents[2] / "config" / "hotwords.example.txt"
        if sample.is_file():
            try:
                hotwords_path.write_text(sample.read_text())
                print(f"  [ok  ] starter hotwords -> {hotwords_path}")
                print("          (enable it with `hotwords_file` in your config)")
            except OSError:
                pass
    elif hotwords_path.is_file():
        print(f"  [ok  ] hotwords file present -> {hotwords_path}")

    # The tray icon is the always-present surface on every desktop (issue
    # #207): make sure the login autostart entry matches the setting
    # (default: on), so the icon is there from first install. Disabling
    # hides the entry (Hidden=true), which also shadows a system-wide
    # entry a package shipped.
    from . import autostart
    try:
        if system._config.load_config().get("tray_visible", True):
            p = autostart.enable(sys.executable)
            print(f"  [ok  ] tray icon autostart -> {p}")
            print("         (turn it off in the settings window, Settings > Desktop)")
        else:
            autostart.disable()
            print("  [--  ] tray icon disabled (tray_visible = false)")
    except OSError as e:
        print(f"  [--  ] could not write the tray autostart entry: {e}")

    # The desktop menu entry (issue #269) opens the Monitor window and is
    # independent of the tray icon: users who turn the tray off still need a
    # way to start the application.
    try:
        entry, icon = autostart.install_app_entry()
        print(f"  [ok  ] desktop menu entry -> {entry}")
        if icon is None:
            print("          (the app icon could not be installed; the menu"
                  " shows a generic icon)")
    except OSError as e:
        print(f"  [--  ] could not write the desktop menu entry: {e}")

    print("\nKeybind: bind your Dictation key to a *toggle* (press to start, press again to stop).")
    print("  Run `tays keybind` for copy-paste steps for your desktop (KDE/GNOME/Sway/…).")
    print("\nThen just try:  tays start   (or:  tays status)")
    if getattr(_args, "download_model", False):
        return cmd_download(argparse.Namespace(model=None))
    return 0


def _sample_config_text() -> str:
    lines = ["# type-as-you-speak — sample config", ""]
    for key, val in system._config.DEFAULTS.items():
        if key == "hallucination_tails":
            lines.append("hallucination_tails = [")
            lines += [f"    {v!r}," for v in val]
            lines.append("]")
        elif isinstance(val, bool):
            lines.append(f"{key} = {str(val).lower()}")
        else:
            lines.append(f"{key} = {val!r}")
    return "\n".join(lines) + "\n"


def cmd_download(_args) -> int:
    """Fetch a model for offline dictation — for the configured engine, or
    `--engine` when given. The engine registry owns the per-engine download
    path (issue #274 step 5); the exit codes are the shared contract
    (0 ok, 1 failed, 2 disk full, 3 unavailable, 4 validation failed)."""
    from . import engines
    cfg = system._config.load_config()
    engine = getattr(_args, "engine", None) or cfg.get("engine", "whisper")
    if engine not in engines.names():
        print(f"type-as-you-speak: unknown engine {engine!r} "
              f"(available: {', '.join(engines.names())})", file=sys.stderr)
        return 2
    model = getattr(_args, "model", None)
    if model is None:
        # The per-engine default lives in a per-engine key; resolve it from
        # the freshly loaded config here (the provider closures fall back
        # to their own import-time defaults for in-process callers).
        model = (cfg.get("granite_model", "470m") if engine == "granite"
                 else cfg["model_name"])
    return engines.download(engine, model, force=getattr(_args, "force", False))


_MODELS = [
    ("tiny.en",        "75 MB",  "fastest, weakest - quick drafts or very low power"),
    ("base.en",        "145 MB", "light and fast, noticeably rougher accuracy"),
    ("small.en",       "484 MB", "good everyday balance - the default for most people"),
    ("medium.en",      "1.5 GB", "very good accuracy; best quality-per-size for English"),
    ("large-v3-turbo", "1.6 GB", "top-tier accuracy and still fast; needs more VRAM"),
    ("large-v3",       "3 GB",   "highest accuracy, slowest and heaviest"),
]


# Display extras for the granite sizes — the name -> repo mapping itself
# lives in granite_asr.GRANITE_SIZES (the engine module owns it); this table
# only adds size + note for `tays models`, the twin of _MODELS above. A size
# missing here still lists (with a generic note), so a new granite release
# needs no code change.
_GRANITE_INFO = {
    "470m": ("946 MB", "granite-speech-5.0 TurboCTC - native punctuation; "
                       "needs the [granite] extra (torch)"),
}


def _print_models_whisper(cfg) -> int:
    cur = cfg["model_name"]
    print(f"Current model: {cur}\n")
    print(f"  {'MODEL':16} {'SIZE':>8}   notes")
    print("  " + "-" * 60)
    for name, size, note in _MODELS:
        mark = "   * (current)" if name == cur else ""
        print(f"  {name:16} {size:>8}   {note}{mark}")
    print("\n  Change it:")
    print('    per run:     tays start --model <name>')
    print('    permanently: model_name = "<name>"   in   ~/.config/type-as-you-speak/config.toml')
    print("  (The .en models are English-only: fastest and most accurate for English.)")
    return 0


def _print_models_granite(cfg) -> int:
    from . import granite_asr
    cur = str(cfg.get("granite_model", "470m")).strip().lower()
    print(f"Engine: granite - current model: {cur}\n")
    print(f"  {'SIZE':8} {'MODEL':<48} notes")
    print("  " + "-" * 76)
    for name, repo in granite_asr.GRANITE_SIZES.items():
        size, note = _GRANITE_INFO.get(name.lower(),
                                       ("-", "see the model card on huggingface.co"))
        mark = "   * (current)" if name.lower() == cur else ""
        print(f"  {name:8} {repo:<48} {note}{mark}")
    print("\n  Change it:")
    print('    per run:     tays start --engine granite')
    print('    permanently: engine = "granite"  +  granite_model = "<size>"')
    print('                 in   ~/.config/type-as-you-speak/config.toml')
    print('  (Granite needs the [granite] extra:  pip install "type-as-you-speak[granite]")')
    return 0


def cmd_models(_args) -> int:
    """List the models for an engine — the configured one, or `--engine`.
    A pointer to the other engines keeps the switch discoverable."""
    from . import engines
    cfg = system._config.load_config()
    engine = getattr(_args, "engine", None) or cfg.get("engine", "whisper")
    if engine not in engines.names():
        print(f"type-as-you-speak: unknown engine {engine!r} "
              f"(available: {', '.join(engines.names())})", file=sys.stderr)
        return 2
    if engine == "granite":
        rc = _print_models_granite(cfg)
    else:
        rc = _print_models_whisper(cfg)
    others = [n for n in engines.names() if n != engine]
    if others:
        print(f"\n  Other engines: {', '.join(others)} - "
              f"list their models with 'tays models --engine <name>'")
    return rc
