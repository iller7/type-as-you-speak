"""The machine-readable status contract (``tays status --json``) and the
human-readable ``tays status`` — the functions the existing readiness tests
didn't reach: GPU/CPU name lookups, the GPU-name branch of the
status dict, and both ``cmd_status`` paths."""

import json
from types import SimpleNamespace

from type_as_you_speak import cli, state_files


def _base(monkeypatch, tmp_path, running: bool = True, device: str = "cpu"):
    monkeypatch.setattr(
        cli.system, "_is_running", lambda: (running, 123 if running else None)
    )
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    # The state-file protocol resolves its own directory (#697): point the
    # owner at the same tmp dir the system-level patch uses.
    monkeypatch.setattr(state_files, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.status, "_cpu_name", lambda: None)
    monkeypatch.setattr(
        cli.system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {
                "engine": "whisper",
                "model_name": "small.en",
                "device": device,
                "strict_offline": False,
            },
            config_warnings=lambda: [],
            corrections_warnings=lambda: [],
        ),
    )


# ---- GPU / CPU name lookups (descriptive status line) -----------------------


def test_gpu_name_delegates_to_the_detection_owner(monkeypatch):
    # #784: status decorates the line with the owner's name — the parsing,
    # the vendor order and the failure states are the owner's contract
    # (test_gpus.py), not a second implementation here.
    from type_as_you_speak import gpus

    monkeypatch.setattr(
        gpus,
        "probe_nvidia",
        lambda: gpus.GpuProbe(gpus.ProbeState.FOUND, name="NVIDIA GeForce RTX 5090"),
    )
    assert cli._gpu_name() == "NVIDIA GeForce RTX 5090"

    # An NVIDIA probe that failed is no name — but neither is it absence:
    # the descriptive line simply has nothing confirmed to show.
    monkeypatch.setattr(
        gpus,
        "probe_nvidia",
        lambda: gpus.GpuProbe(gpus.ProbeState.UNKNOWN, reason="nvidia-smi exited 1"),
    )
    monkeypatch.setattr(
        gpus,
        "probe_amd",
        lambda: gpus.GpuProbe(gpus.ProbeState.FOUND, name="Radeon RX 7900 XTX"),
    )
    assert cli._gpu_name() == "Radeon RX 7900 XTX"


class _FakeFile:
    def __init__(self, lines) -> None:
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        return iter(self._lines)


def _patch_cpuinfo(monkeypatch, lines):
    """Fake only the ``/proc/cpuinfo`` open; leave every other open alone."""
    import builtins

    real = builtins.open

    def fake(path, *a, **kw):
        if str(path).endswith("cpuinfo"):
            return _FakeFile(lines)
        return real(path, *a, **kw)

    monkeypatch.setattr("builtins.open", fake)


def test_cpu_name_reads_model_name_from_cpuinfo(monkeypatch):
    _patch_cpuinfo(
        monkeypatch,
        ["processor\t: 0\n", "model name\t: AMD Ryzen 9 9950X\n", "flags\t: x\n"],
    )
    assert cli._cpu_name() == "AMD Ryzen 9 9950X"


def test_cpu_name_falls_back_to_lscpu(monkeypatch):
    import builtins

    real = builtins.open

    def fake(path, *a, **kw):
        if str(path).endswith("cpuinfo"):
            raise OSError("no cpuinfo")
        return real(path, *a, **kw)

    monkeypatch.setattr("builtins.open", fake)
    monkeypatch.setattr(
        cli.status.subprocess,
        "run",
        lambda cmd, **kw: SimpleNamespace(
            stdout="Model name\t: Intel(R) Core(TM) i7\n"
        ),
    )
    assert cli._cpu_name() == "Intel(R) Core(TM) i7"


def test_cpu_name_none_when_unavailable(monkeypatch):
    import builtins

    real = builtins.open

    def fake(path, *a, **kw):
        if str(path).endswith("cpuinfo"):
            raise OSError("no cpuinfo")
        return real(path, *a, **kw)

    monkeypatch.setattr("builtins.open", fake)
    monkeypatch.setattr(
        cli.status.subprocess, "run", lambda cmd, **kw: SimpleNamespace(stdout="")
    )
    assert cli._cpu_name() is None


def test_cpu_vendor_reads_vendor_id_from_cpuinfo(monkeypatch):
    # #1068: the Device row's CPU option wears the silicon's vendor mark —
    # the vendor comes from the same file the name does.
    _patch_cpuinfo(
        monkeypatch,
        [
            "processor\t: 0\n",
            "vendor_id\t: AuthenticAMD\n",
            "model name\t: AMD Ryzen 9 9950X\n",
        ],
    )
    assert cli.status._cpu_vendor() == "amd"
    _patch_cpuinfo(
        monkeypatch,
        [
            "processor\t: 0\n",
            "vendor_id\t: GenuineIntel\n",
            "model name\t: Intel(R) Core(TM) i7\n",
        ],
    )
    assert cli.status._cpu_vendor() == "intel"


def test_cpu_vendor_unknown_when_the_vendor_is_not_listed(monkeypatch):
    # An unlisted vendor string reads None outright; a missing vendor_id
    # line (aarch64 boards have none) falls through to lscpu, stubbed
    # empty here — both read None, and the caller falls back to the
    # generic chip, never a wrong vendor's mark.
    _patch_cpuinfo(monkeypatch, ["processor\t: 0\n", "vendor_id\t: SomeOtherVendor\n"])
    assert cli.status._cpu_vendor() is None
    import builtins

    real = builtins.open

    def fake(path, *a, **kw):
        if str(path).endswith("cpuinfo"):
            return _FakeFile(["processor\t: 0\n", "model name\t: ARM Cortex-A76\n"])
        return real(path, *a, **kw)

    monkeypatch.setattr("builtins.open", fake)
    monkeypatch.setattr(
        cli.status.subprocess, "run", lambda cmd, **kw: SimpleNamespace(stdout="")
    )
    assert cli.status._cpu_vendor() is None


def test_cpu_vendor_falls_back_to_lscpu(monkeypatch):
    import builtins

    real = builtins.open

    def fake(path, *a, **kw):
        if str(path).endswith("cpuinfo"):
            raise OSError("no cpuinfo")
        return real(path, *a, **kw)

    monkeypatch.setattr("builtins.open", fake)
    monkeypatch.setattr(
        cli.status.subprocess,
        "run",
        lambda cmd, **kw: SimpleNamespace(stdout="Vendor ID:\tAuthenticAMD\n"),
    )
    assert cli.status._cpu_vendor() == "amd"
    monkeypatch.setattr(
        cli.status.subprocess, "run", lambda cmd, **kw: SimpleNamespace(stdout="")
    )
    assert cli.status._cpu_vendor() is None


# ---- the GPU-name branch of the status dict ---------------------------------


def test_status_dict_adds_gpu_when_the_live_session_is_on_gpu(monkeypatch, tmp_path):
    # The GPU name is only shown for a CONFIRMED live session (live.json whose pid
    # matches the running one) that reports a cuda/rocm device.
    _base(monkeypatch, tmp_path, running=True, device="cpu")
    (tmp_path / "live.json").write_text(
        json.dumps({"pid": 123, "state": "listening", "device": "cuda"})
    )
    monkeypatch.setattr(cli.status, "_gpu_name", lambda: "NVIDIA GeForce RTX 5090")
    st = cli._status_dict()
    assert st["device"] == "cuda"
    assert st["gpu"] == "NVIDIA GeForce RTX 5090"


def test_status_dict_omits_gpu_without_a_confirmed_gpu_session(monkeypatch, tmp_path):
    _base(monkeypatch, tmp_path, running=True, device="cuda")
    monkeypatch.setattr(cli.status, "_gpu_name", lambda: "NVIDIA GeForce RTX 5090")
    st = cli._status_dict()
    assert "gpu" not in st, "no confirmed live session -> no speculative GPU name"


def test_status_dict_reports_the_configured_engine(monkeypatch, tmp_path):
    # the fake config is complete, like the real load_config() output the
    # production paths hand it (#791): the engine key is explicit
    _base(monkeypatch, tmp_path, running=False, device="cpu")
    assert cli._status_dict()["engine"] == "whisper"


def test_status_dict_live_engine_overrides_the_config(monkeypatch, tmp_path):
    _base(monkeypatch, tmp_path, running=True, device="cpu")
    (tmp_path / "live.json").write_text(
        json.dumps({"pid": 123, "state": "listening", "engine": "test-blob"})
    )
    assert cli._status_dict()["engine"] == "test-blob"


# ---- cmd_status: both the JSON and human paths ------------------------------


def test_cmd_status_json_is_machine_readable(monkeypatch, tmp_path, capsys):
    _base(monkeypatch, tmp_path, running=False, device="cpu")
    rc = cli.cmd_status(SimpleNamespace(json=True))
    st = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert st["app"] == "type-as-you-speak"
    assert st["running"] is False
    assert st["state"] == "stopped"


def test_cmd_status_human_is_not_running(monkeypatch, tmp_path, capsys):
    # #877: a stopped session is the report, not a failure — status exits 0
    # in both states, the same contract --json already carried (consumers
    # read the state, never the exit code), and the one stop/cancel report
    # in the same state.
    monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
    rc = cli.cmd_status(SimpleNamespace(json=False))
    assert rc == 0
    assert "not running" in capsys.readouterr().out


def test_cmd_status_only_shows_current_session_metadata(monkeypatch, tmp_path, capsys):
    _base(monkeypatch, tmp_path)
    (tmp_path / "live.log").write_text("model: private-sentinel\nprivate-sentinel\n")
    (tmp_path / "live.json").write_text(
        json.dumps(
            {"pid": 123, "model": "tiny.en", "device": "cpu", "state": "listening"}
        )
    )
    assert cli.cmd_status(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "running (pid 123)" in out
    assert "model: tiny.en on cpu" in out
    assert "private-sentinel" not in out


def test_human_status_does_not_repeat_untrusted_metadata(monkeypatch, tmp_path, capsys):
    _base(monkeypatch, tmp_path)
    (tmp_path / "live.json").write_text(
        json.dumps(
            {
                "pid": 123,
                "model": "/tmp/private-sentinel",
                "device": "cpu\\nprivate-sentinel",
            }
        )
    )
    assert cli.cmd_status(SimpleNamespace(json=False)) == 0
    assert "private-sentinel" not in capsys.readouterr().out


def test_effective_commit_lag_respects_the_engine_and_current_session(
    monkeypatch, tmp_path
):
    _base(monkeypatch, tmp_path, running=False)
    cfg = dict(
        model_name="tiny.en",
        engine="whisper",
        device="cpu",
        strict_offline=True,
        commit_lag_s=1.2,
    )
    monkeypatch.setattr(cli.system._config, "load_config", lambda: cfg)
    assert cli._status_dict()["commit_lag_s"] == 2.5
    cfg["engine"] = "granite"
    assert cli._status_dict()["commit_lag_s"] == 1.2
    cfg["commit_lag_s"] = 3.25
    assert cli._status_dict()["commit_lag_s"] == 3.25
    monkeypatch.setattr(cli.system, "_is_running", lambda: (True, 123))
    assert cli._status_dict()["commit_lag_s"] is None
    for lag, expected in [
        (2.5, 2.5),
        ("private", None),
        (True, None),
        (float("nan"), None),
    ]:
        (tmp_path / "live.json").write_text(
            json.dumps({"pid": 123, "engine": "whisper", "commit_lag_s": lag})
        )
        assert cli._status_dict()["commit_lag_s"] == expected


def test_only_a_live_popup_requests_the_private_meter(monkeypatch, tmp_path, capsys):
    directory = tmp_path / "state #1"
    directory.mkdir()
    _base(monkeypatch, directory)
    monkeypatch.setenv("TAYS_PLASMA_METER", "1")
    args = cli.build_parser().parse_args(["status", "--json"])
    assert args.func(args) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["meter_url"] == (directory / "level.ini").as_uri()
    marker = directory / "plasma.meter"
    marker.unlink()
    monkeypatch.delenv("TAYS_PLASMA_METER")
    assert cli.cmd_status(SimpleNamespace(json=True)) == 0
    assert "meter_url" not in json.loads(capsys.readouterr().out)
    monkeypatch.setenv("TAYS_PLASMA_METER", "1")
    _base(monkeypatch, directory, running=False)
    assert args.func(args) == 0
    assert "meter_url" not in json.loads(capsys.readouterr().out)
    assert not marker.exists()


def test_status_ignores_invalid_or_future_meter_values(monkeypatch, tmp_path):
    import time

    _base(monkeypatch, tmp_path)
    for ts, value in [
        (None, 0.2),
        ("oops", 0.3),
        (time.time() + 10, 0.4),
        (time.time(), "text"),
        (time.time(), 2),
    ]:
        (tmp_path / "level.json").write_text(json.dumps({"ts": ts, "level": value}))
        assert cli._status_dict()["level"] is None


# ---- config warnings in the status surfaces (issue #436) ----------------------


def test_status_warnings_are_additive_and_visible(monkeypatch, tmp_path, capsys):
    _base(monkeypatch, tmp_path, running=False, device="cpu")
    warnings = ["unknown setting 'moodle_name' - ignored"]
    monkeypatch.setattr(cli.system._config, "config_warnings", lambda: warnings)
    assert cli.cmd_status(SimpleNamespace(json=True)) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["warnings"] == warnings, "the JSON contract carries the warnings"
    # #877: stopped is the report, not a failure — human mode exits 0 here
    # too, like --json above.
    assert cli.cmd_status(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "not running" in out
    assert "moodle_name" in out, "the human status surfaces the warnings too"


def test_a_clean_config_reports_no_warnings(monkeypatch, tmp_path):
    _base(monkeypatch, tmp_path, running=False, device="cpu")
    assert cli._status_dict()["warnings"] == []


def test_status_warnings_read_the_real_config_file(monkeypatch, tmp_path):
    # No _base fake here: the hermetic config module reads the real (tmp)
    # config file, so the whole path - file -> warnings -> status - is one test.
    from type_as_you_speak import config

    p = config.user_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("moodle_name = 1\n")
    monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(cli.status, "_cpu_name", lambda: None)
    st = cli._status_dict()
    assert any("moodle_name" in w for w in st["warnings"]), st["warnings"]


def test_status_warnings_carry_corrections_counts(monkeypatch, tmp_path, capsys):
    """#897: the status surface carries the corrections malformed counts
    too — the additive warnings key, whole path: config file -> corrections
    file -> warnings. Counts only, never line content."""
    from type_as_you_speak import config

    # No _base fake: its load_config double carries no corrections keys and
    # its config_warnings stub would hide the real surface.
    rules = tmp_path / "rules.txt"
    rules.write_text("dropafter: the bold\n", encoding="utf-8")
    p = config.user_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f'cleanup_rules_file = "{rules}"\n', encoding="utf-8")
    monkeypatch.setattr(cli.system, "_is_running", lambda: (False, None))
    monkeypatch.setattr(cli.status, "_cpu_name", lambda: None)
    st = cli._status_dict()
    joined = "\n".join(st["warnings"])
    assert f"cleanup rules file {rules}: 1 malformed line(s) skipped" in joined
    assert "the bold" not in joined  # counts, never content
    assert cli.cmd_status(SimpleNamespace(json=False)) == 0
    assert "malformed" in capsys.readouterr().out


# ---- install-path and source-first wiring disclosure (issue #469) ------------------


def test_status_discloses_install_path_and_wiring(monkeypatch, tmp_path):
    _base(monkeypatch, tmp_path, running=False)
    st = cli._status_dict()
    assert st["wired_checkout"] is None
    assert st["wiring_mismatch"] is False
    assert st["install_path"], "every surface discloses where this install lives"
    # The wiring state lives under XDG_STATE_HOME (the hermetic conftest puts
    # it under tmp_path); a wiring pointing elsewhere is exactly the drift
    # the surfaces must show before a session misbehaves.
    state = tmp_path / "state" / "type-as-you-speak"
    state.mkdir(parents=True)
    wiring_file = state / "wiring.json"
    wiring_file.write_text(
        json.dumps({"mode": "unmanaged", "checkout": "/somewhere/else"})
    )
    st = cli._status_dict()
    assert st["wired_checkout"] == "/somewhere/else"
    assert st["wiring_mismatch"] is True
    wiring_file.write_text(
        json.dumps({"mode": "unmanaged", "checkout": st["install_path"]})
    )
    st = cli._status_dict()
    assert st["wiring_mismatch"] is False


def test_status_human_output_discloses_the_install_path(monkeypatch, tmp_path, capsys):
    _base(monkeypatch, tmp_path, running=False)
    cli.cmd_status(SimpleNamespace(json=False))
    out = capsys.readouterr().out
    assert "installed at" in out


def test_status_human_output_names_the_version(monkeypatch, tmp_path, capsys):
    # #18-B: the human status text shows the build next to the install
    # location — the JSON contract already carries it; the surface must too.
    from type_as_you_speak import __version__

    _base(monkeypatch, tmp_path, running=False)
    cli.cmd_status(SimpleNamespace(json=False))
    out = capsys.readouterr().out
    assert __version__ in out


def test_status_carries_the_build_identity(monkeypatch, tmp_path, capsys):
    """#911: the build identity rides both contracts — `tays status --json`
    exposes the same fields the human line renders: the short commit a
    source checkout runs, between the version and the install location."""
    from type_as_you_speak import wiring

    _base(monkeypatch, tmp_path, running=False)
    monkeypatch.setattr(wiring, "build_id", lambda: "9ce14c9")
    st = cli._status_dict()
    assert st["build"] == "9ce14c9"
    cli.cmd_status(SimpleNamespace(json=False))
    out = capsys.readouterr().out
    assert "  build: 9ce14c9" in out
    assert out.index("build: 9ce14c9") < out.index("installed at")


def test_status_without_a_build_identity_never_fabricates_one(
    monkeypatch, tmp_path, capsys
):
    # A packaged install: the JSON field is null and the human line omits
    # the build entirely — the version stays the identity (#911).
    from type_as_you_speak import wiring

    _base(monkeypatch, tmp_path, running=False)
    monkeypatch.setattr(wiring, "build_id", lambda: None)
    st = cli._status_dict()
    assert st["build"] is None
    cli.cmd_status(SimpleNamespace(json=False))
    out = capsys.readouterr().out
    assert "  build:" not in out


def test_status_human_output_warns_on_wiring_drift(monkeypatch, tmp_path, capsys):
    _base(monkeypatch, tmp_path, running=True)
    state = tmp_path / "state" / "type-as-you-speak"
    state.mkdir(parents=True)
    (state / "wiring.json").write_text(
        json.dumps({"mode": "unmanaged", "checkout": "/somewhere/else"})
    )
    assert cli.cmd_status(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "/somewhere/else" in out
    assert "warning" in out.lower()
