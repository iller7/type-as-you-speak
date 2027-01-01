# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""System setup and model management: the `setup` requirement check (and
sample-config drop), `download` (cached model for strict-offline dictation),
and `models` (the model/size tables the GUI also lists). All three are
engine-aware: they act on the configured engine (or `--engine`), so
whisper, granite, parakeet and cohere share one command surface (issue
#274 step 5, #288, #690).

The shared config / privacy aliases are read through the base layer
(system), so a patch on ``cli.system._config`` / ``cli.system._privacy``
reaches every command here.
"""

import argparse
import os
import shutil
import sys
from pathlib import Path

from . import __version__
from . import autostart, console, docs_setup, input_tools, system, wiring


def _session() -> str:
    """'wayland', 'x11', or 'none' — which display server we're in (if any).

    ydotool types into the focused window on both, so this only drives the
    clipboard-fallback tool (wl-copy vs xclip) and the wording of the check."""
    if (
        os.environ.get("WAYLAND_DISPLAY")
        or os.environ.get("XDG_SESSION_TYPE") == "wayland"
    ):
        return "wayland"
    rt = os.environ.get("XDG_RUNTIME_DIR", "")
    if rt and any(p.is_socket() for p in Path(rt).glob("wayland-*")):
        return "wayland"
    if os.environ.get("DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "x11":
        return "x11"
    return "none"


def runtime_checks() -> list[tuple[str, bool, str]]:
    """The requirements report — one implementation for both surfaces
    (#989): ``tays setup`` prints these rows, the settings window's System
    tab renders them. Each row is (name, ok, hint): the hint is empty when
    the requirement is met, and names the remedy when it is not. The probes
    degrade instead of raising, so the report is safe on any session."""
    sess = _session()
    checks: list[tuple[str, bool, str]] = []
    import ctypes.util

    checks.append(
        (
            "Strict offline protection (libseccomp)",
            bool(ctypes.util.find_library("seccomp")),
            "libseccomp2 on Debian/Ubuntu; libseccomp on Fedora/Arch",
        )
    )
    checks.append(
        (
            "GUI session (Wayland or X11)",
            sess != "none",
            "run this inside a desktop session (Wayland or X11)",
        )
    )
    for name, exe, hint in (
        ("ffmpeg", "ffmpeg", "apt install ffmpeg / dnf install ffmpeg"),
        (
            "PulseAudio (pactl)",
            "pactl",
            "apt install pulseaudio-utils / dnf install pulseaudio-utils",
        ),
    ):
        path = shutil.which(exe)
        checks.append((name, bool(path), hint if not path else ""))
    installed = bool(shutil.which("ydotool"))
    supported = installed and input_tools.client_supported()
    hint = (
        "need ydotool type with --file, --escape, --key-delay and --key-hold"
        if installed
        else "install a compatible ydotool client and daemon for your distro"
    )
    checks.append(("ydotool client", supported, "" if supported else hint))
    reachable = input_tools.daemon_reachable()
    checks.append(
        (
            "ydotool daemon socket",
            reachable,
            ""
            if reachable
            else "check YDOTOOL_SOCKET, your user service and /dev/uinput permissions (see SECURITY.md)",
        )
    )
    # The clipboard-fallback tool depends on the desktop session.
    if sess == "wayland":
        clip_name, clip_exe, clip_hint = (
            "wl-copy (clipboard fallback)",
            "wl-copy",
            "apt install wl-clipboard",
        )
    elif sess == "x11":
        clip_name, clip_exe, clip_hint = (
            "xclip (clipboard fallback)",
            "xclip",
            "apt install xclip",
        )
    else:
        clip_name, clip_exe, clip_hint = (
            "clipboard (wl-copy or xclip)",
            "wl-copy",
            "wl-clipboard (Wayland) or xclip (X11)",
        )
    clip_ok = bool(shutil.which(clip_exe)) or (
        sess == "none" and bool(shutil.which("xclip"))
    )
    checks.append((clip_name, clip_ok, clip_hint if not clip_ok else ""))
    checks.append(
        (
            "notify-send (desktop notifications)",
            bool(shutil.which("notify-send")),
            "part of most desktops (libnotify)",
        )
    )
    return checks


def cmd_setup(_args) -> int:
    print(console.section(f"tays Dictation ({__version__}) - setup check"))
    print()

    # A dev checkout gets the same stable path ./install.sh writes, so bare
    # `tays`, the panel add-on and the documented keybind resolve the same
    # way after setup (#638). Wire it before the checks so they report the
    # state setup leaves behind, not the state it found.
    wiring_outcome = wiring.wire_from_setup()
    if wiring_outcome["outcome"] == "wired":
        print(console.ok_line(f"stable launcher -> {wiring_outcome['link']}"))
    elif wiring_outcome["outcome"] == "already-wired":
        print(console.ok_line("stable launcher already points at this checkout"))
    elif wiring_outcome["outcome"] == "snapshot-present":
        print(
            console.info_line(
                "a source install is present — this"
                " checkout is not wired; run `tays use-checkout` to switch to it"
            )
        )
    elif wiring_outcome["outcome"] in ("foreign-link", "venv-unrunnable"):
        print(console.warn_line(wiring_outcome["detail"]))

    checks = runtime_checks()
    # The docs toolchain is a checkout-only requirement (#669): `make docs`
    # needs Ruby/Bundler, which no install route provides. Report it with
    # the other tools; the fixer below offers the consent-gated install.
    _docs = docs_setup.detect()
    if _docs.in_checkout:
        _docs_missing = docs_setup.gaps(_docs)
        checks.append(
            (
                "Docs build toolchain (Ruby + Bundler)",
                not _docs_missing,
                ""
                if not _docs_missing
                else "accept the docs fix offer below, or see"
                " docs/contributor-setup.md#build-and-preview-the-documentation",
            )
        )
    # A bare `tays` on PATH is the documented command for every install
    # route, including a dev checkout once setup wires it (#638): surface
    # a missing launcher here instead of letting `tays doctor`/`start`
    # fail with "command not found" and no explanation.
    _launcher = autostart.launcher_state()
    checks.append(
        (
            "tays command on PATH",
            _launcher["stable"] is not None or _launcher["on_path"],
            "no stable launcher at ~/.local/bin/tays — run `tays setup` from"
            " the checkout to wire it, or ./install.sh (source install)",
        )
    )

    print(console.section("Requirements"))
    for label, ok, hint in checks:
        for line in console.check_lines(ok, label, hint):
            print(line)

    # The input stack is the one gap the check list cannot fix by reading it
    # (#548): offer the shared fixer — consent-gated, every command printed
    # before it runs. --fix-input is explicit consent for unattended runs;
    # declining leaves today's behaviour (diagnostics + clipboard fallback)
    # with the printed commands as the manual remedy.
    from . import input_setup

    # A fixer returning 1 (declined, failed, or guidance-only) must reach
    # the shell: scripts and unattended runs cannot tell "fixed" from
    # "not fixed" from a success exit code.
    fix_failed = False
    if input_setup.gaps(input_setup.detect()):
        fix_failed = (
            fix_failed
            or input_setup.ensure_input(assume_yes=getattr(_args, "fix_input", False))
            != 0
        )

    # The GPU runtime is the next gap the check list cannot see (#559): a
    # card proves nothing — CTranslate2 dlopens libcublas at the first
    # decode (#553). Offer the same consent-gated fixer: NVIDIA gets the
    # locked runtime into the app's own environment, AMD gets printed
    # guidance (never a silent system install). --fix-gpu is explicit
    # consent for unattended runs; declining keeps the CPU fallback.
    from . import gpu_setup

    if gpu_setup.gaps(gpu_setup.detect()):
        fix_failed = (
            fix_failed
            or gpu_setup.ensure_gpu(assume_yes=getattr(_args, "fix_gpu", False)) != 0
        )

    # The docs toolchain is the next gap the check list surfaces but cannot
    # fix (#669): a bare `bundle: not found` was a poor first run for a docs
    # contributor, and no install route provides Ruby/Bundler. Same
    # consent-gated fixer; --fix-docs is explicit consent for unattended
    # runs; declining leaves `make docs` failing with the guard's message.
    if docs_setup.gaps(_docs):
        fix_failed = (
            fix_failed
            or docs_setup.ensure_docs(assume_yes=getattr(_args, "fix_docs", False)) != 0
        )

    # Optional engine tools (#1163): the shared torch chain is absent from a
    # light sync, and the sheet must never read all-clear while the three
    # torch engines cannot run. Same consent-gated fixer shape as GPU/docs;
    # --fix-tools is explicit consent for unattended runs.
    from . import torch_backend, toolchain

    if torch_backend.missing_deps():
        fix_failed = (
            fix_failed
            or toolchain.ensure_tools(assume_yes=getattr(_args, "fix_tools", False))
            != 0
        )

    # Configured-engine readiness: the optional torch-chain tools are a real
    # requirement — report them with the same shared hint the start preflight
    # uses (#288, #446), so setup never all-clears an engine that cannot run.
    # The model cache stays informational.
    print()
    print(console.section("Model"))
    cfg = system._config.load_config()
    engine = cfg.get("engine")
    if engine == "granite":
        from . import granite_asr

        if granite_asr.missing_deps():
            for line in console.check_lines(
                False, "Granite engine tools", granite_asr.tools_missing_message()
            ):
                print(line)
        label = granite_asr.model_label(cfg)
        cached = granite_asr.cached_granite(cfg.get("granite_model"))
        if cached is not None:
            print(console.ok_line(f"Granite model '{label}' is cached"))
        else:
            print(console.info_line(f"Granite model '{label}' not cached yet"))
            print(console.note("use `tays download` or the GUI Download button"))
    elif engine == "parakeet":
        from . import parakeet_asr

        if parakeet_asr.missing_deps():
            for line in console.check_lines(
                False, "Parakeet engine tools", parakeet_asr.tools_missing_message()
            ):
                print(line)
        label = parakeet_asr.model_label(cfg)
        cached = parakeet_asr.cached_parakeet(cfg.get("parakeet_model"))
        if cached is not None:
            print(console.ok_line(f"Parakeet model '{label}' is cached"))
        else:
            print(console.info_line(f"Parakeet model '{label}' not cached yet"))
            print(console.note("use `tays download` or the GUI Download button"))
    elif engine == "cohere":
        from . import cohere_asr

        if cohere_asr.missing_deps():
            for line in console.check_lines(
                False, "Cohere engine tools", cohere_asr.tools_missing_message()
            ):
                print(line)
        label = cohere_asr.model_label(cfg)
        cached = cohere_asr.cached_cohere(cfg.get("cohere_model"))
        if cached is not None:
            print(console.ok_line(f"Cohere model '{label}' is cached"))
        else:
            print(console.info_line(f"Cohere model '{label}' not cached yet"))
            print(console.note("use `tays download` or the GUI Download button"))
    else:
        model = cfg["model_name"]
        from .model_cache import cached_model_path

        if cached_model_path(model) is not None:
            print(console.ok_line(f"Whisper model '{model}' is cached"))
        else:
            print(console.info_line(f"Whisper model '{model}' not cached yet"))
            print(console.note("use `tays download` or the GUI Download button"))

    # Drop a sample config file if the user doesn't have one yet
    print()
    print(console.section("Configuration"))
    ucfg = system._config.user_config_path()
    if not ucfg.is_file():
        try:
            ucfg.parent.mkdir(parents=True, exist_ok=True)
            ucfg.write_text(bundled_sample_text(), encoding="utf-8")
            print(console.ok_line(f"wrote sample config -> {ucfg}"))
            print(console.note("(edit it to change model, device, lag, phrases, …)"))
        except OSError as e:
            print(console.warn_line(f"could not write sample config: {e}"))
    else:
        print(console.ok_line(f"config present -> {ucfg}"))

    # Seed every corrections surface with its worked sample (#868, round 2:
    # the maintainer asked six times for samples visible at first run — a
    # default install used to seed nothing, because the default config names
    # no corrections file). Each surface's target is the path the config
    # names or — when it names none — the file's natural home next to the
    # config, which is also the path the Settings boxes offer. An absent
    # file is created from the bundled sample; a 0-byte leftover is refilled
    # (an empty file carries no user content, so seeding it destroys
    # nothing); a file with content is never rewritten.
    written = 0
    for key, sample_name in _CORRECTION_SAMPLES.items():
        label = key.removesuffix("_file").replace("_", " ")
        configured = str(cfg.get(key, "") or "").strip()
        targets = (
            [Path(configured).expanduser()]
            if configured
            else [ucfg.parent / _CORRECTION_DEFAULT_NAMES[key]]
        )
        text = _bundled_sample(sample_name)
        if text is None:
            print(console.warn_line(f"could not find the {label} sample"))
            continue
        for target in targets:
            exists = target.is_file()
            empty = exists and target.stat().st_size == 0
            if exists and not empty:
                continue
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
                written += 1
                if empty:
                    print(
                        console.ok_line(
                            f"refilled empty {label} file with its sample -> {target}"
                        )
                    )
                else:
                    print(console.ok_line(f"wrote {label} sample -> {target}"))
            except OSError as e:
                print(console.warn_line(f"could not write {label} sample: {e}"))
    if written == 0:
        print(console.ok_line(f"corrections files in place -> {ucfg.parent}"))
    else:
        print(console.note("(worked samples — edit them, then point the matching"))
        print(
            console.note(
                " setting at one to enable it: `hotwords_file`,"
                " `cleanup_rules_file`, `replacements_file`, …)"
            )
        )

    # The tray icon is the always-present surface on every desktop (issue
    # #207): make sure the login autostart entry matches the setting
    # (default: on), so the icon is there from first install. Disabling
    # hides the entry (Hidden=true), which also shadows a system-wide
    # entry a package shipped.
    print()
    print(console.section("Desktop integration"))
    if not _gui_extra_available():
        # The tray icon and the Monitor menu entry both launch the GUI,
        # which a core-only install cannot run: writing entries for it
        # would only degrade at login (#590).
        print(
            console.info_line(
                "GUI extra not installed — skipping the tray autostart"
                " and desktop menu entries"
            )
        )
        print(
            console.note(
                "(install it with pip install 'tays[gui]',"
                " or `uv sync --extra gui` in a source checkout)"
            )
        )
    else:
        notice = autostart.provenance_notice(sys.executable)
        if notice:
            print(console.warn_line(notice))

        try:
            if system._config.load_config().get("tray_visible", True):
                p = autostart.enable(sys.executable)
                if p is None:
                    print(
                        console.ok_line(
                            f"tray icon autostart: skipped —"
                            f" the package's system entry"
                            f" {autostart.system_tray_entry()} owns login"
                        )
                    )
                else:
                    print(console.ok_line(f"tray icon autostart -> {p}"))
                    print(
                        console.note(
                            "(turn it off in the settings window, Settings > Desktop)"
                        )
                    )
            else:
                autostart.disable()
                print(console.info_line("tray icon disabled (tray_visible = false)"))
        except OSError as e:
            print(console.warn_line(f"could not write the tray autostart entry: {e}"))

        # The desktop menu entry (issue #269) opens the Monitor window and
        # is independent of the tray icon: users who turn the tray off
        # still need a way to start the application.
        try:
            entry, icon = autostart.install_app_entry()
            if entry is None:
                print(
                    console.ok_line(
                        f"desktop menu entry: skipped —"
                        f" the package's system entry"
                        f" {autostart.system_app_entry()} exists"
                    )
                )
            else:
                print(console.ok_line(f"desktop menu entry -> {entry}"))
                if icon is None:
                    print(
                        console.note(
                            "(the app icon could not be installed; the menu"
                            " shows a generic icon)"
                        )
                    )
        except OSError as e:
            print(console.warn_line(f"could not write the desktop menu entry: {e}"))

        # The panel add-on for this desktop (#633): KDE gets the Plasma
        # applet, GNOME the Shell extension — both drive the CLI, so they
        # belong to the same desktop-integration pass as the autostart
        # and menu entries. --no-addons opts out.
        if wiring_outcome["outcome"] in ("foreign-link", "venv-unrunnable"):
            # The add-on would drive a launcher that does not resolve —
            # installing it would only place a dead surface (#638).
            print(
                console.warn_line(
                    "skipping the panel add-on — no working `tays` on PATH to drive it"
                )
            )
        elif not getattr(_args, "no_addons", False):
            from . import addons

            desktop = addons.detect_desktop()
            if desktop is None:
                print(
                    console.info_line(
                        "no KDE Plasma or GNOME desktop detected"
                        " — skipping the panel add-on"
                    )
                )
            else:
                try:
                    addons.print_result(addons.install_for(desktop))
                except (OSError, ValueError) as e:
                    print(
                        console.warn_line(
                            f"could not install the {desktop} add-on: {e}"
                        )
                    )

    print()
    print(console.section("Next steps"))
    print(
        "  Keybind: bind your Dictation key to a *toggle* (press to start, press again to stop)."
    )
    print(
        "    Run `tays keybind` for copy-paste steps for your desktop (KDE/GNOME/Sway/…)."
    )
    print()
    print(
        f"  Then just try:  {console.paint('tays start', 'bold')}   (or: tays status)"
    )
    if getattr(_args, "download_model", False):
        return cmd_download(argparse.Namespace(model=None)) or (1 if fix_failed else 0)
    return 1 if fix_failed else 0


def _bundled_sample(name: str) -> str | None:
    """A shipped sample file (``default.toml``, ``hotwords.example.txt``)
    from the package data, so seeding works identically from a checkout,
    pipx, or wheel install (#580). Falls back to the source checkout's
    ``config/`` copy when the package data is absent (e.g. a bare src
    tree); None when neither exists."""
    try:
        from importlib.resources import files

        resource = files("type_as_you_speak") / "data" / name
        if resource.is_file():
            return resource.read_text(encoding="utf-8")
    except (ModuleNotFoundError, OSError, ValueError):
        pass
    return _checkout_sample(name)


def _checkout_sample(name: str) -> str | None:
    """The source checkout's ``config/`` copy of a sample file, when this
    process runs from a checkout. None in an installed layout."""
    checkout = Path(__file__).resolve().parents[2] / "config" / name
    if checkout.is_file():
        return checkout.read_text(encoding="utf-8")
    return None


def _gui_extra_available() -> bool:
    """Whether the optional `gui` extra (PySide6 + tomlkit) is importable,
    so the tray and Monitor entries setup writes can actually launch."""
    import importlib.util

    return all(
        importlib.util.find_spec(name) is not None for name in ("PySide6", "tomlkit")
    )


def sample_config_text() -> str:
    lines = ["# tays Dictation — sample config", ""]
    for key, val in system._config.DEFAULTS.items():
        if isinstance(val, list):
            lines.append(f"{key} = [")
            lines += [f"    {v!r}," for v in val]
            lines.append("]")
        elif isinstance(val, bool):
            lines.append(f"{key} = {str(val).lower()}")
        else:
            lines.append(f"{key} = {val!r}")
    return "\n".join(lines) + "\n"


def bundled_sample_text() -> str:
    """The text every seeding surface writes: the shipped sample —
    comments and all — with the generated all-keys text as the fallback
    when the bundle is not installed. One owner, because the reset
    button, `tays setup` and a first GUI save must write the same file
    shape (#807)."""
    return _bundled_sample("default.toml") or sample_config_text()


# The corrections surfaces with a bundled worked sample (#868): the config
# key that names the file and the sample it seeds from. The setup seeding
# loop and the GUI's creation pre-population both read through this one
# table, so the two cannot drift apart (#807: one owner).
_CORRECTION_SAMPLES = {
    "hotwords_file": "hotwords.example.txt",
    "hallucination_tails_file": "hallucination-tails.example.txt",
    "cleanup_fillers_file": "cleanup-fillers.example.txt",
    "cleanup_rules_file": "cleanup-rules.example.txt",
    "replacements_file": "replacements.example.txt",
    "voice_commands_file": "voice-commands.example.txt",
}

# The natural home for each corrections file when the config names none
# (#868 round 2): next to the settings file, the same path the GUI offers
# in the file row (gui_settings._CORRECTIONS ``default_file``). Setup seeds
# these on first install so the Settings boxes show worked entries from the
# first run; the GUI test suite pins the same names on its side.
_CORRECTION_DEFAULT_NAMES = {
    "hotwords_file": "hotwords.txt",
    "hallucination_tails_file": "hallucination-tails.txt",
    "cleanup_fillers_file": "cleanup-fillers.txt",
    "cleanup_rules_file": "cleanup-rules.txt",
    "replacements_file": "replacements.txt",
    "voice_commands_file": "voice-commands.txt",
}


def bundled_correction_sample(key: str) -> str:
    """The bundled worked sample for a corrections surface (#868): the
    format header plus worked starter lines, written wherever the product
    creates the file so a created file never starts empty and teaches the
    format. Same package-data/checkout resolution as the hotwords seeding
    (#580); empty when the surface is unknown or the bundle is not
    installed."""
    name = _CORRECTION_SAMPLES.get(key)
    return (_bundled_sample(name) if name else None) or ""


# Back-compat: the cli re-export hub still publishes the private name, and
# tests patch it directly (#698 — public name is the definition now).
_sample_config_text = sample_config_text


def cmd_download(_args) -> int:
    """Fetch a model for offline dictation — for the configured engine, or
    `--engine` when given. `--cleanup` fetches the optional session-end
    cleanup model instead (#455 — not an engine; its own download path).
    The engine registry owns the per-engine download
    path (issue #274 step 5); the exit codes are the shared contract
    (0 ok, 1 failed, 2 disk full, 3 unavailable, 4 validation failed)."""
    if getattr(_args, "cleanup", False):
        from .cleanup_model import download_command
        from .model_cache import CLI_STATUS

        result = download_command(force=getattr(_args, "force", False))
        return CLI_STATUS.get(result, result)

    from . import engines

    cfg = system._config.load_config()
    engine = getattr(_args, "engine", None) or cfg.get("engine")
    if engine not in engines.names():
        console.fail(
            f"unknown engine {engine!r} (available: {', '.join(engines.names())})"
        )
        return 2
    model = getattr(_args, "model", None)
    if model is None:
        # The per-engine default lives in a per-engine key; resolve it from
        # the freshly loaded config here (the provider closures fall back
        # to their own import-time defaults for in-process callers).
        if engine == "granite":
            model = cfg.get("granite_model")
        elif engine == "parakeet":
            model = cfg.get("parakeet_model")
        elif engine == "cohere":
            model = cfg.get("cohere_model")
        else:
            model = cfg["model_name"]
    from .model_cache import CLI_STATUS

    result = engines.download(engine, model, force=getattr(_args, "force", False))
    return CLI_STATUS.get(result, result)


MODELS = [
    ("tiny.en", "75 MB", "fastest, weakest - quick drafts or very low power"),
    ("base.en", "145 MB", "light and fast, noticeably rougher accuracy"),
    ("small.en", "484 MB", "good everyday balance - the default for most people"),
    ("medium.en", "1.5 GB", "very good accuracy; best quality-per-size for English"),
    ("large-v3-turbo", "1.6 GB", "top-tier accuracy and still fast; needs more VRAM"),
    ("large-v3", "3 GB", "highest accuracy, slowest and heaviest"),
]

# Back-compat: the cli re-export hub still publishes the private name (#698).
_MODELS = MODELS


def _print_models_whisper(cfg) -> int:
    cur = cfg["model_name"]
    print(f"Current model: {cur}\n")
    print(f"  {'MODEL':16} {'SIZE':>8}   notes")
    print("  " + "-" * 60)
    for name, size, note in MODELS:
        mark = "   * (current)" if name == cur else ""
        print(f"  {name:16} {size:>8}   {note}{mark}")
    print("\n  Change it:")
    print("    per run:     tays start --model <name>")
    print(
        '    permanently: model_name = "<name>"   in   ~/.config/type-as-you-speak/config.toml'
    )
    print("  (The .en models are English-only: fastest and most accurate for English.)")
    return 0


def _print_models_granite(cfg) -> int:
    from . import granite_asr

    cur = str(cfg.get("granite_model")).strip().lower()
    print(f"Engine: granite - current model: {cur}\n")
    print(f"  {'SIZE':8} {'MODEL':<48} notes")
    print("  " + "-" * 76)
    for name, repo in granite_asr.GRANITE_SIZES.items():
        size, note = granite_asr.GRANITE_INFO.get(
            name.lower(), ("-", "see the model card on huggingface.co")
        )
        mark = "   * (current)" if name.lower() == cur else ""
        print(f"  {name:8} {repo:<48} {note}{mark}")
    print("\n  Change it:")
    print("    per run:     tays start --engine granite")
    print('    permanently: engine = "granite"  +  granite_model = "<size>"')
    print("                 in   ~/.config/type-as-you-speak/config.toml")
    print(f"  Granite needs the [granite] extra. {granite_asr.tools_hint()}")
    return 0


def _print_models_parakeet(cfg) -> int:
    from . import parakeet_asr

    cur = str(cfg.get("parakeet_model")).strip().lower()
    print(f"Engine: parakeet - current model: {cur}\n")
    print(f"  {'SIZE':8} {'MODEL':<48} notes")
    print("  " + "-" * 76)
    for name, repo in parakeet_asr.PARAKEET_MODELS.items():
        size, note = parakeet_asr.PARAKEET_INFO.get(
            name.lower(), ("-", "see the model card on huggingface.co")
        )
        mark = "   * (current)" if name.lower() == cur else ""
        print(f"  {name:8} {repo:<48} {note}{mark}")
    print("\n  Change it:")
    print("    per run:     tays start --engine parakeet")
    print('    permanently: engine = "parakeet"  +  parakeet_model = "<size>"')
    print("                 in   ~/.config/type-as-you-speak/config.toml")
    print(f"  Parakeet needs the [parakeet] extra. {parakeet_asr.tools_hint()}")
    return 0


def _print_models_cohere(cfg) -> int:
    from . import cohere_asr

    cur = str(cfg.get("cohere_model")).strip().lower()
    print(f"Engine: cohere - current model: {cur}\n")
    print(f"  {'SIZE':8} {'MODEL':<48} notes")
    print("  " + "-" * 76)
    for name, repo in cohere_asr.COHERE_MODELS.items():
        size, note = cohere_asr.COHERE_INFO.get(
            name.lower(), ("-", "see the model card on huggingface.co")
        )
        mark = "   * (current)" if name.lower() == cur else ""
        print(f"  {name:8} {repo:<48} {note}{mark}")
    print("\n  Change it:")
    print("    per run:     tays start --engine cohere")
    print('    permanently: engine = "cohere"  +  cohere_model = "<size>"')
    print("                 in   ~/.config/type-as-you-speak/config.toml")
    print(f"  Cohere needs the [cohere] extra. {cohere_asr.tools_hint()}")
    return 0


def cmd_models(_args) -> int:
    """List the models for an engine — the configured one, or `--engine`.
    A pointer to the other engines keeps the switch discoverable."""
    from . import engines

    cfg = system._config.load_config()
    engine = getattr(_args, "engine", None) or cfg.get("engine")
    if engine not in engines.names():
        console.fail(
            f"unknown engine {engine!r} (available: {', '.join(engines.names())})"
        )
        return 2
    if engine == "granite":
        rc = _print_models_granite(cfg)
    elif engine == "parakeet":
        rc = _print_models_parakeet(cfg)
    elif engine == "cohere":
        rc = _print_models_cohere(cfg)
    else:
        rc = _print_models_whisper(cfg)
    others = [n for n in engines.names() if n != engine]
    if others:
        print(
            f"\n  Other engines: {', '.join(others)} - "
            f"list their models with 'tays models --engine <name>'"
        )
    return rc
