---
lang: en
title: "Create the development environment"
parent: Contributor setup
nav_order: 2
---

# Create the development environment

```sh
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
uv sync --locked --python 3.14 --extra gui
uv run --locked tays --help
uv run --locked tays --version
uv run --locked tays setup
```

`make setup` runs `uv sync --locked --extra gui` using the selected interpreter. 

If the venv already carries the locked cu12 GPU runtime family — installed by `tays setup --fix-gpu` or an explicit `--extra cuda` sync — `make setup` detects it and syncs with `--extra cuda` as well, so a later re-sync never strips a runtime you already have (#855). The same detection preserves an installed engine chain: when the venv carries the engine chain an earlier product-path install added (the GUI's **Install system tools** button, or an explicit extra sync), `make setup` detects it and syncs with the matching engine extra, so a later re-sync never strips an engine you already have (#859). With the chain absent or partially installed, nothing changes — the product's install path re-runs. With the runtime family absent or partially installed, the command stays exactly the light sync it always was: detection installs nothing new, and a partial family is never preserved — the consent-gated fixer re-runs to reinstall and re-prove the whole family. 

uv installs the project as editable and includes the `dev` dependency group by default; the `gui` extra adds PySide6 and TOML editing support. No cloud LLM account or private audio is required. 

Then run `uv run --locked tays setup` once: `make setup` only synchronises the environment, and the second step is what diagnoses the system tools and writes the desktop entries (tray autostart and app-menu entry) for this checkout, plus the panel add-on for the detected desktop (KDE applet or GNOME extension; `--no-addons` opts out). It also detects the GPU: on a machine with an NVIDIA card but no CUDA runtime, it offers the consent-gated fix — every command is printed before it runs and nothing is installed before you agree; decline and dictation keeps working on CPU. In a source checkout it also checks the docs-build toolchain (Ruby, Bundler and the development headers for `make docs`) and offers the same consent-gated install when they are missing. `tays doctor` states which device a session will use and why. 

Setup also writes the stable launcher `~/.local/bin/tays` pointing at this checkout's venv — the same path `./install.sh` writes — so bare `tays` works afterwards and the panel add-on and keybind resolve through it. Use `uv run --locked tays …` to guarantee this checkout when another install is present.

Use `uv run --locked` so commands run against this checkout rather than a separately installed `tays`. Keep `uv.lock` committed. A deliberate dependency refresh uses `uv lock --upgrade`, followed by appropriate tests, dependency audits and package checks; do not hand-edit the lockfile.

An explicit `uv sync` that does not include the engine extras removes a previously installed engine chain from the venv — uv's precise sync prunes packages outside the lock and the requested extras. If dictation later reports missing engine tools after such a sync, re-add the chain with `uv sync --locked --extra gui --extra granite` (or `--extra parakeet` / `--extra cohere`), or use the GUI's **Install system tools** button.

Setup has now written the desktop entries, so the app is installed on this machine: open it from the application menu as **tays Dictation**, or from a terminal run `uv run --locked tays download` to fetch the model your configuration selects and then `uv run --locked tays start` to begin dictating. The next page, [Run the app on Linux](setup-run.md), walks the full first run.
