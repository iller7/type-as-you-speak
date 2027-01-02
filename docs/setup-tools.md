---
lang: en
title: "Tools and supported hosts"
parent: Contributor setup
nav_order: 1
---

# Tools and supported hosts

Develop with Python 3.14 and uv 0.9 or later — CI pins a specific current uv for reproducibility, so a different-but-recent local uv is fine. Standard wheel-based environments support Python 3.11–3.14. Fedora 45 packages use Python 3.15 with the distro's native ONNX Runtime; that exception does not make a normal Python 3.15 `uv sync` supported. The lockfile pins the resolved Python dependencies and build tools.

Install Git and Make, plus `actionlint` and ShellCheck for `make check`. CI pins actionlint 1.7.12; the lint commands also use Ruff, mypy and Zizmor from the locked development group. Native package builds need Docker with Buildx and Linux x86-64 execution. 

Documentation builds separately need Ruby, Bundler and the ruby development headers on `PATH` — the native gems in the docs build compile against `ruby.h`, so the runtime packages alone are not enough. The reproducible pins are Ruby 3.3.14 (`docs/.ruby-version`) and Bundler 4.1.1 (`docs/Gemfile.lock`), and the docs CI job installs the same Ruby with `ruby/setup-ruby`. `tays setup` from this checkout checks for the toolchain and offers a consent-gated install of the distro packages (every command printed first; declining changes nothing) — the same offer as the input and GPU fixers. `.ruby-version` records the pin, but not every version manager reads it automatically, so confirm the selected version with `ruby --version` before building.

Development and verification target Linux. Desktop dictation depends on Linux audio, input and process-isolation facilities; portable checks may pass elsewhere with Linux-only skips, but that does not establish desktop support on other operating systems. macOS and Windows are out of scope before v1; see the [platform matrix](testing.md).
