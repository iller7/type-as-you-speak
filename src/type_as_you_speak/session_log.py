# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The writer side of the session log: one diagnostic line per call (#697).

Every line is written once, by this module (#1133): the registered file
sink carries the stamped record to the bounded ``live.log`` in every
launch mode — attached or detached — and the ``[live]``-prefixed stderr
mirror is the live view. A detached session's stderr already is the log
file (the launcher points the descriptor at it), so there the mirror
stays off and the file carries the line exactly once; the system module
decides that once, where the file facts live, and registers the sink —
this leaf keeps its stdlib-only imports. ``tays logs`` reads the file.
The helper was ``runtime._log``: a private name called from a dozen modules,
a shared logging utility disguised as an internal. This leaf module is its
honest home — it depends on nothing but the standard library, so every
module (session core, engines, hooks, desktop surfaces) can import it
without coupling. The one Qt-facing helper (#964) imports PySide6 lazily
inside the function, so the import-time leaf property holds for every
importer.

The diagnostics master switch (#965) lives here too: the flag every writer
consults, set by each process bootstrap from the loaded config
(``diagnostics``, default on). Off mutes the diagnostic family; the
content contract holds either way.

The content contract is unchanged: diagnostics name keys and states, never
values — no speech, hotwords, credentials or file contents (the privacy
contract; ``tays logs``' docstring states the same for the file).
"""

import os
import sys
import threading
import time

# The timestamp format every diagnostic surface shares (#953): the system
# lifecycle lines (system._log_line) and the timestamped streams below stamp
# with one constant, so a log read across surfaces orders by one clock.
STAMP_FORMAT = "%Y-%m-%dT%H:%M:%S"

# The diagnostics master switch (#965): config key ``diagnostics`` (default
# on), the settings window's System-tab checkbox. This leaf reads nothing:
# each process bootstrap sets the flag from the loaded config — runtime for
# every CLI process, resident for the holder — and the writers consult it
# (log below, system._log_line, the tray's Qt sink, the download outcome).
# Off mutes the diagnostic family; notifications and on-screen surfaces
# are unaffected, and the content contract holds either way.
_enabled = True


def set_enabled(enabled: bool) -> None:
    """Set the diagnostics master switch (#965) — the process bootstrap's
    call, from the loaded config. Process-wide: every writer in this
    process follows from here."""
    global _enabled
    _enabled = bool(enabled)


def is_enabled() -> bool:
    """Whether this process writes diagnostic lines (#965)."""
    return _enabled


# The file destination and the mirror decision, registered by the system
# log family (#1133): this leaf owns the line — prefix, stamp, mute gate —
# and the registrant owns the file (0600, cap) plus the once-per-process
# decision of whether stderr already is the log. Without a registrant the
# writer mirrors only, the pre-#1133 behaviour for a process without the
# base layer.
_file_sink = None
_mirror_stderr = True


def set_file_sink(sink, *, mirror_stderr: bool = True) -> None:
    """Register the family's file append and its mirror decision (#1133).
    ``sink`` takes the ready stamped line; ``mirror_stderr`` is False when
    the process's stderr already is the log file (a detached session), so
    the mirror would double every line."""
    global _file_sink, _mirror_stderr
    _file_sink = sink
    _mirror_stderr = mirror_stderr


def log(msg):
    """The one writer for the diagnostic family (#1133): stamp once,
    consult the master switch once, and let the registered sink carry the
    record in every launch mode; the ``[live]`` mirror is the live view."""
    if not _enabled:
        return
    if _file_sink is not None:
        _file_sink(f"{_stamp()} {msg}")
    if _mirror_stderr:
        print(f"[live] {msg}", file=sys.stderr, flush=True)


def _stamp():
    return time.strftime(STAMP_FORMAT)


class TimestampedStream:
    """A line-oriented timestamping wrapper around a diagnostic stream.

    The surfaces whose descriptors a launcher hands to a log file (the tray
    child) would otherwise write bare lines — unorderable and
    uncorrelatable (#953). Every complete line this wrapper emits carries
    the shared stamp; a line split across writes still gets exactly one,
    because the tail stays buffered until the newline completes it. Flush
    stamps a pending partial, so a crash mid-line still reads as a line.
    A lock makes concurrent writers (Qt worker threads, the Qt message
    handler) safe; everything else about the wrapped stream passes through
    (isatty, encoding, fileno).
    """

    def __init__(self, inner):
        self._inner = inner
        self._partial = ""
        self._lock = threading.Lock()

    def write(self, text):
        if not text:
            return 0
        with self._lock:
            self._partial += text
            lines = self._partial.split("\n")
            self._partial = lines.pop()
            for line in lines:
                self._inner.write(f"{_stamp()} {line}\n")
            self._inner.flush()
        return len(text)

    def flush(self):
        with self._lock:
            if self._partial:
                self._inner.write(f"{_stamp()} {self._partial}\n")
                self._partial = ""
            self._inner.flush()

    def __getattr__(self, name):
        return getattr(self._inner, name)


def install_timestamped_streams():
    """Stamp this process's stdout/stderr lines (#953). Called by the
    tray, monitor and pill children (#964), whose descriptors the
    launchers point at their log files: their own prints and Qt's
    category messages (routed through the message handler below) all
    land timestamped, like every other diagnostic surface."""
    sys.stdout = TimestampedStream(sys.stdout)
    sys.stderr = TimestampedStream(sys.stderr)


# Benign font-coverage noise (#998): Qt's font backend probes the system
# font's OpenType script coverage and warns per missing script ("OpenType
# support missing for \"Noto Sans\", script 12"). On a clean install that
# is cosmetic — every surface renders — and nothing the user can act on,
# so it stays off the default surface. The filter is deliberately narrow:
# a real font failure is a diagnostic and still surfaces.
_BENIGN_QT_PATTERNS = ("OpenType support missing",)


def qt_message_handler(_type, _context, message):
    """Qt's message-handler sink (#953): the category messages (qt.qpa.*)
    ride the process's timestamped stderr like every other line, so the
    surface log carries them stamped instead of bare. One implementation
    for every GUI child (#964): the tray, the monitor and the pill all
    install it through install_qt_message_handler. The diagnostics master
    switch mutes it like every other diagnostic line (#965). The known
    benign font-coverage probe is filtered from the default surface;
    TAYS_QT_VERBOSE=1 puts it back for font debugging (#998)."""
    if not _enabled:
        return
    if os.environ.get("TAYS_QT_VERBOSE") != "1" and any(
        pattern in message for pattern in _BENIGN_QT_PATTERNS
    ):
        return
    sys.stderr.write(f"{message}\n")


def install_qt_message_handler():
    """Route this process's Qt category messages into the log family
    (#953, #964). The PySide import is deferred to the call: this module
    stays stdlib-only at import time, so the core never couples to the
    gui extra — only the GUI surfaces call this, and only where PySide6
    exists. Each GUI child's main() runs it before the window builds,
    like the tray's has since #953."""
    from PySide6.QtCore import qInstallMessageHandler

    qInstallMessageHandler(qt_message_handler)
