---
lang: en
title: "Fedora / Copr (planned)"
parent: Installation
nav_order: 9
---

# Fedora / Copr (planned)

This page is a placeholder. A Copr project is an approved destination but **publishes no packages today**: the Fedora RPMs are GitHub Release assets, not Copr builds, and no Copr repository is configured on your machine. Qualification — the Fedora 44/45 SRPM-to-chroot mapping and the FOSS-component eligibility review — is tracked in [#326](https://github.com/iller7/type-as-you-speak/issues/326).

## What is in place

The release workflow builds a source RPM under both Fedora profiles; Copr qualification rebuilds the same source-only recipe offline and checks dependency and runtime qualification before any submission. Publication stays user-triggered.

## Install today instead

The [Fedora guide](install-fedora.md) installs the release RPM; or [install from source](install-source.md). When Copr publication succeeds, this placeholder is replaced by the real repository page.