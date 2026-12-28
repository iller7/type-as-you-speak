"""The session liveness and audio-output ducking contracts (system.py) — the
"audible volume duck/un-duck" behaviour. The whole ducking subsystem was
previously untested. External tools (pactl, notify-send) and liveness are
stubbed or driven with real pids so no real audio or process is touched."""

import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from type_as_you_speak import system


def _pactl(volume_pct, muted=False, fail=False, deny_writes=False):
    """A subprocess.run stand-in answering the pactl sub-commands system uses.

    The sink state is modelled: a successful set-sink-volume/set-sink-mute
    changes what the later get-sink-volume/get-sink-mute report. With
    deny_writes the writes exit 0 but change nothing — the shape pipewire's
    protocol-pulse denial inside a Flatpak sandbox takes (#25, 2026-12-13:
    reads succeed, writes are denied server-side, pactl still exits 0)."""
    calls: list = []
    state = {"volume": volume_pct, "muted": muted}

    def _run(cmd, **kw):
        calls.append(cmd)
        if fail:
            raise OSError("no pactl")
        sub = cmd[1] if len(cmd) > 1 else ""
        if sub == "get-default-sink":
            return SimpleNamespace(stdout="speakers")
        if sub == "get-sink-volume":
            return SimpleNamespace(stdout=f"Volume: {state['volume']}%")
        if sub == "get-sink-mute":
            return SimpleNamespace(stdout="yes" if state["muted"] else "off")
        if not deny_writes:
            if sub == "set-sink-volume":
                state["volume"] = int(cmd[-1].rstrip("%"))
            elif sub == "set-sink-mute":
                state["muted"] = cmd[-1] == "1"
        return SimpleNamespace(stdout="")

    return _run, calls


def _duck_env(
    monkeypatch,
    tmp_path,
    volume_pct=80,
    muted=False,
    duck_cfg=(5, 400),
    dry=False,
    fail_pactl=False,
    deny_writes=False,
):
    """Point the ducking state at a temp dir, stub the config + logging, and
    install a pactl stand-in. Returns the list of subprocess calls made."""
    if dry:
        monkeypatch.setenv("DICTATE_DRY_RUN", "1")
    else:
        monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(
        system,
        "_config",
        SimpleNamespace(
            load_config=lambda: {
                "duck_volume_pct": duck_cfg[0],
                "duck_ramp_ms": duck_cfg[1],
            }
        ),
    )
    monkeypatch.setattr(system, "_log_line", lambda *a: None)
    monkeypatch.setattr(system.time, "sleep", lambda *a: None)
    _run, calls = _pactl(volume_pct, muted, fail_pactl, deny_writes)
    monkeypatch.setattr(system.subprocess, "run", _run)
    return calls


def _set_state(tmp_path, st):
    (tmp_path / "duck.json").write_text(json.dumps(st))


# ---- duck state file ----------------------------------------------------------


def test_duck_state_round_trip(monkeypatch, tmp_path):
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)
    assert system._read_duck_state() is None  # absent
    system._write_duck_state({"volume_pct": 42, "pid": 1})
    assert system._read_duck_state() == {"volume_pct": 42, "pid": 1}
    system._clear_duck_state()
    assert system._read_duck_state() is None


def test_read_duck_state_is_none_on_bad_json(monkeypatch, tmp_path):
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)
    (tmp_path / "duck.json").write_text("not json")
    assert system._read_duck_state() is None


def test_write_duck_state_reports_a_missing_state_dir(monkeypatch, tmp_path):
    # No state dir, no recovery file: the write fails honestly instead of
    # creating one — a session that cannot save its duck state must not duck.
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path / "missing")
    assert system._write_duck_state({"volume_pct": 42, "pid": 1}) is False


def test_write_duck_state_removes_the_tmp_file_when_publish_fails(
    monkeypatch, tmp_path
):
    # The owner-only tmp file must not survive a failed publish.
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)

    def refuse(self, target):
        raise OSError("publish failed")

    monkeypatch.setattr(Path, "replace", refuse)
    assert system._write_duck_state({"volume_pct": 42, "pid": 1}) is False
    assert list(tmp_path.iterdir()) == [], "the tmp file must be cleaned up"


def test_write_duck_state_survives_a_failed_tmp_cleanup(monkeypatch, tmp_path):
    # Even the cleanup failing is not an exception path: the publish failure
    # is the only outcome the caller sees.
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)

    def refuse(*args, **kwargs):
        raise OSError("cleanup failed")

    monkeypatch.setattr(Path, "replace", refuse)
    monkeypatch.setattr(Path, "unlink", refuse)
    assert system._write_duck_state({"volume_pct": 42, "pid": 1}) is False


@pytest.mark.parametrize(
    "state",
    [
        [],
        {"volume_pct": "80"},
        {"volume_pct": -1},
        {"volume_pct": 151},
        {"volume_pct": 10**400},
        {"volume_pct": 80, "pid": "1"},
        {"legacy_mute": True, "sink": "@DEFAULT_SINK@"},
        {"volume_pct": 80, "sink": "--help"},
        {"volume_pct": 80, "sink": "audio\x00"},
        {"volume_pct": 80, "sink": "12"},
    ],
)
def test_malformed_recovery_data_cannot_change_audio(monkeypatch, tmp_path, state):
    calls = _duck_env(monkeypatch, tmp_path)
    _set_state(tmp_path, state)
    system._duck_restore_stale()
    assert not calls


# ---- duck ON ------------------------------------------------------------------


def test_duck_on_lowers_the_volume_and_saves_it(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, volume_pct=80)
    system._duck_on(os.getpid())
    assert (tmp_path / "duck.json").stat().st_mode & 0o777 == 0o600
    assert json.loads((tmp_path / "duck.json").read_text()) == {
        "volume_pct": 80,
        "pid": os.getpid(),
        "sink": "speakers",
    }
    assert any(c[1] == "set-sink-volume" for c in calls)


def test_duck_on_warns_when_the_denied_write_never_lands(monkeypatch, tmp_path):
    # pipewire can deny a sink write server-side while pactl still exits 0 —
    # the Flatpak-sandbox case recorded on #25 (2026-12-13). A read-back is the
    # only honest check, so the session must warn instead of claiming success.
    logs = []
    _duck_env(monkeypatch, tmp_path, volume_pct=80, deny_writes=True)
    monkeypatch.setattr(system, "_log_line", logs.append)
    system._duck_on(os.getpid())
    assert not any(line.startswith("ducked output") for line in logs)
    assert any("did not take effect" in line for line in logs)


def test_duck_on_logs_success_when_the_ramp_lands(monkeypatch, tmp_path):
    logs = []
    _duck_env(monkeypatch, tmp_path, volume_pct=80)
    monkeypatch.setattr(system, "_log_line", logs.append)
    system._duck_on(os.getpid())
    assert any(line.startswith("ducked output to 5%") for line in logs)


def test_duck_on_warns_when_the_ramp_cannot_finish(monkeypatch, tmp_path):
    # A ramp that fails on an exit status is a ducking failure too: it must be
    # visible, not silent. The saved volume stays in place for a retry.
    logs = []
    _duck_env(monkeypatch, tmp_path)
    monkeypatch.setattr(system, "_log_line", logs.append)
    monkeypatch.setattr(system, "_ramp_volume", lambda *a, **kw: False)
    system._duck_on(os.getpid())
    assert json.loads((tmp_path / "duck.json").read_text())["volume_pct"] == 80
    assert not any(line.startswith("ducked output") for line in logs)
    assert any("did not take effect" in line for line in logs)


def test_duck_on_is_a_noop_in_dry_run(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, dry=True)
    system._duck_on(os.getpid())
    assert not (tmp_path / "duck.json").exists()
    assert not any(c[1] == "set-sink-volume" for c in calls)


def test_duck_on_skips_when_another_live_session_owns_it(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path)
    monkeypatch.setattr(system, "_alive", lambda pid: True)
    _set_state(tmp_path, {"volume_pct": 80, "pid": 99999})
    system._duck_on(12345)
    assert json.loads((tmp_path / "duck.json").read_text())["pid"] == 99999
    assert not any(c[1] == "set-sink-volume" for c in calls)


def test_duck_on_uses_the_legacy_hard_mute_when_target_is_zero(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, duck_cfg=(0, 400))
    system._duck_on(os.getpid())
    st = json.loads((tmp_path / "duck.json").read_text())
    assert st.get("legacy_mute") is True
    assert any(c[1] == "set-sink-mute" and c[-1] == "1" for c in calls)


def test_duck_on_skips_when_the_sink_is_already_muted(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, muted=True)
    system._duck_on(os.getpid())
    assert not (tmp_path / "duck.json").exists()
    assert not any(c[1] == "set-sink-volume" for c in calls)


def test_duck_on_skips_when_already_quiet_enough(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, volume_pct=3)  # below the 5% target
    system._duck_on(os.getpid())
    assert not (tmp_path / "duck.json").exists()
    assert not any(c[1] == "set-sink-volume" for c in calls)


def test_duck_on_skips_when_there_is_no_sink(monkeypatch, tmp_path):
    _duck_env(monkeypatch, tmp_path, fail_pactl=True)
    system._duck_on(os.getpid())
    assert not (tmp_path / "duck.json").exists()


def test_duck_on_gives_up_when_the_state_cannot_be_saved(monkeypatch, tmp_path):
    # Without a saved volume the duck cannot be undone — an unwritable state
    # file means no duck at all, never an unramped volume.
    calls = _duck_env(monkeypatch, tmp_path)
    monkeypatch.setattr(system, "_write_duck_state", lambda st: False)
    system._duck_on(os.getpid())
    assert not (tmp_path / "duck.json").exists()
    assert not any(c[1] == "set-sink-volume" for c in calls)


def test_duck_on_keeps_the_state_when_the_ramp_cannot_finish(monkeypatch, tmp_path):
    # A failed ramp leaves the saved volume in place: a retry or the next
    # stale restore can still bring the output back.
    calls = _duck_env(monkeypatch, tmp_path)
    monkeypatch.setattr(system, "_ramp_volume", lambda *a, **kw: False)
    system._duck_on(os.getpid())
    assert json.loads((tmp_path / "duck.json").read_text())["volume_pct"] == 80
    assert not any(c[1] == "set-sink-volume" for c in calls)


# ---- duck OFF / restore -------------------------------------------------------


def test_duck_off_restores_the_saved_volume(monkeypatch, tmp_path):
    # The sink is currently ducked (5%); restoring must ramp it back to 80%.
    calls = _duck_env(monkeypatch, tmp_path, volume_pct=5)
    _set_state(tmp_path, {"volume_pct": 80, "pid": os.getpid()})
    system._duck_off()
    assert not (tmp_path / "duck.json").exists()  # state cleared after restore
    assert any(c[1] == "set-sink-volume" for c in calls)


def test_duck_off_is_a_noop_without_any_state(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path)
    system._duck_off()
    assert not any(c[1] == "set-sink-volume" for c in calls)


def test_duck_off_keeps_state_owned_by_a_live_session(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path)
    monkeypatch.setattr(system, "_alive", lambda pid: True)
    _set_state(tmp_path, {"volume_pct": 80, "pid": 99999})
    system._duck_off()
    assert (tmp_path / "duck.json").exists()
    assert not any(c[1] == "set-sink-volume" for c in calls)


def test_restore_duck_unmutes_a_legacy_mute_state(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path)
    _set_state(tmp_path, {"legacy_mute": True, "pid": os.getpid()})
    system._restore_duck({"legacy_mute": True, "pid": os.getpid()})
    assert any(c[1] == "set-sink-mute" and c[-1] == "0" for c in calls)
    assert not (tmp_path / "duck.json").exists()


def test_restore_duck_ramps_back_to_the_saved_volume(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path)
    system._restore_duck({"volume_pct": 72, "pid": os.getpid()})
    assert any(c[1] == "set-sink-volume" for c in calls)


def test_duck_restore_stale_restores_when_the_owner_is_dead(monkeypatch, tmp_path):
    # The sink is still ducked (5%) by a dead session; restore must ramp to 80%.
    calls = _duck_env(monkeypatch, tmp_path, volume_pct=5)
    monkeypatch.setattr(system, "_alive", lambda pid: False)
    _set_state(tmp_path, {"volume_pct": 80, "pid": 4242})
    system._duck_restore_stale()
    assert not (tmp_path / "duck.json").exists()
    assert any(c[1] == "set-sink-volume" for c in calls)


def test_duck_restore_stale_keeps_state_when_the_owner_is_alive(monkeypatch, tmp_path):
    _duck_env(monkeypatch, tmp_path)
    monkeypatch.setattr(system, "_alive", lambda pid: True)
    _set_state(tmp_path, {"volume_pct": 80, "pid": 4242})
    system._duck_restore_stale()
    assert (tmp_path / "duck.json").exists()


def test_duck_off_is_a_noop_in_dry_run_even_with_state(monkeypatch, tmp_path):
    # Dry run never touches the user's audio — not even a restore that the
    # saved state says is owed.
    calls = _duck_env(monkeypatch, tmp_path, dry=True)
    _set_state(tmp_path, {"volume_pct": 80, "pid": os.getpid()})
    system._duck_off()
    assert (tmp_path / "duck.json").exists()
    assert not calls


def test_duck_restore_stale_is_a_noop_in_dry_run(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, dry=True)
    _set_state(tmp_path, {"volume_pct": 80, "pid": 4242})
    monkeypatch.setattr(system, "_alive", lambda pid: False)
    system._duck_restore_stale()
    assert (tmp_path / "duck.json").exists()
    assert not calls


# ---- the volume ramp + pactl parsing -----------------------------------------


def test_ramp_volume_steps_between_start_and_target(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, volume_pct=80)
    system._ramp_volume(40, 400)
    sets = [c for c in calls if c[1] == "set-sink-volume"]
    assert sets, "a non-trivial ramp must issue set-sink-volume steps"
    assert all(40 <= int(c[-1].rstrip("%")) <= 80 for c in sets)


def test_ramp_volume_skips_when_already_at_the_target(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, volume_pct=40)
    system._ramp_volume(40, 400)
    assert not any(c[1] == "set-sink-volume" for c in calls)


def test_sink_volume_pct_parses_the_pactl_output(monkeypatch, tmp_path):
    _duck_env(monkeypatch, tmp_path, volume_pct=63)
    assert system._sink_volume_pct() == 63


@pytest.mark.parametrize("volume", [151, 10**400])
def test_duck_skips_volumes_that_cannot_be_restored(monkeypatch, tmp_path, volume):
    calls = _duck_env(monkeypatch, tmp_path, volume_pct=volume)
    system._duck_on(os.getpid())
    assert system._read_duck_state() is None
    assert not any(c[1] == "set-sink-volume" for c in calls)


def test_restore_preserves_boosted_volume(monkeypatch, tmp_path):
    _duck_env(monkeypatch, tmp_path, volume_pct=150)
    system._duck_on(os.getpid())
    calls = _duck_env(monkeypatch, tmp_path, volume_pct=5)
    system._duck_off()
    assert calls[-1][-1] == "150%"


def test_sink_volume_pct_is_none_when_pactl_fails(monkeypatch, tmp_path):
    _duck_env(monkeypatch, tmp_path, fail_pactl=True)
    assert system._sink_volume_pct() is None


def test_sink_muted_reads_the_pactl_state(monkeypatch, tmp_path):
    _duck_env(monkeypatch, tmp_path, muted=True)
    assert system._sink_muted() is True
    _duck_env(monkeypatch, tmp_path, muted=False)
    assert system._sink_muted() is False


# ---- liveness ---------------------------------------------------------------


def test_alive_is_true_for_a_live_pid():
    assert system._alive(os.getpid()) is True


def test_alive_is_false_for_a_missing_pid(monkeypatch):
    def _kill(pid, sig):
        raise ProcessLookupError()

    monkeypatch.setattr(os, "kill", _kill)
    assert system._alive(1234) is False


def test_alive_is_true_when_kill_is_denied(monkeypatch):
    def _kill(pid, sig):
        raise PermissionError()

    monkeypatch.setattr(os, "kill", _kill)
    assert system._alive(1234) is True


def test_alive_is_false_for_none_or_nonpositive():
    assert system._alive(None) is False
    assert system._alive(0) is False
    assert system._alive(-1) is False


def test_is_running_reflects_liveness(monkeypatch, tmp_path):
    monkeypatch.setattr(system, "_pidfile", lambda: tmp_path / "live.pid")
    monkeypatch.setattr(system, "_alive", lambda pid: False)
    (tmp_path / "live.pid").write_text(str(os.getpid()))
    assert system._is_running() == (False, None)
    monkeypatch.setattr(system, "_alive", lambda pid: True)
    if os.name == "posix":
        from type_as_you_speak import lifecycle

        monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)
        assert system._is_running() == (False, None)
        with lifecycle._acquire_lock("live.pid", os.getpid()):
            assert system._is_running() == (True, os.getpid())
        assert system._is_running() == (False, None)
    else:
        assert system._is_running() == (True, os.getpid())


def test_is_running_trusts_liveness_off_posix(monkeypatch, tmp_path):
    # Without flock there is no ownership probe to fall back on: a live pid
    # in the pidfile is the whole answer.
    monkeypatch.setattr(system, "_pidfile", lambda: tmp_path / "live.pid")
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)
    (tmp_path / "live.pid").write_text(str(os.getpid()))
    monkeypatch.setattr(os, "name", "nt")
    assert system._is_running() == (True, os.getpid())


def test_remove_pid_clears_the_metadata_only_for_the_expected_owner(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(system, "_pidfile", lambda: tmp_path / "live.pid")
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)
    (tmp_path / "live.pid").write_text("777")
    (tmp_path / "live.json").write_text("{}")
    (tmp_path / "level.json").write_text("{}")
    (tmp_path / "level.ini").write_text("[General]")
    (tmp_path / "transcript.json").write_text("{}")
    # wrong owner -> refuse to touch it
    assert system._remove_pid(expected_pid=4242) is False
    assert (tmp_path / "live.pid").exists()
    assert (tmp_path / "level.ini").exists()
    # correct owner -> cleared
    assert system._remove_pid(expected_pid=777) is True
    assert not (tmp_path / "level.ini").exists()
    assert not (tmp_path / "live.pid").exists()
    assert not (tmp_path / "live.json").exists()


# ---- legacy mute + notifications ---------------------------------------------


def test_mute_sets_the_sink_mute_state(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path)
    system._mute(True)
    assert any(c[1] == "set-sink-mute" and c[-1] == "1" for c in calls)


def test_mute_is_a_noop_in_dry_run(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, dry=True)
    system._mute(True)
    assert not any(c[1] == "set-sink-mute" for c in calls)


def test_notify_fires_when_the_tool_is_present(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path)
    monkeypatch.setattr(system, "_dry", lambda: False)
    monkeypatch.setattr(
        system.shutil,
        "which",
        lambda name: "/usr/bin/notify-send" if name == "notify-send" else None,
    )
    system._notify("Listening…", "Speak now")
    assert any(c[0] == "notify-send" for c in calls)


def test_notify_skips_when_the_tool_is_missing(monkeypatch):
    monkeypatch.setattr(system, "_dry", lambda: False)
    monkeypatch.setattr(system.shutil, "which", lambda name: None)
    calls: list = []
    monkeypatch.setattr(
        system.subprocess,
        "run",
        lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(),
    )
    system._notify("x", "y")
    assert calls == []


def test_notify_skips_in_dry_run(monkeypatch):
    monkeypatch.setattr(system, "_dry", lambda: True)
    monkeypatch.setattr(system.shutil, "which", lambda name: "/usr/bin/notify-send")
    calls: list = []
    monkeypatch.setattr(
        system.subprocess,
        "run",
        lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(),
    )
    system._notify("x", "y")
    assert calls == []


def test_notify_swallows_a_broken_notification_backend(monkeypatch, tmp_path):
    # A notification is a courtesy, never a failure path: a backend that
    # dies mid-call must not take the session with it.
    _duck_env(monkeypatch, tmp_path)
    monkeypatch.setattr(system, "_dry", lambda: False)
    monkeypatch.setattr(system.shutil, "which", lambda name: "/usr/bin/notify-send")

    def broken(cmd, **kw):
        raise RuntimeError("notification backend down")

    monkeypatch.setattr(system.subprocess, "run", broken)
    system._notify("Dictation", "hello")  # must not raise


# ---- log helpers -------------------------------------------------------------


def test_log_line_appends_a_timestamped_line(monkeypatch, tmp_path):
    monkeypatch.setattr(system, "_state_dir", lambda: tmp_path)
    system._log_line("hello")
    line = (tmp_path / "live.log").read_text().strip()
    assert line.endswith("hello")
    assert len(line.split(" ", 1)) == 2, "a timestamp prefix is expected"


def test_log_line_swallows_an_unwritable_log(monkeypatch, tmp_path):
    # The log must never break startup: an unwritable destination is
    # ignored, the line is simply lost.
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    monkeypatch.setattr(system, "_logfile", lambda: blocked)
    system._log_line("hello")  # must not raise


def test_bounded_log_truncates_when_over_the_cap(monkeypatch, tmp_path):
    log = tmp_path / "live.log"
    log.write_text("x" * (system.MAX_LOG_BYTES + 10))
    system._bounded_log(log)
    assert log.stat().st_size == 0


# ---- PATH hardening ----------------------------------------------------------


def test_ensure_path_adds_missing_dirs_and_is_idempotent(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/custom/bin")
    system._ensure_path()
    parts = os.environ["PATH"].split(os.pathsep)
    assert "/custom/bin" in parts  # existing entries preserved
    assert "/usr/bin" in parts and "/usr/sbin" in parts
    before = os.environ["PATH"]
    system._ensure_path()
    assert os.environ["PATH"] == before


def test_hard_mute_preserves_already_muted_output(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, muted=True, duck_cfg=(0, 0))
    system._duck_on(os.getpid())
    system._duck_off()
    assert system._read_duck_state() is None
    assert not any(c[1] == "set-sink-mute" for c in calls)


def test_no_mute_when_prior_state_is_unknown(monkeypatch, tmp_path):
    calls = _duck_env(monkeypatch, tmp_path, fail_pactl=True, duck_cfg=(0, 0))
    system._duck_on(os.getpid())
    assert not any(c[1] == "set-sink-mute" for c in calls)
    assert system._read_duck_state() is None


def test_failed_hard_mute_does_not_own_an_unmute(monkeypatch, tmp_path):
    _duck_env(monkeypatch, tmp_path, duck_cfg=(0, 0))
    actions = []
    monkeypatch.setattr(
        system, "_mute", lambda mute, sink: actions.append(mute) or False
    )
    system._duck_on(os.getpid())
    system._duck_off()
    assert actions == [True]
    assert system._read_duck_state() is None


def test_failed_unmute_can_be_retried_after_crash(monkeypatch, tmp_path):
    _duck_env(monkeypatch, tmp_path, duck_cfg=(0, 0))
    system._duck_on(os.getpid())
    _duck_env(monkeypatch, tmp_path, fail_pactl=True)
    system._duck_off()
    assert system._read_duck_state()["legacy_mute"]
    calls = _duck_env(monkeypatch, tmp_path, muted=True)
    monkeypatch.setattr(system, "_alive", lambda pid: False)
    system._duck_restore_stale()
    assert system._read_duck_state() is None
    assert any(c[1] == "set-sink-mute" and c[-1] == "0" for c in calls)


@pytest.mark.parametrize(
    "target, action", [(5, "set-sink-volume"), (0, "set-sink-mute")]
)
def test_restore_follows_original_sink_when_default_changes(
    monkeypatch, tmp_path, target, action
):
    _duck_env(monkeypatch, tmp_path, duck_cfg=(target, 0))
    system._duck_on(os.getpid())
    run, calls = _pactl(5, muted=not target)

    def changed(cmd, **kw):
        if cmd[1] == "get-default-sink":
            return SimpleNamespace(stdout="headphones")
        return run(cmd, **kw)

    monkeypatch.setattr(system.subprocess, "run", changed)
    system._duck_off()
    writes = [cmd for cmd in calls if cmd[1] == action]
    assert writes and all(cmd[2] == "speakers" for cmd in writes)
    assert system._read_duck_state() is None


@pytest.mark.parametrize("failure", ["read", "exit", "timeout"])
def test_failed_restore_keeps_original_volume_until_success(
    monkeypatch, tmp_path, failure
):
    _duck_env(monkeypatch, tmp_path, volume_pct=20)
    original = {"volume_pct": 80, "pid": 12345, "sink": "speakers"}
    _set_state(tmp_path, original)
    monkeypatch.setattr(system, "_alive", lambda pid: False)
    messages = []
    monkeypatch.setattr(system, "_log_line", messages.append)
    run, calls = _pactl(20)

    def interrupted(cmd, **kw):
        if failure == "read" and cmd[1] == "get-sink-volume":
            raise OSError("device unavailable")
        if cmd[1] == "set-sink-volume" and len(calls) >= 2:
            if failure == "timeout":
                raise subprocess.TimeoutExpired(cmd, timeout=5)
            if kw.get("check"):
                raise subprocess.CalledProcessError(1, cmd)
        return run(cmd, **kw)

    monkeypatch.setattr(system.subprocess, "run", interrupted)
    system._duck_off()
    assert system._read_duck_state() == original
    assert "output volume restored" not in messages
    system._duck_restore_stale()
    system._duck_on(os.getpid())
    assert system._read_duck_state() == original
    calls = _duck_env(monkeypatch, tmp_path, volume_pct=20)
    system._duck_restore_stale()
    assert calls[-1][-1] == "80%"
    assert system._read_duck_state() is None
