ARG FEDORA=45
FROM fedora:44@sha256:15da97ed9aa94dd3d92c3925eb89520f6c80e07ea7ee24cba848d1f8b6912b3e AS fedora44
FROM fedora:45@sha256:a7d72ba2745b100a3351087472e5ee7b2450af7cf331e7673007e3817612839c AS fedora45

FROM fedora44 AS source
RUN dnf install -y rpm-build python3-rpm-macros
COPY *.tar.gz *.spec /inputs/
RUN --network=none rpmbuild -bs --define '_sourcedir /inputs' --define '_srcrpmdir /out' /inputs/*.spec && \
    rpm -qpl /out/*.src.rpm > /files && test "$(wc -l < /files)" = 2 && \
    grep -Fxq type-as-you-speak.spec /files && \
    grep -Fxq "$(basename /inputs/*.tar.gz)" /files && sha256sum /out/*.src.rpm

FROM scratch AS srpm
COPY --from=source /out/ /

FROM fedora${FEDORA} AS verify
ARG FEDORA
COPY *.src.rpm /inputs/
RUN test "$(rpm -E '%fedora')" = "$FEDORA" && test "$(uname -m)" = x86_64 && \
    dnf install -y rpm-build dnf5-plugins && dnf builddep -y /inputs/*.src.rpm && \
    rpm -q python3 python3-pyside6 python3-tomlkit python3-setuptools && \
    for capability in 'python3dist(faster-whisper) >= 1.2.1' 'python3dist(ctranslate2)' 'python3dist(av)' \
        'python3dist(tokenizers)' 'python3dist(huggingface-hub)' 'python3dist(numpy) >= 2.3' 'python3dist(onnxruntime) >= 1.26'; do \
      providers=$(dnf -q repoquery --whatprovides "$capability") || exit 1; \
      echo "Fedora $FEDORA inventory $capability: ${providers:-MISSING}"; \
    done
RUN --network=none set -eu; \
    sha256sum /inputs/*.src.rpm; \
    rpmbuild --rebuild --define '_rpmdir /out' /inputs/*.src.rpm; \
    set -- /out/noarch/*.rpm; test "$#" = 1; \
    test "$(rpm -qp --qf '%{RELEASE}.%{ARCH}' "$1")" = "0.1.copr.fc$FEDORA.noarch"; \
    rpm -qpR "$1" > /requires; cat /requires; \
    for dep in faster-whisper numpy onnxruntime; do grep -Eq "python3([.][0-9]+)?dist\($dep\)" /requires; done; \
    case "$FEDORA" in 44) qt=6.11 ;; 45) qt=6.12 ;; *) exit 1 ;; esac; \
    grep -Fq "python3-pyside6 >= $qt" /requires; grep -Fq 'python3-tomlkit >= 0.13.2' /requires; \
    rpm -qpl "$1" > /files; grep -Fxq /usr/bin/tays /files; \
    if grep -E '^/opt/|\.(whl|onnx|so)(\.|$)' /files; then exit 1; fi; \
    echo "Source rebuild only. Installation and inference require the missing providers."
