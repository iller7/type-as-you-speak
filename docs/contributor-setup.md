---
lang: en
title: Contributor setup
parent: Developing
nav_order: 1
has_children: true
has_toc: false
---

# Contributor setup

Use an editable checkout to develop the application. The user-facing `install.sh` creates a locked, non-editable installation with staged activation and rollback; pulling its source checkout does not update that installed copy. Run from a clone, `install.sh` installs that checkout's source; the one-step `curl` route instead installs the latest published release — [Install from source](install-source.md) compares the routes. See [installation](install.md) and [issue #18](https://github.com/iller7/type-as-you-speak/issues/18) for that separate workflow.

Each step of the setup, one page each:

- [Tools and supported hosts](setup-tools.md) — Python 3.14, uv 0.9+ and the hosts CI supports.
- [Create the development environment](setup-env.md) — the editable environment `make setup` builds.
- [Run the app on Linux](setup-run.md) — running the app against the system requirements.
- [Select checks for the change](setup-checks.md) — the check ladder: which command answers which change.
- [Run the test suite](setup-tests.md) — running the test suite.
- [Build and preview the documentation](setup-docs.md) — building and previewing the documentation.
- [Propose a change](setup-propose.md) — proposing the change: the branch, PR and review conventions.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="tools-and-supported-hosts"></a>
<a id="create-the-development-environment"></a>
<a id="run-the-app-on-linux"></a>
<a id="select-checks-for-the-change"></a>
<a id="run-the-test-suite"></a>
<a id="build-and-preview-the-documentation"></a>
<a id="propose-a-change"></a>
