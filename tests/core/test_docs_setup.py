# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The shared docs-toolchain fixer (issue #669): detect, plan, apply — with
consent. The contract mirrors the input (#548) and GPU (#559) fixers: the
check is checkout-only, nothing runs without consent, every command is
printed before it runs, sudo appears only on the package step, and
declining leaves the system exactly as it was. The probes are patched so
the tests never touch the real machine."""

import subprocess
from types import SimpleNamespace

from type_as_you_speak import docs_setup


def _state(**overrides):
    base = dict(
        in_checkout=True,
        pm="apt-get",
        ruby_present=True,
        bundle_present=True,
        ruby_version="3.3.14",
        bundle_version="4.1.1",
        ruby_pin="3.3.14",
        bundler_pin="4.1.1",
        ruby_headers=True,
    )
    base.update(overrides)
    return docs_setup.DocsState(**base)


def _no_run(monkeypatch):
    """Make any subprocess call fail the test loudly."""

    def forbidden(*args, **kwargs):
        raise AssertionError(f"the fixer ran a command without consent: {args}")

    monkeypatch.setattr(docs_setup.subprocess, "run", forbidden)


def _fake_which(monkeypatch, names):
    monkeypatch.setattr(
        docs_setup.shutil,
        "which",
        lambda name: f"/usr/bin/{name}" if name in names else None,
    )


def _checkout(tmp_path):
    """A fake docs/ tree: Gemfile + the two pin files, as the repo has them."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "Gemfile").write_text('source "https://rubygems.org"\n', encoding="utf-8")
    (docs / ".ruby-version").write_text("3.3.14\n", encoding="utf-8")
    (docs / "Gemfile.lock").write_text(
        "GEM\n  remote: https://rubygems.org/\n  specs:\n\n"
        "PLATFORMS\n  ruby\n\nDEPENDENCIES\n\nBUNDLED WITH\n   4.1.1\n",
        encoding="utf-8",
    )
    return docs


def _stdin(monkeypatch, tty, answer=None):
    monkeypatch.setattr(docs_setup.sys.stdin, "isatty", lambda: tty)
    if answer is not None:
        monkeypatch.setattr("builtins.input", lambda prompt="": answer)


# ---- the checkout gate: an installed layout never requires it ---------------


def test_outside_a_checkout_the_toolchain_is_not_a_requirement():
    state = _state(
        in_checkout=False,
        pm=None,
        ruby_present=False,
        bundle_present=False,
        ruby_version=None,
        bundle_version=None,
        ruby_pin=None,
        bundler_pin=None,
    )
    assert docs_setup.gaps(state) == []
    assert docs_setup.plan(state) == []


def test_ensure_outside_a_checkout_changes_nothing(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(docs_setup, "detect", lambda: _state(in_checkout=False))
    assert docs_setup.ensure_docs() == 0
    assert capsys.readouterr().out == ""


def test_detect_without_a_gemfile_is_not_a_checkout(monkeypatch, tmp_path):
    monkeypatch.setattr(docs_setup, "CHECKOUT_GEMFILE", tmp_path / "docs" / "Gemfile")
    state = docs_setup.detect()
    assert state.in_checkout is False
    assert docs_setup.gaps(state) == []


# ---- detection: read-only facts --------------------------------------------


def test_detect_reads_versions_and_pins(monkeypatch, tmp_path):
    docs = _checkout(tmp_path)
    monkeypatch.setattr(docs_setup, "CHECKOUT_GEMFILE", docs / "Gemfile")
    _fake_which(monkeypatch, {"dnf", "apt-get", "ruby", "bundle"})
    hdr = tmp_path / "include"
    hdr.mkdir()
    (hdr / "ruby.h").write_text("/* ruby */\n", encoding="utf-8")

    def fake_run(argv, **kwargs):
        if argv[0] == "ruby" and len(argv) > 1 and argv[1] == "-rrbconfig":
            stdout = str(hdr).encode()
        elif argv[0] == "ruby":
            stdout = b"ruby 3.3.14 (2026-11-19 revision f4c37f481b) [x86_64-linux]\n"
        else:
            stdout = b"4.1.1\n"
        return SimpleNamespace(returncode=0, stdout=stdout, stderr=b"")

    monkeypatch.setattr(docs_setup.subprocess, "run", fake_run)
    state = docs_setup.detect()
    assert state.in_checkout is True
    assert state.pm == "dnf"  # probed first, like the input fixer
    assert state.ruby_present and state.bundle_present
    assert state.ruby_version == "3.3.14"
    assert state.bundle_version == "4.1.1"
    assert state.ruby_pin == "3.3.14"
    assert state.bundler_pin == "4.1.1"
    assert state.ruby_headers is True


def test_detect_reports_missing_headers(monkeypatch, tmp_path):
    """The runtime packages alone carry no ruby.h: native gems in the docs
    build fail to compile, so the probe must see the empty header dir."""
    docs = _checkout(tmp_path)
    monkeypatch.setattr(docs_setup, "CHECKOUT_GEMFILE", docs / "Gemfile")
    _fake_which(monkeypatch, {"apt-get", "ruby", "bundle"})
    hdr = tmp_path / "include"
    hdr.mkdir()  # the directory exists, ruby.h does not

    def fake_run(argv, **kwargs):
        if argv[0] == "ruby" and len(argv) > 1 and argv[1] == "-rrbconfig":
            stdout = str(hdr).encode()
        elif argv[0] == "ruby":
            stdout = b"ruby 4.0.10 (2026-11-19 revision a704b7cd95) [x86_64-linux]\n"
        else:
            stdout = b"4.1.1\n"
        return SimpleNamespace(returncode=0, stdout=stdout, stderr=b"")

    monkeypatch.setattr(docs_setup.subprocess, "run", fake_run)
    state = docs_setup.detect()
    assert state.ruby_headers is False
    gaps = docs_setup.gaps(state)
    assert any("Ruby headers" in g for g in gaps)
    steps = docs_setup.plan(state)
    assert len(steps) == 1
    assert steps[0].argv == ["apt-get", "install", "-y", "ruby-dev"]


def test_detect_degrades_on_failing_probes(monkeypatch, tmp_path):
    docs = _checkout(tmp_path)
    (docs / ".ruby-version").unlink()
    (docs / "Gemfile.lock").write_text("GEM\n  specs:\n", encoding="utf-8")
    monkeypatch.setattr(docs_setup, "CHECKOUT_GEMFILE", docs / "Gemfile")
    _fake_which(monkeypatch, {"apt-get", "ruby", "bundle"})

    def failing_run(argv, **kwargs):
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"")

    monkeypatch.setattr(docs_setup.subprocess, "run", failing_run)
    state = docs_setup.detect()
    assert state.pm == "apt-get"
    assert state.ruby_present and state.bundle_present  # which() still finds them
    assert state.ruby_version is None and state.bundle_version is None
    assert state.ruby_pin is None  # no .ruby-version in the tree
    assert state.bundler_pin is None  # no BUNDLED WITH in the lockfile
    assert docs_setup.gaps(state) == []  # presence is what counts


def test_detect_degrades_on_probe_errors(monkeypatch, tmp_path):
    docs = _checkout(tmp_path)
    monkeypatch.setattr(docs_setup, "CHECKOUT_GEMFILE", docs / "Gemfile")
    _fake_which(monkeypatch, {"apt-get", "ruby", "bundle"})

    def timeout_run(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, 10)

    monkeypatch.setattr(docs_setup.subprocess, "run", timeout_run)
    state = docs_setup.detect()
    assert state.ruby_version is None and state.bundle_version is None


def test_package_map_covers_both_distro_routes():
    # Names verified 2026-12-26: apt on Ubuntu 26.10, dnf per the Fedora
    # packages database. One package-manager call, like the input fixer.
    assert docs_setup.PACKAGE_MAP[("ruby", "apt-get")] == "ruby"
    assert docs_setup.PACKAGE_MAP[("bundle", "apt-get")] == "ruby-bundler"
    assert docs_setup.PACKAGE_MAP[("ruby", "dnf")] == "ruby"
    assert docs_setup.PACKAGE_MAP[("bundle", "dnf")] == "rubygem-bundler"


# ---- gaps and planning ------------------------------------------------------


def test_gaps_name_the_missing_tools_and_the_pins():
    gaps = docs_setup.gaps(
        _state(
            ruby_present=False,
            ruby_version=None,
            bundle_present=False,
            bundle_version=None,
        )
    )
    assert any("Ruby" in g and "3.3.14" in g for g in gaps)
    assert any("Bundler" in g and "4.1.1" in g for g in gaps)
    assert docs_setup.gaps(_state()) == []


def test_plan_is_one_package_call_with_sudo():
    steps = docs_setup.plan(
        _state(pm="apt-get", ruby_present=False, bundle_present=False)
    )
    assert len(steps) == 1
    step = steps[0]
    assert step.argv == ["apt-get", "install", "-y", "ruby", "ruby-bundler"]
    assert step.sudo is True


def test_plan_maps_only_the_missing_tool():
    steps = docs_setup.plan(_state(pm="dnf", bundle_present=False))
    assert len(steps) == 1
    assert steps[0].argv == ["dnf", "install", "-y", "rubygem-bundler"]


def test_plan_adds_the_headers_package_to_the_same_call():
    steps = docs_setup.plan(
        _state(ruby_present=False, bundle_present=False, ruby_headers=False)
    )
    assert len(steps) == 1
    assert steps[0].argv == [
        "apt-get",
        "install",
        "-y",
        "ruby",
        "ruby-bundler",
        "ruby-dev",
    ]


def test_plan_headers_only_uses_the_distro_development_package():
    steps = docs_setup.plan(_state(pm="dnf", ruby_headers=False))
    assert len(steps) == 1
    assert steps[0].argv == ["dnf", "install", "-y", "ruby-devel"]


def test_plan_guidance_without_a_package_manager():
    steps = docs_setup.plan(_state(pm=None, bundle_present=False))
    assert len(steps) == 1
    assert steps[0].argv is None
    assert "package manager" in steps[0].what


def test_plan_empty_when_ready():
    assert docs_setup.plan(_state()) == []


# ---- consent ----------------------------------------------------------------


def test_decline_leaves_the_system_untouched(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(docs_setup, "detect", lambda: _state(bundle_present=False))
    _stdin(monkeypatch, tty=True, answer="n")
    assert docs_setup.ensure_docs() == 1
    out = capsys.readouterr().out
    assert "Left unchanged" in out
    # The command was printed before the decline — every command, printed first.
    assert "apt-get install -y ruby-bundler" in out


def test_eof_on_the_prompt_is_a_decline(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(docs_setup, "detect", lambda: _state(bundle_present=False))
    _stdin(monkeypatch, tty=True)

    def raise_eof(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", raise_eof)
    assert docs_setup.ensure_docs() == 1
    assert "Left unchanged" in capsys.readouterr().out


def test_noninteractive_run_points_at_the_flag(monkeypatch, capsys):
    _no_run(monkeypatch)
    monkeypatch.setattr(docs_setup, "detect", lambda: _state(bundle_present=False))
    _stdin(monkeypatch, tty=False)
    assert docs_setup.ensure_docs() == 1
    out = capsys.readouterr().out
    assert "nothing was changed" in out
    assert "--fix-docs" in out


# ---- applying ---------------------------------------------------------------


def _fake_install(monkeypatch):
    ran = []

    def fake_run(argv, **kwargs):
        ran.append(list(argv))
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(docs_setup.subprocess, "run", fake_run)
    return ran


def test_consent_applies_the_plan_and_verifies(monkeypatch, capsys):
    states = [
        _state(bundle_present=False, bundle_version=None),
        _state(ruby_version="3.3.14", bundle_version="4.0.18"),
    ]
    monkeypatch.setattr(docs_setup, "detect", lambda: states.pop(0))
    _stdin(monkeypatch, tty=True, answer="y")
    ran = _fake_install(monkeypatch)
    assert docs_setup.ensure_docs() == 0
    assert len(ran) == 1
    assert "apt-get" in ran[0]  # sudo prefix only when not already root
    assert ran[0][-3:] == ["install", "-y", "ruby-bundler"]
    out = capsys.readouterr().out
    assert "3.3.14" in out and "4.0.18" in out
    assert "make docs" in out


def test_the_after_fix_report_names_a_version_that_misses_the_pin(monkeypatch, capsys):
    """#1162: the package-manager fix installs whatever the distro carries,
    which need not be the pin the gap line cited. The after-fix report must
    say so instead of a bare ✓ that reads as the pins being satisfied."""
    states = [
        _state(ruby_present=False, ruby_version=None),
        _state(ruby_version="4.0.10", bundle_version="4.0.20"),
    ]
    monkeypatch.setattr(docs_setup, "detect", lambda: states.pop(0))
    _stdin(monkeypatch, tty=True, answer="y")
    _fake_install(monkeypatch)
    assert docs_setup.ensure_docs() == 0
    out = capsys.readouterr().out
    assert "ruby 4.0.10 ≠ pinned 3.3.14" in out
    assert "bundler 4.0.20 ≠ pinned 4.1.1" in out
    assert "version manager" in out


def test_the_after_fix_report_is_silent_when_the_versions_match_the_pins(
    monkeypatch, capsys
):
    states = [
        _state(ruby_present=False, ruby_version=None),
        _state(ruby_version="3.3.14", bundle_version="4.1.1"),
    ]
    monkeypatch.setattr(docs_setup, "detect", lambda: states.pop(0))
    _stdin(monkeypatch, tty=True, answer="y")
    _fake_install(monkeypatch)
    assert docs_setup.ensure_docs() == 0
    assert "≠ pinned" not in capsys.readouterr().out


def test_assume_yes_applies_without_a_prompt(monkeypatch, capsys):
    states = [_state(ruby_present=False, ruby_version=None), _state()]
    monkeypatch.setattr(docs_setup, "detect", lambda: states.pop(0))
    _stdin(monkeypatch, tty=False)  # unattended: no tty, but explicit consent
    ran = _fake_install(monkeypatch)
    assert docs_setup.ensure_docs(assume_yes=True) == 0
    assert len(ran) == 1
    assert "apt-get" in ran[0]
    assert ran[0][-2:] == ["-y", "ruby"]


def test_a_failed_step_stops_the_plan(monkeypatch, capsys):
    states = [_state(bundle_present=False), _state(bundle_present=False)]
    monkeypatch.setattr(docs_setup, "detect", lambda: states.pop(0))
    ran = []

    def failing_run(argv, **kwargs):
        ran.append(list(argv))
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"E: could not lock\n")

    monkeypatch.setattr(docs_setup.subprocess, "run", failing_run)
    assert docs_setup.ensure_docs(assume_yes=True) == 1
    out = capsys.readouterr().out
    assert "the fix stopped here" in out
    assert len(ran) == 1


def test_a_step_that_could_not_run_stops_the_plan(monkeypatch, capsys):
    states = [_state(bundle_present=False), _state(bundle_present=False)]
    monkeypatch.setattr(docs_setup, "detect", lambda: states.pop(0))

    def exploding_run(argv, **kwargs):
        raise OSError("could not run the package manager")

    monkeypatch.setattr(docs_setup.subprocess, "run", exploding_run)
    assert docs_setup.ensure_docs(assume_yes=True) == 1
    assert "could not run" in capsys.readouterr().out


def test_the_after_fix_report_fails_while_headers_are_still_missing(
    monkeypatch, capsys
):
    """The ✓ is presence-and-headers: a fix that installed ruby and bundler
    but left the header dir empty must not report the toolchain ready."""
    states = [_state(ruby_headers=False), _state(ruby_headers=False)]
    monkeypatch.setattr(docs_setup, "detect", lambda: states.pop(0))
    _stdin(monkeypatch, tty=False)
    _fake_install(monkeypatch)
    assert docs_setup.ensure_docs(assume_yes=True) == 1
    assert "still missing" in capsys.readouterr().out


def test_guidance_route_changes_nothing_and_fails(monkeypatch, capsys):
    _no_run(monkeypatch)
    states = [
        _state(pm=None, bundle_present=False),
        _state(pm=None, bundle_present=False),
    ]
    monkeypatch.setattr(docs_setup, "detect", lambda: states.pop(0))
    assert docs_setup.ensure_docs() == 1
    out = capsys.readouterr().out
    assert "package manager" in out
    assert "still missing" in out
