ARG BASE_IMAGE=ubuntu:24.04@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b
FROM scratch AS previous
FROM ${BASE_IMAGE} AS build
ENV DEBIAN_FRONTEND=noninteractive PIP_DISABLE_PIP_VERSION_CHECK=1 QT_QPA_PLATFORM=offscreen
RUN apt-get update && apt-get install -y --no-install-recommends libseccomp2 python3 python3-venv ca-certificates curl cmake build-essential \
    libfontconfig1 libegl1 libopengl0 libgl1 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libdbus-1-3 \
    desktop-file-utils appstream && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /tools
ENV PATH="/tools/bin:${PATH}"
RUN pip install --no-cache-dir uv==0.13.9
ENV UV_PYTHON=/usr/bin/python3 UV_PYTHON_DOWNLOADS=never
WORKDIR /work
COPY . .
RUN uv sync --locked --python /usr/bin/python3 --extra gui
ENV PATH="/work/.venv/bin:/tools/bin:${PATH}"
RUN uv run --locked pytest && uv run --locked python -m build --no-isolation && uv run --locked twine check dist/*.whl dist/*.tar.gz
RUN desktop-file-validate data/type-as-you-speak.desktop && appstreamcli validate --no-net data/type-as-you-speak.metainfo.xml
RUN bash packaging/deb/build-deb.sh
FROM ${BASE_IMAGE} AS upgrade
ARG REQUIRE_UPGRADE=0
ENV DEBIAN_FRONTEND=noninteractive
COPY --from=previous / /previous/
COPY --from=build /work/dist/*.deb /candidate/
COPY --from=build /work/scripts/check-package-upgrade.py /check-package-upgrade.py
RUN if [ -f /previous/previous.deb ]; then \
      apt-get update && apt-get install -y --no-install-recommends python3 ca-certificates && \
      mkdir -p /home /run && touch /run/tays-upgrade-test-container && \
      python3 /check-package-upgrade.py deb /previous/previous.deb /candidate/*.deb; \
    else [ "$REQUIRE_UPGRADE" = 0 ] && echo 'Upgrade check not requested'; fi && touch /upgrade-verified
FROM ${BASE_IMAGE} AS smoke
COPY --from=upgrade /upgrade-verified /upgrade-verified
ENV DEBIAN_FRONTEND=noninteractive QT_QPA_PLATFORM=offscreen
COPY --from=build /work/dist/*.deb /packages/
COPY --from=build /work/dist/*.cdx.json /packages/
COPY --from=build /work/scripts/check-input-helper.py /tmp/check-input-helper.py
RUN apt-get update && apt-get install -y --no-install-recommends /packages/*.deb && \
    test "$(tays --version)" = "type-as-you-speak $(dpkg-query --show --showformat='${Version}' type-as-you-speak)" && \
    tays --help && \
    PY="$(sed -n '1s/^#!//p' /usr/bin/tays)" && "$PY" -c 'import sys; sys.path.insert(0,"/opt/type-as-you-speak/pydeps"); import numpy, onnxruntime, faster_whisper; from PySide6.QtWidgets import QApplication; app=QApplication([])' && \
    PATH="/opt/type-as-you-speak/bin:$PATH" PYTHONPATH=/opt/type-as-you-speak/pydeps "$PY" /tmp/check-input-helper.py
FROM scratch AS artifacts
COPY --from=smoke /packages/ /
