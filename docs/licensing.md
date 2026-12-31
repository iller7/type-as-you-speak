---
lang: en
title: Licensing
nav_order: 10
---

# Licensing and commercial options

The current public first-party source is **AGPL-3.0-only**, meaning GNU Affero General Public License version 3. The version is fixed explicitly; a commercial exception or future licence change requires a separate decision. [LICENSE](https://github.com/iller7/type-as-you-speak/blob/master/LICENSE) contains the unmodified official terms.

{% include page-outline.md %}

AGPL permits commercial activity. It requires corresponding source and the applicable notices when conveying covered software, and a source offer to users interacting remotely with a modified version over a network where section 13 applies. It permits competing compliant forks and private local modifications; it does not grant exclusivity to the maintainer. See the [GNU explanation](https://www.gnu.org/licenses/why-affero-gpl.html).

For different permissions, see [commercial licensing enquiries](https://github.com/iller7/type-as-you-speak/blob/master/COMMERCIAL.md). An alternative agreement can cover only rights the copyright holder controls. No commercial contract, contributor rights grant, paid edition or cloud service is created by publishing that page.

## What an installation contains

| Material | Where it comes from |
| --- | --- |
| Application and applet | AGPL-3.0-only unless explicitly stated. AppStream descriptive metadata is CC0-1.0. |
| Microphone and typing helpers | DEBs ship a private ydotool build with its upstream AGPL licence, source and provenance in `/usr/share/doc/type-as-you-speak/ydotool/`. |
| DEB and RPM builds | The [native build](https://github.com/iller7/type-as-you-speak/blob/master/packaging/README.md#native-audio-dependencies) uses the distribution’s FFmpeg and omits PyAV, x264 and x265 from the private dependencies. Published v0.10.0 packages still contain those libraries. |
| Python installations | Installing unmodified faster-whisper can pull in a separate PyAV wheel containing FFmpeg, x264 and x265. The application wheel carries notices only for those libraries. |
| Voice activity detection | faster-whisper includes an adapted [Silero VAD](https://github.com/snakers4/silero-vad/blob/fba061dc5559f696e62171e9a0741782b0fdc23c/LICENSE) model under the Silero Team’s MIT terms. |
| Recognition models | Whisper, Granite, Parakeet and Cohere weights download separately. The tested Whisper tiny.en and small.en revisions ([tiny.en](https://huggingface.co/Systran/faster-whisper-tiny.en/tree/0d3d19a32d3338f10357c0889762bd8d64bbdeba) and [small.en](https://huggingface.co/Systran/faster-whisper-small.en/tree/d1d751a5f8271d482d14ca55d9e2deeebbae577f)) declare MIT, [Granite Speech 470M](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc/tree/b8e0718e5b6d70b2e079add8a07c7689c95b89f1) declares Apache-2.0, [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) by NVIDIA is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) — attribution required when the weights or their output are reused; the model card documents the terms — and the [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/tree/d99838e261282b5198596c33d7a106ca66230ff0) and [Cohere Transcribe 2](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) weights by Cohere declare Apache-2.0. Check the specific revision for other models. |
| Vendor marks | The vendor logos bundled in the package identify each vendor descriptively — OpenAI, NVIDIA, IBM and Cohere for the engines, NVIDIA and AMD for the GPU device options: they say whose model an engine uses and whose GPU a device option drives. Those names and logos are trademarks of their respective owners; their presence implies no endorsement or affiliation and grants no trademark rights. |
| Curated theme colours | Each curated theme's colour values adapt from its own published palette, licence-verified per theme under the permissive bar (MIT, Apache-2.0, BSD, ISC, CC0 or CC BY; copyleft, non-commercial or share-alike conditions and the absence of a grant are excluded): Dracula from dracula/dracula-theme (MIT); Snazzy and Gruvbox Dark from their kitty-themes confs, whose headers record the grants (MIT, Connor Holyday; MIT/X11, morhetz — the conf files belong to the MIT [kitty-themes collection](https://github.com/dexpota/kitty-themes), copyright (c) 2019 Fabrizio Destro); One Dark value-for-value from the Atom syntax theme atom/one-dark-syntax's published palette (MIT); Ayu Mirage and Ayu Light from the ayu project's published palettes (dempfi/ayu, MIT); Solarized Dark and Solarized Light from the official Solarized colour table (MIT, copyright (c) 2011 Ethan Schoonover); Nord from nordtheme/nord's colour repository (MIT — its CC BY-NC-SA brand assets are a different repository and are not used); Catppuccin Mocha and Catppuccin Latte from catppuccin/palette's published flavour palettes (MIT, copyright (c) 2021 Catppuccin); Night Owl from sdras/night-owl-vscode-theme's published theme JSON (MIT); One Light re-derived value-for-value from atom/one-light-syntax's published palette (MIT); Gruvbox Light from the light palette published in morhetz/gruvbox's colors/gruvbox.vim (MIT); Tokyo Night from folke/tokyonight.nvim's published storm and night palettes (Apache-2.0). Monokai, Tomorrow and Tango Light do not ship: their upstreams carry no verifiable permissive grant; the original One Light entry was removed because its values traced to a kitty conf with no recorded grant, and the theme returns re-derived from the verified Atom source. The docs-pinned Light and Dark palettes mirror the documentation site's own CSS and are not derived from any of the above. |
| Optional tools | Granite, Parakeet and Cohere install PyTorch, torchaudio and Transformers separately — one shared tools directory serves all three engines. These packages, their dependencies and optional NVIDIA libraries retain their own terms. |
| Test recordings | The source archive includes [LibriSpeech recordings and a derived clip](https://github.com/iller7/type-as-you-speak/tree/master/tests/fixtures/audio) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The fixture guide credits the authors and documents changes. |
| Demo media | The README demo GIF and the AppStream screenshots in `docs/assets/` are captures of the product UI. The GIF's waveform is a synthetic level envelope and its transcript a generic sample sentence; no audio, speech or text from any user appears in any demo. The captures show the window's own content only — desktop chrome (title bar, window buttons) is drawn by the desktop environment and differs between them, so it is deliberately not depicted; a composited title bar once misreported the shipped look and was removed. |

## Before redistributing

Start with the [package notices and source references](https://github.com/iller7/type-as-you-speak/tree/master/packaging/third-party-notices) and the [release inventory](distribution.md). Check the actual files you intend to distribute, including libraries inside wheels. A Python dependency list alone misses these files.

Review the [FFmpeg build and source requirements](https://ffmpeg.org/legal.html), [Qt obligations](https://www.qt.io/development/open-source-lgpl-obligations), notices and corresponding source for the exact binaries. [Issue #10](https://github.com/iller7/type-as-you-speak/issues/10) tracks outstanding work.

## Contributions and commercial rights

The project accepts contributions under the public licence: contributions are licensed to the public under AGPL-3.0-only (inbound = outbound), the project requires no contributor licence agreement, and a contribution's copyright stays with its contributor. The project claims no relicense rights over contributions. Before including outside code under different terms, obtain the necessary written permissions from the rights holders or exclude that code. A commit signature or contributor credit alone does not establish those permissions. [Issue #10](https://github.com/iller7/type-as-you-speak/issues/10) tracks the outstanding component/model/contributor-rights audit.
