# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The bug-report bundle (#970): one self-contained text file a user adds to a
GitHub issue so a maintainer can troubleshoot without a live machine.

The bundle converges on `tays debug`'s collectors (#867) — one source for the
diagnostic content — under a bug-report header. What rides:

  * the version / build / install facts,
  * the system-and-environment dataset (state dir, desktop integration, the
    doctor readiness report, the status report, config-vs-disk, caches) —
    embedded through their own renderers, never re-implemented,
  * the #965-gated log-derived parts: the normalised signature inventory and
    the recent raw log tails,
  * an optional failure context (a classified category, never raw text).

Privacy: every section is a product-generated fact — counts, normalised
signatures, file metadata, the doctor/status reports (debug's contract: never
dictated text, audio, hotwords or credentials). The raw tails ride the session
log's own sanitisation (keys and states, never values); a list file contributes
only its path/size fact, never its words. The #965 diagnostics switch gates the
log-derived parts (signature inventory + raw tails); the system facts always
ride, so a report is useful even with diagnostics off.

The issue is the repository's own bug template (`.github/ISSUE_TEMPLATE/bug.yml`),
opened prefilled: the Environment field is filled from the machine's facts and
the reporter writes their description in the form's own required field. The
bundle rides the form's diagnostics field — pasted from the clipboard, which
:func:`submit_bundle` fills; the saved file is the no-clipboard fallback — and
the template applies its own ``bug`` label. (Drag-and-drop file upload is a
GitHub comment-box behaviour, not an issue-form one, so it is never offered.)
The web form is the route (maintainer decision, #970): the reporter submits on
GitHub, where they write issues anyway, and no gh dependency stands between a
broken machine and a filed report.

The bundle is plain text by construction: console colour is suppressed for the
assembly so a terminal run never embeds ANSI codes in the file. Read-only —
nothing is written into the state or config dirs. Handing the bundle to GitHub
(the prefilled form + the clipboard) is :func:`submit_bundle`'s job.
"""

import os
import platform
import shutil
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from . import (
    __version__,
    config,
    debug,
    doctor,
    logs,
    state_files,
    status,
    wiring,
)

# How many recent lines of each state log the raw-tails section carries.
DEFAULT_TAIL_LINES = 200

# The log family the raw tails cover — debug's canonical names, one source.
_LOG_NAMES = debug._LOG_NAMES


def _distro_name(path: Path = Path("/etc/os-release")) -> str:
    """The distro fact bug.yml's Environment field asks for: PRETTY_NAME
    from os-release. Read-only, and a missing file degrades to 'unknown' —
    the report files on any Linux, and the fact is named, never guessed."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return "unknown"
    for line in text.splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip().strip('"')
    return "unknown"


def _environment_lines(rep: dict) -> list[str]:
    """The auto-filled Environment field, mirroring bug.yml's description:
    distro/version, desktop, Wayland or X11, install method, tays version,
    Python version, CPU/GPU and model. Every fact comes from an existing
    collector — doctor's report, wiring, platform — nothing re-probed here."""
    desktop = rep.get("desktop") or {}
    device = rep.get("device") or {}
    model = rep.get("model") or {}
    install = wiring.report()
    build = install.get("build")
    where = install.get("install_path") or "unknown"
    if build:
        method = f"{where} (source checkout, build {build})"
    else:
        method = f"{where} (packaged install)"
    lines = [
        f"- Distro: {_distro_name()}",
        f"- Desktop: {desktop.get('de') or 'unknown'} ({desktop.get('session') or 'unknown'})",
        f"- Install method: {method}",
        f"- tays version: {__version__}",
        f"- Python: {platform.python_version()}",
        f"- GPU: {device.get('gpu') or 'none detected'}",
    ]
    cpu = status._cpu_name()
    if cpu:
        lines.append(f"- CPU: {cpu}")
    lines.append(f"- Model: {model.get('engine', '?')} {model.get('model', '?')}")
    return lines


def _header_lines(rep: dict, *, failure_context, diagnostics_on: bool) -> list[str]:
    install = rep.get("install") or {}
    build = install.get("build")
    version_token = f"{rep['version']} · {build}" if build else str(rep["version"])
    return [
        "tays bug report",
        "==============",
        f"App:         tays Dictation {version_token}",
        f"Install:     {install.get('install_path') or '—'}",
        f"Generated:   {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"Context:     {'after failure' if failure_context else 'manual'}",
        f"Diagnostics: {'on' if diagnostics_on else 'off'}",
    ]


def _system_lines(state_dir, cfg: dict, rep: dict) -> list[str]:
    """The system-and-environment dataset, assembled from debug's collectors
    and the doctor/status renderers."""
    lines = ["-- State dir --"]
    lines += debug._state_dir_lines(state_dir)
    lines += ["", "-- Desktop integration --"]
    lines += debug._desktop_lines()
    lines += ["", "-- Readiness report (tays doctor) --"]
    lines += doctor._render(rep).splitlines()
    lines += ["", "-- Session state (tays status) --"]
    status_lines, _rc = status._status_human()
    lines += status_lines
    lines += ["", "-- Config vs disk --"]
    lines += debug._config_lines(cfg, state_dir)
    lines += ["", "-- Caches --"]
    lines += debug._cache_lines(cfg)
    return lines


def _raw_tail_lines(state_dir, count: int) -> list[str]:
    """The recent lines of each state log, verbatim — the session log's own
    sanitisation is the privacy contract here (keys and states, never values)."""
    lines: list[str] = []
    for name in _LOG_NAMES:
        lines.append(f"--- {name} (last {count}) ---")
        data = logs._read_log(state_dir / name)
        if data is None:
            lines.append("(missing or unreadable)")
            continue
        tail = logs._tail_lines(data, count)
        lines += tail if tail else ["(empty)"]
    return lines


def _section(title: str, lines: list[str]) -> str:
    return f"== {title} ==\n" + "\n".join(lines)


def build_bundle(
    *,
    failure_context: str | None = None,
    tail_lines: int = DEFAULT_TAIL_LINES,
    include_raw_tails: bool = True,
    rep: dict | None = None,
) -> str:
    """The bug-report bundle as one plain-text string. Read-only, pure
    assembly: no state or config write, no network. ``include_raw_tails=False``
    drops the bulkiest section (the recent raw log lines) when a caller has to
    fit the bundle under a size ceiling — the signature inventory and system
    facts still ride. ``rep`` is a pre-built doctor report: a caller that
    needs the same report for other sections (the issue's Environment field)
    passes it in so the probes run once, not twice."""
    cfg = config.load_config()
    state_dir = state_files.state_dir()
    rep = rep if rep is not None else doctor._report()
    diagnostics_on = bool(cfg["diagnostics"])

    # The bundle is a file artifact: render plain regardless of the caller's
    # terminal, so a TTY run never embeds ANSI codes (console's NO_COLOR rule).
    prev_no_color = os.environ.get("NO_COLOR")
    os.environ["NO_COLOR"] = "1"
    try:
        blocks = [
            "\n".join(
                _header_lines(
                    rep, failure_context=failure_context, diagnostics_on=diagnostics_on
                )
            )
        ]
        blocks.append(
            _section("System and environment", _system_lines(state_dir, cfg, rep))
        )
        if diagnostics_on:
            blocks.append(
                _section(
                    "Diagnostic log summary (normalised)",
                    debug._signature_lines(state_dir),
                )
            )
            if include_raw_tails:
                blocks.append(
                    _section("Recent log lines", _raw_tail_lines(state_dir, tail_lines))
                )
        else:
            blocks.append(
                "Diagnostic log content is not included — the #965 diagnostics "
                "master switch is off."
            )
        if failure_context:
            blocks.append(_section("Failure context", [failure_context]))
        return "\n\n".join(blocks) + "\n"
    finally:
        if prev_no_color is None:
            os.environ.pop("NO_COLOR", None)
        else:
            os.environ["NO_COLOR"] = prev_no_color


# ---------------------------------------------------------------- submission
# The bundle is a file; getting it to GitHub is the last step. The route
# (maintainer decision, #970): open the repository's bug issue FORM, prefilled,
# and let the reporter submit it on GitHub — the place they write issues
# anyway. Why this route:
#
#   * GitHub's issue forms accept query parameters named after each field's
#     id, so the title and the auto-collected Environment field ride the URL
#     (bug.yml: environment). The reporter's description is theirs to write,
#     in the form's own required field — no in-app form duplicating GitHub's.
#   * The bundle is far too big for a URL (GitHub 414s well before 64 KB), so
#     it rides the clipboard: the reporter pastes it into the diagnostics
#     field. The saved file is the no-clipboard fallback (open it, copy,
#     paste). Drag-and-drop file upload is a GitHub comment-box behaviour,
#     not an issue-form one, so it is never offered — the paste path is the
#     one that always works, and it leads.
#   * The template applies its own ``bug`` label.
#
# No backend, no token handling, no network from the app itself beyond opening
# the reporter's browser — and no gh dependency: the route works for everyone.

ISSUE_REPO = "iller7/type-as-you-speak"


def default_bundle_path() -> Path:
    """The bundle's home when --output is not given: the working directory,
    timestamped so repeat reports never overwrite each other."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Path.cwd() / f"tays-bug-report-{stamp}.txt"


def _issue_title() -> str:
    """The form's title default: bug.yml declares none, so the app offers a
    standing one the reporter can edit — even a minimal submit stays
    identifiable."""
    return f"Bug report — tays Dictation {__version__}"


def _web_issue_url(env_lines: list[str]) -> str:
    """The bug form's URL, prefilled field by field: GitHub's issue forms take
    query parameters named after each field's id (bug.yml: environment) plus
    title. The reporter's description is not prefilled — it is theirs to
    write, in the form's own required field. No labels parameter: the template
    applies its own ``bug`` label (an explicit one would REPLACE it)."""
    params = {
        "template": "bug.yml",
        "title": _issue_title(),
        "environment": "\n".join(env_lines),
    }
    return f"https://github.com/{ISSUE_REPO}/issues/new?" + urlencode(params)


def _open_browser(url: str) -> bool:
    try:
        return bool(webbrowser.open(url))
    except webbrowser.Error:
        return False


# Clipboard tools, in preference order (Wayland then X11). Each is fed the
# bundle on stdin; the ones that fork to serve the selection are run with the
# pipes detached so this call returns as soon as the copy is handed off.
_CLIPBOARD_TOOLS = (
    ["wl-copy"],
    ["xclip", "-selection", "clipboard"],
    ["xsel", "--clipboard", "--input"],
)


def _copy_to_clipboard(text: str) -> bool:
    """Best-effort clipboard copy so the diagnostics field is a single paste,
    never a manual file hunt. True when a tool took the text; False when none
    is available (headless), and the caller falls back to naming the file."""
    for cmd in _CLIPBOARD_TOOLS:
        if not shutil.which(cmd[0]):
            continue
        try:
            done = subprocess.run(
                cmd,
                input=text,
                text=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if done.returncode == 0:
            return True
    return False


def submit_bundle(*, output=None, failure_context=None) -> dict:
    """Package the diagnostic bundle and hand it to GitHub (#970): save the
    bundle, copy it to the clipboard, and open the repository's bug form
    prefilled with the title and the environment. The reporter describes the
    problem in the form and pastes the diagnostics (already on the clipboard)
    into its diagnostics field, then submits — the route works for everyone,
    with no gh dependency. This is the ONE implementation the CLI and the GUI
    both call. It blocks on subprocess / clipboard / browser, so the GUI runs
    it on the QThreadPool and renders the result, while the CLI calls it
    directly and prints.

    Returns a result dict:
      route: "web" (the prefilled form opened) | "error" (the bundle could
             not be written)
      url: the prefilled form URL (web), else None
      path: the local bundle file, else None on a write error
      clipboard: whether the bundle is on the clipboard
      browser_opened: whether the form opened
      detail: the error reason (error route only)
    """
    # The doctor report is probed once: the bundle embeds it and the
    # Environment field reads it from the same facts.
    rep = doctor._report()
    bundle = build_bundle(failure_context=failure_context, rep=rep)
    out = Path(output) if output else default_bundle_path()
    try:
        out.write_text(bundle, encoding="utf-8")
    except OSError as error:
        return {
            "route": "error",
            "url": None,
            "path": None,
            "clipboard": False,
            "browser_opened": False,
            "detail": f"cannot write the bug-report bundle: {error}",
        }

    env_lines = _environment_lines(rep)
    clipboard_ok = _copy_to_clipboard(bundle)
    url = _web_issue_url(env_lines)
    return {
        "route": "web",
        "url": url,
        "path": out,
        "clipboard": clipboard_ok,
        "browser_opened": _open_browser(url),
        "detail": "",
    }


def next_steps(result: dict) -> str:
    """What the reporter does to finish the report — the ONE source both
    surfaces render (the CLI prints it, the GUI's status label shows it), so
    the wording cannot drift between them. Plain language, naming the form's
    real fields, and paste leads: the diagnostics are already on the
    clipboard, so finishing is three concrete steps, not a file hunt. (The
    saved file is named explicitly only in the no-clipboard branch, where it
    is the paste source.)"""
    if result["clipboard"]:
        step2 = (
            "Your diagnostics are already on your clipboard — click the "
            "form's 'Sanitised diagnostics' box and paste (Ctrl+V)"
        )
    else:
        step2 = (
            f"Open the saved file ({result['path']}), select all its text, "
            "copy it, and paste it into the form's 'Sanitised diagnostics' box"
        )
    return (
        "To finish filing the report:\n"
        "  1. In the form, describe the problem in the 'Steps, expected "
        "result and actual result' box.\n"
        f"  2. {step2}.\n"
        "  3. Press 'Submit new issue'."
    )


def cmd_bug_report(args) -> int:
    """`tays bug-report` — the CLI surface over :func:`submit_bundle`: save
    the diagnostics file, open the prefilled bug form, and print what the
    reporter does next. Exit 0 when the user has what they need — this is a
    report, never a verdict; exit 1 only when the file could not be written."""
    result = submit_bundle(output=getattr(args, "output", None))
    if result["route"] == "error":
        print(f"tays: {result['detail']}", file=sys.stderr)
        return 1
    print(f"Saved your diagnostic report:\n  {result['path']}")
    if result["browser_opened"]:
        print(
            "\nThe bug report form is open in your browser, with your system "
            "details already filled in."
        )
    else:
        print("\nNo browser opened. Open the bug report form yourself:")
        print(f"  {result['url']}")
    print(f"\n{next_steps(result)}")
    return 0
