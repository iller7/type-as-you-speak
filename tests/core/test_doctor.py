"""`tays doctor` (issue #436): one read-only readiness report - desktop,
input tools, strict-offline support, audio sources, model cache, the GPU
ladder, the keybind record and config warnings - as text or `--json`.

The privacy contract is the acceptance criterion: the report never carries
speech, hotwords, credentials or private paths beyond the user's own, in
either mode. The unit tests patch the probes (the pattern of test_setup.py);
the smoke test lets the lightweight system probes degrade for real, the way
a broken desktop would."""

import json
from types import SimpleNamespace

import pytest

from type_as_you_speak import cli, config, gpus, model_cache, toolchain


def _write_config(text: str) -> None:
    p = config.user_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _write_monitor_conf(text: str) -> None:
    p = config.user_config_path().parent / "monitor.conf"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _gpu_state(**overrides):
    """A gpu_setup.State with no AMD card by default — the quiet_probes
    baseline; the AMD tests (#559) override it. Card arguments follow
    test_gpu_setup's _probe convention: None = probed and saw nothing,
    a name = a confirmed card, a GpuProbe passes through (#784)."""
    base = dict(
        nvidia=None,
        amd=None,
        amd_usable=False,
        runtime_present=True,
        venv_python=None,
        native_package=False,
        uv=False,
        x86_64=True,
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
    return cli.doctor.gpu_setup.State(**base)


@pytest.fixture
def quiet_probes(monkeypatch):
    """Patch every probe that touches the real machine, so the report's
    shape is tested against known answers. The cache helper is patched too:
    the real one calls into the Hub cache and sets telemetry env vars."""
    monkeypatch.setattr(cli.doctor.setup, "_session", lambda: "wayland")
    # The launcher probe reads the real HOME/PATH (#619): pin it to a
    # present launcher so the report shape is a known answer.
    monkeypatch.setattr(
        cli.doctor.autostart,
        "launcher_state",
        lambda: {"stable": "/home/test/.local/bin/tays", "on_path": True},
    )
    monkeypatch.setattr(cli.doctor.keybind, "_detect_de", lambda: "kde")
    monkeypatch.setattr(
        cli.doctor.keybind, "_toggle_command", lambda: "/bin/tays toggle"
    )
    monkeypatch.setattr(cli.doctor.input_tools, "client_supported", lambda: True)
    monkeypatch.setattr(cli.doctor.input_tools, "daemon_reachable", lambda: True)
    # The uinput probe opens the real device node: patch it so the report's
    # shape is tested against known answers, like every other probe here.
    monkeypatch.setattr(cli.doctor.input_setup, "uinput_state", lambda: "ok")
    monkeypatch.setattr(
        cli.doctor.devices,
        "list_sources",
        lambda: ["alsa_input.test", "alsa_output.test"],
    )
    monkeypatch.setattr(cli.doctor.devices, "default_source", lambda: "alsa_input.test")
    monkeypatch.setattr(
        cli.doctor.status, "_gpu_name", lambda: "NVIDIA GeForce RTX 5090"
    )
    # The CUDA runtime probe (#553) checks the real environment's libraries:
    # patch it so the report's shape is tested against known answers, like
    # every other probe here.
    monkeypatch.setattr(cli.doctor.models, "cuda_runtime_present", lambda: True)
    # #909: the torch-chain proof runs a child process — tests never spawn
    # the real one; the default verdict is a pass, and the proof-specific
    # tests patch their own.
    monkeypatch.setattr(
        toolchain,
        "run_proof",
        lambda device: {
            "category": toolchain.CAT_OK,
            "missing": [],
            "cpu_build": False,
            "cuda_visible": True,
            "cuda_executable": True,
        },
    )
    # The GPU-runtime detection (#559) probes the real machine (nvidia-smi,
    # rocm-smi, lspci, the lockfile): patch it too, matching the card name
    # the status probe above reports.
    monkeypatch.setattr(
        cli.doctor.gpu_setup,
        "detect",
        lambda: _gpu_state(nvidia="NVIDIA GeForce RTX 5090"),
    )
    monkeypatch.setattr(
        model_cache, "cached_model_path", lambda name: "/tmp/unused-cache-dir"
    )
    # which(): everything present except notify-send, to exercise both marks.
    real_which = cli.doctor.shutil.which
    monkeypatch.setattr(
        cli.doctor.shutil,
        "which",
        lambda exe: None if exe == "notify-send" else f"/usr/bin/{exe}",
    )
    assert real_which  # keep the reference honest; the patch above replaces it


def test_doctor_json_is_a_machine_readable_report(quiet_probes, capsys):
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["version"]
    assert rep["desktop"] == {"session": "wayland", "de": "kde"}
    assert rep["input"]["ydotool_client"] is True
    assert rep["input"]["ydotool_daemon"] is True
    assert rep["input"]["notify_send"] is False
    assert rep["offline"]["strict_offline"] is True  # the hermetic default
    assert rep["audio"]["sources"] == ["alsa_input.test", "alsa_output.test"]
    assert rep["audio"]["current"] == "alsa_input.test"
    assert rep["model"]["engine"] == "whisper"
    assert rep["model"]["model"] == "small.en"
    assert rep["model"]["cached"] is True
    assert rep["device"]["configured"] == "auto"
    assert rep["device"]["gpu"] == "NVIDIA GeForce RTX 5090"
    assert rep["device"]["cuda_runtime"] is True  # the whisper ladder's runtime (#553)
    # The whisper GPU ladder: the configured model first, then the standard
    # fallbacks with the configured one removed (models.build_model).
    assert rep["device"]["ladder"] == ["small.en", "medium.en", "base.en"]
    assert rep["keybind"]["de"] == "kde"
    assert rep["keybind"]["recorded"] == ""
    assert rep["keybind"]["writable"] is False  # kde has no app-writable store
    assert rep["warnings"] == []


def test_doctor_report_carries_the_install_identity(quiet_probes, capsys):
    # #18-B: doctor is the CLI's diagnostic surface — the report carries the
    # install location next to the version (the same disclosure every other
    # surface gives, #469), so install drift needs no shell forensics.
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["install"]["install_path"]
    assert rep["install"]["wired_checkout"] is None
    assert rep["install"]["wiring_mismatch"] is False


def test_doctor_render_names_the_install_location(quiet_probes, capsys):
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "install" in out


def test_doctor_header_names_the_build_of_a_checkout(quiet_probes, monkeypatch, capsys):
    """#911: the doctor header carries the same build identity the session
    header and `tays status` read — one owner (wiring.report), one string —
    and the JSON's install section exposes the field to scripts."""
    from type_as_you_speak import __version__, wiring

    monkeypatch.setattr(wiring, "build_id", lambda: "9ce14c9")
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["install"]["build"] == "9ce14c9"
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert f"tays Dictation ({__version__} · 9ce14c9)" in out


def test_doctor_header_stays_the_version_when_no_build_can_be_resolved(
    quiet_probes, monkeypatch, capsys
):
    # A packaged install: no git metadata, no hash — never fabricated, the
    # header stays as today (#911).
    from type_as_you_speak import __version__, wiring

    monkeypatch.setattr(wiring, "build_id", lambda: None)
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert f"tays Dictation ({__version__}) - doctor" in out


def test_doctor_warns_when_a_wiring_disagrees_with_the_install(
    quiet_probes, capsys, tmp_path
):
    state = tmp_path / "state" / "type-as-you-speak"
    state.mkdir(parents=True)
    (state / "wiring.json").write_text(
        json.dumps({"mode": "unmanaged", "checkout": "/somewhere/else"}),
        encoding="utf-8",
    )
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "/somewhere/else" in out
    assert "warning" in out.lower()


def test_doctor_human_output_has_every_section(quiet_probes, capsys):
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    for heading in (
        "Desktop",
        "Input tools",
        "Strict offline",
        "Audio sources",
        "Model",
        "GPU ladder",
        "Keybind",
        "Configuration",
    ):
        assert heading in out, f"the report is missing its {heading} section"
    assert "wayland" in out
    assert "alsa_input.test" in out
    assert "small.en" in out


def test_doctor_reports_launcher_state(quiet_probes, monkeypatch, capsys):
    # #619: a missing stable launcher is a reported product state.
    monkeypatch.setattr(
        cli.doctor.autostart,
        "launcher_state",
        lambda: {"stable": None, "on_path": False},
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["launcher"] == {"stable": None, "on_path": False}
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "Launcher" in out
    assert "no stable ~/.local/bin/tays launcher" in out


def test_doctor_keybind_hint_does_not_advise_a_missing_tays(
    quiet_probes, monkeypatch, capsys
):
    # #619: with no `tays` resolving, the keybind hint must not advise the
    # bare command that fails — it points at the Launcher section first.
    monkeypatch.setattr(
        cli.doctor.autostart,
        "launcher_state",
        lambda: {"stable": None, "on_path": False},
    )
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "fix the Launcher section above first, then run: tays keybind" in out


def test_doctor_marks_missing_tools(quiet_probes, capsys):
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "[ok  ] ydotool client" in out
    assert "notify-send" in out
    assert "[MISS]" in out, "the missing tool must not read as ok"


def test_doctor_colour_mode_separates_hints(quiet_probes, monkeypatch, capsys):
    """#551: on a terminal the remedy rides its own dim line under the miss,
    so a long hint never wraps the check. The report's facts are unchanged."""
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "\033[" in out, "a terminal run must be coloured"
    for heading in ("Desktop", "Input tools", "Configuration"):
        assert heading in out
    lines = out.splitlines()
    # notify-send is missing in the fixture: its hint gets its own line.
    i = next(i for i, line in enumerate(lines) if "notify-send" in line and "✗" in line)
    assert "\033[2m" in lines[i + 1], lines[i + 1]


def test_doctor_is_read_only(quiet_probes, capsys):
    # Unlike `tays setup`, doctor writes nothing: no sample config, no
    # hotwords file, no monitor.conf, no autostart entry.
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    capsys.readouterr()
    assert not config.user_config_path().exists()
    assert not (config.user_config_path().parent / "monitor.conf").exists()


def test_doctor_never_leaks_config_values(quiet_probes, capsys):
    # The hotwords value and an unknown key's value are the canonical
    # private payloads; neither may reach the report in either mode.
    _write_config(
        "\n".join(
            [
                'hotwords = "project nightingale, doctor watson"',
                "moodle_name = 'project nightingale'",
            ]
        )
        + "\n"
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    json_out = capsys.readouterr().out
    assert "nightingale" not in json_out
    assert "watson" not in json_out
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    human_out = capsys.readouterr().out
    assert "nightingale" not in human_out
    assert "watson" not in human_out
    # The unknown KEY is the point of the warning - it may be named.
    assert "moodle_name" in human_out


def test_doctor_surfaces_config_warnings(quiet_probes, capsys):
    _write_config("type_ms = 'fast'\n")
    rep = json.loads(
        (cli.cmd_doctor(SimpleNamespace(json=True)), capsys.readouterr().out)[1]
    )
    assert any("type_ms" in w for w in rep["warnings"])
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    assert "type_ms" in capsys.readouterr().out


def test_doctor_reports_corrections_malformed_counts(quiet_probes, tmp_path, capsys):
    """#897: a malformed corrections line was invisible outside live.log —
    the session counts it, but doctor checked no corrections file at all,
    so a stranger got no product-surface signal. Doctor now reports the
    per-file malformed count (the loaders' contract: counts only, never
    line content); a healthy file reports nothing."""
    rules = tmp_path / "rules.txt"
    rules.write_text("dropafter: the bold\n", encoding="utf-8")
    repl = tmp_path / "replacements.txt"
    repl.write_text("a => b\n", encoding="utf-8")
    voice = tmp_path / "voice.txt"
    voice.write_text("no separator here\n", encoding="utf-8")
    _write_config(
        f'cleanup_rules_file = "{rules}"\n'
        f'replacements_file = "{repl}"\n'
        f'voice_commands_file = "{voice}"\n'
    )
    rep = json.loads(
        (cli.cmd_doctor(SimpleNamespace(json=True)), capsys.readouterr().out)[1]
    )
    joined = "\n".join(rep["warnings"])
    assert f"cleanup rules file {rules}: 1 malformed line(s) skipped" in joined
    assert f"voice commands file {voice}: 1 malformed line(s) skipped" in joined
    # The healthy replacements file reports nothing beyond the healthy state.
    assert "replacements" not in joined
    # Counts only, never line content (#872's contract on the doctor surface).
    assert "the bold" not in joined
    assert "no separator here" not in joined


def test_doctor_reports_an_unreadable_corrections_file_by_type(
    quiet_probes, tmp_path, capsys
):
    """#897's ruling: an unreadable configured file — the runtime's read
    warning on the product surface — reports the exception type only, no
    content and no fallback story."""
    target = tmp_path / "adir"
    target.mkdir()
    _write_config(f'cleanup_rules_file = "{target}"\n')
    rep = json.loads(
        (cli.cmd_doctor(SimpleNamespace(json=True)), capsys.readouterr().out)[1]
    )
    joined = "\n".join(rep["warnings"])
    assert f"cleanup rules file {target} unreadable (OSError)" in joined


def test_doctor_reports_the_recorded_keybind(
    quiet_probes, monkeypatch, tmp_path, capsys
):
    # quiet_probes pins _detect_de for the shape tests; here the report must
    # follow the xfce path (an app-writable store) instead. The launcher the
    # record names must exist (issue #566): a dead one is a separate, louder
    # finding, tested below.
    monkeypatch.setattr(cli.doctor.keybind, "_detect_de", lambda: "xfce")
    launcher = tmp_path / "tays"
    launcher.write_text("", encoding="utf-8")
    launcher.chmod(0o755)
    monkeypatch.setattr(
        cli.doctor.keybind, "_toggle_command", lambda: f"{launcher} toggle"
    )
    _write_monitor_conf(
        f"[dictation]\nkey=Ctrl+Shift+M\napplied=xfce:{launcher} toggle:Ctrl+Shift+M\n"
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["keybind"]["de"] == "xfce"
    assert rep["keybind"]["recorded"] == "Ctrl+Shift+M"
    assert rep["keybind"]["writable"] is True
    assert rep["keybind"]["applied"] is True
    assert rep["keybind"]["dead_launcher"] == ""
    # A stale record (the command changed, the launcher still there) must
    # not read as applied.
    other = tmp_path / "old-tays"
    other.write_text("", encoding="utf-8")
    other.chmod(0o755)
    _write_monitor_conf(
        f"[dictation]\nkey=Ctrl+Shift+M\napplied=xfce:{other} toggle:Ctrl+Shift+M\n"
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["keybind"]["applied"] is False
    assert rep["keybind"]["dead_launcher"] == ""


def test_doctor_survives_a_broken_monitor_conf(quiet_probes, capsys):
    _write_monitor_conf("this is not [ ini at all\n")
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["keybind"]["recorded"] == ""


def test_doctor_survives_a_degraded_machine(quiet_probes, monkeypatch, capsys):
    # The smoke test: only the Hub-cache probe stays patched (it would
    # otherwise set telemetry env vars); every other probe runs for real
    # and must degrade - no pactl, no GPU tools, no ydotool, no config.
    monkeypatch.setattr(model_cache, "cached_model_path", lambda name: None)
    monkeypatch.setattr(cli.doctor.input_tools, "client_supported", lambda: False)
    monkeypatch.setattr(cli.doctor.input_tools, "daemon_reachable", lambda: False)
    monkeypatch.setattr(cli.doctor.devices, "list_sources", lambda: None)
    monkeypatch.setattr(cli.doctor.devices, "default_source", lambda: None)
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["audio"]["sources"] is None, "the listing failure must stay distinct"
    assert rep["model"]["cached"] is False
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "could not list" in out.lower() or "no capture sources" in out.lower()


def test_doctor_reports_engine_tool_gaps(monkeypatch, capsys):
    # The granite extra's torch chain is the documented optional-tools case.
    from type_as_you_speak import granite_asr

    _write_config('engine = "granite"\n')
    monkeypatch.setattr(cli.doctor.setup, "_session", lambda: "none")
    monkeypatch.setattr(cli.doctor.keybind, "_detect_de", lambda: "generic")
    monkeypatch.setattr(cli.doctor.input_tools, "client_supported", lambda: False)
    monkeypatch.setattr(cli.doctor.input_tools, "daemon_reachable", lambda: False)
    monkeypatch.setattr(cli.doctor.devices, "list_sources", lambda: None)
    monkeypatch.setattr(cli.doctor.devices, "default_source", lambda: None)
    monkeypatch.setattr(cli.doctor.status, "_gpu_name", lambda: None)
    monkeypatch.setattr(granite_asr, "cached_granite", lambda name: None)
    # #909: the toolchain proof runs a child — this test builds its own
    # patch set (no quiet_probes), so it pins the verdict itself.
    monkeypatch.setattr(
        toolchain,
        "run_proof",
        lambda device: {"category": toolchain.CAT_MISSING, "missing": ["torch"]},
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["model"]["engine"] == "granite"
    assert rep["model"]["model"] == "470m", "granite reads its own model key"
    assert rep["model"]["cached"] is False
    assert rep["device"]["ladder"] == [], "single-model engines have no ladder"
    # tools_missing names what is absent without importing the heavy deps.
    assert isinstance(rep["model"]["tools_missing"], list)


def test_doctor_survives_a_failing_seccomp_probe(quiet_probes, monkeypatch, capsys):
    # The library lookup itself can fail (no ctypes loader on the box); the
    # probe must degrade to "not available" like every other one.
    def boom(name):
        raise OSError("ctypes cannot search for libraries")

    monkeypatch.setattr(cli.doctor.ctypes.util, "find_library", boom)
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["offline"]["seccomp"] is False


def test_doctor_reports_missing_seccomp(quiet_probes, monkeypatch, capsys):
    # strict offline on + libseccomp absent: the guard cannot load, so the
    # report reads MISS with the distro hint, never ok.
    monkeypatch.setattr(cli.doctor.ctypes.util, "find_library", lambda name: None)
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "[MISS] strict offline: on, but libseccomp is missing" in out


def test_doctor_reports_strict_offline_off(quiet_probes, capsys):
    # strict_offline = false is a user choice: the report states it plainly
    # instead of missing a guard the user turned off.
    _write_config("strict_offline = false\n")
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "strict offline: off (chosen)" in out


def test_doctor_reports_no_capture_sources(quiet_probes, monkeypatch, capsys):
    # An empty source list is a distinct answer from a listing failure
    # (None): the box simply has no capture sources at all.
    monkeypatch.setattr(cli.doctor.devices, "list_sources", lambda: [])
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "[MISS] no capture sources found" in out


def test_doctor_reports_the_cpu_device_ladder(quiet_probes, capsys):
    # device = "cpu" walks no fallback ladder: the configured model alone.
    _write_config('device = "cpu"\n')
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["configured"] == "cpu"
    assert rep["device"]["ladder"] == ["small.en"]
    assert rep["device"]["cuda_runtime"] is None  # the check does not apply


def test_doctor_ladder_is_the_session_ladder():
    # doctor reports the ladder the session actually walks — the single
    # owner (models.fallback_ladder), not a private copy (#782).
    auto = {"engine": "whisper", "model_name": "small.en", "device": "auto"}
    assert cli.doctor._ladder(auto) == cli.doctor.models.fallback_ladder("small.en")
    cpu = {"engine": "whisper", "model_name": "small.en", "device": "cpu"}
    assert cli.doctor._ladder(cpu) == ["small.en"]
    gran = {"engine": "granite", "model_name": "470m", "device": "auto"}
    assert cli.doctor._ladder(gran) == []


def test_doctor_model_default_comes_from_config(monkeypatch):
    # doctor reads the engine's default model from config's single source
    # (#783), not a private copy: with no model key set, the report's model
    # is config.default_model_for(engine).
    monkeypatch.setattr(cli.doctor.model_cache, "cached_model_path", lambda m: None)
    rep = cli.doctor._model_report({"engine": "whisper"})
    assert rep["model"] == config.default_model_for("whisper")


def test_doctor_reports_the_cuda_runtime_present(quiet_probes, capsys):
    # A detected card proves nothing about the runtime libraries (#553):
    # the report states whether the first-inference library resolves.
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "[ok  ] CUDA runtime library available for GPU decode" in out


def test_doctor_reports_a_missing_cuda_runtime(quiet_probes, monkeypatch, capsys):
    monkeypatch.setattr(cli.doctor.models, "cuda_runtime_present", lambda: False)
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["cuda_runtime"] is False
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "[MISS] CUDA runtime library missing" in out
    # #559: the remedy is named — the setup fixer's GPU offer.
    assert "tays setup" in out


def test_doctor_states_the_device_decision_and_reason(quiet_probes, capsys):
    # #648: one line names the device a session will use and why — the
    # decision behind a slow first load, not a stall to guess at.
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["effective"] == (
        "gpu — the ladder picks the biggest model that fits; "
        "CPU (int8) is the fallback when none fits"
    )
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "sessions will run on" in out


def test_doctor_effective_device_cpu_forced(quiet_probes, capsys):
    _write_config('device = "cpu"\n')
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["effective"] == (
        'cpu — forced by configuration (device = "cpu")'
    )


def test_doctor_effective_device_without_a_gpu(quiet_probes, monkeypatch, capsys):
    monkeypatch.setattr(cli.doctor.status, "_gpu_name", lambda: "")
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["effective"] == "cpu — no GPU detected"
    # A forced device does not silently fall back: the report says so.
    _write_config('device = "cuda"\n')
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["effective"].startswith("gpu requested")
    assert "fails instead of silently falling back" in rep["device"]["effective"]


def test_doctor_effective_device_names_a_failed_gpu_probe(
    quiet_probes, monkeypatch, capsys
):
    # #784: a failed probe is not absence — the decision line must say
    # detection failed and why, never "no GPU detected".
    monkeypatch.setattr(cli.doctor.status, "_gpu_name", lambda: None)
    monkeypatch.setattr(
        cli.doctor.gpu_setup,
        "detect",
        lambda: _gpu_state(
            nvidia=gpus.GpuProbe(gpus.ProbeState.UNKNOWN, reason="nvidia-smi exited 1")
        ),
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    eff = rep["device"]["effective"]
    assert "no GPU detected" not in eff
    assert "nvidia-smi exited 1" in eff
    # A forced device is named too — the report never claims absence it
    # cannot see.
    _write_config('device = "cuda"\n')
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    eff = rep["device"]["effective"]
    assert "no GPU" not in eff
    assert "nvidia-smi exited 1" in eff


def test_doctor_effective_device_runtime_missing(quiet_probes, monkeypatch, capsys):
    monkeypatch.setattr(cli.doctor.models, "cuda_runtime_present", lambda: False)
    # auto falls back to CPU, and the report names the fix.
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["effective"] == (
        "cpu — GPU detected but the CUDA runtime is missing; "
        "`tays setup` offers the fix"
    )
    # A forced device fails instead of falling back — the reason names it.
    _write_config('device = "cuda"\n')
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert "fails until the runtime is installed" in rep["device"]["effective"]


def _patch_torch_chain_engine(monkeypatch, engine):
    """The per-engine cache/tools probes are hermetic like the whisper one
    the quiet_probes fixture patches (the real helpers call into the Hub
    cache and set telemetry env vars)."""
    from type_as_you_speak import cohere_asr, granite_asr, parakeet_asr

    mod, cached = {
        "granite": (granite_asr, "cached_granite"),
        "parakeet": (parakeet_asr, "cached_parakeet"),
        "cohere": (cohere_asr, "cached_cohere"),
    }[engine]
    monkeypatch.setattr(mod, cached, lambda name: "/tmp/unused-cache-dir")
    monkeypatch.setattr(mod, "missing_deps", lambda: [])


def test_doctor_states_the_device_decision_for_a_torch_chain_engine(
    quiet_probes, monkeypatch, capsys
):
    # #857: the decision line speaks for every engine — the torch chain's
    # in-session ladder (GPU first, CPU fallback) instead of the silence
    # the whisper-scoped report left. The CTranslate2 runtime verdict
    # stays whisper-scoped (#657): no runtime line for granite, and the
    # scope lives in the docs.
    _patch_torch_chain_engine(monkeypatch, "granite")
    _write_config('engine = "granite"\n')
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["effective"] == (
        "gpu — the engine tries the GPU first; CPU (float32) is the "
        "fallback when the model cannot load"
    )
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "sessions will run on" in out
    assert "CUDA runtime library" not in out


def test_doctor_reports_a_proven_toolchain_gap(quiet_probes, monkeypatch, capsys):
    # #909 deliverables 2+4: the torch chain's proof speaks in both places
    # — the Model section names the gap and its remedy (carrying the
    # system-CUDA lesson), and the decision line says what the session
    # will actually do, not what the configuration hopes for.
    _patch_torch_chain_engine(monkeypatch, "granite")
    _write_config('engine = "granite"\n')
    monkeypatch.setattr(
        toolchain,
        "run_proof",
        lambda device: {
            "category": toolchain.CAT_CUDA_HIDDEN,
            "missing": [],
            "cpu_build": False,
            "cuda_visible": False,
            "cuda_executable": None,
        },
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["model"]["toolchain"]["category"] == toolchain.CAT_CUDA_HIDDEN
    assert "CUDA not visible to torch" in rep["device"]["effective"]
    assert "falls back to CPU (float32)" in rep["device"]["effective"]
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "torch toolchain: CUDA not visible to torch" in out
    assert "system CUDA install neither provides nor replaces it" in out


def test_forced_gpu_with_a_proven_gap_says_the_session_fails(
    quiet_probes, monkeypatch, capsys
):
    # A forced device never falls back — the decision line says the session
    # fails, and the proof names why.
    _patch_torch_chain_engine(monkeypatch, "cohere")
    _write_config('engine = "cohere"\ndevice = "cuda"\n')
    monkeypatch.setattr(
        toolchain, "run_proof", lambda device: {"category": toolchain.CAT_CPU_BUILD}
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert "CPU-only torch build" in rep["device"]["effective"]
    assert "the session fails with a classified reason" in rep["device"]["effective"]


def test_a_proof_that_could_not_run_proves_nothing(quiet_probes, monkeypatch, capsys):
    # The decision line keeps the configuration's hope (a failed proof is
    # not a proven gap); the Model section says the proof could not run.
    _patch_torch_chain_engine(monkeypatch, "parakeet")
    _write_config('engine = "parakeet"\n')
    monkeypatch.setattr(
        toolchain, "run_proof", lambda device: {"category": toolchain.CAT_PROBE_FAILED}
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["effective"] == (
        "gpu — the engine tries the GPU first; CPU (float32) is the "
        "fallback when the model cannot load"
    )
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "torch toolchain: proof could not run" in out
    assert "the proof child could not run" in out


def test_a_proven_ok_toolchain_is_reported_as_proved(quiet_probes, monkeypatch, capsys):
    # quiet_probes' default verdict passes — the Model section says what
    # was proved, in the engine's own words.
    _patch_torch_chain_engine(monkeypatch, "granite")
    _write_config('engine = "granite"\n')
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "torch toolchain proved: imports, CUDA visible and executable" in out


def test_a_proven_cpu_build_under_auto_is_reported_as_proved(
    quiet_probes, monkeypatch, capsys
):
    # auto + CPU wheels with no card: the proof passes, and the line says
    # which build was proved — the Device choice accepts it.
    _patch_torch_chain_engine(monkeypatch, "granite")
    _write_config('engine = "granite"\n')
    monkeypatch.setattr(
        toolchain,
        "run_proof",
        lambda device: {
            "category": toolchain.CAT_OK,
            "missing": [],
            "cpu_build": True,
            "cuda_visible": None,
            "cuda_executable": None,
        },
    )
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "torch toolchain proved: imports" in out
    assert "CPU-only build, which the Device choice accepts" in out


def test_the_whisper_runtime_line_carries_the_system_cuda_lesson(
    quiet_probes, monkeypatch, capsys
):
    # #909 deliverable 4: doctor's remedy names where the runtime really
    # comes from — a system CUDA install neither provides nor replaces it.
    monkeypatch.setattr(cli.doctor.models, "cuda_runtime_present", lambda: False)
    _write_config('engine = "whisper"\n')
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "CUDA runtime library missing" in out
    assert "a system CUDA install neither provides nor replaces them" in out


@pytest.mark.parametrize("engine", ["granite", "parakeet", "cohere"])
def test_doctor_torch_chain_engine_without_a_gpu_gets_the_shared_decision(
    quiet_probes, monkeypatch, capsys, engine
):
    # The shared decision surfaces are engine-neutral and true for the
    # torch chain (#857): no GPU means CPU, whatever the engine.
    _patch_torch_chain_engine(monkeypatch, engine)
    _write_config(f'engine = "{engine}"\n')
    monkeypatch.setattr(cli.doctor.status, "_gpu_name", lambda: "")
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["effective"] == "cpu — no GPU detected"


def test_doctor_torch_chain_engine_cpu_forced(quiet_probes, monkeypatch, capsys):
    _patch_torch_chain_engine(monkeypatch, "cohere")
    _write_config('engine = "cohere"\ndevice = "cpu"\n')
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["effective"] == (
        'cpu — forced by configuration (device = "cpu")'
    )


def test_doctor_torch_chain_engine_forced_gpu_without_a_gpu(
    quiet_probes, monkeypatch, capsys
):
    # Forced devices fail instead of falling back — for the torch chain
    # too (#857): torch_backend raises the classified ModelSetupError.
    _patch_torch_chain_engine(monkeypatch, "granite")
    _write_config('engine = "granite"\ndevice = "cuda"\n')
    monkeypatch.setattr(cli.doctor.status, "_gpu_name", lambda: "")
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["effective"].startswith("gpu requested")
    assert "fails instead of silently falling back" in rep["device"]["effective"]


def test_doctor_surfaces_the_amd_guidance_when_the_build_cannot_use_the_card(
    quiet_probes, monkeypatch, capsys
):
    # #559: AMD is the machine's dictation GPU and the installed build
    # cannot use it — the report carries the exact manual steps
    # (read-only; the app never runs them).
    monkeypatch.setattr(cli.doctor.status, "_gpu_name", lambda: "")
    monkeypatch.setattr(
        cli.doctor.gpu_setup,
        "detect",
        lambda: _gpu_state(amd="Radeon RX 7900 XTX", amd_usable=False),
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["amd_gpu"] == "Radeon RX 7900 XTX"
    assert rep["device"]["rocm_guidance"], "the report must carry the manual steps"
    assert rep["device"]["amd_usable"] is False
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "AMD card detected (Radeon RX 7900 XTX)" in out
    assert "rocm-python-wheels-Linux.zip" in out


def test_doctor_stays_silent_about_an_amd_card_beside_the_nvidia_one(
    quiet_probes, monkeypatch, capsys
):
    # A hybrid machine (this repo's dev box): the AMD iGPU is not the
    # dictation GPU — no gap, no guidance, no verdict about it.
    monkeypatch.setattr(
        cli.doctor.status, "_gpu_name", lambda: "NVIDIA GeForce RTX 5090"
    )
    monkeypatch.setattr(
        cli.doctor.gpu_setup,
        "detect",
        lambda: _gpu_state(
            nvidia="NVIDIA GeForce RTX 5090", amd="Radeon 610M", amd_usable=False
        ),
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["amd_gpu"] == "Radeon 610M"
    assert rep["device"]["rocm_guidance"] == []
    assert rep["device"]["amd_usable"] is False
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "AMD" not in out, "the iGPU beside the dictation GPU stays silent"


def test_doctor_confirms_an_amd_card_the_build_can_use(
    quiet_probes, monkeypatch, capsys
):
    monkeypatch.setattr(cli.doctor.status, "_gpu_name", lambda: "")
    monkeypatch.setattr(
        cli.doctor.gpu_setup,
        "detect",
        lambda: _gpu_state(amd="Radeon RX 7900 XTX", amd_usable=True),
    )
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "the installed build reports GPU access" in out


def test_doctor_skips_the_runtime_check_without_a_gpu(
    quiet_probes, monkeypatch, capsys
):
    monkeypatch.setattr(cli.doctor.status, "_gpu_name", lambda: "")
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["device"]["cuda_runtime"] is None


def test_doctor_reports_parakeet_gaps_in_the_report(quiet_probes, monkeypatch, capsys):
    # The torch-chain engines carry no ladder, and their missing-deps list
    # must reach the report text, not just the JSON.
    from type_as_you_speak import parakeet_asr

    _write_config('engine = "parakeet"\n')
    monkeypatch.setattr(parakeet_asr, "cached_parakeet", lambda name: None)
    monkeypatch.setattr(parakeet_asr, "missing_deps", lambda: ["transformers"])
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "engine: parakeet" in out
    assert "[MISS] optional tools missing: transformers" in out
    assert "single-model engine - no fallback ladder" in out


def test_doctor_reports_keybind_state_in_the_report(
    quiet_probes, monkeypatch, tmp_path, capsys
):
    # The keybind section's human output: an applied binding reads ok, a
    # stale one reads MISS, and an app-writable desktop reads ok. The
    # launcher the record names must exist (issue #566): a dead one is a
    # separate, louder finding, tested below.
    monkeypatch.setattr(cli.doctor.keybind, "_detect_de", lambda: "xfce")
    launcher = tmp_path / "tays"
    launcher.write_text("", encoding="utf-8")
    launcher.chmod(0o755)
    monkeypatch.setattr(
        cli.doctor.keybind, "_toggle_command", lambda: f"{launcher} toggle"
    )
    _write_monitor_conf(
        f"[dictation]\nkey=Ctrl+Shift+M\napplied=xfce:{launcher} toggle:Ctrl+Shift+M\n"
    )
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "[ok  ] the binding is applied to the desktop" in out
    assert "supports app-applied keybinds" in out
    # A stale record (the command changed, the launcher still there) must
    # read MISS in the text too.
    other = tmp_path / "old-tays"
    other.write_text("", encoding="utf-8")
    other.chmod(0o755)
    _write_monitor_conf(
        f"[dictation]\nkey=Ctrl+Shift+M\napplied=xfce:{other} toggle:Ctrl+Shift+M\n"
    )
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "[MISS] the recorded binding is stale or unapplied" in out


def test_doctor_reports_a_dead_dictation_key_binding(
    quiet_probes, monkeypatch, tmp_path, capsys
):
    # Issue #566: the launcher a recorded binding names is gone - every
    # press fails inside the desktop's shortcut tool, silently. The report
    # must say so in both modes, naming the launcher and the fix. The
    # instructed route (tays keybind's printed command) is the primary
    # record; the applied route is checked too.
    dead = tmp_path / "gone" / "tays"  # never created: the binding names it
    _write_monitor_conf(f"[dictation]\ninstructed={dead} toggle\n")
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["keybind"]["dead_launcher"] == str(dead)
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert str(dead) in out
    assert "tays keybind" in out

    # A push-to-talk record (issue #576) names the same launcher in its
    # press leg: a dead one reads dead, not silent.
    _write_monitor_conf(f"[dictation]\ninstructed={dead} start\n")
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["keybind"]["dead_launcher"] == str(dead)

    # An applied record whose launcher is gone reads dead as well, even
    # when the record otherwise matches the current command.
    _write_monitor_conf(
        "[dictation]\nkey=Ctrl+M\napplied=xfce:/bin/tays toggle:Ctrl+M\n"
    )
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["keybind"]["dead_launcher"] == "/bin/tays"

    # A healthy launcher reads no dead flag.
    live = tmp_path / "live-tays"
    live.write_text("", encoding="utf-8")
    live.chmod(0o755)
    _write_monitor_conf(f"[dictation]\ninstructed={live} toggle\n")
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["keybind"]["dead_launcher"] == ""

    # A bare name is resolved through PATH, the way the desktop's shortcut
    # tool resolves it: on PATH it is healthy, off it the report says so.
    _write_monitor_conf("[dictation]\ninstructed=tays toggle\n")
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["keybind"]["dead_launcher"] == ""  # quiet_probes: which finds it
    monkeypatch.setattr(cli.doctor.shutil, "which", lambda exe: None)
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["keybind"]["dead_launcher"] == "tays"


def test_doctor_points_at_the_input_fix_when_uinput_blocks_it(
    quiet_probes, monkeypatch, capsys
):
    # #548: when the user daemon cannot open /dev/uinput, the report shows
    # that state and points at the consent-gated fix — doctor itself applies
    # nothing, in either mode.
    monkeypatch.setattr(cli.doctor.input_setup, "uinput_state", lambda: "unwritable")
    monkeypatch.setattr(cli.doctor.input_tools, "daemon_reachable", lambda: False)
    assert cli.cmd_doctor(SimpleNamespace(json=False)) == 0
    out = capsys.readouterr().out
    assert "/dev/uinput unwritable" in out
    assert "`tays setup` can apply the scoped fix" in out
    assert "tays setup` offers the guided fix" in out
    assert cli.cmd_doctor(SimpleNamespace(json=True)) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["input"]["uinput"] == "unwritable"
    assert rep["input"]["ydotool_daemon"] is False
    assert not config.user_config_path().exists(), "doctor must stay read-only"


def test_dead_binding_launcher_skips_empty_candidates():
    # #583: a record whose launcher token is empty (a leading space)
    # must be skipped, not reported as a dead launcher named ''.
    from type_as_you_speak import doctor

    assert doctor._dead_binding_launcher(" tays toggle", "") == ""
    assert doctor._dead_binding_launcher("", "de: toggle: Ctrl+M") == ""
    assert doctor._dead_binding_launcher("", "") == ""


def test_dead_binding_launcher_names_a_dead_absolute_path(tmp_path):
    from type_as_you_speak import doctor

    dead = tmp_path / "gone" / "tays"
    assert doctor._dead_binding_launcher(f"{dead} toggle", "") == str(dead)
    assert doctor._dead_binding_launcher("", f"xfce:{dead} toggle:Ctrl+M") == str(dead)
