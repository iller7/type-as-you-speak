import os
import socket
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from type_as_you_speak import cli, input_tools


@pytest.mark.skipif(os.name == "nt", reason="Linux daemon uses a Unix socket")
def test_daemon_uses_the_configured_private_socket(monkeypatch, tmp_path):
    with (
        tempfile.TemporaryDirectory(dir="/tmp") as directory,
        socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as server,
    ):
        path = Path(directory) / "custom.sock"
        monkeypatch.setenv("XDG_RUNTIME_DIR", directory)
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
        monkeypatch.setenv("YDOTOOL_SOCKET", str(path))
        monkeypatch.delenv("DICTATE_DRY_RUN", raising=False)
        monkeypatch.setattr(cli.shutil, "which", lambda exe: f"/usr/bin/{exe}")
        monkeypatch.setattr(
            cli.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1)
        )
        monkeypatch.setattr(cli.time, "sleep", lambda _: None)
        commands = []

        def start(command, **kwargs):
            commands.append(command)
            server.bind(str(path))
            return SimpleNamespace()

        monkeypatch.setattr(cli.subprocess, "Popen", start)
        cli._ensure_ydotool_daemon()
        assert commands == [
            ["/usr/bin/ydotoold", "--socket-path", str(path), "--socket-perm", "0600"]
        ]
        cli._ensure_ydotool_daemon()
        assert len(commands) == 1, "An existing configured socket must be reused"


@pytest.mark.parametrize("custom", [True, False])
def test_socket_probe_does_not_send_data_or_accept_stale_sockets(monkeypatch, custom):
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        monkeypatch.setenv("XDG_RUNTIME_DIR", directory)
        monkeypatch.delenv("YDOTOOL_SOCKET", raising=False)
        path = str(Path(directory) / ".ydotool_socket")
        if custom:
            path += ".custom"
            monkeypatch.setenv("YDOTOOL_SOCKET", path)
        assert not input_tools.daemon_reachable()
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as server:
            server.bind(path)
            assert input_tools.daemon_reachable()
            server.setblocking(False)
            with pytest.raises(BlockingIOError):
                server.recv(4096)
        assert Path(path).is_socket()
        assert not input_tools.daemon_reachable()


@pytest.mark.parametrize(
    "missing", [None, "--file", "--escape", "--key-delay", "--key-hold"]
)
def test_client_probe_is_isolated_and_requires_all_flags(monkeypatch, missing):
    import subprocess

    monkeypatch.setenv("YDOTOOL_SOCKET", "/never/use/session")
    flags = ["--file", "--escape", "--key-delay", "--key-hold"]

    def probe(command, **kwargs):
        assert command == ["ydotool", "type"]
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert 0 < kwargs["timeout"] <= 5
        path = Path(kwargs["env"]["YDOTOOL_SOCKET"])
        assert path.is_socket() and path.parent == Path(
            kwargs["env"]["XDG_RUNTIME_DIR"]
        )
        assert path.parent.stat().st_mode & 0o077 == 0
        help_text = " ".join(f"{flag}=VALUE" for flag in flags if flag != missing)
        return subprocess.CompletedProcess(command, 0, stdout=help_text.encode())

    monkeypatch.setattr(subprocess, "run", probe)
    assert input_tools.client_supported() == (missing is None)
    assert os.environ["YDOTOOL_SOCKET"] == "/never/use/session"


def test_failed_client_probe_is_quiet(monkeypatch, capsys):
    import subprocess

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("synthetic", 2, output=b"private")

    monkeypatch.setattr(subprocess, "run", timeout)
    assert not input_tools.client_supported()
    assert capsys.readouterr() == ("", "")
