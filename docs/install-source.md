---
lang: en
title: "Install from source"
parent: Installation
nav_order: 4
has_children: true
has_toc: false
---

# Install from source

Use this route if you want a source installation and can manage its system prerequisites. For a published distro package, return to [Installation](install.md). These instructions follow the current checkout; installed release behaviour can differ.

Three routes share this page; pick the one that matches what you want:

| You want | Route | What gets installed |
| --- | --- | --- |
| Develop or edit the code | `make setup` / `uv sync` — [contributor setup](contributor-setup.md) | the editable checkout |
| Run the latest source | `./install.sh` from your clone | a locked, non-editable snapshot of that checkout's source |
| Run the latest stable release | the one-step `curl … \| bash` below | the latest published release tag — no checkout needed |

**The same script, two sources.** `install.sh` installs what is next to it: run from a checkout it installs that checkout's source; piped to Bash from the URL below (no checkout) it downloads and installs the latest published release. The URL names the release for exactly that reason.
## First run
Continue with [First run and models](install-first-run.md) for setup, input permissions and the explicit model download.

## Remove the installation
The cross-route removal contract lives on its own page: [Remove the installation](remove.md) — `tays uninstall` for every route, what it keeps and discloses, the package-manager steps it prints, the manual fallback and the after-removal notes. The source route adds two notes: a checkout you run from is your own code and is left untouched, and after removing, do not run `tays setup` from a checkout unless you intend to wire a fresh install.


The install itself, one step per page:

- [Requirements](requirements.md) — the table of what the source route needs and why.
- [One-step install](one-step-install.md) — the one-step install command.
- [Install with the source installer](source-installer.md) — the installer script's flow, and the optional engine tools it covers.
- [Alternative: pipx or pip](pipx-or-pip.md) — the pipx/pip alternative and its trade-offs.
- [Source-first wiring](source-first-wiring.md) — making the checkout the authoritative install without hand-edited desktop links.
- [Update and rollback](update-and-rollback.md) — updating the checkout and snapshot together, and rolling back.
- [Remove old source environments](remove-old-source-envs.md) — cleaning the environments left under TAYS_HOME.
- [Building distro packages](build-distro-packages.md) — the container targets for distro packages.

<!-- Redirect stubs: the fragments below moved to the child pages
listed above; the anchors keep older links resolving to this page. -->
<a id="requirements"></a>
<a id="one-step-install"></a>
<a id="install-with-the-source-installer"></a>
<a id="alternative-pipx-or-pip"></a>
<a id="first-run"></a>
<a id="source-first-wiring"></a>
<a id="update-and-rollback"></a>
<a id="remove-old-source-environments"></a>
<a id="remove-the-installation"></a>
<a id="building-distro-packages"></a>
