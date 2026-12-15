# PyAV and bundled codecs

The v0.10.0 Debian 12 package uses PyAV 18.1.1. Debian 13, Ubuntu 24.04 and 26.04, and Fedora 45 use 19.0.2. All five binary packages contain libavcodec, libx264 and libx265 shared libraries under /opt/type-as-you-speak/pydeps/av.libs. Installing a system ffmpeg or ffmpeg-free package does not replace those files. The Fedora source RPM also contains the PyAV wheel in its build inputs.

The source installer obtains dependencies separately. The Arch recipe resolves Python dependencies through the distribution. Inspect the actual dependency builds before redistributing either installation.

# Upstream build inputs

PyAV 18.1.1 selects pyav-ffmpeg 8.1.3-1. PyAV 19.0.2 selects 9.0.2-1. These are the pinned vendor manifests and corresponding build recipes for the audited Linux wheels.

- https://github.com/PyAV-Org/PyAV/blob/d12635cad7465c12c16f6b9755800c6c6cc32ae6/scripts/ffmpeg-latest.json
- https://github.com/PyAV-Org/pyav-ffmpeg/blob/11aa2e28d0f07657da5f7256ba59e1e9214f9009/scripts/pkg.py
- https://github.com/PyAV-Org/PyAV/blob/a4ad0133b13eb84067dc6e8105eb1fc8f8b93c4f/scripts/ffmpeg-latest.json
- https://github.com/PyAV-Org/pyav-ffmpeg/blob/bac889417e26be29615cb6a3f38318151fed55cd/scripts/pkg.py

Both recipes pin x264 b35605ace3ddf7c1a5d67a2eb553f034aef41d55 and x265 4.3. We verified the four source archives against the SHA-256 values in the recipes. The two codec COPYING files match those sources. FFmpeg 8.1.3 and 9.0.2 carry identical LICENSE.md and COPYING texts. The manifest references the byte-identical GPLv2, GPLv3 and LGPLv3 copies under qt-for-python to avoid duplicating them.

# Redistribution review

Review patches/ffmpeg.patch and patches/x265.patch in each build tree alongside the original sources. The vendor FFmpeg patch moves libx264 and libx265 from the GPL list to the version 3 list in configure. The embedded libavcodec licence string alone cannot resolve the terms for the combination. See FFmpeg-LICENSE.txt and https://ffmpeg.org/legal.html.

These records identify upstream inputs. Verifying the exact distributed binaries against their build sources, supplying corresponding source and assessing licence compatibility remain open under https://github.com/iller7/type-as-you-speak/issues/10.
