"""``tays logs`` — the bounded session log reader (issue #439).

The session log is private by construction (no raw backend text, no speech,
no hotwords ever reach it), so the command only reads and prints it. These
tests use synthetic diagnostic lines only and cover the acceptance surface:
the tail window and --lines, behaviour with the session stopped or running,
the read-only guarantee, and --follow's graceful degradation (a missing log,
a truncated log, appended and partially written lines)."""

import pytest

from type_as_you_speak import cli

# The timestamp prefix every real log line carries (system._log_line).
_STAMP = "2026-12-23T10:00:00"


def _run(monkeypatch, tmp_path, argv):
    """Parse one ``tays`` invocation against a tmp state dir and run it."""
    monkeypatch.setattr(cli.system, "_state_dir", lambda: tmp_path)
    args = cli.build_parser().parse_args(argv)
    return args.func(args)


def _write_log(tmp_path, lines):
    (tmp_path / "live.log").write_text(
        "".join(f"{_STAMP} {line}\n" for line in lines), encoding="utf-8"
    )


def _append_log(tmp_path, text):
    with open(tmp_path / "live.log", "a", encoding="utf-8") as f:
        f.write(text)


def _fake_sleep(monkeypatch, script):
    """Replace the follow loop's sleep with ``script(call)``: one fake tick
    per loop pass, so a test controls what the session writes between polls.
    The script raises KeyboardInterrupt to end the stream, exactly as Ctrl-C
    would — main() turns that into the app's standard exit."""

    def fake_sleep(_seconds):
        fake_sleep.calls.append(_seconds)
        script(len(fake_sleep.calls))

    fake_sleep.calls = []
    monkeypatch.setattr(cli.logs.time, "sleep", fake_sleep)


# ---- the command surface ------------------------------------------------------


def test_logs_is_listed_in_the_command_surface():
    # iter_subcommands drives the About table and the generated reference —
    # the command must be registered, not just implemented.
    names = [name for name, _summary, _command in cli.iter_subcommands()]
    assert "logs" in names


def test_the_parser_registers_logs_with_its_flags():
    args = cli.build_parser().parse_args(["logs"])
    assert args.cmd == "logs"
    assert args.func is cli.cmd_logs
    assert args.follow is False
    assert args.lines == cli.DEFAULT_TAIL_LINES
    args = cli.build_parser().parse_args(["logs", "--follow", "--lines", "5"])
    assert args.follow is True
    assert args.lines == 5


@pytest.mark.parametrize("bad", ["0", "-3", "many"])
def test_lines_rejects_a_non_positive_or_non_numeric_count(bad):
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["logs", "--lines", bad])


# ---- the one-shot tail ---------------------------------------------------------


def test_tail_shows_the_last_lines_of_the_session_log(monkeypatch, tmp_path, capsys):
    _write_log(tmp_path, [f"line {i}" for i in range(30)])
    assert _run(monkeypatch, tmp_path, ["logs", "--lines", "5"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [f"{_STAMP} line {i}" for i in range(25, 30)]


def test_tail_defaults_to_the_documented_window(monkeypatch, tmp_path, capsys):
    _write_log(tmp_path, [f"line {i}" for i in range(50)])
    assert _run(monkeypatch, tmp_path, ["logs"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == cli.DEFAULT_TAIL_LINES


def test_tail_works_with_the_session_stopped_and_running(monkeypatch, tmp_path, capsys):
    # Stopped: no pid file at all — reading the log is still the operation.
    _write_log(tmp_path, ["STOP (manual) session_pid=4242"])
    assert _run(monkeypatch, tmp_path, ["logs"]) == 0
    assert "STOP (manual)" in capsys.readouterr().out
    # Running: the pid file is present, but the command never consults it —
    # the same read works either way (issue #439 acceptance).
    (tmp_path / "live.pid").write_text("4242\n")
    assert _run(monkeypatch, tmp_path, ["logs"]) == 0
    assert "STOP (manual)" in capsys.readouterr().out


def test_a_missing_log_is_reported_and_nothing_is_written(
    monkeypatch, tmp_path, capsys
):
    # The read-only guarantee: no log yet -> a clear note, a non-zero exit,
    # and no file written into existence.
    assert _run(monkeypatch, tmp_path, ["logs"]) == 1
    captured = capsys.readouterr()
    assert "no session log" in captured.err
    assert captured.out == ""
    assert not (tmp_path / "live.log").exists()


def test_an_empty_log_reads_clean(monkeypatch, tmp_path, capsys):
    (tmp_path / "live.log").write_text("", encoding="utf-8")
    assert _run(monkeypatch, tmp_path, ["logs"]) == 0
    assert capsys.readouterr().out == ""


# ---- --follow -------------------------------------------------------------------


def test_follow_streams_lines_appended_after_the_tail(monkeypatch, tmp_path, capsys):
    _write_log(tmp_path, ["first line"])

    def script(call):
        if call == 1:
            _append_log(tmp_path, "appended line\n")
        else:
            raise KeyboardInterrupt

    _fake_sleep(monkeypatch, script)
    with pytest.raises(KeyboardInterrupt):
        _run(monkeypatch, tmp_path, ["logs", "--follow"])
    out = capsys.readouterr().out
    assert "first line" in out
    assert "appended line" in out


def test_follow_shows_the_tail_window_before_streaming(monkeypatch, tmp_path, capsys):
    _write_log(tmp_path, [f"line {i}" for i in range(30)])

    def script(_call):
        raise KeyboardInterrupt

    _fake_sleep(monkeypatch, script)
    with pytest.raises(KeyboardInterrupt):
        _run(monkeypatch, tmp_path, ["logs", "--follow", "--lines", "5"])
    assert capsys.readouterr().out.splitlines() == [
        f"{_STAMP} line {i}" for i in range(25, 30)
    ]


def test_follow_waits_for_a_log_that_does_not_exist_yet(monkeypatch, tmp_path, capsys):
    def script(call):
        if call == 1:
            _write_log(tmp_path, ["START (foreground) pid=1"])
        elif call == 2:
            _append_log(tmp_path, "listening\n")
        else:
            raise KeyboardInterrupt

    _fake_sleep(monkeypatch, script)
    with pytest.raises(KeyboardInterrupt):
        _run(monkeypatch, tmp_path, ["logs", "--follow"])
    captured = capsys.readouterr()
    assert "waiting for the session log" in captured.err
    assert "START (foreground)" in captured.out
    assert "listening" in captured.out


def test_follow_resumes_after_the_bounded_log_truncates(monkeypatch, tmp_path, capsys):
    _write_log(tmp_path, ["old line before the reset"])

    def script(call):
        if call == 1:
            # What a new session start does to an over-large log (system.
            # _bounded_log): truncate it, then write the new session's first
            # lines. The stream must resync from the beginning.
            (tmp_path / "live.log").write_text("", encoding="utf-8")
            _append_log(tmp_path, "START (foreground) pid=2\n")
        else:
            raise KeyboardInterrupt

    _fake_sleep(monkeypatch, script)
    with pytest.raises(KeyboardInterrupt):
        _run(monkeypatch, tmp_path, ["logs", "--follow"])
    captured = capsys.readouterr()
    assert "truncated" in captured.err
    assert "START (foreground) pid=2" in captured.out


def test_follow_holds_a_partial_line_until_it_is_complete(
    monkeypatch, tmp_path, capsys
):
    (tmp_path / "live.log").write_text("", encoding="utf-8")

    def script(call):
        if call == 1:
            with open(tmp_path / "live.log", "ab") as f:
                f.write(b"half a li")
        elif call == 2:
            with open(tmp_path / "live.log", "ab") as f:
                f.write(b"ne\n")
        else:
            raise KeyboardInterrupt

    _fake_sleep(monkeypatch, script)
    with pytest.raises(KeyboardInterrupt):
        _run(monkeypatch, tmp_path, ["logs", "--follow"])
    out = capsys.readouterr().out
    assert "half a line" in out
    assert out.count("half a line") == 1, "the partial line is printed once complete"
