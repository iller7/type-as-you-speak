# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""The writer side of the session log: one diagnostic line per call (#697).

Every line goes to the live process's stderr behind the ``[live]`` prefix —
for a detached session that descriptor is the bounded ``live.log`` (the
system module's log family caps and owns the file; ``tays logs`` reads it).
The helper was ``runtime._log``: a private name called from a dozen modules,
a shared logging utility disguised as an internal. This leaf module is its
honest home — it depends on nothing but the standard library, so every
module (session core, engines, hooks, desktop surfaces) can import it
without coupling.

The content contract is unchanged: diagnostics name keys and states, never
values — no speech, hotwords, credentials or file contents (the privacy
contract; ``tays logs``' docstring states the same for the file).
"""

import sys


def log(msg):
    print(f"[live] {msg}", file=sys.stderr, flush=True)
