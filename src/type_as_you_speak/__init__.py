# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""type-as-you-speak — AI voice dictation - privacy-first local dictation for Linux (Wayland & X11).

Press a key and the words you speak are typed into the focused window as you
talk: each word finalises with full sentence context, so it never changes and
punctuation lands at real sentence ends.

Modules:
  config  — tunables + defaults (TOML / env / built-ins), no heavy deps
  engine  — the live streaming session (faster-whisper, word-level commits)
  cli     — the `tays` command (start / stop / toggle / status / setup)
"""

from .privacy import configure_environment as _configure_environment

_configure_environment()

__version__ = "0.14.1"  # x-release-please-version

# Product tagline: the single declaration. The CLI help reads this constant;
# packaging and metadata surfaces embed it verbatim and are pinned by
# tests/release/test_product_tagline.py so they cannot drift apart.
TAGLINE = "AI voice dictation - privacy-first local dictation"
