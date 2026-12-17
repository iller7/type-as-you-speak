ARG BASE_IMAGE=ubuntu:24.04@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b
FROM scratch AS previous
FROM ${BASE_IMAGE} AS apt-base
ARG BASE_IMAGE
ARG TARGETARCH
# Use the Ubuntu mirror preferred by GitHub's Azure-hosted runners.
# Preserve suites, archive keyrings and signature checks; leave Debian/ports alone.
RUN if [ -f /etc/apt/sources.list.d/ubuntu.sources ]; then \
      sed -i -e 's|http://archive\.ubuntu\.com/ubuntu|http://azure.archive.ubuntu.com/ubuntu|g' \
        -e 's|http://security\.ubuntu\.com/ubuntu|http://azure.archive.ubuntu.com/ubuntu|g' \
        /etc/apt/sources.list.d/ubuntu.sources; \
    fi
# Cache mounts share APT downloads within a builder; they are not exported.
RUN rm -f /etc/apt/apt.conf.d/docker-clean && \
    printf '%s\n' 'Binary::apt::APT::Keep-Downloaded-Packages "true";' \
      'APT::Update::Error-Mode "any";' > /etc/apt/apt.conf.d/99tays-cache
FROM apt-base AS toolchain
ENV DEBIAN_FRONTEND=noninteractive PIP_DISABLE_PIP_VERSION_CHECK=1 QT_QPA_PLATFORM=offscreen
RUN --mount=type=cache,id=tays-apt-${BASE_IMAGE}-${TARGETARCH}-archives,target=/var/cache/apt/archives,sharing=locked \
    --mount=type=cache,id=tays-apt-${BASE_IMAGE}-${TARGETARCH}-lists,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends libseccomp2 python3 python3-venv ca-certificates curl cmake build-essential \
    libfontconfig1 libegl1 libopengl0 libgl1 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libdbus-1-3 \
    desktop-file-utils appstream
RUN python3 -m venv /tools
ENV PATH="/tools/bin:${PATH}"
RUN pip install --no-cache-dir uv==0.13.15
ENV UV_PYTHON=/usr/bin/python3 UV_PYTHON_DOWNLOADS=never
FROM toolchain AS build
WORKDIR /work
COPY . .
RUN uv sync --locked --python /usr/bin/python3 --extra gui
ENV PATH="/work/.venv/bin:/tools/bin:${PATH}"
# The full test suite is gated by the checks matrix (Python 3.11-3.14); this
# stage qualifies the package itself, and the smoke stage runs the installed
# result.
RUN uv run --locked python -m build --no-isolation && uv run --locked twine check dist/*.whl dist/*.tar.gz
RUN desktop-file-validate data/type-as-you-speak.desktop && appstreamcli validate --no-net data/type-as-you-speak.metainfo.xml
RUN bash packaging/deb/build-deb.sh
FROM apt-base AS upgrade
ARG REQUIRE_UPGRADE=0
ENV DEBIAN_FRONTEND=noninteractive
COPY --from=previous / /previous/
COPY --from=build /work/dist/*.deb /candidate/
COPY --from=build /work/scripts/check-package-upgrade.py /check-package-upgrade.py
RUN --mount=type=cache,id=tays-apt-${BASE_IMAGE}-${TARGETARCH}-archives,target=/var/cache/apt/archives,sharing=locked \
    --mount=type=cache,id=tays-apt-${BASE_IMAGE}-${TARGETARCH}-lists,target=/var/lib/apt/lists,sharing=locked \
    if [ -f /previous/previous.deb ]; then \
      apt-get update && apt-get install -y --no-install-recommends python3 ca-certificates && \
      mkdir -p /home /run && touch /run/tays-upgrade-test-container && \
      python3 /check-package-upgrade.py deb /previous/previous.deb /candidate/*.deb; \
    else [ "$REQUIRE_UPGRADE" = 0 ] && echo 'Upgrade check not requested'; fi && touch /upgrade-verified
FROM apt-base AS smoke
COPY --from=upgrade /upgrade-verified /upgrade-verified
ENV DEBIAN_FRONTEND=noninteractive QT_QPA_PLATFORM=offscreen
COPY --from=build /work/dist/*.deb /packages/
COPY --from=build /work/dist/*.cdx.json /packages/
COPY --from=build /work/scripts/check-input-helper.py /tmp/check-input-helper.py
COPY --from=build /work/scripts/check-autostart.py /tmp/check-autostart.py
COPY --from=build /work/scripts/check-native-audio.py /tmp/check-native-audio.py
COPY --from=build /work/scripts/check-granite-tools.py /tmp/check-granite-tools.py
COPY --from=build /work/scripts/check-third-party-notices.py /tmp/check-third-party-notices.py
# Minimal images strip documentation; retain this package's tree for installed-notice verification.
# File-level checks come first — the autostart entry is present, the installed
# files match their checksums — and only then the package runs: executing tays
# can legitimately touch runtime state (Python writes bytecode caches), so
# integrity is asserted on what the package manager installed, before anything
# runs it.
RUN --mount=type=cache,id=tays-apt-${BASE_IMAGE}-${TARGETARCH}-archives,target=/var/cache/apt/archives,sharing=locked \
    --mount=type=cache,id=tays-apt-${BASE_IMAGE}-${TARGETARCH}-lists,target=/var/lib/apt/lists,sharing=locked \
    printf '%s\n' 'path-include /usr/share/doc/type-as-you-speak' \
      'path-include /usr/share/doc/type-as-you-speak/*' > /etc/dpkg/dpkg.cfg.d/zz-type-as-you-speak-docs && \
    apt-get update && apt-get install -y --no-install-recommends /packages/*.deb && \
    test -f /etc/xdg/autostart/type-as-you-speak-tray.desktop && \
    dpkg -V type-as-you-speak && \
    test "$(tays --version)" = "type-as-you-speak $(dpkg-query --show --showformat='${Version}' type-as-you-speak)" && \
    tays --help && \
    PY="$(sed -n '1s/^#!//p' /usr/bin/tays)" && "$PY" -c 'import sys; sys.path.insert(0,"/opt/type-as-you-speak/pydeps"); import numpy, onnxruntime, faster_whisper; from PySide6.QtWidgets import QApplication; app=QApplication([])' && \
    PATH="/opt/type-as-you-speak/bin:$PATH" PYTHONPATH=/opt/type-as-you-speak/pydeps "$PY" /tmp/check-input-helper.py && \
    PYTHONPATH=/opt/type-as-you-speak/pydeps "$PY" /tmp/check-autostart.py && \
    PYTHONPATH=/opt/type-as-you-speak/pydeps "$PY" /tmp/check-native-audio.py && \
    PYTHONPATH=/opt/type-as-you-speak/pydeps "$PY" /tmp/check-granite-tools.py && \
    "$PY" /tmp/check-third-party-notices.py --installed /opt/type-as-you-speak/pydeps \
      --notices /usr/share/doc/type-as-you-speak/third-party
# Ubuntu uses the same installed-package check on x86-64 and native ARM64.
# Keep the test tools and model out of the clean install and exported packages.
FROM smoke AS recognition
WORKDIR /check
COPY scripts/prepare-test-model.py scripts/recognition.py scripts/check-inference-network.py scripts/
COPY tests/fixtures/audio/ tests/fixtures/audio/
COPY tests/conftest.py tests/
COPY tests/recognition/test_recognition.py tests/recognition/
COPY pyproject.toml .
ENV PYTHONPATH=/opt/type-as-you-speak/pydeps
RUN --mount=type=cache,id=tays-apt-${BASE_IMAGE}-${TARGETARCH}-archives,target=/var/cache/apt/archives,sharing=locked \
    --mount=type=cache,id=tays-apt-${BASE_IMAGE}-${TARGETARCH}-lists,target=/var/lib/apt/lists,sharing=locked \
    set -eu; . /etc/os-release; \
    if [ "$ID" = debian ]; then exit 0; fi; \
    test "$ID" = ubuntu; \
    test "$(dpkg-query -W -f='${Architecture}' type-as-you-speak)" = "$TARGETARCH"; \
    getconf GNU_LIBC_VERSION; \
    ln -s "$(sed -n '1s/^#!//p' /usr/bin/tays)" /check/python; ./python --version; \
    apt-get update; apt-get install -y --no-install-recommends ca-certificates python3-pytest strace; \
    ./python scripts/prepare-test-model.py --output /tmp/recognition-model
RUN --network=none set -eu; . /etc/os-release; \
    if [ "$ID" = debian ]; then exit 0; fi; \
    ./python scripts/check-inference-network.py --model /tmp/recognition-model --installed-path "$PYTHONPATH"; \
    touch /recognition-verified

FROM recognition AS arm64-check
RUN test "$(uname -m)" = aarch64 && test "$TARGETARCH" = arm64 && test -f /recognition-verified

FROM scratch AS artifacts
COPY --from=recognition /packages/ /
