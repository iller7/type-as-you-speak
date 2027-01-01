"""The ``setup`` requirement check, model table, download, and sample-config
helpers — previously the least-covered module. Exercises the real functions
with the external dependencies (PATH lookups, subprocess probes, the config
module) stubbed, so no real daemon, GPU, or user config is touched."""

import ctypes.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from type_as_you_speak import (
    addons,
    docs_setup,
    gpus,
    gpu_setup,
    setup,
    torch_backend,
)

ROOT = Path(__file__).resolve().parents[2]


def _env(monkeypatch, tmp_path, session, present, daemon_running=True, compatible=True):
    monkeypatch.setattr(setup, "_session", lambda: session)
    # A satisfied install has a stable launcher (#619); individual tests
    # override this to exercise the missing-launcher branch.
    monkeypatch.setattr(
        setup.autostart,
        "launcher_state",
        lambda: {"stable": str(tmp_path / ".local" / "bin" / "tays"), "on_path": True},
    )
    monkeypatch.setattr(
        setup.shutil,
        "which",
        lambda name: ("/bin/" + name) if name in present else None,
    )
    monkeypatch.setattr(
        ctypes.util,
        "find_library",
        lambda name: "/lib/libseccomp.so" if name == "seccomp" else None,
    )

    monkeypatch.setattr(setup.input_tools, "client_supported", lambda: compatible)
    monkeypatch.setattr(setup.input_tools, "daemon_reachable", lambda: daemon_running)
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {"engine": "whisper", "model_name": "small.en"},
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    # A leaked YDOTOOL_SOCKET (the app sets the session default in-process
    # elsewhere in the suite) would read as a user-configured socket.
    monkeypatch.delenv("YDOTOOL_SOCKET", raising=False)
    # cmd_setup writes the tray autostart entry (issue #207) and the desktop
    # menu entry + its icon (issue #269): keep them in the temp dir, never
    # the real ~/.config/autostart or ~/.local/share. HOME too: the entry
    # writers prefer a stable ~/.local/bin/tays (#565), so the real one
    # must never leak into a setup test.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    # A test HOME has no dev checkout (#638): the real current_checkout()
    # would find the test suite's own checkout and link tmp_path at it.
    # Installed-product behaviour is the default; checkout tests point it
    # at a fake tree instead.
    monkeypatch.setattr(setup.wiring, "current_checkout", lambda *a, **kw: None)
    # The GPU probes (#559) would otherwise read the real machine — a dev
    # box can carry both an NVIDIA and an AMD card.
    monkeypatch.setattr(gpu_setup, "detect", lambda: _no_gpu_state())
    # The docs-toolchain probe (#669) would otherwise read the real machine
    # through the shared shutil patch above — setup tests get a ready
    # toolchain by default; docs tests point it at a missing one.
    monkeypatch.setattr(docs_setup, "detect", lambda: _no_docs_state())
    # The optional engine chain (#1163) would otherwise read the real
    # machine's torch install — a CI host runs without it, and a setup test
    # must not change its verdict with the host's packages. Tests that
    # exercise the chain fixer point it at a missing chain themselves.
    monkeypatch.setattr(torch_backend, "missing_deps", lambda: [])


def _satisfied_tools():
    return {"ffmpeg", "pactl", "ydotool", "wl-copy", "notify-send"}


def _no_gpu_state(**overrides):
    """A gpu_setup.State with no cards (or lightly carded) — the default
    for setup tests, so the GPU probes never read the real machine. Card
    arguments follow test_gpu_setup's _probe convention: None = probed and
    saw nothing, a name = a confirmed card, a GpuProbe passes through
    (#784)."""
    base = dict(
        nvidia=None,
        amd=None,
        amd_usable=False,
        runtime_present=False,
        venv_python=None,
        native_package=False,
        uv=False,
        x86_64=False,
        lock_versions={},
    )
    base.update(overrides)

    def probe(value):
        if isinstance(value, gpus.GpuProbe):
            return value
        if value is None:
            return gpus.GpuProbe(gpus.ProbeState.NONE)
        return gpus.GpuProbe(gpus.ProbeState.FOUND, name=value)

    base["nvidia"] = probe(base["nvidia"])
    base["amd"] = probe(base["amd"])
    return gpu_setup.State(**base)


def _no_docs_state(**overrides):
    """A docs_setup.DocsState with the toolchain ready — the default for
    setup tests, so the docs probe never reads the real machine."""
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


# ---- _session: which display server ------------------------------------------


@pytest.mark.parametrize(
    "env,expected",
    [
        ({"WAYLAND_DISPLAY": "wayland-0"}, "wayland"),
        ({"XDG_SESSION_TYPE": "wayland"}, "wayland"),
        ({"DISPLAY": ":0"}, "x11"),
        ({"XDG_SESSION_TYPE": "x11"}, "x11"),
        ({}, "none"),
    ],
)
def test_session_detection(monkeypatch, env, expected):
    for var in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "DISPLAY", "XDG_RUNTIME_DIR"):
        monkeypatch.delenv(var, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert setup._session() == expected


def test_session_detects_a_live_wayland_socket(monkeypatch, tmp_path):
    import socket as _socket

    rt = tmp_path / "rt"
    rt.mkdir()
    sock = _socket.socket(_socket.AF_UNIX)
    sock.bind(str(rt / "wayland-0"))
    sock.close()
    for var in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "DISPLAY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(rt))
    assert setup._session() == "wayland"


def test_setup_summary_mentions_the_panel_addon():
    # The About table and generated reference read this string straight
    # from the parser — it must stay honest about the add-on install
    # (#633), not revert to the pre-add-on wording.
    from type_as_you_speak import cli

    summaries = {name: summary for name, summary, _cmd in cli.iter_subcommands()}
    assert "add-on" in summaries["setup"]


# ---- cmd_setup: the requirement check ---------------------------------------


def test_setup_reports_all_satisfied(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert "setup check" in out
    assert "MISS" not in out, out
    assert (tmp_path / "config.toml").is_file(), (
        "a sample config should be dropped when the user has none yet"
    )


def test_setup_prints_the_desktop_section_once(monkeypatch, tmp_path, capsys):
    """#871: cmd_setup printed the "Desktop integration" section header
    twice back to back — ee9074c (the #614 fix) added a second copy. Every
    setup run showed the duplicated header."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert out.count("Desktop integration") == 1


def test_setup_flags_missing_tools(monkeypatch, tmp_path, capsys):
    from type_as_you_speak import input_setup

    _env(monkeypatch, tmp_path, "none", set())
    monkeypatch.setattr(input_setup, "ensure_input", lambda **kw: 0)
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert "MISS" in out
    assert "ffmpeg" in out and "ydotool" in out


def test_setup_colour_mode_on_a_terminal(monkeypatch, tmp_path, capsys):
    """#551: a terminal run gets the section format with coloured marks; the
    facts are the same ones plain mode prints."""
    from type_as_you_speak import input_setup

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(input_setup, "ensure_input", lambda **kw: 0)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    setup.cmd_setup(SimpleNamespace(download_model=False, fix_input=False))
    out = capsys.readouterr().out
    assert "\033[" in out, "a terminal run must be coloured"
    for heading in (
        "Requirements",
        "Model",
        "Configuration",
        "Desktop integration",
        "Next steps",
    ):
        assert heading in out
    assert "✓" in out, "the all-satisfied check list shows green ticks"
    assert "MISS" not in out


def test_setup_colour_mode_puts_hints_on_their_own_line(monkeypatch, tmp_path, capsys):
    """A long remedy must never wrap the check: on a terminal the hint is
    the next line, dimmed and aligned under the label."""
    from type_as_you_speak import input_setup

    _env(monkeypatch, tmp_path, "none", set())
    # Keep the fixer out of the frame: this test is about the check list.
    monkeypatch.setattr(input_setup, "ensure_input", lambda **kw: 0)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    setup.cmd_setup(SimpleNamespace(download_model=False, fix_input=False))
    lines = capsys.readouterr().out.splitlines()
    miss = [i for i, line in enumerate(lines) if "✗" in line]
    assert miss, "the missing tools must read as misses"
    for i in miss:
        assert "\033[2m" in lines[i + 1], lines[i + 1]


def test_setup_reports_when_the_daemon_is_not_running(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools(), daemon_running=False)
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "[MISS] ydotool daemon socket" in out


def test_runtime_checks_are_the_rows_both_surfaces_report(monkeypatch, tmp_path):
    """#989: one implementation of the requirements report — `tays setup`
    prints these rows, the settings window's System tab renders them. The
    facts (name, ok, hint) cannot drift between the two surfaces."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    rows = setup.runtime_checks()
    assert all(ok for _name, ok, _hint in rows), "a satisfied install has no misses"
    names = [name for name, _ok, _hint in rows]
    # The requirements the first-run journey needs: mic capture, audio
    # tools, typing client and daemon, clipboard fallback, notifications.
    for needle in (
        "ffmpeg",
        "PulseAudio",
        "ydotool client",
        "daemon socket",
        "clipboard",
        "notify-send",
    ):
        assert any(needle in n for n in names), f"no row for {needle}: {names}"


def test_runtime_checks_name_the_misses_and_their_hints(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, "x11", {"ffmpeg", "pactl", "notify-send"})
    rows = {name: (ok, hint) for name, ok, hint in setup.runtime_checks()}
    client = [(n, v) for n, v in rows.items() if "ydotool client" in n][0]
    assert client[1][0] is False
    assert client[1][1], "a miss must carry its hint"
    # An X11 session names xclip as the clipboard fallback.
    assert any("xclip" in n for n in rows)


def test_cmd_setup_prints_the_runtime_check_rows(monkeypatch, tmp_path, capsys):
    """The printed check list IS runtime_checks() — the CLI and the GUI
    render one report, so the rows cannot drift (#989)."""
    from type_as_you_speak import input_setup

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(input_setup, "ensure_input", lambda **kw: 0)
    setup.cmd_setup(SimpleNamespace(download_model=False, fix_input=False))
    out = capsys.readouterr().out
    for name, _ok, _hint in setup.runtime_checks():
        assert name in out, f"the printed report must carry every runtime row: {name}"


def test_setup_offers_the_input_fix_when_the_stack_is_incomplete(
    monkeypatch, tmp_path, capsys
):
    # #548: setup must not just report the input gap — it offers the shared
    # consent-gated fixer right after the check list.
    from type_as_you_speak import input_setup

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools(), daemon_running=False)
    calls = []
    monkeypatch.setattr(input_setup, "ensure_input", lambda **kw: calls.append(kw) or 1)
    assert setup.cmd_setup(SimpleNamespace(download_model=False, fix_input=False)) == 1
    assert calls == [{"assume_yes": False}]


def test_setup_fix_input_flag_is_explicit_consent(monkeypatch, tmp_path, capsys):
    from type_as_you_speak import input_setup

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools(), daemon_running=False)
    calls = []
    monkeypatch.setattr(input_setup, "ensure_input", lambda **kw: calls.append(kw) or 1)
    assert setup.cmd_setup(SimpleNamespace(download_model=False, fix_input=True)) == 1
    assert calls == [{"assume_yes": True}]


def test_setup_exits_zero_when_a_fix_applies(monkeypatch, tmp_path, capsys):
    from type_as_you_speak import input_setup

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools(), daemon_running=False)
    monkeypatch.setattr(input_setup, "ensure_input", lambda **kw: 0)
    assert setup.cmd_setup(SimpleNamespace(download_model=False, fix_input=True)) == 0


def test_setup_does_not_offer_a_fix_when_the_stack_is_complete(
    monkeypatch, tmp_path, capsys
):
    from type_as_you_speak import input_setup

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        input_setup,
        "ensure_input",
        lambda **kw: pytest.fail("setup offered a fix with nothing missing"),
    )
    setup.cmd_setup(SimpleNamespace(download_model=False, fix_input=True))
    out = capsys.readouterr().out
    assert "MISS" not in out
    assert "input' group" not in out


def test_setup_fix_gpu_flag_is_explicit_consent(monkeypatch, tmp_path, capsys):
    # A detected NVIDIA card without the runtime libraries is the gap the
    # GPU fixer owns (#559); --fix-gpu is its explicit unattended consent.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        gpu_setup,
        "detect",
        lambda: _no_gpu_state(nvidia="NVIDIA GeForce RTX 5090"),
    )
    calls = []
    monkeypatch.setattr(gpu_setup, "ensure_gpu", lambda **kw: calls.append(kw) or 1)
    assert setup.cmd_setup(SimpleNamespace(download_model=False, fix_gpu=True)) == 1
    assert calls == [{"assume_yes": True}]


def test_setup_does_not_offer_a_gpu_fix_when_the_runtime_is_present(
    monkeypatch, tmp_path, capsys
):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        gpu_setup,
        "detect",
        lambda: _no_gpu_state(nvidia="NVIDIA GeForce RTX 5090", runtime_present=True),
    )
    monkeypatch.setattr(
        gpu_setup,
        "ensure_gpu",
        lambda **kw: pytest.fail("setup offered a GPU fix with nothing missing"),
    )
    setup.cmd_setup(SimpleNamespace(download_model=False, fix_input=False))
    out = capsys.readouterr().out
    assert "MISS" not in out
    assert "GPU runtime" not in out


def test_setup_reports_the_missing_docs_toolchain(monkeypatch, tmp_path, capsys):
    # #669: a source checkout without Ruby/Bundler gets the check line and
    # the fixer offer; without --fix-docs the offer runs interactively.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        docs_setup,
        "detect",
        lambda: _no_docs_state(
            ruby_present=False,
            ruby_version=None,
            bundle_present=False,
            bundle_version=None,
        ),
    )
    calls = []
    monkeypatch.setattr(docs_setup, "ensure_docs", lambda **kw: calls.append(kw) or 1)
    assert setup.cmd_setup(SimpleNamespace(download_model=False)) == 1
    out = capsys.readouterr().out
    assert "Docs build toolchain" in out
    assert calls == [{"assume_yes": False}]


def test_setup_fix_docs_flag_is_explicit_consent(monkeypatch, tmp_path, capsys):
    # The docs toolchain gap is owned by the docs fixer (#669); --fix-docs
    # is its explicit unattended consent.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        docs_setup,
        "detect",
        lambda: _no_docs_state(bundle_present=False, bundle_version=None),
    )
    calls = []
    monkeypatch.setattr(docs_setup, "ensure_docs", lambda **kw: calls.append(kw) or 1)
    assert setup.cmd_setup(SimpleNamespace(download_model=False, fix_docs=True)) == 1
    assert calls == [{"assume_yes": True}]


def test_setup_does_not_offer_a_docs_fix_when_the_toolchain_is_ready(
    monkeypatch, tmp_path, capsys
):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        docs_setup,
        "ensure_docs",
        lambda **kw: pytest.fail("setup offered a docs fix with nothing missing"),
    )
    setup.cmd_setup(SimpleNamespace(download_model=False, fix_docs=True))
    out = capsys.readouterr().out
    assert "MISS" not in out


def test_setup_reports_an_older_client_even_with_a_live_daemon(
    monkeypatch, tmp_path, capsys
):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools(), compatible=False)
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "[MISS] ydotool client" in out
    assert "--escape" in out and "--file" in out
    assert "[ok  ] ydotool daemon socket" in out
    assert "apt install ydotool" not in out


def test_setup_keeps_an_existing_config_and_hotwords(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    (tmp_path / "config.toml").write_text("model_name = 'large-v3'\n")
    (tmp_path / "hotwords.txt").write_text("alpha\n")
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "config present" in out
    # #868 round 2: a file with content is never rewritten — the user's
    # own hotwords survive setup untouched.
    assert (tmp_path / "config.toml").read_text() == "model_name = 'large-v3'\n"
    assert (tmp_path / "hotwords.txt").read_text() == "alpha\n"


def test_seeding_works_from_an_installed_layout(monkeypatch, tmp_path, capsys):
    # #580: no source checkout behind __file__ (a wheel/pipx install) —
    # the package data still seeds both files, with the usual lines.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(setup, "_checkout_sample", lambda name: None)
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "wrote sample config" in out
    assert "wrote hotwords sample" in out
    assert (tmp_path / "config.toml").read_text() == (
        ROOT / "config" / "default.toml"
    ).read_text(encoding="utf-8")
    assert (tmp_path / "hotwords.txt").read_text() == (
        ROOT / "config" / "hotwords.example.txt"
    ).read_text(encoding="utf-8")


_SAMPLE_FILES = (
    "default.toml",
    "hotwords.example.txt",
    "cleanup-rules.example.txt",
    "cleanup-fillers.example.txt",
    "replacements.example.txt",
    "voice-commands.example.txt",
    "hallucination-tails.example.txt",
)


def test_bundled_samples_match_the_checkout_copies():
    # #580: the shipped package data and the repo's config/ copies are
    # one source of truth — drift fails here, not in a user's first run.
    # #868: every corrections surface has a sample in both places.
    from importlib.resources import files

    for name in _SAMPLE_FILES:
        assert (files("type_as_you_speak") / "data" / name).read_text(
            encoding="utf-8"
        ) == (ROOT / "config" / name).read_text(encoding="utf-8")


def test_bundled_correction_samples_parse_cleanly():
    """#868/#827: every worked line of every bundled sample parses through
    the real parser — zero malformed, exactly the expected entries. A
    sample that drifts from the parser's behaviour fails here, not in a
    user's first dictation."""
    from type_as_you_speak import commands, config

    def sample(name):
        return (ROOT / "config" / name).read_text(encoding="utf-8")

    # Whole-line family — the entry is the line, '#' cuts anywhere.
    assert config.correction_entries([], sample("hotwords.example.txt")) == [
        "Linux",
        "dictation",
        "keystroke",
        "clipboard",
        "daemon",
        "glue",
    ]
    assert config.correction_entries([], sample("cleanup-fillers.example.txt")) == [
        "uh",
        "um",
        "you know",
    ]
    assert config.correction_entries([], sample("hallucination-tails.example.txt")) == [
        "Thanks for watching.",
        "Subscribe to my channel.",
    ]

    # Directive family.
    rules, bad = config.cleanup_rule_entries([], sample("cleanup-rules.example.txt"))
    assert bad == 0
    assert rules == [
        ("drop-after", "oops"),
        ("keep-after", "I mean"),
        ("keep-after", "no wait"),
    ]

    # Arrow family — replacements and voice commands share the shape.
    pairs, bad = config.replacement_entries([], sample("replacements.example.txt"))
    assert bad == 0
    assert pairs == [("Dr Watson", "Doctor Watson"), ("teh", "the")]
    entries, bad = commands.parse_entries([], sample("voice-commands.example.txt"))
    assert bad == 0
    assert entries == [
        ("insert newline", "shift+enter"),
        ("select line", "shift+end"),
        ("go to top", "ctrl+home"),
    ]


def test_setup_seeds_a_configured_but_missing_corrections_file(
    monkeypatch, tmp_path, capsys
):
    """#868 criterion 2: a corrections file the config names exists after
    the documented setup path — seeded from its bundled worked sample, so
    the load-time "file unreadable" warning never fires for it."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    target = tmp_path / "replacements.txt"
    monkeypatch.setattr(
        setup.system._config,
        "load_config",
        lambda: {
            "engine": "whisper",
            "model_name": "small.en",
            "replacements_file": str(target),
        },
    )
    setup.cmd_setup(SimpleNamespace(download_model=False))
    assert target.is_file(), "the configured corrections file was not seeded"
    assert target.read_text(encoding="utf-8") == setup.bundled_correction_sample(
        "replacements_file"
    )
    assert "teh => the" in target.read_text(encoding="utf-8")


def test_setup_leaves_an_existing_corrections_file_untouched(
    monkeypatch, tmp_path, capsys
):
    """#868: seeding fills absent files only — a configured file the user
    already owns is never rewritten."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    target = tmp_path / "replacements.txt"
    target.write_text("myword => my replacement\n", encoding="utf-8")
    monkeypatch.setattr(
        setup.system._config,
        "load_config",
        lambda: {
            "engine": "whisper",
            "model_name": "small.en",
            "replacements_file": str(target),
        },
    )
    setup.cmd_setup(SimpleNamespace(download_model=False))
    assert target.read_text(encoding="utf-8") == "myword => my replacement\n"


def test_correction_seeding_works_from_an_installed_layout(
    monkeypatch, tmp_path, capsys
):
    """#580/#868: no source checkout behind __file__ (a wheel/pipx install)
    — the package data still seeds a configured-but-missing corrections
    file, with the usual lines."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(setup, "_checkout_sample", lambda name: None)
    target = tmp_path / "voice-commands.txt"
    monkeypatch.setattr(
        setup.system._config,
        "load_config",
        lambda: {
            "engine": "whisper",
            "model_name": "small.en",
            "voice_commands_file": str(target),
        },
    )
    setup.cmd_setup(SimpleNamespace(download_model=False))
    assert target.is_file()
    assert target.read_text(encoding="utf-8") == (
        ROOT / "config" / "voice-commands.example.txt"
    ).read_text(encoding="utf-8")


# Every corrections surface, by the file name setup seeds next to the
# config and the bundled sample it seeds from. The names are the GUI's
# offered default paths (gui_settings._CORRECTIONS default_file) — a
# rename on either side fails here or in the GUI suite, not in a
# user's first run.
_FIRST_INSTALL_FILES = {
    "hotwords.txt": "hotwords.example.txt",
    "hallucination-tails.txt": "hallucination-tails.example.txt",
    "cleanup-fillers.txt": "cleanup-fillers.example.txt",
    "cleanup-rules.txt": "cleanup-rules.example.txt",
    "replacements.txt": "replacements.example.txt",
    "voice-commands.txt": "voice-commands.example.txt",
}


def test_setup_seeds_every_corrections_file_on_first_install(
    monkeypatch, tmp_path, capsys
):
    """#868 round 2: a fresh install seeds every corrections surface next
    to the config from its bundled worked sample — not only the files the
    config names (the default config names none). The Settings boxes read
    the file at the offered default path, so the user sees real entries
    ('teh => the', 'drop-after: oops') from the first run and can learn
    the format by editing them."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    setup.cmd_setup(SimpleNamespace(download_model=False))
    for name, sample in _FIRST_INSTALL_FILES.items():
        target = tmp_path / name
        assert target.is_file(), f"{name} was not seeded on first install"
        assert target.read_text(encoding="utf-8") == (
            ROOT / "config" / sample
        ).read_text(encoding="utf-8")
    out = capsys.readouterr().out
    assert "wrote replacements sample" in out
    assert "wrote cleanup rules sample" in out


def test_setup_heals_an_empty_corrections_file(monkeypatch, tmp_path, capsys):
    """#868 round 2: a 0-byte leftover (the pre-#868 GUI save created
    empty files) carries no user content, so setup refills it from the
    sample instead of leaving the user with empty Settings boxes. The
    'never rewrite an existing file' rule protects content, not emptiness.
    """
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    rules = tmp_path / "cleanup-rules.txt"
    repl = tmp_path / "replacements.txt"
    rules.write_text("", encoding="utf-8")
    repl.write_text("", encoding="utf-8")
    monkeypatch.setattr(
        setup.system._config,
        "load_config",
        lambda: {
            "engine": "whisper",
            "model_name": "small.en",
            "cleanup_rules_file": str(rules),
            "replacements_file": str(repl),
        },
    )
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "refilled empty cleanup rules file" in out
    assert "refilled empty replacements file" in out
    assert rules.read_text(encoding="utf-8") == setup.bundled_correction_sample(
        "cleanup_rules_file"
    )
    assert repl.read_text(encoding="utf-8") == setup.bundled_correction_sample(
        "replacements_file"
    )


def test_setup_writes_the_tray_autostart_entry_by_default(
    monkeypatch, tmp_path, capsys
):
    """The tray icon is on by default, so first install (pip/pipx route)
    writes the per-user autostart entry into the temp XDG_CONFIG_HOME."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    entry = tmp_path / "autostart" / "type-as-you-speak-tray.desktop"
    assert entry.is_file(), "the default-on tray icon needs its autostart entry"
    assert "Hidden" not in entry.read_text(encoding="utf-8")
    assert "tray icon autostart" in out


def test_setup_names_the_stable_launcher_when_one_exists(monkeypatch, tmp_path, capsys):
    # #565: with a stable ~/.local/bin/tays present, setup must write the
    # entry against it, wherever the running interpreter lives.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    launcher = tmp_path / ".local" / "bin" / "tays"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    launcher.chmod(0o755)
    setup.cmd_setup(SimpleNamespace(download_model=False))
    entry = (tmp_path / "autostart" / "type-as-you-speak-tray.desktop").read_text(
        encoding="utf-8"
    )
    assert f'Exec="{launcher}" tray --detach' in entry


def test_setup_discloses_a_stable_launcher_from_another_install(
    monkeypatch, tmp_path, capsys
):
    # #581: the stable launcher resolves into a snapshot install while
    # setup runs from a checkout — the entries still name the stable
    # launcher (resolution order unchanged), but setup says so first.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    target = tmp_path / "snapshot" / "bin" / "tays"
    target.parent.mkdir(parents=True)
    target.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    target.chmod(0o755)
    stable = tmp_path / ".local" / "bin" / "tays"
    stable.parent.mkdir(parents=True)
    stable.symlink_to(target)
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "points at" in out
    assert str(target) in out
    entry = (tmp_path / "autostart" / "type-as-you-speak-tray.desktop").read_text(
        encoding="utf-8"
    )
    assert f'Exec="{stable}" tray --detach' in entry


def test_setup_is_quiet_when_the_stable_launcher_is_this_install(
    monkeypatch, tmp_path, capsys
):
    # #581: stable launcher and invoking interpreter in the same
    # environment — no provenance noise.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    target = tmp_path / "venv" / "bin" / "tays"
    target.parent.mkdir(parents=True)
    target.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    target.chmod(0o755)
    stable = tmp_path / ".local" / "bin" / "tays"
    stable.parent.mkdir(parents=True)
    stable.symlink_to(target)
    monkeypatch.setattr(
        setup.sys, "executable", str(tmp_path / "venv" / "bin" / "python")
    )
    setup.cmd_setup(SimpleNamespace(download_model=False))
    assert "points at" not in capsys.readouterr().out


def test_setup_falls_back_without_a_stable_launcher(monkeypatch, tmp_path, capsys):
    # #565: HOME is synthetic, so no stable launcher exists — the entry
    # must resolve through the interpreter-adjacent fallback, never the
    # developer's real ~/.local/bin/tays.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    assert not (tmp_path / ".local" / "bin" / "tays").exists()
    setup.cmd_setup(SimpleNamespace(download_model=False))
    entry = (tmp_path / "autostart" / "type-as-you-speak-tray.desktop").read_text(
        encoding="utf-8"
    )
    assert "Exec=" in entry
    assert ".local/bin/tays" not in entry


def test_setup_wires_a_dev_checkout(monkeypatch, tmp_path, capsys):
    """#638: setup from a checkout writes the stable ~/.local/bin/tays
    launcher — the same path ./install.sh writes — and the tray entry
    resolves through it, so bare `tays`, the panel add-on and the
    documented keybind all work after setup, not just the venv fallback."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    checkout = tmp_path / "checkout"
    (checkout / ".venv" / "bin").mkdir(parents=True)
    (checkout / "src" / "type_as_you_speak").mkdir(parents=True)
    (checkout / "pyproject.toml").write_text(
        '[project]\nname = "tays"\nversion = "0.0.0"\n',
        encoding="utf-8",
    )
    python = checkout / ".venv" / "bin" / "python"
    python.write_text("#!/bin/sh\necho 'tays Dictation 0.0.0-test'\n")
    python.chmod(0o755)
    tays = checkout / ".venv" / "bin" / "tays"
    tays.write_text("#!/bin/sh\nexit 0\n")
    tays.chmod(0o755)
    monkeypatch.setattr(setup.wiring, "current_checkout", lambda *a, **kw: checkout)
    monkeypatch.setattr(
        setup.sys, "executable", str(checkout / ".venv" / "bin" / "python")
    )
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    link = tmp_path / ".local" / "bin" / "tays"
    assert link.is_symlink()
    assert Path(os.readlink(link)) == tays
    entry = (tmp_path / "autostart" / "type-as-you-speak-tray.desktop").read_text(
        encoding="utf-8"
    )
    assert f'Exec="{link}" tray --detach' in entry
    assert "stable launcher" in out


def test_setup_defers_to_a_packages_system_entries(monkeypatch, tmp_path, capsys):
    """#585: when a distro package's system entries exist, setup leaves them
    alone — no per-user copies shadowing the package, and the run says what
    it skipped and why."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    system_dir = tmp_path / "etc-autostart"
    system_dir.mkdir()
    (system_dir / "type-as-you-speak-tray.desktop").write_text("[Desktop Entry]\n")
    monkeypatch.setattr(setup.autostart, "_system_autostart_dir", lambda: system_dir)
    data_dir = tmp_path / "xdg-data"
    (data_dir / "applications").mkdir(parents=True)
    (data_dir / "applications" / "type-as-you-speak.desktop").write_text(
        "[Desktop Entry]\n"
    )
    monkeypatch.setenv("XDG_DATA_DIRS", str(data_dir))
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "skipped" in out
    assert "system entry" in out
    assert not (tmp_path / "autostart" / "type-as-you-speak-tray.desktop").exists()
    assert not (tmp_path / "applications" / "type-as-you-speak.desktop").exists()
    assert not setup.autostart.app_icon_path().exists()


def test_setup_hides_the_tray_autostart_when_disabled(monkeypatch, tmp_path, capsys):
    """tray_visible = false must be respected: the entry is hidden
    (Hidden=true), which also shadows any system-wide one a package shipped."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {"model_name": "small.en", "tray_visible": False},
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    entry = tmp_path / "autostart" / "type-as-you-speak-tray.desktop"
    assert "Hidden=true" in entry.read_text(encoding="utf-8")
    assert "tray icon disabled" in out


def test_setup_writes_the_desktop_menu_entry(monkeypatch, tmp_path, capsys):
    """The app menu entry (issue #269) opens the Monitor window and ships
    with the canonical coral icon under the bare theme name — the applet's
    grey/red state icons carry -idle/-active names, so they never collide."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    entry = tmp_path / "applications" / "type-as-you-speak.desktop"
    assert entry.is_file(), "the menu entry is the way in without the tray icon"
    text = entry.read_text(encoding="utf-8")
    exec_line = next(line for line in text.splitlines() if line.startswith("Exec="))
    assert exec_line.endswith(" monitor"), "the menu opens the Monitor, never dictation"
    assert "Icon=type-as-you-speak" in text
    assert "desktop menu entry" in out
    icon = (
        tmp_path / "icons" / "hicolor" / "scalable" / "apps" / "type-as-you-speak.svg"
    )
    assert (
        icon.read_bytes()
        == (ROOT / "src/type_as_you_speak/icons/type-as-you-speak.svg").read_bytes()
    )


def test_setup_writes_the_desktop_menu_entry_even_with_the_tray_off(
    monkeypatch, tmp_path, capsys
):
    """tray_visible = false hides the tray icon; the menu entry is the way
    in then, so it is written regardless (issue #269)."""
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {"model_name": "small.en", "tray_visible": False},
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "tray icon disabled" in out
    assert (tmp_path / "applications" / "type-as-you-speak.desktop").is_file()


def test_setup_can_trigger_the_model_download(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    import type_as_you_speak.model_cache as mc

    called = []
    monkeypatch.setattr(
        mc, "download_command", lambda model, force=False: called.append(model) or 0
    )
    rc = setup.cmd_setup(SimpleNamespace(download_model=True))
    assert rc == 0
    assert called, "download_model=True must request a model download"


# ---- model table, download, sample config -----------------------------------


def test_models_lists_the_table_and_marks_current(monkeypatch, capsys):
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {"engine": "whisper", "model_name": "small.en"}
        ),
    )
    rc = setup.cmd_models(SimpleNamespace())
    out = capsys.readouterr().out
    assert rc == 0
    assert "small.en" in out and "tiny.en" in out and "large-v3" in out
    assert "(current)" in out


def test_cmd_download_forwards_model_and_force(monkeypatch):
    import type_as_you_speak.model_cache as mc

    calls = []
    monkeypatch.setattr(
        mc,
        "download_command",
        lambda model, force=False: calls.append((model, force)) or 0,
    )
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {"engine": "whisper", "model_name": "small.en"}
        ),
    )
    rc = setup.cmd_download(SimpleNamespace(model="large-v3", force=True))
    assert rc == 0
    assert calls == [("large-v3", True)]


def test_cmd_download_defaults_to_the_configured_model(monkeypatch):
    import type_as_you_speak.model_cache as mc

    calls = []
    monkeypatch.setattr(
        mc,
        "download_command",
        lambda model, force=False: calls.append((model, force)) or 0,
    )
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {"engine": "whisper", "model_name": "small.en"}
        ),
    )
    setup.cmd_download(SimpleNamespace(model=None, force=False))
    assert calls == [("small.en", False)]


# ---- engine-aware download / models / setup cache check (issue #274 step 5)


def _granite_config(extra=None):
    cfg = {
        "model_name": "small.en",
        "granite_model": "470m",
        "engine": "granite",
    }
    cfg.update(extra or {})
    return SimpleNamespace(load_config=lambda: cfg)


def test_cmd_download_dispatches_to_the_configured_engine(monkeypatch):
    """engine = granite routes to the granite twin, never the whisper path."""
    from type_as_you_speak import granite_asr

    calls = []
    monkeypatch.setattr(
        granite_asr,
        "download_granite",
        lambda name, force=False: calls.append((name, force)) or 0,
    )
    monkeypatch.setattr(setup.system, "_config", _granite_config())
    rc = setup.cmd_download(SimpleNamespace(model=None, engine=None, force=False))
    assert rc == 0
    assert calls == [("470m", False)]  # the configured granite_model


def test_cmd_download_engine_flag_overrides_the_config(monkeypatch):
    import type_as_you_speak.granite_asr as ga
    import type_as_you_speak.model_cache as mc

    calls = []
    monkeypatch.setattr(
        mc,
        "download_command",
        lambda model, force=False: calls.append(("whisper", model)) or 0,
    )
    monkeypatch.setattr(
        ga,
        "download_granite",
        lambda name, force=False: calls.append(("granite", name)) or 0,
    )
    monkeypatch.setattr(setup.system, "_config", _granite_config({"engine": "whisper"}))
    rc = setup.cmd_download(SimpleNamespace(model=None, engine="granite", force=False))
    assert rc == 0
    assert calls == [("granite", "470m")]


def test_cmd_download_rejects_an_unknown_engine(monkeypatch, capsys):
    monkeypatch.setattr(setup.system, "_config", _granite_config({"engine": "whisper"}))
    rc = setup.cmd_download(SimpleNamespace(model=None, engine="qwen", force=False))
    assert rc == 2
    assert "unknown engine" in capsys.readouterr().err


# ---- cleanup-model download (#455): not an engine, its own path ------------------


def test_cmd_download_cleanup_bypasses_the_engine_registry(monkeypatch):
    from type_as_you_speak import cleanup_model

    calls = []
    monkeypatch.setattr(
        cleanup_model,
        "download_command",
        lambda force=False: calls.append(force) or 0,
    )
    # The cleanup branch must not touch the config or the engine registry.
    rc = setup.cmd_download(
        SimpleNamespace(model=None, engine=None, force=True, cleanup=True)
    )
    assert rc == 0
    assert calls == [True]


def test_cmd_download_cleanup_maps_the_shared_exit_codes(monkeypatch):
    from type_as_you_speak import cleanup_model, model_cache

    monkeypatch.setattr(
        cleanup_model,
        "download_command",
        lambda force=False: model_cache.TOOLS_FAILED,
    )
    rc = setup.cmd_download(
        SimpleNamespace(model=None, engine=None, force=False, cleanup=True)
    )
    # The engine path folds TOOLS_FAILED (6) into the public 4; cleanup too.
    assert rc == 4


def test_models_lists_the_granite_sizes(monkeypatch, capsys):
    monkeypatch.setattr(setup.system, "_config", _granite_config())
    rc = setup.cmd_models(SimpleNamespace(engine=None))
    out = capsys.readouterr().out
    assert rc == 0
    assert "470m" in out
    assert "ibm-granite/granite-speech-5.0-470m-turboctc" in out
    assert "(current)" in out
    assert "[granite] extra" in out
    # The other-engine pointer keeps the switch discoverable.
    assert "whisper" in out


def test_models_points_a_whisper_user_at_the_other_engines(monkeypatch, capsys):
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {"engine": "whisper", "model_name": "small.en"}
        ),
    )
    setup.cmd_models(SimpleNamespace())
    out = capsys.readouterr().out
    # The registry's order depends on which engine modules loaded first —
    # assert membership, not a sequence the import order decides.
    others = next(
        line for line in out.splitlines() if line.startswith("  Other engines:")
    )
    assert all(name in others for name in ("granite", "parakeet", "cohere"))


def test_models_rejects_an_unknown_engine(monkeypatch, capsys):
    monkeypatch.setattr(setup.system, "_config", _granite_config())
    rc = setup.cmd_models(SimpleNamespace(engine="nope"))
    assert rc == 2
    assert "unknown engine" in capsys.readouterr().err


def test_setup_reports_the_granite_cache_status(monkeypatch, tmp_path, capsys):
    """The setup check reports the CONFIGURED engine's cache, not whisper's."""
    from type_as_you_speak import granite_asr

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=_granite_config().load_config,
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    monkeypatch.setattr(granite_asr, "cached_granite", lambda name: tmp_path / "snap")
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "Granite model 'granite-speech-470m' is cached" in out
    assert "Whisper model" not in out


def test_setup_reports_a_missing_granite_cache(monkeypatch, tmp_path, capsys):
    from type_as_you_speak import granite_asr

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=_granite_config().load_config,
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    monkeypatch.setattr(granite_asr, "cached_granite", lambda name: None)
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "Granite model 'granite-speech-470m' not cached yet" in out
    assert "`tays download`" in out


def test_setup_reports_missing_granite_engine_tools(monkeypatch, tmp_path, capsys):
    """A configured engine whose optional tools are absent is a MISS with the
    start preflight's shared hint — setup never all-clears it (#446). The
    cache report still prints alongside, and setup stays a report (rc 0)."""
    from type_as_you_speak import granite_asr

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=_granite_config().load_config,
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    monkeypatch.setattr(granite_asr, "missing_deps", lambda: ["torch"])
    monkeypatch.setattr(granite_asr, "tools_missing_message", lambda: "INSTALL-HINT")
    monkeypatch.setattr(granite_asr, "cached_granite", lambda name: tmp_path / "snap")
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert "[MISS] Granite engine tools  -  INSTALL-HINT" in out
    assert "Granite model 'granite-speech-470m' is cached" in out


def test_setup_silent_about_installed_granite_engine_tools(
    monkeypatch, tmp_path, capsys
):
    from type_as_you_speak import granite_asr

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=_granite_config().load_config,
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    monkeypatch.setattr(granite_asr, "missing_deps", lambda: [])
    monkeypatch.setattr(granite_asr, "cached_granite", lambda name: tmp_path / "snap")
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "engine tools" not in out
    assert "Granite model 'granite-speech-470m' is cached" in out


# ---- the parakeet twin of the engine-aware surface (#288) ---------------------


def _parakeet_config(extra=None):
    cfg = {
        "model_name": "small.en",
        "parakeet_model": "0.6b-v3",
        "engine": "parakeet",
    }
    cfg.update(extra or {})
    return SimpleNamespace(load_config=lambda: cfg)


def test_cmd_download_dispatches_to_the_configured_parakeet_engine(monkeypatch):
    """engine = parakeet routes to the parakeet twin, never the whisper path."""
    from type_as_you_speak import parakeet_asr

    calls = []
    monkeypatch.setattr(
        parakeet_asr,
        "download_parakeet",
        lambda name, force=False: calls.append((name, force)) or 0,
    )
    monkeypatch.setattr(setup.system, "_config", _parakeet_config())
    rc = setup.cmd_download(SimpleNamespace(model=None, engine=None, force=False))
    assert rc == 0
    assert calls == [("0.6b-v3", False)]  # the configured parakeet_model


def test_models_lists_the_parakeet_sizes(monkeypatch, capsys):
    monkeypatch.setattr(setup.system, "_config", _parakeet_config())
    rc = setup.cmd_models(SimpleNamespace(engine=None))
    out = capsys.readouterr().out
    assert rc == 0
    assert "0.6b-v3" in out
    assert "nvidia/parakeet-tdt-0.6b-v3" in out
    assert "(current)" in out
    assert "[parakeet] extra" in out
    # CC-BY-4.0 attribution travels with the model wherever it is named.
    assert "CC-BY-4.0" in out
    # The other-engine pointer keeps the switch discoverable.
    assert "whisper" in out


def test_setup_reports_the_parakeet_cache_status(monkeypatch, tmp_path, capsys):
    """The setup check reports the CONFIGURED engine's cache, not whisper's."""
    from type_as_you_speak import parakeet_asr

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=_parakeet_config().load_config,
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    monkeypatch.setattr(parakeet_asr, "cached_parakeet", lambda name: tmp_path / "snap")
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "Parakeet model 'parakeet-tdt-0.6b-v3' is cached" in out
    assert "Whisper model" not in out


def test_setup_reports_a_missing_parakeet_cache(monkeypatch, tmp_path, capsys):
    from type_as_you_speak import parakeet_asr

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=_parakeet_config().load_config,
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    monkeypatch.setattr(parakeet_asr, "cached_parakeet", lambda name: None)
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "Parakeet model 'parakeet-tdt-0.6b-v3' not cached yet" in out
    assert "`tays download`" in out


def test_setup_reports_missing_parakeet_engine_tools(monkeypatch, tmp_path, capsys):
    """The parakeet twin of the tools MISS (#446)."""
    from type_as_you_speak import parakeet_asr

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=_parakeet_config().load_config,
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    monkeypatch.setattr(parakeet_asr, "missing_deps", lambda: ["torch"])
    monkeypatch.setattr(parakeet_asr, "tools_missing_message", lambda: "INSTALL-HINT")
    monkeypatch.setattr(parakeet_asr, "cached_parakeet", lambda name: tmp_path / "snap")
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert "[MISS] Parakeet engine tools  -  INSTALL-HINT" in out
    assert "Parakeet model 'parakeet-tdt-0.6b-v3' is cached" in out


def test_setup_silent_about_installed_parakeet_engine_tools(
    monkeypatch, tmp_path, capsys
):
    from type_as_you_speak import parakeet_asr

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            load_config=_parakeet_config().load_config,
            user_config_path=lambda: tmp_path / "config.toml",
            DEFAULTS={"model_name": "small.en"},
        ),
    )
    monkeypatch.setattr(parakeet_asr, "missing_deps", lambda: [])
    monkeypatch.setattr(parakeet_asr, "cached_parakeet", lambda name: tmp_path / "snap")
    setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert "engine tools" not in out
    assert "Parakeet model 'parakeet-tdt-0.6b-v3' is cached" in out


def test_sample_config_text_serializes_the_defaults(monkeypatch):
    monkeypatch.setattr(
        setup.system,
        "_config",
        SimpleNamespace(
            DEFAULTS={
                "model_name": "small.en",
                "strict_offline": False,
                "hallucination_tails": ["blah", "noise"],
            }
        ),
    )
    text = setup._sample_config_text()
    assert "model_name = 'small.en'" in text
    assert "strict_offline = false" in text
    assert "hallucination_tails = [" in text
    assert "'blah'" in text and "'noise'" in text


@pytest.mark.parametrize("status,expected", [(5, 0), (6, 4)])
def test_internal_download_outcomes_preserve_cli_contract(
    monkeypatch, status, expected
):
    from type_as_you_speak import engines

    monkeypatch.setattr(setup.system, "_config", _granite_config())
    monkeypatch.setattr(engines, "download", lambda *args, **kwargs: status)
    assert setup.cmd_download(SimpleNamespace(model=None)) == expected


@pytest.mark.parametrize("available", [False, True])
def test_whisper_setup_uses_offline_snapshot_check(
    monkeypatch, tmp_path, capsys, available
):
    from type_as_you_speak import model_cache

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    calls = []

    def cached(name):
        calls.append(name)
        return tmp_path if available else None

    monkeypatch.setattr(model_cache, "cached_model_path", cached)
    setup.cmd_setup(SimpleNamespace(download_model=False))
    assert calls == ["small.en"]
    assert (
        "Whisper model 'small.en' is cached" in capsys.readouterr().out
    ) == available


# ---- desktop-write failure branches (#583): warn and continue ---------------


def test_setup_flags_a_missing_tays_launcher(monkeypatch, tmp_path, capsys):
    # #619: setup must say when no bare `tays` resolves, instead of
    # leaving `tays doctor` to fail with "command not found". #638: the
    # remedy now names the checkout wiring setup itself performs.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(
        setup.autostart, "launcher_state", lambda: {"stable": None, "on_path": False}
    )
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert "tays command on PATH" in out
    assert "wire it" in out and "./install.sh" in out


def test_setup_skips_desktop_entries_without_the_gui_extra(
    monkeypatch, tmp_path, capsys
):
    # #590: a core-only install cannot run the tray or the Monitor, so
    # setup must not write entries for them — but still complete.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(setup, "_gui_extra_available", lambda: False)
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert "GUI extra not installed" in out
    assert not (tmp_path / "autostart").exists()
    assert not (tmp_path / "applications").exists()


def test_setup_warns_and_continues_when_the_sample_config_cannot_write(
    monkeypatch, tmp_path, capsys
):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())

    def boom(self, *args, **kwargs):
        raise OSError("read-only filesystem")

    monkeypatch.setattr(Path, "write_text", boom)
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0  # a desktop-write failure never fails setup
    assert "could not write sample config" in out


def test_setup_warns_and_continues_when_the_autostart_write_fails(
    monkeypatch, tmp_path, capsys
):
    from type_as_you_speak import autostart

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())

    def boom(executable=None):
        raise OSError("no autostart dir")

    monkeypatch.setattr(autostart, "enable", boom)
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert "could not write the tray autostart entry" in out
    assert "desktop menu entry" in out  # the menu write still ran


def test_setup_warns_and_continues_when_the_menu_write_fails(
    monkeypatch, tmp_path, capsys
):
    from type_as_you_speak import autostart

    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())

    def boom(executable=None):
        raise OSError("no applications dir")

    monkeypatch.setattr(autostart, "install_app_entry", boom)
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    out = capsys.readouterr().out
    assert rc == 0
    assert "could not write the desktop menu entry" in out
    assert "tray icon autostart" in out  # the tray write still ran


def test_setup_installs_the_detected_desktop_addon(monkeypatch, tmp_path, capsys):
    # #633: setup installs the panel add-on for the detected desktop
    # alongside the autostart and menu entries.
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(addons, "detect_desktop", lambda *a, **k: "kde")
    rc = setup.cmd_setup(SimpleNamespace(download_model=False))
    assert rc == 0
    dest = tmp_path / "plasma" / "plasmoids" / "org.iller7.tays"
    assert (dest / "metadata.json").is_file()
    assert "Add Widgets" in capsys.readouterr().out


def test_setup_no_addons_skips_the_panel_addon(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, "wayland", _satisfied_tools())
    monkeypatch.setattr(addons, "detect_desktop", lambda *a, **k: "kde")
    rc = setup.cmd_setup(SimpleNamespace(download_model=False, no_addons=True))
    assert rc == 0
    assert not (tmp_path / "plasma" / "plasmoids" / "org.iller7.tays").exists()
