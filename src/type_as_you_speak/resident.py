# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The optional resident ASR engine holder (#427).

A separate, long-lived process that keeps the model warm between sessions.
It loads the model once — including the throwaway warmup decode — and binds
its Unix-domain socket only AFTER the model is warm: socket presence IS the
warmth signal. Sessions inside the idle window connect through Proxy instead
of loading; after ``holder_idle_s`` with no open connection the holder
exits, and process exit releases RAM/VRAM completely (no allocator
fragmentation left behind).

Design decisions (recorded in #427):

- The holder lives OUTSIDE the restricted dictation process but obeys strict
  offline: like engine.main() it applies the irreversible Linux process
  guard (offline.enforce()) before the inference stack is imported, and
  fails closed (exit 2, no model load) when the guard cannot be installed.
- Exactly one holder per user: flock on the resident.lock inode through the
  existing _acquire_lock machinery; the loser of a double spawn exits
  quietly (0). The session lock (live.pid) is untouched — the holder never
  captures audio, never types, never reads live state.
- The idle timer never fires mid-request: an in-flight decode always
  completes; the check happens between requests and on connection close. A
  running session holds one persistent connection, so the timer can never
  fire mid-session; the connection drop at session end starts the countdown.
- The holder re-reads its config on every new connection: if the feature
  turned off, or the engine/model/device config changed, it exits — a
  config change takes effect within one idle window, not never.
- IPC is JSON lines over AF_UNIX in the owner-only state dir; audio travels
  as base64 float32; segments serialize exactly the fields the session
  consumes. Type-only logging everywhere (the house contract): never
  dictation text, audio, config values or exception messages.

The session side never blocks on the holder: try_connect() is a zero-wait
probe, a cold holder means the session loads the model locally exactly as
today (plus a best-effort detached spawn for the NEXT session), and a holder
that dies mid-session surfaces as ResidentError — which the session's
existing transcribe error path turns into the in-process CPU fallback.
Dictation is never lost to the holder."""

import base64
import json
import os
import select
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import config, lifecycle, offline, runtime, session_log, system

# How often the serve loop wakes while a session connection is open: prompt
# enough to notice an EOF or a stop flag, cheap enough to be invisible.
_POLL_S = 0.5


class ResidentError(RuntimeError):
    """The holder is unreachable or failed mid-request. The session's
    existing transcribe error path routes this to the in-process CPU
    fallback (engage_cpu_fallback) — dictation is never lost to the holder."""


def supported() -> bool:
    """The feature is Linux-only: flock + AF_UNIX + the process guard."""
    return os.name == "posix" and hasattr(socket, "AF_UNIX")


def socket_path() -> Path:
    """The holder's listening socket in the owner-only state dir."""
    return system._state_dir() / "resident.sock"


def _config_fingerprint(cfg: dict) -> str:
    """The config the loaded model was chosen for (#427): engine, model and
    device. A change on a new connection unloads the holder."""
    return json.dumps(
        {
            "engine": str(cfg.get("engine", "whisper")).strip().lower(),
            "model_name": str(cfg.get("model_name", "")),
            "device": str(cfg.get("device", "")),
        },
        sort_keys=True,
    )


# ---- the holder ---------------------------------------------------------------


def serve() -> int:
    """The holder entry point (python -m type_as_you_speak.resident).

    Quiet exits (0) are the normal course: the feature off, a non-whisper
    engine (v1 scope), or another holder already owns the flock. Exit 2 is
    the fail-closed guard refusal or a model-load failure, mirroring
    engine.main()'s codes."""
    if not supported():
        return 0
    cfg = config.load_config()
    if not cfg.get("resident_engine", False):
        return 0
    if str(cfg.get("engine", "whisper")).strip().lower() != "whisper":
        return 0  # v1 covers whisper only; config_warnings() tells the user
    if cfg.get("strict_offline", True):
        # The same irreversible guard as engine.main(), applied BEFORE the
        # inference stack is imported. Fail closed: no model load without it.
        try:
            offline.enforce()
        except RuntimeError as error:
            # Type-only: the message can name libraries to install, and the
            # holder's log channel never carries messages.
            session_log.log(
                f"resident holder: network guard unavailable ({type(error).__name__})"
            )
            return 2
    lock = lifecycle._acquire_lock("resident.pid", os.getpid())
    if lock is None:
        return 0  # the loser of the double-spawn race: exactly one holder
    try:
        return _serve(cfg)
    finally:
        lifecycle._release_lock(lock)


def _serve(cfg: dict) -> int:
    from . import engines, models

    try:
        models._preload_nvidia()
        provider = engines.get(str(cfg.get("engine", "whisper")).strip().lower())
        model = provider.build()
    except Exception as error:
        session_log.log(f"resident holder: model load failed ({type(error).__name__})")
        return 2
    if provider.warmup is not None:
        # The throwaway decode the session would otherwise run: the holder
        # pays it once, at load time, before the socket exists. Best-effort,
        # exactly as in run_session's warmup() — but recorded, never silent
        # (#553): the socket is the warmth signal, and a failure here means
        # the first real decode pays the cost.
        try:
            provider.warmup(model)
        except Exception as e:
            session_log.log(f"resident holder: warmup failed ({type(e).__name__})")
            system._log_line(f"resident holder warmup: {engines.error_detail(e)}")
    fingerprint = _config_fingerprint(cfg)
    srv = _bind_socket()
    return _serve_loop(srv, model, fingerprint, runtime.HOLDER_IDLE_S)


def _bind_socket() -> socket.socket:
    """Bind the listening socket AFTER the model is warm: socket presence is
    the warmth signal (#427)."""
    path = socket_path()
    try:
        path.unlink()  # a crashed holder's leftover would fail the bind
    except FileNotFoundError:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(path))
    srv.listen(4)
    os.chmod(path, 0o600)  # owner-only, like the state dir itself
    return srv


def _serve_loop(srv, model, fingerprint, idle_s, stop=None) -> int:
    """Serve connections until the idle bound passes with no open connection
    (or the config moved on). The socket file goes with the holder."""
    path = socket_path()
    open_conns = []
    last_seen = time.monotonic()
    try:
        while True:
            if stop is not None and stop.get("flag"):
                break
            if open_conns:
                timeout = _POLL_S
            else:
                idle_left = idle_s - (time.monotonic() - last_seen)
                if idle_left <= 0:
                    break  # the idle bound passed with no session attached
                timeout = idle_left
            try:
                # The connections go in the READ list (a writable socket would
                # make select return instantly and spin): an EOF or a request
                # is what the loop reacts to.
                readable, _, _ = select.select([srv] + open_conns, [], [], timeout)
            except (OSError, ValueError):
                break  # a fd went away: nothing left to serve
            if srv in readable:
                conn, _ = srv.accept()
                # Re-read the config on every new connection (#427): if the
                # engine/model/device config moved on, exit now — the
                # connecting session sees EOF and falls back like any holder
                # loss. The feature-off case needs no check here: a session
                # only connects while the feature is on (engine.main gates),
                # so a turned-off holder simply ages out within one idle
                # window — "a config change takes effect within one idle
                # window, not never".
                fresh = config.load_config()
                if _config_fingerprint(fresh) != fingerprint:
                    conn.close()
                    break
                conn.settimeout(None)
                open_conns.append(conn)
                last_seen = time.monotonic()
            for conn in readable:
                if conn is srv:
                    continue
                # v1 serves connections synchronously, one at a time (a
                # dictation app's sessions are one-at-a-time; the rest queue
                # in the listener's backlog). The drop starts the countdown.
                _serve_connection(conn, model)
                open_conns.remove(conn)
                conn.close()
                last_seen = time.monotonic()
    finally:
        for conn in open_conns:
            try:
                conn.close()
            except OSError:
                pass
        try:
            srv.close()
        except OSError:
            pass
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    return 0


def _serve_connection(conn, model) -> None:
    """Read JSON-line requests until the peer closes (EOF) or the connection
    breaks; the caller then drops it and the idle countdown starts. Synchronous
    by design: one connection at a time (v1), the listener's backlog holding
    the rest."""
    buf = b""
    try:
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                return  # the session ended
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not _serve_request(conn, model, line):
                    return  # the connection broke mid-request
    except OSError:
        return


def _serve_request(conn, model, line: bytes) -> bool:
    """One request, one reply. Any failure replies with the error TYPE only
    (the house contract); the proxy turns it into ResidentError and the
    session falls back to its in-process CPU model."""
    try:
        request = json.loads(line)
        if request.get("op") != "transcribe":
            raise ValueError("unsupported op")
        audio = np.frombuffer(base64.b64decode(request["audio_b64"]), dtype=np.float32)
        segments, _info = model.transcribe(audio, **(request.get("kwargs") or {}))
        reply = {"segments": _serialize_segments(segments)}
    except Exception as error:
        # Type-only: never the message, never the audio, never the kwargs.
        session_log.log(f"resident holder: request failed ({type(error).__name__})")
        reply = {"error": type(error).__name__}
    try:
        conn.sendall((json.dumps(reply) + "\n").encode())
    except OSError:
        return False
    return True


def _serialize_segments(segments) -> list:
    """Exactly the fields the session consumes: segment text/start/end/words;
    word word/start/end (#427)."""
    out = []
    for seg in segments:
        words = getattr(seg, "words", None)
        out.append(
            {
                "text": seg.text,
                "start": seg.start,
                "end": seg.end,
                "words": (
                    [{"word": w.word, "start": w.start, "end": w.end} for w in words]
                    if words
                    else None
                ),
            }
        )
    return out


# ---- the session side ----------------------------------------------------------


class Proxy:
    """The session-side handle on a warm holder (#427). Presents the model
    interface the session consumes — transcribe(audio, **kwargs) ->
    (segments, info) — over the persistent connection. ``resident = True`` is
    the warmup-skip marker: the holder already ran the throwaway decode at
    load time, so run_session must not re-warm it. Every failure raises
    ResidentError."""

    resident = True

    def __init__(self, sock):
        self._sock = sock
        self._buf = b""

    def transcribe(self, audio, **kwargs):
        try:
            request = {
                "op": "transcribe",
                "audio_b64": base64.b64encode(
                    np.ascontiguousarray(audio, dtype=np.float32).tobytes()
                ).decode(),
                "kwargs": kwargs,
            }
            self._sock.sendall((json.dumps(request) + "\n").encode())
            line = self._read_line()
        except OSError as error:
            raise ResidentError(
                f"holder connection failed ({type(error).__name__})"
            ) from error
        try:
            reply = json.loads(line)
            if not isinstance(reply, dict):
                raise ValueError("malformed reply")
            if reply.get("error"):
                raise ResidentError(f"holder failed the request ({reply['error']})")
            return self._decode_reply(reply)
        except ResidentError:
            raise
        except Exception as error:
            raise ResidentError(
                f"holder reply unusable ({type(error).__name__})"
            ) from error

    def _read_line(self) -> str:
        while b"\n" not in self._buf:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise ResidentError("holder closed the connection")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        return line.decode()

    @staticmethod
    def _decode_reply(reply: dict):
        segments = []
        for seg in reply["segments"]:
            words = seg.get("words")
            segments.append(
                SimpleNamespace(
                    text=seg["text"],
                    start=seg["start"],
                    end=seg["end"],
                    words=(
                        [
                            SimpleNamespace(
                                word=w["word"], start=w["start"], end=w["end"]
                            )
                            for w in words
                        ]
                        if words
                        else None
                    ),
                )
            )
        return segments, reply.get("info")

    def close(self) -> None:
        """Drop the connection: the holder's idle countdown starts (#427).
        Idempotent — the session's finally block and any retry may both call."""
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


def try_connect():
    """The zero-wait warmth probe (#427): None when cold — no socket file, a
    dead holder's leftover, or a holder not accepting — never raises, never
    hangs. A session must never wait for the holder: warmth is a bonus, the
    local load is the guarantee."""
    path = socket_path()
    if not path.exists():
        return None
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        # A healthy holder's listener completes the connect synchronously;
        # timeout 0 makes every other answer (refused, leftover file, full
        # backlog) immediate instead of blocking the session.
        sock.settimeout(0)
        sock.connect(str(path))
    except OSError:
        sock.close()
        return None
    sock.settimeout(None)  # blocking request/response from here on
    return Proxy(sock)


def spawn_holder() -> bool:
    """Best-effort detached spawn for the NEXT session (#427): the cmd_toggle
    spawn shape — the session's own environment (so per-run DICTATE_*
    overrides reach the holder), a new session, no terminal. Never blocks a
    session, never fails one: the loser of the flock race exits quietly
    inside the holder, and a spawn failure just means today's session loads
    locally exactly as it does with the feature off."""
    try:
        env = system._privacy.python_environment()
        if runtime.CFG.get("strict_offline", True):
            env["DICTATE_STRICT_OFFLINE"] = "1"
        subprocess.Popen(
            [sys.executable, "-m", "type_as_you_speak.resident"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        )
    except Exception as error:
        session_log.log(f"resident holder: spawn failed ({type(error).__name__})")
        return False
    return True


if __name__ == "__main__":
    sys.exit(serve())
