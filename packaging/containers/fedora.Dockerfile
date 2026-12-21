ARG BASE_IMAGE=fedora:45@sha256:a7d72ba2745b100a3351087472e5ee7b2450af7cf331e7673007e3817612839c
FROM scratch AS previous
FROM ${BASE_IMAGE} AS toolchain
ARG EXPECTED_FEDORA
RUN test -z "$EXPECTED_FEDORA" || test "$(rpm -E %fedora)" = "$EXPECTED_FEDORA"
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 QT_QPA_PLATFORM=offscreen HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_XET=1
COPY packaging/fedora/type-as-you-speak.spec /tmp/type-as-you-speak.spec
# All dnf transactions share one signed-metadata download: an intermediate
# 'dnf clean all' wiped the metadata between installs and forced each later
# install to re-fetch it (#396). Clean once, before this layer is committed.
RUN dnf install -y python3-devel python3-pip rpm-build findutils gcc \
    desktop-file-utils appstream && \
    if python3 -c 'import sys; sys.exit(sys.version_info < (3, 15))'; then \
      dnf install -y python3-onnxruntime && printf 'export TAYS_NATIVE_ONNX=1\n' > /build-profile.env; \
    else printf 'export TAYS_NATIVE_ONNX=0\n' > /build-profile.env; fi && \
    python3 -c 'import subprocess; deps=subprocess.check_output(["rpmspec", "--query", "--buildrequires", "/tmp/type-as-you-speak.spec"], text=True).splitlines(); subprocess.run(["dnf", "install", "-y", *deps], check=True)' && \
    rm /tmp/type-as-you-speak.spec && dnf clean all
RUN python3 -m venv /tools
ENV PATH="/tools/bin:${PATH}"
RUN pip install --no-cache-dir uv==0.13.15
ENV UV_PYTHON=/usr/bin/python3 UV_PYTHON_DOWNLOADS=never
FROM toolchain AS build
WORKDIR /work
COPY . .
RUN . /build-profile.env && if [ "$TAYS_NATIVE_ONNX" = 1 ]; then \
      uv venv --system-site-packages --python /usr/bin/python3 .venv && \
      uv sync --locked --python /usr/bin/python3 --extra gui --no-install-package onnxruntime; \
    else uv sync --locked --python /usr/bin/python3 --extra gui; fi
ENV PATH="/work/.venv/bin:/tools/bin:${PATH}" UV_NO_SYNC=1
# The full test suite is gated by the checks matrix (Python 3.11-3.14); this
# stage qualifies the package itself.
RUN python -m pip check && uv run --locked python -m build --no-isolation && \
    . /build-profile.env && bash scripts/prepare-wheelhouse.sh
RUN mkdir -p /root/rpmbuild/SOURCES && cp dist/*.tar.gz /root/rpmbuild/SOURCES/ && \
    tar -czf /root/rpmbuild/SOURCES/wheelhouse.tar.gz -C dist/wheelhouse .
RUN rpmbuild -ba --define '_binary_payload w3.zstdio' packaging/fedora/type-as-you-speak.spec && \
    rpm -qp --qf '%{NAME} %{ARCH}: %{PAYLOADCOMPRESSOR} flags=%{PAYLOADFLAGS}\n' /root/rpmbuild/RPMS/*/*.rpm && \
    ls -l /root/rpmbuild/RPMS/*/*.rpm
FROM ${BASE_IMAGE} AS upgrade
ARG REQUIRE_UPGRADE=0
COPY --from=previous / /previous/
COPY --from=build /root/rpmbuild/RPMS/ /candidate/
COPY --from=build /work/scripts/check-package-upgrade.py /check-package-upgrade.py
RUN if [ -f /previous/previous.rpm ]; then \
      dnf install -y python3 && mkdir -p /home /run && touch /run/tays-upgrade-test-container && \
      python3 /check-package-upgrade.py rpm /previous/previous.rpm /candidate/*/*.rpm; \
    else [ "$REQUIRE_UPGRADE" = 0 ] && echo 'Upgrade check not requested'; fi && touch /upgrade-verified
FROM ${BASE_IMAGE} AS smoke
ENV QT_QPA_PLATFORM=offscreen
COPY --from=build /root/rpmbuild/RPMS/ /packages/
COPY --from=build /work/scripts/check-input-helper.py /tmp/check-input-helper.py
COPY --from=build /work/scripts/check-autostart.py /tmp/check-autostart.py
COPY --from=build /work/scripts/check-native-audio.py /tmp/check-native-audio.py
COPY --from=build /work/scripts/check-granite-tools.py /tmp/check-granite-tools.py
COPY --from=build /work/scripts/check-third-party-notices.py /tmp/check-third-party-notices.py
# File-level checks come first — the autostart entry is present, the installed
# files match their checksums — and only then the package runs: executing tays
# can legitimately touch runtime state (Python writes bytecode caches), so
# integrity is asserted on what the package manager installed, before anything
# runs it.
RUN dnf install -y /packages/*/*.rpm && \
    test -f /etc/xdg/autostart/type-as-you-speak-tray.desktop && \
    rpm -V type-as-you-speak && \
    test "$(tays --version)" = "type-as-you-speak $(rpm --query --queryformat '%{VERSION}' type-as-you-speak)" && \
    tays --help && \
    /usr/bin/python3 -c 'import sys; from pathlib import Path; sys.path.insert(0,"/opt/type-as-you-speak/pydeps"); import numpy, onnxruntime, faster_whisper; from PySide6.QtWidgets import QApplication; app=QApplication([]); Path("/native-onnx-version").write_text(onnxruntime.__version__)' && \
    PYTHONPATH=/opt/type-as-you-speak/pydeps /usr/bin/python3 /tmp/check-input-helper.py && \
    PYTHONPATH=/opt/type-as-you-speak/pydeps /usr/bin/python3 /tmp/check-autostart.py && \
    PYTHONPATH=/opt/type-as-you-speak/pydeps /usr/bin/python3 /tmp/check-native-audio.py && \
    PYTHONPATH=/opt/type-as-you-speak/pydeps /usr/bin/python3 /tmp/check-granite-tools.py && \
    /usr/bin/python3 /tmp/check-third-party-notices.py --installed /opt/type-as-you-speak/pydeps \
      --notices /usr/share/licenses/type-as-you-speak/third-party
# Exercise the installed RPM without the checkout or build environment. Keep
# the test tools, model and tracer out of the package and the clean install.
FROM smoke AS recognition
WORKDIR /check
RUN dnf install -y --setopt=install_weak_deps=False python3-pytest strace
COPY scripts/prepare-test-model.py scripts/recognition.py scripts/check-inference-network.py scripts/
COPY tests/fixtures/audio/ tests/fixtures/audio/
COPY tests/conftest.py tests/
COPY tests/recognition/test_recognition.py tests/recognition/
COPY pyproject.toml .
ENV PYTHONPATH=/opt/type-as-you-speak/pydeps
RUN python3 --version && python3 scripts/prepare-test-model.py --output /tmp/recognition-model
RUN --network=none python3 scripts/check-inference-network.py --model /tmp/recognition-model \
      --installed-path /opt/type-as-you-speak/pydeps && touch /recognition-verified

FROM build AS verify
COPY --from=smoke /opt/type-as-you-speak/pydeps /installed-pydeps
COPY --from=smoke /native-onnx-version /native-onnx-version
RUN PYTHONPATH=/installed-pydeps python -c 'from pathlib import Path; import onnxruntime; assert onnxruntime.__version__ == Path("/native-onnx-version").read_text()'
RUN mkdir /out && SBOM="/out/fedora$(rpm -E %fedora)-dependencies.cdx.json" && \
    . /build-profile.env && if [ "$TAYS_NATIVE_ONNX" = 1 ]; then \
      python scripts/audit.py /installed-pydeps --system-package onnxruntime --format cyclonedx-json --output "$SBOM"; \
    else python scripts/audit.py /installed-pydeps --format cyclonedx-json --output "$SBOM"; fi
# Collect RPMs only after the independent audit, recognition and upgrade checks.
COPY --from=recognition /recognition-verified /recognition-verified
COPY --from=upgrade /upgrade-verified /upgrade-verified
RUN cp /root/rpmbuild/RPMS/*/*.rpm /root/rpmbuild/SRPMS/*.rpm /out/
FROM scratch AS artifacts
COPY --from=verify /out/ /
