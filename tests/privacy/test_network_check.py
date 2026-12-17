import importlib.util
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/check-inference-network.py"


def checker():
    spec = importlib.util.spec_from_file_location("network_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "probe_trace", ["socket(0x2, 0x1, 0) = 3", "syscall_0xffff(0) = 0"]
)
def test_network_or_invalid_trace_cannot_pass(monkeypatch, tmp_path, probe_trace):
    module = checker()
    traces = iter(["socket(0x2) = 3\nsocket(0xa) = 3", probe_trace])
    monkeypatch.setattr(module, "trace_command", lambda *args: next(traces))
    with pytest.raises(RuntimeError, match="network activity or invalid trace"):
        module.check(tmp_path)


def test_unproven_tracer_cannot_report_privacy_success(monkeypatch, tmp_path):
    module = checker()
    monkeypatch.setattr(module, "trace_command", lambda *args: "")
    with pytest.raises(RuntimeError, match="positive control"):
        module.check(tmp_path)


@pytest.mark.parametrize(
    "status,stderr", [(1, ""), (0, "strace: Exit of unknown pid 27 ignored")]
)
def test_probe_failure_or_tracer_warning_cannot_pass(
    monkeypatch, tmp_path, status, stderr
):
    module = checker()
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=status, stderr=stderr),
    )
    with pytest.raises(RuntimeError, match="probe or tracer failed"):
        module.trace_command(["unused"], tmp_path / "trace", {})


def test_tracer_timeout_cannot_report_success(monkeypatch, tmp_path):
    module = checker()

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("strace", 120)

    monkeypatch.setattr(module.subprocess, "run", timeout)
    with pytest.raises(RuntimeError, match="timed out"):
        module.trace_command(["unused"], tmp_path / "trace", {})


@pytest.mark.parametrize(
    "code,stderr,expected",
    [
        (1, "", "exit status 1"),
        (-31, "", "signal 31"),
        (0, "strace: private", "tracer diagnostics"),
    ],
)
def test_failure_identifies_stage_and_status_without_raw_output(
    monkeypatch, tmp_path, code, stderr, expected
):
    module = checker()
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=code, stderr=stderr + " PRIVATE_STDERR", stdout="PRIVATE_STDOUT"
        ),
    )
    with pytest.raises(RuntimeError) as failure:
        module.trace_command(["python", "--probe"], tmp_path / "trace", {})
    message = str(failure.value)
    assert "inference" in message
    assert expected in message
    assert "PRIVATE" not in message
    assert "strace: private" not in message


def test_failed_recognition_reports_numeric_cases_and_phases_only(
    monkeypatch, tmp_path
):
    import json

    module = checker()
    summary = {
        "collected": 9,
        "passed": 8,
        "failed": 1,
        "skipped": 0,
        "deselected": 0,
        "collection_errors": 0,
        "failures": [{"case": 7, "phase": "call"}],
        "untrusted": "PRIVATE_TRANSCRIPT",
    }
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1,
            stderr="PRIVATE_PATH",
            stdout="PRIVATE_TRANSCRIPT\nTAYS_PROBE_RESULT " + json.dumps(summary),
        ),
    )
    with pytest.raises(RuntimeError) as failure:
        module.trace_command(["python", "--probe"], tmp_path / "trace", {})
    message = str(failure.value)
    assert "passed=8" in message
    assert "failed=1" in message
    assert "case 7 (call)" in message
    assert "PRIVATE" not in message


@pytest.mark.parametrize(
    "payload",
    [
        "PRIVATE_TRANSCRIPT",
        '{"collected": "PRIVATE_TRANSCRIPT"}',
        '{"collected": true}',
        '{"collected": -1}',
        "x" * 5000,
        "[" * 1500 + "0" + "]" * 1500,
    ],
)
def test_invalid_recognition_summary_is_never_echoed(monkeypatch, tmp_path, payload):
    module = checker()
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1, stderr="", stdout="TAYS_PROBE_RESULT " + payload
        ),
    )
    with pytest.raises(RuntimeError) as failure:
        module.trace_command(["python", "--probe"], tmp_path / "trace", {})
    assert "recognition summary unavailable" in str(failure.value)
    assert "PRIVATE" not in str(failure.value)
    assert payload not in str(failure.value)


def test_pytest_probe_report_contains_no_nodeids_or_failure_payloads(
    tmp_path, monkeypatch
):
    import json

    module = checker()
    reporter = module.ProbeResults()
    suite = tmp_path / "test_private_path.py"
    suite.write_text(
        "import pytest\n"
        "def test_pass(): pass\n"
        "def test_fail(): assert False, 'PRIVATE_TRANSCRIPT'\n"
        "@pytest.mark.skip(reason='PRIVATE_REASON')\n"
        "def test_skip(): pass\n"
    )
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    status = pytest.main(["-q", "-o", "addopts=", str(suite)], plugins=[reporter])
    assert status == 1
    assert reporter.summary() == {
        "collected": 3,
        "passed": 1,
        "failed": 1,
        "skipped": 1,
        "deselected": 0,
        "collection_errors": 0,
        "failures": [{"case": 2, "phase": "call"}],
    }
    assert "PRIVATE" not in json.dumps(reporter.summary())
    assert "private_path" not in json.dumps(reporter.summary())
    assert not reporter.succeeded()


@pytest.mark.parametrize("outcome", ["passed", "skipped", "failed"])
def test_empty_or_incomplete_security_suite_cannot_succeed(outcome):
    module = checker()
    reporter = module.ProbeResults()
    assert not reporter.succeeded()
    reporter.pytest_collection_finish(
        SimpleNamespace(items=[SimpleNamespace(nodeid="test")])
    )
    reporter.pytest_runtest_logreport(
        SimpleNamespace(
            nodeid="test",
            when="setup",
            passed=outcome == "passed",
            skipped=outcome == "skipped",
            failed=outcome == "failed",
        )
    )
    assert not reporter.succeeded()


@pytest.mark.parametrize("outcome", ["failed", "skipped"])
def test_collection_failures_and_skips_cannot_be_hidden_by_passing_cases(outcome):
    module = checker()
    reporter = module.ProbeResults()
    reporter.pytest_collection_finish(
        SimpleNamespace(items=[SimpleNamespace(nodeid="test")])
    )
    reporter.pytest_runtest_logreport(
        SimpleNamespace(
            nodeid="test", when="call", passed=True, skipped=False, failed=False
        )
    )
    reporter.pytest_collectreport(
        SimpleNamespace(failed=outcome == "failed", skipped=outcome == "skipped")
    )
    assert not reporter.succeeded()


@pytest.mark.parametrize("outcome", ["empty", "skipped", "passed"])
def test_probe_requires_completed_cases_before_idle_window(
    monkeypatch, tmp_path, capsys, outcome
):
    from huggingface_hub import utils
    from type_as_you_speak import offline, privacy

    module = checker()
    monkeypatch.setattr(offline, "enforce", lambda: None)
    monkeypatch.setattr(privacy, "disable_inference_telemetry", lambda: None)
    monkeypatch.setattr(utils, "send_telemetry", lambda *args: None)
    waits = []
    monkeypatch.setattr(module.time, "sleep", waits.append)

    def run_cases(args, plugins):
        reporter = plugins[0]
        if outcome != "empty":
            reporter.pytest_collection_finish(
                SimpleNamespace(items=[SimpleNamespace(nodeid="PRIVATE_NODEID")])
            )
            reporter.pytest_runtest_logreport(
                SimpleNamespace(
                    nodeid="PRIVATE_NODEID",
                    when="call",
                    passed=outcome == "passed",
                    skipped=outcome == "skipped",
                    failed=False,
                )
            )
        return 0

    monkeypatch.setattr(pytest, "main", run_cases)
    assert module.probe(tmp_path) == (0 if outcome == "passed" else 1)
    assert waits == ([15] if outcome == "passed" else [])
    assert "PRIVATE" not in capsys.readouterr().out


def test_deselected_cases_cannot_establish_full_probe_success(tmp_path, monkeypatch):
    """Keep the nested selection independent of keywords in the parent checkout and temporary directory names."""
    module = checker()
    reporter = module.ProbeResults()
    suite = tmp_path / "test_selection.py"
    suite.write_text("def test_selected(): pass\ndef test_excluded(): pass\n")
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    status = pytest.main(
        [
            "-q",
            "-o",
            "addopts=",
            f"--rootdir={tmp_path}",
            "-k",
            "test_selected",
            str(suite),
        ],
        plugins=[reporter],
    )
    summary = reporter.summary()
    assert status == 0, f"nested selection run failed: {summary}"
    assert not reporter.succeeded(), f"deselected cases must block success: {summary}"
    assert summary["passed"] == 1, f"one case must pass: {summary}"
    assert summary["deselected"] == 1, f"one case must be deselected: {summary}"


def test_granite_traces_only_the_explicit_probe_and_rejects_activity(
    monkeypatch, tmp_path
):
    module = checker()
    calls = []
    monkeypatch.setenv("PYTEST_ADDOPTS", "-o python_functions=test_missing*")
    monkeypatch.setenv("PYTEST_PLUGINS", "unrelated")

    def traced(command, log, environment):
        assert not {"PYTEST_ADDOPTS", "PYTEST_PLUGINS"}.intersection(environment)
        calls.append(command)
        assert environment["HF_HUB_OFFLINE"] == "0"
        if "--control" in command:
            return "socket(0x2) = 3\\nsocket(0xa) = 3"
        return "connect(0x4) = -1"

    monkeypatch.setattr(module, "trace_command", traced)
    with pytest.raises(RuntimeError, match="network activity"):
        module.check(tmp_path, engine="granite")
    control, inference = calls
    assert "granite" not in control
    assert inference[inference.index("--engine") + 1] == "granite"


@pytest.mark.parametrize(
    "override",
    [
        None,
        {"collected": 0, "passed": 0},
        {"passed": 1},
        {"skipped": 1},
        {"deselected": 1},
        {"collection_errors": 1},
        {"failed": 1},
        {},
    ],
)
def test_success_requires_a_complete_sanitised_report(
    monkeypatch, tmp_path, capsys, override
):
    import json

    module = checker()
    summary = dict.fromkeys(module.REPORT_COUNTS, 0)
    summary.update(collected=2, passed=2, failures=[], extra="PRIVATE_TRANSCRIPT")
    output = "PRIVATE_STDOUT"
    if override is not None:
        output += "\n" + module.REPORT_PREFIX + json.dumps(summary | override)
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stderr="", stdout=output),
    )
    log = tmp_path / "trace"
    log.write_text("")
    if override == {}:
        assert module.trace_command(["python", "--probe"], log, {}) == ""
        assert "collected=2, passed=2" in (message := capsys.readouterr().out)
    else:
        with pytest.raises(RuntimeError, match="recognition") as failure:
            module.trace_command(["python", "--probe"], log, {})
        message = str(failure.value) + capsys.readouterr().out
    assert "PRIVATE" not in message


def test_installed_probe_requires_selected_package(monkeypatch, tmp_path):
    module = checker()
    calls = []

    def trace(command, log, environment):
        calls.append(command)
        if "--control" in command:
            return "socket(0x2) = 3\nsocket(0x2) = 3"
        assert environment["PYTHONPATH"] == str(tmp_path)
        return ""

    monkeypatch.setenv("PYTHONPATH", "unrelated")
    monkeypatch.setattr(module, "trace_command", trace)
    module.check(tmp_path / "model", installed_path=tmp_path)
    command = calls[-1]
    assert command[command.index("--installed-path") + 1] == str(tmp_path)
    with pytest.raises(RuntimeError, match="installed package"):
        module.probe(tmp_path / "model", installed_path=tmp_path)


@pytest.mark.parametrize("last", ["duplicate", "invalid", "oversized"])
def test_success_rejects_ambiguous_probe_output(last):
    import json

    module = checker()
    summary = dict.fromkeys(module.REPORT_COUNTS, 0)
    summary.update(collected=2, passed=2, failures=[])
    valid = json.dumps(summary)
    second = {"duplicate": valid, "invalid": "PRIVATE", "oversized": "x" * 5000}[last]
    output = f"{module.REPORT_PREFIX}{valid}\n{module.REPORT_PREFIX}{second}"
    with pytest.raises(RuntimeError, match="recognition"):
        module.recognition_summary(output, require_success=True)
