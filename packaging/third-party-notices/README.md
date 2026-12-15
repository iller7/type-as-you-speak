# Supplemental dependency notices

The [manifest](manifest.json) records upstream notice sources, immutable commits, hashes and the dependency versions reviewed for these notices. The project retains upstream texts verbatim. The app licence and third-party permissions are separate.

| Component | Evidence |
| --- | --- |
| CTranslate2 and Qt for Python | The locked wheels omit standalone upstream licence files. The Qt texts include alternative terms. Their presence grants no commercial licence. |
| PyAV | [Codec notes](pyav/README.pyav.txt) identify the upstream build recipes, FFmpeg texts and x264 and x265 libraries inside upstream Linux PyAV wheels. We retain these notices for Python installs. Native DEB and RPM checks reject installed PyAV. |
| Silero VAD | [faster-whisper 1.2.1](https://github.com/SYSTRAN/faster-whisper/blob/65882eee9f5cdbeeb2d877f1131d48cf241b327d/faster_whisper/assets/silero_vad_v6.onnx) includes an [adaptation of Silero v6.0](https://github.com/SYSTRAN/faster-whisper/pull/1373). The manifest pins the [Silero Team’s licence](silero-vad/LICENSE.txt) from upstream and the model hash from faster-whisper. |

## Installed locations

- DEB packages use `/usr/share/doc/type-as-you-speak/third-party`.
- The binary RPM uses `/usr/share/licenses/type-as-you-speak/third-party`.
- Python installations retain this directory under `type_as_you_speak-*.dist-info/licenses/packaging/third-party-notices` even when the installer removes its temporary checkout. The app wheel carries the notices separately from dependency binaries.

## Reviewing an upgrade

1. Inspect the selected wheels for every supported Python version. Compare the bundled libraries, models and notices with the previous release. Verify any changed texts against the upstream commit and record their SHA-256 digests.
2. Update the manifest. Schema 3 allows multiple reviewed host versions for a vendored component, such as the two PyAV versions selected by Python minor. Components sharing a host must agree on the complete version set. An optional `asset` records a file relative to the installed dependency directory and its SHA-256 digest.
3. Run `make check` and `make build`. The offline checker compares the complete lockfile version set. Native builds check the selected installed version and asset bytes without importing dependencies. The wheel and source archive checks require matching notices and metadata.

[Issue #10](https://github.com/iller7/type-as-you-speak/issues/10) tracks the remaining component, corresponding-source and commercial rights review. An inventory or successful check cannot establish redistribution clearance.
