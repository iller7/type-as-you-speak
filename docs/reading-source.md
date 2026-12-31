---
lang: en
title: "Reading and changing the source"
parent: Architecture
nav_order: 2
---

# Reading and changing the source

Start at the command in `cli.build_parser`, follow its handler, then read the focused module and its tests. `cli.py` and `engine.py` deliberately re-export older names for compatibility with existing callers and tests; finding a name there does not make the facade its implementation owner.

| If the change affects… | Start with… | Verify with… |
| --- | --- | --- |
| A setting, default or override | `config.py`, `config/default.toml`, then its consumer | `tests/core/test_config.py`; GUI save/data tests when exposed in settings |
| Speech onset, latency or when words become final | `audio.py`, `session.py`, `text.py` | Core audio/session/readiness tests, then explicit recognition qualification |
| Device selection or model availability | `engines.py`, `models.py`, `torch_backend.py`, `granite_asr.py`, `parakeet_asr.py`, `cohere_asr.py`, `model_cache.py`, `runtime.py` | Core model/cache tests; real hardware for GPU behaviour |
| Start/stop, status or cleanup | `lifecycle.py`, `status.py`, `system.py` | Platform single-instance, daemon and log-retention tests |
| Settings interactions or downloads | `gui.py`, `gui_settings.py`, `gui_lifecycle.py`, `gui_settings_pages.py`, `gui_pages.py`, `gui_help.py`, `gui_data.py`, `gui_system.py`, `gui_download.py` | `tests/gui/`; real desktop QA for focus and accessibility |
| Input helpers or privacy | `typing.py`, `system.py`, `privacy.py`, `offline.py` | Core input and privacy tests; Linux integration for enforcement/input |

Keep pure configuration/text transformations independent of Qt and device access. Put desktop subprocess, permission and environment handling behind the existing system/input boundaries. Inference imports and microphone capture must remain after offline enforcement; moving imports can change that guarantee even if the public command is unchanged. See [Testing and platforms](testing.md) for selecting checks and recording hardware limits.
