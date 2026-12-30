# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""#970: the bug-report bundle — one self-contained text file a user adds to a
GitHub issue.

The pins here are the acceptance criteria: the bundle carries the version and
the system facts (doctor/status/config/state-dir), the recent raw log tails,
the #965 diagnostics switch gates the log-derived parts (tails + signature
inventory) while system facts always ride, the bundle never carries list-file
contents (a hotwords file's words stay out — only its path/size fact), and an
optional failure context is included when given. Privacy mirrors debug's
contract: product-generated facts only, never dictated text, audio, hotwords
or credentials.

The route (maintainer decision, #970): the repository's bug issue form
(.github/ISSUE_TEMPLATE/bug.yml), opened prefilled — GitHub's issue forms
take query parameters named after each field's id, so the title and the
auto-filled Environment field ride the URL. The full bundle is far too big
for a URL (GitHub 414s well before 64 KB), so it rides the clipboard — the
reporter pastes it into the form's diagnostics field (drag-and-drop file
upload is a GitHub comment-box behaviour, not an issue-form one, so it is
never offered); the saved file is the no-clipboard fallback. The reporter
describes the problem in the form's own required field and submits.
The template applies its own ``bug`` label. No gh dependency: the route
works for everyone.
"""

from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from type_as_you_speak import __version__, bug_report, cli, debug, state_files


def _write_config(tmp_path: Path, text: str) -> None:
    cfg_dir = tmp_path / "cfg" / "type-as-you-speak"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "config.toml").write_text(text, encoding="utf-8")


def _state() -> Path:
    d = state_files.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _bundle(monkeypatch, **kwargs) -> str:
    # The desktop section shells out to pgrep; keep the world hermetic like
    # the debug tests do.
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    return bug_report.build_bundle(**kwargs)


def _rep() -> dict:
    """A doctor-report stand-in for the environment-field pins: the facts the
    Environment section reads, without the real machine's probes."""
    return {
        "desktop": {"de": "kde", "session": "wayland"},
        "device": {"gpu": "NVIDIA GeForce RTX 5090"},
        "model": {"engine": "whisper", "model": "medium.en"},
    }


def test_bundle_carries_version_and_system_facts(monkeypatch, tmp_path):
    _write_config(tmp_path, "")  # defaults — diagnostics on
    _state()
    out = _bundle(monkeypatch)
    # The header names the app version.
    assert __version__ in out
    # doctor's readiness report is embedded through its own renderer.
    assert "Strict offline" in out
    # The state-dir listing is present.
    assert "State dir" in out or "state dir" in out.lower()


def test_bundle_includes_raw_log_tails_when_diagnostics_on(monkeypatch, tmp_path):
    _write_config(tmp_path, "")  # diagnostics defaults on
    state = _state()
    (state / "live.log").write_text(
        "2026-12-29T10:00:05 [live] typed (+1337 chars)\n", encoding="utf-8"
    )
    out = _bundle(monkeypatch)
    # The raw tail carries the actual recent line (normalisation would strip
    # the number from the signature inventory, but not from the raw tail).
    assert "+1337 chars" in out
    assert "live.log" in out


def test_bundle_gates_log_content_when_diagnostics_off(monkeypatch, tmp_path):
    _write_config(tmp_path, "diagnostics = false\n")
    state = _state()
    (state / "live.log").write_text(
        "2026-12-29T10:00:05 [live] typed (+1337 chars)\n", encoding="utf-8"
    )
    out = _bundle(monkeypatch)
    # The raw tail and the signature inventory are log-derived — both gated.
    assert "+1337 chars" not in out
    assert "Diagnostic log summary" not in out
    assert "Recent log lines" not in out
    # The switch is named as a fact, and system facts still ride.
    assert "off" in out.lower()
    assert "Strict offline" in out


def test_bundle_never_carries_list_file_contents(monkeypatch, tmp_path):
    # A hotwords file's words are user content: only its path/size fact may
    # ride, never the words.
    sentinel = "ZEBRAFISH-SENTINEL-WORD"
    hw = tmp_path / "hotwords.txt"
    hw.write_text(f"{sentinel}\n", encoding="utf-8")
    _write_config(tmp_path, f'hotwords_file = "{hw}"\n')
    _state()
    out = _bundle(monkeypatch)
    assert sentinel not in out
    # The path-like setting is reported (a path, not content).
    assert "hotwords_file" in out


def test_bundle_carries_failure_context(monkeypatch, tmp_path):
    _write_config(tmp_path, "")
    _state()
    out = _bundle(monkeypatch, failure_context="session failed: audio source died")
    assert "session failed: audio source died" in out
    assert "Failure context" in out


# ---------------------------------------------------------------- CLI + routes


def test_bug_report_parser_registered_and_wired():
    parser = cli.build_parser()
    args = parser.parse_args(["bug-report"])
    assert args.func is bug_report.cmd_bug_report
    assert args.output is None
    args = parser.parse_args(["bug-report", "--output", "/tmp/x.txt"])
    assert args.output == "/tmp/x.txt"


def test_cmd_bug_report_saves_bundle_and_opens_the_prefilled_form(
    monkeypatch, tmp_path, capsys
):
    _write_config(tmp_path, "")
    _state()
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    # Hermetic: never touch the real clipboard or browser from a test.
    monkeypatch.setattr(bug_report, "_copy_to_clipboard", lambda text: True)
    opened = []
    monkeypatch.setattr(
        bug_report, "_open_browser", lambda url: opened.append(url) or True
    )
    out = tmp_path / "b.txt"
    rc = bug_report.cmd_bug_report(SimpleNamespace(output=str(out)))
    captured = capsys.readouterr().out
    assert rc == 0
    # The bundle was written: header + version.
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert "tays bug report" in text and __version__ in text
    # The repo's bug issue FORM opened (template=bug.yml).
    assert opened
    assert opened[0].startswith(
        "https://github.com/iller7/type-as-you-speak/issues/new"
    )
    assert "template=bug.yml" in opened[0]
    # The instructions are plain and concrete (#970 desktop-QA finding: the
    # old "drag the bundle file" wording was unfollowable): the saved file is
    # named by its path, the steps are numbered, the form's real fields are
    # quoted, and PASTE leads (the diagnostics are on the clipboard).
    assert "Saved your diagnostic report" in captured
    assert str(out) in captured
    assert "1." in captured and "2." in captured and "3." in captured
    assert "Steps, expected result and actual result" in captured
    assert "Sanitised diagnostics" in captured
    assert "Submit new issue" in captured
    assert "clipboard" in captured
    # The drag claim is gone: drag-and-drop file upload is documented for
    # GitHub's comment box, not the issue-form fields — never offer it.
    assert "drag" not in captured.lower()


def test_next_steps_lead_with_paste_and_name_the_saved_file():
    """The shared next-steps copy (the CLI prints it, the GUI status shows
    it): one implementation so the wording cannot drift. Paste leads — the
    diagnostics are already on the clipboard — and the no-clipboard branch
    names the saved file explicitly."""
    clipboard = bug_report.next_steps({"clipboard": True, "path": "/tmp/b.txt"})
    assert "clipboard" in clipboard
    assert "paste" in clipboard.lower()
    assert "Sanitised diagnostics" in clipboard
    assert "Steps, expected result and actual result" in clipboard
    assert "Submit new issue" in clipboard
    # The clipboard branch need not name the file (it is a paste, not a hunt).
    assert "drag" not in clipboard.lower()

    no_clip = bug_report.next_steps({"clipboard": False, "path": "/tmp/b.txt"})
    assert "/tmp/b.txt" in no_clip
    assert "Sanitised diagnostics" in no_clip
    assert "drag" not in no_clip.lower()


def test_submit_bundle_result_contract_web(monkeypatch, tmp_path):
    _write_config(tmp_path, "")
    _state()
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    monkeypatch.setattr(bug_report, "_copy_to_clipboard", lambda text: True)
    monkeypatch.setattr(bug_report, "_open_browser", lambda url: True)
    out = tmp_path / "b.txt"
    res = bug_report.submit_bundle(output=str(out))
    assert res["route"] == "web"
    assert res["clipboard"] is True
    assert res["browser_opened"] is True
    assert res["url"].startswith("https://github.com/")
    assert res["path"] == out


def test_submit_bundle_error_when_the_write_fails(monkeypatch, tmp_path):
    _write_config(tmp_path, "")
    _state()
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    bad = tmp_path / "adir"  # a directory cannot be written as a file
    bad.mkdir()
    res = bug_report.submit_bundle(output=str(bad))
    assert res["route"] == "error"
    assert res["path"] is None


# ------------------------------------------------------- the prefilled form


def test_web_route_url_prefills_title_and_environment(monkeypatch, tmp_path):
    """GitHub's issue forms take query parameters named after each field's id
    (bug.yml: environment) plus title — the form opens with those already
    filled. The reporter's description is NOT prefilled (it is theirs to
    write), and no labels parameter rides (the template applies its own bug
    label; an explicit one would replace it)."""
    _write_config(tmp_path, "")
    _state()
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    monkeypatch.setattr(bug_report, "_distro_name", lambda: "TestDistro 1.0")
    monkeypatch.setattr(bug_report, "_copy_to_clipboard", lambda text: True)
    monkeypatch.setattr(bug_report, "_open_browser", lambda url: True)
    res = bug_report.submit_bundle(output=str(tmp_path / "b.txt"))
    parsed = urlparse(res["url"])
    params = parse_qs(parsed.query)
    assert parsed.path.endswith("/issues/new")
    assert params["template"] == ["bug.yml"]
    assert "Bug report" in params["title"][0]
    env = params["environment"][0]
    assert "TestDistro 1.0" in env
    assert "Distro:" in env and "Python:" in env
    # The reporter's description and the labels are deliberately absent.
    assert "reproduce" not in params
    assert "labels" not in params


def test_environment_lines_carry_every_template_field(monkeypatch):
    monkeypatch.setattr(bug_report, "_distro_name", lambda: "Fedora Linux 43")
    lines = bug_report._environment_lines(_rep())
    text = "\n".join(lines)
    # bug.yml's Environment description: distro/version, desktop, Wayland or
    # X11, install method, tays version, Python version, CPU/GPU and model.
    assert "- Distro: Fedora Linux 43" in text
    assert "- Desktop: kde (wayland)" in text
    assert "- Install method:" in text
    assert f"- tays version: {__version__}" in text
    assert "- Python:" in text
    assert "- GPU: NVIDIA GeForce RTX 5090" in text
    assert "- Model: whisper medium.en" in text


def test_distro_name_parses_os_release(tmp_path):
    f = tmp_path / "os-release"
    f.write_text(
        'NAME="Arch Linux"\nPRETTY_NAME="Fedora Linux 43 (Workstation Edition)"\n',
        encoding="utf-8",
    )
    assert bug_report._distro_name(f) == "Fedora Linux 43 (Workstation Edition)"
    # A missing file is a named fact, not an error: the report files anywhere.
    assert bug_report._distro_name(tmp_path / "missing") == "unknown"


def test_submit_bundle_copies_the_bundle_to_the_clipboard(monkeypatch, tmp_path):
    """The bundle is too big for the URL, so it rides the clipboard for the
    diagnostics field — the copy carries the whole bundle, not a pointer."""
    _write_config(tmp_path, "")
    _state()
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    copied = []
    monkeypatch.setattr(
        bug_report, "_copy_to_clipboard", lambda text: copied.append(text) or True
    )
    monkeypatch.setattr(bug_report, "_open_browser", lambda url: True)
    bug_report.submit_bundle(output=str(tmp_path / "b.txt"))
    assert copied, "the clipboard copy must run"
    assert "tays bug report" in copied[0]  # the bundle's own header


def test_copy_to_clipboard_false_when_no_tool(monkeypatch):
    monkeypatch.setattr(bug_report.shutil, "which", lambda name: None)
    assert bug_report._copy_to_clipboard("x") is False


def test_build_bundle_can_drop_raw_tails(monkeypatch, tmp_path):
    _write_config(tmp_path, "")
    _state()
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    full = bug_report.build_bundle()
    trimmed = bug_report.build_bundle(include_raw_tails=False)
    assert "Recent log lines" in full
    assert "Recent log lines" not in trimmed
    # The high-value normalised inventory still rides the trimmed bundle.
    assert "Diagnostic log summary" in trimmed


def test_usage_docs_list_the_bug_report_command():
    for doc in ("docs/usage.md", "docs/fr/usage.md"):
        text = Path(doc).read_text(encoding="utf-8")
        assert "tays bug-report" in text, f"{doc} does not list the bug-report command"
