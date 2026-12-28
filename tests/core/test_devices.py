"""Input-device discovery and selection (#431).

pactl is the only listing path on purpose: capture runs through ffmpeg's
pulse input, so the sources that matter are exactly the ones
PulseAudio/PipeWire's pactl knows — an ALSA-only listing would suggest
devices dictation cannot read. Every test here stubs the subprocess
boundary with synthetic pactl output; no microphone, no audio server,
no real device names.
"""

import subprocess
from types import SimpleNamespace

import pytest

from type_as_you_speak import devices

# Synthetic pactl `list short sources` output: INDEX \t STATE \t NAME \t …
_SOURCES_OUT = (
    "0\tRUNNING\talsa_input.pci-0000_00_1f.3.analog-stereo\tmodule-always-on\t"
    "float32le 2ch 48000Hz\n"
    "1\tIDLE\talsa_input.usb-Logitech_C920-02.analog-stereo\tmodule-always-on\t"
    "float32le 1ch 48000Hz\n"
)


def _ok(stdout: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr="")


def _fail(rc: int = 1, stderr: str = "error") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout="", stderr=stderr)


def _stub_run(monkeypatch, results):
    """Replace subprocess.run with a recorder keyed on an argv substring.

    Values are a CompletedProcess to return or an Exception to raise.
    Returns the list of (argv, kwargs) pairs seen, so tests can pin the
    explicit arg array and the timeout.
    """
    seen = []

    def run(argv, **kwargs):
        seen.append((argv, kwargs))
        for needle, result in results.items():
            if any(needle in str(part) for part in argv):
                if isinstance(result, Exception):
                    raise result
                return result
        raise AssertionError(f"unexpected subprocess call: {argv}")

    monkeypatch.setattr(devices.subprocess, "run", run)
    return seen


# ---- list_sources: the pactl boundary ----------------------------------------


def test_list_sources_returns_names_only(monkeypatch):
    seen = _stub_run(monkeypatch, {"list": _ok(_SOURCES_OUT)})
    assert devices.list_sources() == [
        "alsa_input.pci-0000_00_1f.3.analog-stereo",
        "alsa_input.usb-Logitech_C920-02.analog-stereo",
    ]
    argv, kwargs = seen[0]
    assert argv == ["pactl", "list", "short", "sources"]
    assert kwargs.get("timeout"), "the listing must not block forever"


def test_list_sources_missing_pactl_is_none(monkeypatch):
    _stub_run(monkeypatch, {"list": FileNotFoundError()})
    assert devices.list_sources() is None


def test_list_sources_unreachable_server_is_none(monkeypatch):
    _stub_run(monkeypatch, {"list": _fail(stderr="Connection refused")})
    assert devices.list_sources() is None


def test_list_sources_timeout_is_none(monkeypatch):
    _stub_run(monkeypatch, {"list": subprocess.TimeoutExpired(cmd="pactl", timeout=5)})
    assert devices.list_sources() is None


def test_list_sources_empty_server_is_an_empty_list(monkeypatch):
    # Reachable but silent: a real (empty) answer, not a failure.
    _stub_run(monkeypatch, {"list": _ok("")})
    assert devices.list_sources() == []


def test_default_source_returns_the_name(monkeypatch):
    _stub_run(monkeypatch, {"get-default-source": _ok("alsa_input.webcam\n")})
    assert devices.default_source() == "alsa_input.webcam"


def test_default_source_failure_is_none(monkeypatch):
    _stub_run(monkeypatch, {"get-default-source": _fail()})
    assert devices.default_source() is None


# ---- resolve_input: env > config > default ------------------------------------


def test_resolve_input_prefers_env_then_config_then_default(monkeypatch):
    monkeypatch.setenv("DICTATE_INPUT", "  env.Mic  ")
    assert devices.resolve_input({"input_device": "cfg.Mic"}) == "env.Mic"
    monkeypatch.delenv("DICTATE_INPUT")
    assert devices.resolve_input({"input_device": " cfg.Mic "}) == "cfg.Mic"
    # #791: cfg is guaranteed full (every caller passes a load_config /
    # runtime.CFG dict), so the missing-key shape is not a supported
    # input — the documented default stage handles an empty value.
    assert devices.resolve_input({"input_device": "   "}) == "default"


# ---- cmd_devices: the listing the user sees -----------------------------------


def test_cmd_devices_marks_the_current_source_names_only(monkeypatch, capsys):
    _stub_run(
        monkeypatch,
        {
            "list": _ok(_SOURCES_OUT),
            "get-default-source": _ok("alsa_input.pci-0000_00_1f.3.analog-stereo\n"),
        },
    )
    monkeypatch.setenv("DICTATE_INPUT", "alsa_input.usb-Logitech_C920-02.analog-stereo")
    rc = devices.cmd_devices(SimpleNamespace())
    out = capsys.readouterr().out
    assert rc == 0
    assert "alsa_input.pci-0000_00_1f.3.analog-stereo" in out
    assert "alsa_input.usb-Logitech_C920-02.analog-stereo" in out
    # the marker sits on the configured device, not on the default source
    marked = [line for line in out.splitlines() if "(current)" in line]
    assert len(marked) == 1 and "usb-Logitech" in marked[0]
    # redaction-safe: names only — no states, no sample formats, no audio
    assert "RUNNING" not in out and "float32le" not in out
    # and the way to change it is spelled out
    assert "DICTATE_INPUT" in out and "input_device" in out


def test_cmd_devices_default_input_marks_no_source(monkeypatch, capsys):
    _stub_run(
        monkeypatch,
        {"list": _ok(_SOURCES_OUT), "get-default-source": _ok("alsa_input.webcam\n")},
    )
    rc = devices.cmd_devices(SimpleNamespace())
    out = capsys.readouterr().out
    assert rc == 0
    assert "(current)" not in out
    assert "alsa_input.webcam" in out  # the default source is reported


def test_cmd_devices_without_pactl_fails_clearly(monkeypatch, capsys):
    _stub_run(monkeypatch, {"list": FileNotFoundError()})
    rc = devices.cmd_devices(SimpleNamespace())
    err = capsys.readouterr().err
    assert rc == 1
    assert "pactl" in err


# ---- session start: the effective device, warned not silent --------------------


def _logged(monkeypatch):
    from type_as_you_speak import session_log

    lines = []
    monkeypatch.setattr(session_log, "log", lambda msg: lines.append(msg))
    return lines


def test_session_device_passes_a_listed_device(monkeypatch):
    from type_as_you_speak import engine, runtime

    monkeypatch.setattr(runtime, "CFG", {**runtime.CFG, "input_device": "Webcam.Mic"})
    monkeypatch.setattr(devices, "list_sources", lambda: ["Webcam.Mic", "Other.Mic"])
    assert engine._session_input_device() == "Webcam.Mic"


def test_session_device_warns_and_falls_back_for_an_unknown_device(monkeypatch):
    from type_as_you_speak import engine, runtime

    monkeypatch.setattr(runtime, "CFG", {**runtime.CFG, "input_device": "Ghost.Mic"})
    monkeypatch.setattr(devices, "list_sources", lambda: ["Webcam.Mic"])
    lines = _logged(monkeypatch)
    assert engine._session_input_device() == "default"
    assert len(lines) == 1
    assert "Ghost.Mic" in lines[0] and "warning" in lines[0].lower()


def test_session_device_does_not_warn_without_a_listing(monkeypatch):
    # pactl missing or the server down: no listing to check against, so no
    # false warning — the name passes through and ffmpeg reports any real
    # problem at capture time.
    from type_as_you_speak import engine, runtime

    monkeypatch.setattr(runtime, "CFG", {**runtime.CFG, "input_device": "Ghost.Mic"})
    lines = _logged(monkeypatch)
    monkeypatch.setattr(devices, "list_sources", lambda: None)
    assert engine._session_input_device() == "Ghost.Mic"
    monkeypatch.setattr(devices, "list_sources", lambda: [])
    assert engine._session_input_device() == "Ghost.Mic"
    assert lines == []


def test_session_device_default_never_probes(monkeypatch):
    from type_as_you_speak import engine

    monkeypatch.setattr(
        devices, "list_sources", lambda: pytest.fail("default must not probe")
    )
    assert engine._session_input_device() == "default"


def test_session_device_skips_validation_for_a_wav_file(monkeypatch):
    # DICTATE_WAV replaces the microphone entirely — the device name is
    # irrelevant, so neither probe nor warning.
    from type_as_you_speak import engine, runtime

    monkeypatch.setenv("DICTATE_WAV", "synthetic.wav")
    monkeypatch.setattr(runtime, "CFG", {**runtime.CFG, "input_device": "Ghost.Mic"})
    monkeypatch.setattr(
        devices, "list_sources", lambda: pytest.fail("wav source must not probe")
    )
    assert engine._session_input_device() == "Ghost.Mic"
