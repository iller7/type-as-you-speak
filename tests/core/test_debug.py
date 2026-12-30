# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""#867: `tays debug` — the full diagnostic dataset in one read-only command.

The pins here are the acceptance criteria: sections 1-6 print by default,
the real-path decode is opt-in and never runs unrequested, the command
writes nothing, the privacy contract holds (signatures carry no raw
numbers/pids — dictated content never exists in the logs by contract, and
the normalisation is pinned anyway), and the doctor/status reports are
embedded in full.
"""

import os
from pathlib import Path
from types import SimpleNamespace

from type_as_you_speak import cli, debug, state_files


def _write_config(tmp_path: Path, text: str) -> None:
    cfg_dir = tmp_path / "cfg" / "type-as-you-speak"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "config.toml").write_text(text, encoding="utf-8")


def _run(capsys, decode: bool = False) -> int:
    return debug.cmd_debug(SimpleNamespace(decode=decode))


def _out(capsys) -> str:
    return capsys.readouterr().out


# ---------------------------------------------------------------- parser


def test_debug_parser_registered_and_wired():
    parser = cli.build_parser()
    args = parser.parse_args(["debug"])
    assert args.func is debug.cmd_debug
    assert args.decode is False
    args = parser.parse_args(["debug", "--decode"])
    assert args.decode is True


# ---------------------------------------------------------------- decode opt-in


def test_decode_never_runs_without_the_flag(monkeypatch, capsys, tmp_path):
    from type_as_you_speak import models

    def _boom(*a, **k):
        raise AssertionError("the decode ran without --decode")

    monkeypatch.setattr(models, "_load_model", _boom)
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys)
    out = _out(capsys)
    assert rc == 0
    assert "--decode" in out  # the skipped section says why it is absent


def test_decode_uses_the_product_load_path_on_the_configured_device(
    monkeypatch, capsys, tmp_path
):
    from type_as_you_speak import models

    _write_config(
        tmp_path,
        'engine = "whisper"\nmodel_name = "medium.en"\ndevice = "auto"\n',
    )
    calls = []
    monkeypatch.setattr(models, "_preload_nvidia", lambda: calls.append("preload"))
    monkeypatch.setattr(
        models,
        "_load_model",
        lambda name, **k: calls.append(("load", name, k)) or object(),
    )
    monkeypatch.setattr(
        models, "_validate_gpu_decode", lambda m: calls.append("validate")
    )
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys, decode=True)
    assert rc == 0
    assert "preload" in calls  # the session's preload runs first (#854/#855 path)
    assert ("load", "medium.en", {"device": "cuda", "compute_type": "float16"}) in calls
    assert "validate" in calls  # the #553 throwaway decode


def test_decode_cpu_device_uses_int8(monkeypatch, capsys, tmp_path):
    from type_as_you_speak import models

    _write_config(
        tmp_path,
        'engine = "whisper"\nmodel_name = "small.en"\ndevice = "cpu"\n',
    )
    calls = []
    monkeypatch.setattr(models, "_preload_nvidia", lambda: None)
    monkeypatch.setattr(
        models, "_load_model", lambda name, **k: calls.append(k) or object()
    )
    monkeypatch.setattr(models, "_validate_gpu_decode", lambda m: None)
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys, decode=True)
    assert rc == 0
    assert calls == [{"device": "cpu", "compute_type": "int8"}]


def test_decode_skips_non_whisper_engines(monkeypatch, capsys, tmp_path):
    from type_as_you_speak import models

    _write_config(tmp_path, 'engine = "cohere"\n')
    monkeypatch.setattr(
        models,
        "_load_model",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not load")),
    )
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys, decode=True)
    out = _out(capsys)
    assert rc == 0
    assert "skipped" in out  # the torch-chain engines say why they skip


# ---------------------------------------------------------------- A: state dir


def test_state_dir_section_lists_files_and_pid_liveness(monkeypatch, capsys, tmp_path):
    state = state_files.state_dir()
    state.mkdir(parents=True, exist_ok=True)
    (state / "live.pid").write_text(str(os.getpid()), encoding="utf-8")
    (state / "old.pid").write_text("99999999", encoding="utf-8")
    (state / "live.lock").write_text("", encoding="utf-8")
    (state / "live.log").write_text("one line\n", encoding="utf-8")
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys)
    out = _out(capsys)
    assert rc == 0
    assert "live.pid" in out and "ALIVE" in out
    assert "old.pid" in out and "dead" in out  # stale residue is a fact, not a failure
    assert "live.lock" in out
    assert "live.log" in out


def test_missing_state_dir_is_reported_not_raised(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys)  # the hermetic world has no state dir at all
    out = _out(capsys)
    assert rc == 0
    assert "missing" in out.lower()


# ---------------------------------------------------------------- D: config vs disk vs log


def test_config_section_stats_paths_and_crossreferences_loader_noise(
    monkeypatch, capsys, tmp_path
):
    vc = tmp_path / "vc.txt"
    vc.write_text("# a command\n", encoding="utf-8")
    _write_config(
        tmp_path,
        f'voice_commands_file = "{vc}"\nhotwords_file = "{tmp_path}/missing.txt"\n',
    )
    state = state_files.state_dir()
    state.mkdir(parents=True, exist_ok=True)
    (state / "live.log").write_text(
        "hotwords file missing — inline list only\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys)
    out = _out(capsys)
    assert rc == 0
    assert "voice_commands_file" in out and "exists" in out
    assert "hotwords_file" in out and "MISSING" in out
    # The noise cross-reference names the loader label AND counts the
    # missing-file line (#958 wording: "file missing", not "file
    # unreadable" — the crossref must match both wordings).
    assert "hotwords" in out and "for 'hotwords': 1 line(s)" in out


# ---------------------------------------------------------------- E: signatures


def test_signature_inventory_normalises_counts_and_daily(monkeypatch, capsys, tmp_path):
    state = state_files.state_dir()
    state.mkdir(parents=True, exist_ok=True)
    (state / "live.log").write_text(
        "\n".join(
            [
                "2026-12-29T10:00:00 START (foreground) pid=12345",
                "2026-12-29T10:00:05 round[whisper] took 42.5s, typed (the quick brown fox)",
                "2026-12-29T10:01:00 whisper model failure: out of memory",
                "[live] an untimestamped line with pid=777",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys)
    out = _out(capsys)
    assert rc == 0
    # Privacy/normalisation pins: no raw pid, no raw float in the output.
    assert "pid=12345" not in out and "pid=777" not in out
    assert "42.5" not in out
    assert "pid=P" in out
    # Counts, daily ok/bad and the per-engine last event are the signal.
    assert "2026-12-29" in out
    assert "ok=" in out and "bad=" in out
    assert "whisper" in out and "failure" in out


def test_other_state_logs_are_inventoried(monkeypatch, capsys, tmp_path):
    state = state_files.state_dir()
    state.mkdir(parents=True, exist_ok=True)
    (state / "monitor.log").write_text(
        "2026-12-29T11:00:00 monitor started pid=4242\n", encoding="utf-8"
    )
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys)
    out = _out(capsys)
    assert rc == 0
    assert "monitor.log" in out
    assert "4242" not in out  # normalised in the other logs too


# ---------------------------------------------------------------- read-only + embedding


def test_debug_writes_nothing(monkeypatch, capsys, tmp_path):
    state = state_files.state_dir()
    state.mkdir(parents=True, exist_ok=True)
    (state / "live.log").write_text(
        "2026-12-29T10:00:00 hello pid=1\n", encoding="utf-8"
    )
    cfg_dir = tmp_path / "cfg" / "type-as-you-speak"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "config.toml").write_text('engine = "whisper"\n', encoding="utf-8")

    def _tree(root: Path):
        if not root.exists():
            return None
        return sorted(
            (p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*")
        )

    before_state, before_cfg = _tree(state), _tree(cfg_dir)
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys)
    assert rc == 0
    assert _tree(state) == before_state, "debug wrote into the state dir"
    assert _tree(cfg_dir) == before_cfg, "debug wrote into the config dir"


def test_embeds_doctor_and_status_in_full(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys)
    out = _out(capsys)
    assert rc == 0
    # doctor's rendered report and status's human report, unfiltered.
    assert "Strict offline" in out
    assert "tays: not running" in out


def test_exit_code_zero_on_a_broken_world(monkeypatch, capsys, tmp_path):
    # No state dir, no config: a report, never a verdict — doctor's contract.
    monkeypatch.setattr(debug, "_tray_processes", lambda: [])
    rc = _run(capsys)
    assert rc == 0


# ---------------------------------------------------------------- docs surface


def test_usage_docs_list_the_debug_command():
    for doc in ("docs/usage.md", "docs/fr/usage.md"):
        text = Path(doc).read_text(encoding="utf-8")
        assert "tays debug" in text, f"{doc} does not list the debug command"
