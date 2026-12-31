---
lang: en
title: "Select checks for the change"
parent: Contributor setup
nav_order: 4
---

# Select checks for the change

| Command | Purpose |
| --- | --- |
| `uv run --locked pytest tests/core/test_config.py` | Example focused regression run; choose the test module for your change |
| `uv run --locked pytest` | Fast suite; recognition cases are excluded by default |
| `uv run --locked mypy` | Incremental type check over the checked modules; also part of `make check` |
| `make check` | Python/workflow/shell lint, fast tests, release metadata and lock consistency |
| `make build` | Wheel/sdist build and Twine metadata validation |
| `uv run --locked python scripts/check-dist.py` | Distribution content and installed-wheel smoke checks after building |
| `make audit` | Explicit network-backed dependency security audit |
| `make package-deb` / `make package-rpm` | Native container builds; read the packaging guide for full predecessor qualification |

The mypy check is an incremental ratchet (#435): the checked-module list lives in `pyproject.toml`, every checked module must stay error-free, and the list grows module by module — a targeted `# type: ignore[code]` needs its reason commented on the line, never a blanket ignore.

An optional local mirror of the `make lint` gates is available per clone: `uv run --locked pre-commit install` installs the hooks defined in `.pre-commit-config.yaml`, which check staged changes with the same tools `make check` runs — Ruff, mypy and Zizmor from the locked dev group, plus `actionlint` and ShellCheck from `PATH`. Run them on demand with `uv run --locked pre-commit run --all-files`; `make check` remains the full local gate.

The hooks deliberately reuse the synced dev environment rather than isolated pre-commit environments, so their versions cannot drift from `uv.lock` and the CI pins; the tradeoff is the usual `make setup` plus system-tool prerequisites, shared with `make check`.

Use [Testing and platforms](testing.md) for what is tested, and [Test evidence](test-evidence.md) for the pinned-model recognition commands, the Linux native-network probe and the baselines. Container package checks cover more than `make check`, but neither certifies microphone, focus, permissions or GPU behaviour. Native packaging details live in the [packaging guide](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md).
