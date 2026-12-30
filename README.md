# type-as-you-speak

[![CI](https://github.com/iller7/type-as-you-speak/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/iller7/type-as-you-speak/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/iller7/type-as-you-speak)](https://github.com/iller7/type-as-you-speak/releases/latest) [![License](https://img.shields.io/github/license/iller7/type-as-you-speak)](LICENSE) [![Downloads](https://img.shields.io/github/downloads/iller7/type-as-you-speak/total)](https://github.com/iller7/type-as-you-speak/releases) [![Python](https://img.shields.io/badge/Python-3.11%E2%80%933.15-blue)](docs/testing.md) ![Platform](https://img.shields.io/badge/platform-Linux-blue)

**tays Dictation — AI voice dictation - privacy-first local dictation.** Press a shortcut key, speak naturally in the app you are using, and your words are typed where your cursor is. Recognition runs on your machine, with strict offline mode enabled by default.

Linux packages and Python distributions are available in [the latest release](https://github.com/iller7/type-as-you-speak/releases/latest). Desktop/GPU acceptance remains in progress; the current source checkout includes later, unreleased changes.

Linux desktop integration is available today. Dictation needs input permissions, and compatibility varies by application.

![Settings window showing model, language, device and strict offline controls](docs/assets/settings-window.png)

Press the key, speak, and the words appear — a short demo of the monitor window:

![Dictation demo: toggle dictation, speak, and watch the transcript appear in the monitor window](docs/assets/dictation-demo.gif)

The demo is recorded with the public CC-BY-4.0 fixture audio from the test suite — no microphone and no private speech; see the [licensing guide](docs/licensing.md).

Audio stays on your machine. The first model download needs network access; recognition then runs locally. No cloud LLM provider or account is required.

## Get started

Download a matching distro package from [Releases](https://github.com/iller7/type-as-you-speak/releases), or run the one-step installer on Linux:

```sh
curl -fsSL https://github.com/iller7/type-as-you-speak/releases/latest/download/install.sh | bash
```

Prefer a checkout? Clone the repository and run the installer from it:

```sh
git clone https://github.com/iller7/type-as-you-speak.git
cd type-as-you-speak
./install.sh
tays setup
tays keybind
```

Bind `tays toggle` to a spare key. Press it to start dictation and press it again to stop. The source installer uses a user-owned Python environment and reports missing OS prerequisites. See the [installation guide](docs/install.md) for package versions, optional GUI setup, requirements and updates.

## Documentation and support

[Documentation website](https://iller7.github.io/type-as-you-speak/) · [Installation](docs/install.md) · [Usage](docs/usage.md) · [Troubleshooting](docs/troubleshooting.md)

Linux is the current target. Fedora 45 has a native-RPM Python 3.15 profile; ordinary PyPI-only installs use Python 3.11–3.14. Native-package CI and real-desktop verification have different scopes; see the [distribution guide](packaging/README.md). Flatpak is experimental.

[GitHub Issues](https://github.com/iller7/type-as-you-speak/issues) owns tasks and status. [GitHub Releases](https://github.com/iller7/type-as-you-speak/releases) contains downloads and the automatic changelog.

## Contributing

Use Python 3.14 for development, install the pinned tools, then run `make setup`, `make check` and `make build`. Read [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md) before making changes. Keep the backlog current and deliver completed work through a PR.

## Support

tays is free, open source and runs entirely on your machine. If it saves you time at the keyboard, you can support the work on [GitHub Sponsors](https://github.com/sponsors/iller7) or buy the maintainer a coffee on [Ko-fi](https://ko-fi.com/dictation).

## Licence

The public first-party source uses [AGPL-3.0-only](LICENSE), with [separate commercial licensing enquiries](COMMERCIAL.md) for code the maintainer controls. Dependencies, model weights and bundled tools retain their own terms; see the [licensing guide](docs/licensing.md).
