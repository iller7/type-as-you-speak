---
lang: en
title: "PyPI (planned)"
parent: Installation
nav_order: 7
---

# PyPI (planned)

This page is a placeholder. PyPI is an approved destination but **not published yet**: `pip install tays` does not work today, and the recipe must never be described as a published package. Name ownership and trusted-publishing setup are tracked in [#327](https://github.com/iller7/type-as-you-speak/issues/327) / [#15](https://github.com/iller7/type-as-you-speak/issues/15).

## What is in place

The maintainer registered a GitHub trusted publisher for the `tays` project name (workflow `release-pypi.yml`, environment `pypi`). A pending publisher converts to a normal project on its first successful use, and publication stays user-triggered — CI never publishes silently. Until then the validated wheel and sdist ship as [GitHub Release assets](install.md).

## Install today instead

[Published packages](install.md) for Debian/Ubuntu and Fedora, or [install from source](install-source.md). When PyPI publication succeeds, this placeholder is replaced by the real install page.