# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""XDG base-directory resolution: the one implementation every consumer
uses (issue #571).

The XDG base directory specification ignores empty and relative values
in favour of the ``$HOME`` default. ``install.sh`` mirrors the same rule;
a single helper keeps the Python consumers from drifting apart.
"""

import os
from pathlib import Path


def xdg_base(name: str, *default_parts: str) -> Path:
    """An XDG base directory. ``name`` is the variable (``XDG_CONFIG_HOME``,
    ``XDG_STATE_HOME``, ``XDG_DATA_HOME``); ``default_parts`` is the suffix
    under ``$HOME`` (e.g. ``".config"`` or ``".local", "state"``)."""
    value = os.environ.get(name, "").strip()
    if value.startswith("/"):
        return Path(value)
    return Path.home().joinpath(*default_parts)
