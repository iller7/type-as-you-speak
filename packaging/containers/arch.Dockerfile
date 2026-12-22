FROM archlinux:base@sha256:375a401bb3c6376b37f40b6dfa25067db37ec78d0b7af67ae6315f43a0184a9d AS build
RUN pacman-key --init && pacman -Syu --noconfirm --needed base-devel python-build python-installer python-setuptools python-wheel uv \
    pyside6 qt6-svg python-tomlkit python-numpy python-onnxruntime-cpu python-av python-huggingface-hub python-tqdm python-yaml python-dbus-next \
    ydotool wl-clipboard xclip ffmpeg libpulse libnotify libseccomp && \
    useradd --create-home builder
ENV UV_PYTHON_DOWNLOADS=never HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_OFFLINE=1 QT_QPA_PLATFORM=offscreen
WORKDIR /home/builder
COPY pyproject.toml uv.lock ./
# Keep the system Qt, PyAV and ONNX packages. Build a disposable provider for the AUR-only dependencies.
RUN uv export --locked --no-dev --no-emit-project --prune av --prune onnxruntime --prune numpy \
      --prune huggingface-hub --prune pyyaml --prune tqdm --prune setuptools --prune dbus-next > /tmp/inference.txt && \
    uv pip install --python /usr/bin/python --target /opt/inference --require-hashes --only-binary=:all: \
      --no-deps -r /tmp/inference.txt
COPY --chown=builder:builder packaging/containers/arch-inference/PKGBUILD ./PKGBUILD
USER builder
RUN --network=none makepkg --noconfirm
USER root
RUN --network=none pacman -U --noconfirm tays-ci-inference-*.pkg.tar.zst
COPY --chown=builder:builder . ./source/
USER builder
RUN --network=none mkdir package && cd source && python -m build --sdist --no-isolation --outdir ../package && \
    cd ../package && sha256sum type_as_you_speak-*.tar.gz > SHA256SUMS && \
    python ../source/scripts/render-aur.py . > PKGBUILD && \
    makepkg --printsrcinfo > .SRCINFO && \
    version=$(sed -n 's/^[[:space:]]*pkgver = //p' .SRCINFO) && \
    grep -F "source = https://github.com/iller7/type-as-you-speak/releases/download/v$version/type_as_you_speak-$version.tar.gz" .SRCINFO && \
    grep -F "sha256sums = $(cut -d' ' -f1 SHA256SUMS)" .SRCINFO && \
    makepkg --cleanbuild --noconfirm
USER root
# The minimal image omits documentation. Install the complete app payload for pacman's integrity check.
RUN --network=none sed '/^[[:space:]]*NoExtract[[:space:]]*=/d' /etc/pacman.conf > /tmp/app-pacman.conf && \
    pacman --config /tmp/app-pacman.conf -U --noconfirm package/type-as-you-speak-[0-9]*.pkg.tar.zst && \
    pacman -Qkk type-as-you-speak && pacman -Qo /usr/bin/tays
USER builder
WORKDIR /tmp
RUN --network=none test "$(uname -m)" = x86_64 && \
    test "$(tays --version)" = "type-as-you-speak $(pacman -Q type-as-you-speak | cut -d' ' -f2 | cut -d- -f1)" && \
    tays --help && \
    python -I -c 'import type_as_you_speak.gui, faster_whisper, ctranslate2, tokenizers, numpy, onnxruntime, tomlkit; from PySide6.QtWidgets import QApplication; from type_as_you_speak import tray; app=QApplication([]); assert all(not icon.pixmap(24, 24).isNull() for icon in tray._tray_icons()); print(type_as_you_speak.__file__)' && \
    python -I /home/builder/source/scripts/check-autostart.py
