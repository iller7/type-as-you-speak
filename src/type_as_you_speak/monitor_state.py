# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Monitor level validation and sample history, independent of Qt and the desktop."""

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import time


def read_level(path: Path) -> tuple[float, float] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        ts = float(data["ts"])
        level = float(data["level"])
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return None
    # The publisher rounds timestamps to milliseconds, sometimes just ahead of the reader.
    if -0.001 <= time.time() - ts < 1.0 and math.isfinite(level):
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
