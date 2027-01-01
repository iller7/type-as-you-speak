"""The session-log writer family (#697, #953): the diagnostic line contract
and the timestamped streams the tray child writes through.

The tray launcher hands its child a raw descriptor for tray.log, so every
line the child writes — its own prints and Qt's category messages alike —
used to land bare: unorderable and uncorrelatable. These tests pin the
timestamping contract with synthetic lines only; the privacy contract (no
speech, hotwords, credentials or file contents) holds here as everywhere.
"""

import re
import sys
import time
from io import StringIO
from types import SimpleNamespace

from type_as_you_speak import session_log

# The shape every diagnostic surface stamps lines with: one format shared by
# the system lifecycle lines (system._log_line) and the timestamped streams.
_STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2} ")


def test_complete_lines_carry_one_stamp():
    inner = StringIO()
    stream = session_log.TimestampedStream(inner)
    stream.write("first line\nsecond line\n")
    lines = inner.getvalue().splitlines()
    assert len(lines) == 2
    for line in lines:
        assert _STAMP_RE.match(line)
    assert lines[0].endswith("first line")
    assert lines[1].endswith("second line")


def test_a_line_split_across_writes_gets_exactly_one_stamp():
    inner = StringIO()
    stream = session_log.TimestampedStream(inner)
    stream.write("hel")
    stream.write("lo wo")
    stream.write("rld\n")
    lines = inner.getvalue().splitlines()
    assert len(lines) == 1
    assert lines[0].endswith("hello world")


def test_a_partial_line_waits_for_its_newline_or_flush():
    inner = StringIO()
    stream = session_log.TimestampedStream(inner)
    stream.write("still typing")
    assert inner.getvalue() == ""
    stream.flush()
    assert _STAMP_RE.match(inner.getvalue())
    assert inner.getvalue().endswith("still typing\n")


def test_flushing_with_no_pending_line_writes_nothing():
    inner = StringIO()
    stream = session_log.TimestampedStream(inner)
    stream.write("done\n")
    stream.flush()
    assert len(inner.getvalue().splitlines()) == 1


def test_the_installer_wraps_both_streams(monkeypatch):
    out, err = StringIO(), StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    session_log.install_timestamped_streams()
    assert isinstance(sys.stdout, session_log.TimestampedStream)
    assert isinstance(sys.stderr, session_log.TimestampedStream)
    print("a printed line")
    assert _STAMP_RE.match(out.getvalue())


def test_the_tray_child_stamps_its_own_lines(monkeypatch, tmp_path):
    """#953 wiring: the child cmd_tray runs (the launcher pointed its
    descriptor at tray.log) stamps the line it prints — the already-running
    notice included — through the timestamped streams."""
    from type_as_you_speak import cli

    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.lifecycle, "_acquire_lock", lambda *a, **k: None)
    monkeypatch.setattr(cli.lifecycle, "_read_pid_file", lambda *a: "42")
    out = StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", StringIO())
    rc = cli.cmd_tray(SimpleNamespace(detach=False))
    assert rc == 0
    line = out.getvalue()
    assert _STAMP_RE.match(line)
    assert line.rstrip("\n").endswith("tays: tray icon already running (pid 42)")


def test_qt_messages_carry_the_stream_stamp(monkeypatch):
    """#953: Qt's own log categories (qt.qpa.*) route through the
    timestamped stderr like every other line. #964 moved the sink into
    session_log — one implementation the tray, the monitor and the pill
    all install."""
    inner = StringIO()
    monkeypatch.setattr(sys, "stderr", session_log.TimestampedStream(inner))
    session_log.qt_message_handler(0, None, "qt.qpa.services: registration failed")
    line = inner.getvalue()
    assert _STAMP_RE.match(line)
    assert line.rstrip("\n").endswith("qt.qpa.services: registration failed")


def test_the_system_lifecycle_lines_share_the_stream_format(monkeypatch, tmp_path):
    """One stamp format for every surface: system._log_line's lifecycle
    lines and the timestamped streams read the same constant, so a log
    read across surfaces orders by one clock."""
    from type_as_you_speak import system

    target = tmp_path / "live.log"
    monkeypatch.setattr(system, "_logfile", lambda: str(target))
    system._log_line("lifecycle line")
    line = target.read_text()
    stamp = time.strftime(session_log.STAMP_FORMAT)
    assert line == f"{stamp} lifecycle line\n"


def test_disabled_diagnostics_write_no_line(capsys):
    """#965: the master switch mutes the diagnostic family — with it
    off, session_log.log writes nothing (for a detached session that
    stderr is the bounded live.log, so the file stays empty too). The
    switch is process-wide state: restored here so no other test sees
    it off."""
    session_log.set_enabled(False)
    try:
        session_log.log("a diagnostic line")
        assert capsys.readouterr().err == ""
        assert session_log.is_enabled() is False
    finally:
        session_log.set_enabled(True)
    session_log.log("switch back on")
    assert "[live] switch back on" in capsys.readouterr().err


def test_disabled_diagnostics_write_no_lifecycle_line(monkeypatch, tmp_path):
    """#965: system._log_line rides the same switch — off, the bounded
    file gets no lifecycle line at all."""
    from type_as_you_speak import system

    target = tmp_path / "live.log"
    monkeypatch.setattr(system, "_logfile", lambda: str(target))
    session_log.set_enabled(False)
    try:
        system._log_line("lifecycle line")
        assert not target.exists()
    finally:
        session_log.set_enabled(True)


def test_the_writer_keeps_one_record_in_every_launch_mode(monkeypatch, tmp_path):
    """#1133 retention: the bounded file receives the diagnostic line
    whether the session is attached or detached. Attached — stderr is
    not the log — the file carries the stamped line and the terminal
    carries the ``[live]`` mirror. Detached — the launcher points stderr
    at the log — the mirror stays off, so the file carries the line
    exactly once, never a duplicate. The registration globals ride
    monkeypatch so the import-time baseline survives the test."""
    from type_as_you_speak import system

    target = tmp_path / "live.log"
    monkeypatch.setattr(system, "_session_log", lambda: target)
    err = StringIO()
    monkeypatch.setattr(sys, "stderr", err)

    # Attached: the sink writes the record, the mirror is the view.
    monkeypatch.setattr(session_log, "_file_sink", system._append_log_file)
    monkeypatch.setattr(session_log, "_mirror_stderr", True)
    session_log.log("attached line")
    system._log_line("lifecycle line")
    lines = target.read_text().splitlines()
    assert len(lines) == 2
    for line in lines:
        assert _STAMP_RE.match(line)
    assert lines[0].endswith("attached line")
    assert lines[1].endswith("lifecycle line")
    assert "[live] attached line" in err.getvalue()

    # Detached: stderr is the log file, so the mirror is off.
    err.truncate(0)
    err.seek(0)
    monkeypatch.setattr(session_log, "_mirror_stderr", False)
    session_log.log("detached line")
    assert "[live]" not in err.getvalue()
    copies = [
        line
        for line in target.read_text().splitlines()
        if line.endswith("detached line")
    ]
    assert len(copies) == 1
    assert _STAMP_RE.match(copies[0])


def test_the_mirror_decision_reads_the_descriptors(monkeypatch, tmp_path):
    """#1133: the destination decision is made once, where both facts
    live — a stderr that already is the session log turns the mirror
    off; any other descriptor keeps it on."""
    from type_as_you_speak import system

    target = tmp_path / "live.log"
    target.write_text("")
    monkeypatch.setattr(system, "_session_log", lambda: target)
    with open(target, "ab") as logfd:
        monkeypatch.setattr(sys, "stderr", logfd)
        assert system._log_writer_mirrors() is False
    monkeypatch.setattr(sys, "stderr", StringIO())
    assert system._log_writer_mirrors() is True


def test_disabled_diagnostics_mute_the_qt_category_messages(monkeypatch):
    """#965: the Qt category sink rides the switch too — off, qt.* noise
    lands nowhere (the #953 stamping applies when on). #964: the sink is
    session_log's, so the pin covers the tray, the monitor and the pill
    through their one shared implementation."""
    err = StringIO()
    monkeypatch.setattr(sys, "stderr", err)
    session_log.set_enabled(False)
    try:
        session_log.qt_message_handler(0, None, "qt.qpa.services: registration failed")
    finally:
        session_log.set_enabled(True)
    assert err.getvalue() == ""


_FONT_NOISE = 'OpenType support missing for "Noto Sans", script 12'


def test_benign_font_coverage_noise_stays_off_the_default_surface(monkeypatch):
    """#998: Qt's font backend warns per-script when the system font lacks
    OpenType coverage — cosmetic on a clean install (the UI renders), not
    actionable by the user. The default user surface must not carry it."""
    err = StringIO()
    monkeypatch.setattr(sys, "stderr", err)
    monkeypatch.delenv("TAYS_QT_VERBOSE", raising=False)
    session_log.qt_message_handler(0, None, _FONT_NOISE)
    assert err.getvalue() == ""


def test_tays_qt_verbose_restores_the_font_coverage_noise(monkeypatch):
    """#998: the noise stays inspectable behind an explicit flag — with
    TAYS_QT_VERBOSE=1 it rides the timestamped stderr like every other
    Qt message (font debugging without polluting first launch)."""
    inner = StringIO()
    monkeypatch.setattr(sys, "stderr", session_log.TimestampedStream(inner))
    monkeypatch.setenv("TAYS_QT_VERBOSE", "1")
    session_log.qt_message_handler(0, None, _FONT_NOISE)
    line = inner.getvalue()
    assert _STAMP_RE.match(line)
    assert line.rstrip("\n").endswith(_FONT_NOISE)


def test_the_font_noise_filter_is_narrow(monkeypatch):
    """#998: only the known-benign coverage probe is filtered — a real
    font failure (database not loading) is a diagnostic and still
    surfaces."""
    err = StringIO()
    monkeypatch.setattr(sys, "stderr", err)
    monkeypatch.delenv("TAYS_QT_VERBOSE", raising=False)
    session_log.qt_message_handler(
        0, None, "qt.qpa.fonts: font database failed to load"
    )
    assert "font database failed to load" in err.getvalue()


def test_the_diagnostics_switch_still_mutes_verbose_font_noise(monkeypatch):
    """#998: the #965 master switch governs the whole family — off, even
    the verbose flag writes nothing."""
    err = StringIO()
    monkeypatch.setattr(sys, "stderr", err)
    monkeypatch.setenv("TAYS_QT_VERBOSE", "1")
    session_log.set_enabled(False)
    try:
        session_log.qt_message_handler(0, None, _FONT_NOISE)
    finally:
        session_log.set_enabled(True)
    assert err.getvalue() == ""


def test_the_monitor_child_stamps_its_own_lines(monkeypatch, tmp_path):
    """#964 wiring: the launcher pointed the monitor child's descriptor
    at monitor.log; the child stamps the already-open notice it prints —
    the #953 treatment extended from the tray to the monitor surface."""
    from type_as_you_speak import cli

    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.lifecycle, "_acquire_lock", lambda *a, **k: None)
    monkeypatch.setattr(cli.lifecycle, "_read_pid_file", lambda *a: "42")
    out = StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", StringIO())
    rc = cli.cmd_monitor(SimpleNamespace(detach=False))
    assert rc == 0
    line = out.getvalue()
    assert _STAMP_RE.match(line)
    assert line.rstrip("\n").endswith(
        "tays: window already open (pid 42) - bringing it to the monitor tab"
    )


def test_the_pill_child_stamps_its_own_lines(monkeypatch, tmp_path):
    """#964 wiring: the pill child stamps its already-running notice the
    same way — the #953 treatment extended to the pill surface."""
    from type_as_you_speak import cli

    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    monkeypatch.setattr(cli.lifecycle, "_acquire_lock", lambda *a, **k: None)
    monkeypatch.setattr(cli.lifecycle, "_read_pid_file", lambda *a: "42")
    out = StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", StringIO())
    rc = cli.cmd_pill(SimpleNamespace(detach=False))
    assert rc == 0
    line = out.getvalue()
    assert _STAMP_RE.match(line)
    assert line.rstrip("\n").endswith("tays: pill already running (pid 42)")
