# PyAV native codecs (x264, x265)

The `av` (PyAV) wheel bundles a prebuilt FFmpeg. That FFmpeg build statically
links the x264 and x265 video codecs, and the `av` wheel does not ship their
upstream licence files. This directory preserves the verbatim upstream
`COPYING` file of each of those two codecs.

## Why this matters only for the source-install path

- The `install.sh` / `uv` venv distribution ships the `av` wheel, so these
  bundled codecs are part of what a source install conveys, and their licence
  and copyright notices must travel with that binary.
- The Debian/Ubuntu, Fedora and Arch packages instead depend on the
  distribution's own `ffmpeg` and carry the distribution's notices. They do
  not ship this PyAV bundle, so they are unaffected by this directory.

## Present in the bundle, but not exercised by the app

type-as-you-speak is a speech-to-text dictation app. It captures microphone
audio and decodes speech; it does not encode H.264/H.265 video. The x264 and
x265 encoders are therefore present inside the bundled FFmpeg binary but are
not called by the application. These notices still apply to conveying the
bundled binaries, which is why the codecs' copyright notices and licence terms
are preserved here regardless of whether the app exercises them.

## Licence

Both codecs are licensed under the GNU GPL version 2 (GPL-2.0). Each `COPYING`
file below is the canonical GPL-2.0 text as published by that project. The
x265 file additionally states that a commercial proprietary licence is
available from the x265 project. The app's first-party source is
AGPL-3.0-only, which is compatible with and dominates GPL-2.0, so the GPL
terms are satisfied by the app's own licence and corresponding-source
obligations; these files preserve the codecs' own copyright notices.

## Provenance

Each file's exact upstream repository, immutable commit and SHA256 are
recorded in `../manifest.json` and verified offline by
`scripts/check-third-party-notices.py`. The files are unmodified upstream text;
upstream formatting is preserved verbatim.

This is supplemental notice preservation, not a complete native-component
inventory or redistribution clearance. The broader review remains tracked in
issue [#10](https://github.com/iller7/type-as-you-speak/issues/10).
