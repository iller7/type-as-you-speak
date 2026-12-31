---
lang: en
title: "Alternative: pipx or pip"
parent: Install from source
nav_order: 4
---

# Alternative: pipx or pip

```bash
pipx install "tays[gui] @ git+https://github.com/iller7/type-as-you-speak.git"
# or, into your own venv:
python3 -m venv .venv
. .venv/bin/activate
python -m pip install "tays[gui] @ git+https://github.com/iller7/type-as-you-speak.git"
```

These examples include the settings UI extra. The venv route requires activating that environment in each new terminal to use `tays`. You still need the OS prerequisites above (especially **ydotool + its daemon**) — `pip` can't set those up, but `tays setup` offers the consent-gated input fix afterwards; source setup/upgrade verification remains in [#18](https://github.com/iller7/type-as-you-speak/issues/18).
