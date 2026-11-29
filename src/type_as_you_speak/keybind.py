# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Keybind helper: detect the desktop environment and print copy-paste steps
for binding the Dictation key to `tays toggle` (KDE/GNOME/Sway/Hyprland/Xfce/
generic). Self-contained — no other cli module is needed."""
import os
import shutil

# ---- keybind helper -----------------------------------------------------------
_DE_ALIASES = {
    "kde":      ("kde", "plasma"),
    "gnome":    ("gnome",),
    "sway":     ("sway",),
    "hyprland": ("hyprland",),
    "xfce":     ("xfce",),
}


def _detect_de() -> str:
    """Best-guess desktop environment from the standard env vars."""
    raw = (os.environ.get("XDG_CURRENT_DESKTOP")
           or os.environ.get("DESKTOP_SESSION") or "").lower()
    raw = raw.replace("-", "").replace("_", "").replace(".", "")
    for de, names in _DE_ALIASES.items():
        if any(n in raw for n in names):
            return de
    return "generic"


def _toggle_command() -> str:
    """The single command to bind to a key. `tays toggle` is self-sufficient
    — it restores a stripped environment itself — so bind the CLI directly.
    Lookup order: explicit TAYS override, PATH, the install.sh default."""
    exe = (os.environ.get("TAYS")
           or shutil.which("tays")
           or os.path.expanduser("~/.local/bin/tays"))
    return f"{exe} toggle"


_KEYBIND_STEPS = {
    "kde": (
        "1. System Settings → **Keyboard** → **Global Shortcuts** → **Custom Shortcuts**.\n"
        "2. **Add New…** → **Global/Window Shortcut** (name it “Dictation”).\n"
        "3. **Shortcut** tab → *Record Shortcut* → press your key or combo (e.g. `Ctrl+M`,\n"
        "   or a single key). It's a *run-command* binding, so it won't type into your window.\n"
        "4. **Action** tab → **Run command/URL** → paste:\n\n"
        "         {cmd}\n\n"
        "5. OK / Apply. Done — one press starts, the next stops."
    ),
    "gnome": (
        "GNOME has no built-in “run command” shortcut — install the **Custom Shortcut**\n"
        "extension (GNOME Extensions site), then add:\n"
        "  • Command:  {cmd}\n"
        "  • Shortcut: your key/combo (e.g. `Ctrl+M`)\n"
        "It's a run-command binding, so nothing gets typed into your window."
    ),
    "sway": (
        "In your Sway config (usually `~/.config/sway/config`), add:\n\n"
        "         bindsym ctrl+m exec {cmd}\n\n"
        "then reload with `swmsg -reload`."
    ),
    "hyprland": (
        "In your Hyprland config (`~/.config/hypr/hyprland.conf`), add:\n\n"
        "         bind = CTRL + M, exec, {cmd}\n\n"
        "then `hyprctl reload`."
    ),
    "xfce": (
        "In **Settings → Keyboard → Application Shortcuts**, click **Add**, press your\n"
        "key/combo, and set the command to:\n\n"
        "         {cmd}\n\n"
        "OK. One press starts, the next stops."
    ),
    "generic": (
        "Any environment that can run a command on a key press — bind this command to\n"
        "your Dictation key:\n\n"
        "         {cmd}\n\n"
        "Examples: **OpenLogi** (Logi devices) → set the key's action to *Run Shell\n"
        "Command* with the above; your compositor's global hotkey; or a global-hotkey\n"
        "tool. It's a run-command binding, so it won't type into your window. Press\n"
        "once to start, again to stop."
    ),
}


def cmd_keybind(args) -> int:
    de = (args.de or _detect_de()).lower()
    if de not in _KEYBIND_STEPS:
        de = "generic"
    cmd = _toggle_command()
    print("Bind this command to your Dictation key (a *toggle*: press to start,")
    print("press again to stop):\n")
    print(f"    {cmd}\n")
    print(f"### {de.upper()} ###\n")
    print(_KEYBIND_STEPS[de].format(cmd=cmd))
    print("\n(Use `tays keybind --de <kde|gnome|sway|hyprland|xfce|generic>` to target a specific one.)")
    return 0
