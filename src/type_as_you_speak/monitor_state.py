# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Monitor level validation and sample history, independent of Qt and the desktop."""

from dataclasses import dataclass, field
import json
from pathlib import Path
import time


# The scope's freshness lane: the monitor and the pill read a sample this
# fresh or the session is over and the trace freezes.
SCOPE_MAX_AGE_S = 1.0


def read_level(path: Path, *, max_age_s: float) -> tuple[float, float] | None:
    """The one reader for the level sample (``level``, ``ts``) that
    ``state_files`` writes: shape, range and freshness validated here, in
    one place, so the scope, the pill and the status meter cannot drift
    apart (#1130). ``max_age_s`` is the consumer's freshness lane — the
    scope passes :data:`SCOPE_MAX_AGE_S`, the status meter its own
    ``LEVEL_STALE_S`` — passed explicitly, never hardcoded here."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        ts = float(data["ts"])
        level = float(data["level"])
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return None
    # The publisher rounds timestamps to milliseconds, sometimes just ahead
    # of the reader; a sample older than the lane is gone, and an
    # out-of-range level is a corrupt file, not a sample to clamp.
    if 0 <= level <= 1 and -0.001 <= time.time() - ts <= max_age_s:
        return ts, level
    return None


@dataclass
class WaveHistory:
    """Keep six seconds of levels. A frozen scope must repaint even if its first sample repeats."""

    samples: list[tuple[float, float]] = field(default_factory=list)
    _fresh: bool = False

    def push(self, ts: float, level: float, now: float) -> bool:
        sample = (ts, max(0.0, min(1.0, level)))
        if self.samples and ts == self.samples[-1][0]:
            if self._fresh and sample == self.samples[-1]:
                return False
            self.samples[-1] = sample
        else:
            self.samples.append(sample)
        while self.samples and self.samples[0][0] < now - 6.0:
            self.samples.pop(0)
        self._fresh = True
        return True

    def freeze(self) -> bool:
        was_fresh = self._fresh
        self._fresh = False
        return was_fresh
