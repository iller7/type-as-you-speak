# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Keybind helper: detect the desktop environment, print copy-paste steps for
binding the Dictation key to `tays toggle` (KDE/GNOME/Sway/Hyprland/Xfce/
generic), and - on the desktops that let an app configure global shortcuts -
apply the binding the GUI recorded (issue #241). Self-contained — no other
cli module is needed."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

# ---- keybind helper -----------------------------------------------------------
_DE_ALIASES = {
    "kde": ("kde", "plasma"),
    "gnome": ("gnome",),
    "sway": ("sway",),
    "hyprland": ("hyprland",),
    "xfce": ("xfce",),
}


def _detect_de() -> str:
    """Best-guess desktop environment from the standard env vars."""
    raw = (
        os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION") or ""
    ).lower()
    raw = raw.replace("-", "").replace("_", "").replace(".", "")
    for de, names in _DE_ALIASES.items():
        if any(n in raw for n in names):
            return de
    return "generic"


def _is_launcher(path: str) -> bool:
    """True when path is an existing, executable file - a launcher a key
    binding can actually run."""
    return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)


def _toggle_launcher() -> tuple[str, str | None]:
    """The launcher path to bind, and a user-facing warning when the product
    had to guess a launcher that does not exist yet (issue #489).

    Lookup order: explicit TAYS override, then the shared resolver
    (``autostart.resolve_launcher`` — stable link first, then the
    installation-aware launcher next to the running interpreter, issue
    #573), then PATH. The first candidate that is an existing executable
    wins - a binding must never name a launcher that isn't there. The
    explicit TAYS override is reported as-is: the user chose that path.
    When nothing exists, the install.sh default is the last resort: the
    installer creates the launcher there, so the binding works once the
    install runs - and the warning says so plainly."""
    override = os.environ.get("TAYS")
    if override:
        return override, None
    from . import autostart

    resolved = autostart.resolve_launcher(sys.executable)
    if resolved is not None:
        return resolved, None
    found = shutil.which("tays")
    if found:
        return found, None
    default = os.path.expanduser("~/.local/bin/tays")
    return default, (
        "Warning: that launcher does not exist yet, so the binding does nothing\n"
        "until tays is installed (`./install.sh` from a source checkout, or a\n"
        "published package). The same binding works unchanged once the installer\n"
        "creates it."
    )


def _toggle_command() -> str:
    """The single command to bind to a key. `tays toggle` is self-sufficient
    — it restores a stripped environment itself — so bind the CLI directly.
    The launcher resolves to one that exists when possible; see
    _toggle_launcher (issue #489)."""
    exe, _warning = _toggle_launcher()
    return f"{exe} toggle"


def _plasma_version() -> int | None:
    """The KDE Plasma major version, or None when it cannot be probed
    (#885). `systemsettings --version` prints e.g. 'systemsettings 6.7.5'
    on current desktops, and the settings app ships with every standard
    Plasma install. Best-effort like this module's other probes: a missing
    tool, a timeout or unparseable output means 'unknown', and steps_for
    then prints steps that lead a stranger to the right page on either
    generation."""
    try:
        proc = _run(["systemsettings", "--version"])
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    parts = proc.stdout.split()
    if len(parts) < 2:
        return None
    head = parts[1].split(".")[0]
    try:
        return int(head)
    except ValueError:
        return None


_KEYBIND_STEPS = {
    "kde": (
        "1. System Settings → **Keyboard** → **Global Shortcuts** → **Custom Shortcuts**.\n"
        "2. **Add New…** → **Global/Window Shortcut** (name it “Dictation”).\n"
        "3. **Shortcut** tab → *Record Shortcut* → press {combo_press}.\n"
        "   It's a *run-command* binding, so it won't type into your window.\n"
        "4. **Action** tab → **Run command/URL** → paste:\n\n"
        "         {cmd}\n\n"
        "5. OK / Apply. Done — one press starts, the next stops."
    ),
    "gnome": (
        "GNOME has no built-in “run command” shortcut — install the "
        "**Custom Shortcut** extension (GNOME Extensions site), then add:\n"
        "  • Command:  {cmd}\n"
        "  • Shortcut: {combo_short}\n"
        "It's a run-command binding, so nothing gets typed into your window."
    ),
    "sway": (
        "In your Sway config (usually `~/.config/sway/config`), add:\n\n"
        "         {bindsym_line}\n\n"
        "then reload with `swaymsg reload`."
    ),
    "hyprland": (
        "In your Hyprland config — `~/.config/hypr/hyprland.lua` on 0.57+, "
        "`~/.config/hypr/hyprland.conf` on older releases — add:\n\n"
        "         {hypr_line}\n\n"
        "then `hyprctl reload`."
    ),
    "xfce": (
        "In **Settings → Keyboard → Application Shortcuts**, click **Add**, "
        "press {combo_press}, and set the command to:\n\n"
        "         {cmd}\n\n"
        "OK. One press starts, the next stops."
    ),
    "generic": (
        "Any environment that can run a command on a key press — bind this "
        "command to your Dictation key:\n\n"
        "         {cmd}\n\n"
        "Examples: **OpenLogi** (Logi devices) → set the key's action to *Run "
        "Shell Command* with the above; your compositor's global hotkey; or a "
        "global-hotkey tool. It's a run-command binding, so it won't type into "
        "your window. Press once to start, again to stop."
    ),
}

# Plasma 6 moved global shortcuts out of the Keyboard page into a standalone
# "Shortcuts" entry with a different add-flow (verified on 6.7.5: the Keyboard
# KCM has no shortcuts subsection; the shortcut module is kcm_keys/"Shortcuts"
# and its add menu offers "Add new command or script") (#885). _KDE5_NOTE names
# the legacy page for the unprobeable fallback, so a detection failure still
# leads a stranger to the right one.
_KDE_STEPS_6 = (
    "1. System Settings → **Shortcuts** (on Plasma 6 this is a standalone "
    "entry — not under Keyboard; the search box finds it).\n"
    "2. **Add New** → **Add new command or script**.\n"
    "3. In the dialog:\n"
    "     • Command:  {cmd}\n"
    "     • Name:     Dictation\n"
    "     • Shortcut: {combo_press}\n"
    "   It's a *run-command* binding, so it won't type into your window.\n"
    "4. Save / OK. Done — one press starts, the next stops."
)

_KDE5_NOTE = (
    "\n\n(No standalone “Shortcuts” entry? That means Plasma 5: the page is "
    "Keyboard → **Global Shortcuts** → **Custom Shortcuts** → **Add New…** "
    "→ **Global/Window Shortcut**, where you record the shortcut and set the "
    "run-command action.)"
)


# ---- push-to-talk pair (issue #432) ------------------------------------------------
# Hold-to-talk as an alternative to the toggle: bind `<exe> start` to the key
# press and `<exe> stop` to its release. Only the desktops whose shortcut
# mechanism delivers key *release* events can express the pair - Sway
# (bindsym --release) and Hyprland (bindr / the Lua release flag). The
# run-command shortcuts of KDE, GNOME, XFCE and generic environments fire on
# key press only, with no release event, so the pair stays toggle-only there
# (verified platform input, issue #432). The toggle remains the default.

_PAIR_STEPS = {
    "sway": (
        "In your Sway config (usually `~/.config/sway/config`), bind the "
        "press and the release of the same key:\n\n"
        "         {bindsym_press}\n"
        "         {bindsym_release}\n\n"
        "then reload with `swaymsg reload`.\n\n"
        "Caveat: if another key is pressed during the hold, Sway may not fire "
        "the release binding - `tays stop` (or `tays toggle`) then ends the "
        "session."
    ),
    "hyprland": (
        "In your Hyprland config — `~/.config/hypr/hyprland.lua` on 0.57+, "
        "`~/.config/hypr/hyprland.conf` on older releases — bind the pair:\n\n"
        "         {hypr_press}\n"
        "         {hypr_release}\n\n"
        "then `hyprctl reload`."
    ),
}

_PAIR_NOTE = (
    "This desktop's shortcuts run a command on key *press* only - no release "
    "event is delivered - so a press/release (hold-to-talk) pair cannot be "
    "expressed here. Keep the toggle: one press starts, the next stops."
)

_PAIR_NOTE_GENERIC = (
    _PAIR_NOTE + "\n\nOn X11 an app-side key grab could express hold-to-talk (press "
    "starts, release stops); this app does not grab keys itself, so the "
    "toggle below stays the mode."
)


# ---- combo conversion (issue #241) ----------------------------------------------
# The GUI recorder stores Qt's portable notation ("Ctrl+Shift+M", "Meta+M" -
# Qt spells the Super key "Meta"). Each desktop names the same combo in its
# own keyspec dialect; the mappings below follow each desktop's documented
# syntax (XFCE's xfconf custom-shortcut channel, sway's bindsym keyspecs,
# Hyprland's bind syntax - hyprlang before 0.57, Lua's hl.bind after it).

# The desktops an app can write a binding to. KDE and GNOME have no
# supported app-write path (KDE's hotkey store is a daemon registration
# flow, GNOME needs an extension), so they stay guidance-only.
APPLY_DES = ("xfce", "sway", "hyprland")

_QT_MODS = ("Ctrl", "Shift", "Alt", "Meta")


def _split_combo(combo: str) -> tuple[list[str], str]:
    """'Ctrl+Shift+M' -> (['Ctrl', 'Shift'], 'M'). Unknown modifier tokens
    are dropped by _known_mods, so a stray token never reaches a keyspec."""
    if ", " in combo:
        raise ValueError("Record a single key combination, not a sequence")
    parts = [p for p in combo.split("+") if p]
    if not parts:
        return [], ""
    return parts[:-1], parts[-1]


def _known_mods(tokens: list[str]) -> list[str]:
    return [t for t in tokens if t in _QT_MODS]


def combo_to_xfce(combo: str) -> str:
    """Qt combo -> XFCE keyspec: '<Primary><Shift>m' (channel
    xfce4-keyboard-shortcuts, property /commands/custom/<keyspec>)."""
    mods, key = _split_combo(combo)
    table = {"Ctrl": "<Primary>", "Shift": "<Shift>", "Alt": "<Alt>", "Meta": "<Super>"}
    prefix = "".join(table[m] for m in _known_mods(mods))
    return prefix + _xfce_key(key)


def _xfce_key(token: str) -> str:
    if len(token) == 1:
        return token.lower()
    return {"Del": "Delete", "Space": "space"}.get(token, token)


def combo_to_sway(combo: str) -> str:
    """Qt combo -> sway bindsym keyspec: 'Ctrl+Shift+m' (Super is Mod4)."""
    mods, key = _split_combo(combo)
    table = {"Ctrl": "Ctrl", "Shift": "Shift", "Alt": "Alt", "Meta": "Mod4"}
    parts = [table[m] for m in _known_mods(mods)]
    parts.append(_sway_key(key))
    return "+".join(parts)


def _sway_key(token: str) -> str:
    if len(token) == 1:
        return token.lower()
    return {"Del": "Delete", "Space": "space"}.get(token, token)


def combo_to_hyprland(combo: str, lua: bool) -> str:
    """Qt combo -> Hyprland key string. 0.57+ configures binds in Lua
    ('SUPER + SHIFT + Q'); older releases use hyprlang's
    'bind = SUPER SHIFT, Q, ...'. Modifiers are upper-cased in both;
    key names take their XKB keysym form (the documented 'segment after
    XKB_KEY_' rule: Tab, Print, Delete)."""
    mods, key = _split_combo(combo)
    table = {"Ctrl": "CTRL", "Shift": "SHIFT", "Alt": "ALT", "Meta": "SUPER"}
    parts = [table[m] for m in _known_mods(mods)]
    parts.append(_hypr_key(key))
    if lua:
        return " + ".join(parts)
    return " ".join(parts[:-1]) + ", " + parts[-1]


def _hypr_key(token: str) -> str:
    if len(token) == 1:
        return token.upper()
    return {"Del": "Delete", "Space": "space", "Return": "Return", "Tab": "Tab"}.get(
        token, token
    )


def _lua_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _hypr_example_line(combo: str, cmd: str, release: bool = False) -> str:
    """The example line in whichever Hyprland config format exists on this
    machine: Lua on 0.57+ (hyprland.lua), hyprlang on older releases
    (hyprland.conf). `release` switches the bind to the key-release event -
    hyprlang's bindr, Lua's documented `release` flag (issue #432)."""
    base = Path.home() / ".config" / "hypr"
    if (base / "hyprland.lua").is_file():
        flags = ", { release = true }" if release else ""
        return (
            f'hl.bind("{combo_to_hyprland(combo, lua=True)}", '
            f'hl.dsp.exec_cmd("{_lua_escape(cmd)}"){flags})'
        )
    bind = "bindr" if release else "bind"
    return f"{bind} = {combo_to_hyprland(combo, lua=False)}, exec, {cmd}"


def steps_for(
    de: str | None = None, combo: str | None = None, cmd: str | None = None
) -> str:
    """The copy-paste steps, personalised with the recorded combo when one
    is known (issue #241): the GUI's guidance dialog and `tays keybind`
    print the same text, so the words never drift between the surfaces."""
    de = (de or _detect_de()).lower()
    if de not in _KEYBIND_STEPS:
        de = "generic"
    template = _KEYBIND_STEPS[de]
    if de == "kde":
        # The steps depend on the Plasma generation (#885): 6.x and newer use
        # the standalone Shortcuts entry, 5.x the Keyboard page, and an
        # unprobeable version gets the current steps plus the legacy note.
        major = _plasma_version()
        if major is None:
            template = _KDE_STEPS_6 + _KDE5_NOTE
        elif major >= 6:
            template = _KDE_STEPS_6
    cmd = cmd or _toggle_command()
    example = combo or "Ctrl+M"
    return template.format(
        cmd=cmd,
        combo_press=(
            f"**{combo}**"
            if combo
            else "your key or combo (e.g. `Ctrl+M`, or a single key)"
        ),
        combo_short=(f"`{combo}`" if combo else "your key/combo (e.g. `Ctrl+M`)"),
        bindsym_line=f"bindsym {combo_to_sway(example)} exec {cmd}",
        hypr_line=_hypr_example_line(example, cmd),
    )


def pair_steps_for(
    de: str | None = None, combo: str | None = None, exe: str | None = None
) -> str:
    """The push-to-talk steps (issue #432): the start/stop command pair for
    the desktops that deliver key release events (Sway, Hyprland); the
    feasibility note for the run-command desktops, where the pair cannot be
    expressed and the toggle stays the mode. `exe` is the launcher the pair
    binds - `<exe> start` on press, `<exe> stop` on release."""
    de = (de or _detect_de()).lower()
    exe = exe or _toggle_launcher()[0]
    if de not in _PAIR_STEPS:
        return _PAIR_NOTE_GENERIC if de == "generic" else _PAIR_NOTE
    start, stop = f"{exe} start", f"{exe} stop"
    example = combo or "Ctrl+M"
    if de == "sway":
        keyspec = combo_to_sway(example)
        return _PAIR_STEPS[de].format(
            bindsym_press=f"bindsym {keyspec} exec {start}",
            bindsym_release=f"bindsym --release {keyspec} exec {stop}",
        )
    return _PAIR_STEPS[de].format(
        hypr_press=_hypr_example_line(example, start),
        hypr_release=_hypr_example_line(example, stop, release=True),
    )


def _instructed_line(line: str) -> bool:
    """True for the ``instructed`` key line of a monitor.conf section —
    QSettings writes ``instructed=value``, a hand edit may space it."""
    stripped = line.lstrip()
    if not stripped.startswith("instructed"):
        return False
    rest = stripped[len("instructed") :].lstrip()
    return rest[:1] in ("=", ":")


def _record_instructed(cmd: str) -> None:
    """Record the command this route just instructed the user to bind
    (issue #566): ``tays doctor`` checks that the launcher it names still
    exists, so a binding orphaned by a removal is reported instead of
    dying silently on every press. Desktop chrome and best-effort — the
    record is written line-wise so every line that is not ours survives
    byte-for-byte (the GUI writes this file with QSettings), and an
    unreadable or unwritable config never breaks the printed steps."""
    if not cmd or "\n" in cmd or "\r" in cmd:
        return
    try:
        from .config import monitor_conf_path

        path = monitor_conf_path()
        lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    except OSError:
        return
    header = "[dictation]"
    start = next((i for i, ln in enumerate(lines) if ln.strip() == header), None)
    if start is None:
        if lines:
            lines.append("")
        lines += [header, f"instructed={cmd}"]
    else:
        end = next(
            (
                i
                for i in range(start + 1, len(lines))
                if lines[i].lstrip().startswith("[")
            ),
            len(lines),
        )
        existing = next(
            (i for i in range(start + 1, end) if _instructed_line(lines[i])), None
        )
        if existing is not None:
            lines[existing] = f"instructed={cmd}"
        else:
            lines.insert(start + 1, f"instructed={cmd}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        return


def cmd_keybind(args) -> int:
    de = (args.de or _detect_de()).lower()
    if de not in _KEYBIND_STEPS:
        de = "generic"
    exe, warning = _toggle_launcher()
    if getattr(args, "push_to_talk", False):
        # Hold-to-talk (issue #432): the start/stop pair where the desktop
        # delivers release events; everywhere else the note says why the pair
        # cannot be expressed and the toggle steps follow.
        print("Bind the pair to your Dictation key (push-to-talk: hold the key")
        print("to talk, release it to stop):\n")
        print(f"    press    -> {exe} start")
        print(f"    release  -> {exe} stop\n")
        if warning:
            print(f"{warning}\n")
        print(f"### {de.upper()} ###\n")
        print(pair_steps_for(de=de, exe=exe))
        if de not in _PAIR_STEPS:
            print()
            print(steps_for(de=de, cmd=f"{exe} toggle"))
        print(
            "\n(The toggle stays the default - `tays keybind` without "
            "--push-to-talk prints it.)"
        )
        # Record the press leg (issue #576): doctor checks the launcher the
        # instructed binding names, and a push-to-talk user whose launcher
        # disappears must be flagged just like a toggle user.
        _record_instructed(f"{exe} start")
        return 0
    cmd = f"{exe} toggle"
    _record_instructed(cmd)
    print(
        "Bind this command to your Dictation key (a *toggle*: press to start, "
        "press again to stop):\n"
    )
    print(f"    {cmd}\n")
    if warning:
        print(f"{warning}\n")
    print(f"### {de.upper()} ###\n")
    print(steps_for(de=de, cmd=cmd))
    print(
        "\n(Use `tays keybind --de <kde|gnome|sway|hyprland|xfce|generic>` to target a specific one.)"
    )
    return 0


# ---- applying the binding (issue #241) -------------------------------------------
# XFCE stores custom shortcuts in its settings daemon (xfconf); Sway and
# Hyprland read key binds from their config files. The config-file writes
# are marker-guarded: the block is replaced on the next apply, never
# duplicated, and user content around it is never touched. A missing tool
# or config file is a user-facing message, never an exception.


def apply_binding(
    combo: str, de: str | None = None, cmd: str | None = None
) -> tuple[bool, str]:
    """Bind the recorded combo on the desktop that supports app-written
    shortcuts. Returns (ok, message) - the message is user-facing feedback."""
    de = (de or _detect_de()).lower()
    cmd = cmd or _toggle_command()
    if de == "xfce":
        return _apply_xfce(combo, cmd)
    if de == "sway":
        return _apply_sway(combo, cmd)
    if de == "hyprland":
        return _apply_hyprland(combo, cmd)
    return False, f"{de} has no app-writable shortcut store - use the steps instead."


def _run(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=15)


def _apply_xfce(combo: str, cmd: str) -> tuple[bool, str]:
    keyspec = combo_to_xfce(combo)
    try:
        proc = _run(
            [
                "xfconf-query",
                "-c",
                "xfce4-keyboard-shortcuts",
                "-p",
                f"/commands/custom/{keyspec}",
                "-s",
                cmd,
                "--create",
                "--type",
                "string",
            ]
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"Could not run xfconf-query: {e}"
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return False, f"xfconf-query failed: {detail or proc.returncode}"
    return True, f"Dictation key {combo} bound on XFCE - applied now."


_MARKER = "tays dictation key"


def _replace_block(path: Path, comment: str, line: str) -> None:
    """Upsert the marker-guarded block in path: replace it when the markers
    are there, append otherwise - so saving twice never duplicates the
    binding, and user content around the block is never touched."""
    begin = f"{comment} {_MARKER}"
    end = f"{comment} end {_MARKER}"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.strip() == begin), None)
    stop = None
    if start is not None:
        stop = next(
            (i for i, ln in enumerate(lines) if i > start and ln.strip() == end), None
        )
    if start is not None and stop is not None:
        lines[start : stop + 1] = [begin, line, end]
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend([begin, line, end])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _apply_sway(combo: str, cmd: str) -> tuple[bool, str]:
    path = Path.home() / ".config" / "sway" / "config"
    if not path.is_file():
        return False, (
            f"No Sway config at {path} - the app won't create one. "
            "Use the steps (tays keybind)."
        )
    try:
        _replace_block(path, "#", f"bindsym {combo_to_sway(combo)} exec {cmd}")
        proc = _run(["swaymsg", "reload"])
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"Config updated, but reloading Sway failed: {e}"
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return False, (
            f"Config updated, but `swaymsg reload` failed: {detail}"
            " - run it yourself or log in again."
        )
    return True, f"Dictation key {combo} bound on Sway - applied now."


def _apply_hyprland(combo: str, cmd: str) -> tuple[bool, str]:
    base = Path.home() / ".config" / "hypr"
    lua, conf = base / "hyprland.lua", base / "hyprland.conf"
    if lua.is_file():
        path, comment = lua, "--"
        line = (
            f'hl.bind("{combo_to_hyprland(combo, lua=True)}", '
            f'hl.dsp.exec_cmd("{_lua_escape(cmd)}"))'
        )
    elif conf.is_file():
        path, comment = conf, "#"
        line = f"bind = {combo_to_hyprland(combo, lua=False)}, exec, {cmd}"
    else:
        return False, (
            "No Hyprland config (~/.config/hypr/hyprland.lua or "
            ".conf) - the app won't create one. Use the steps."
        )
    try:
        _replace_block(path, comment, line)
        proc = _run(["hyprctl", "reload"])
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"Config updated, but reloading Hyprland failed: {e}"
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return False, (
            f"Config updated, but `hyprctl reload` failed: {detail}"
            " - run it yourself or log in again."
        )
    return True, f"Dictation key {combo} bound on Hyprland - applied now."
