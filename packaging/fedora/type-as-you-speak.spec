# Upstream bundled RPM, not a Fedora repository submission; see packaging/README.md.
%global debug_package %{nil}
%global native_system_requires dbus-libs fontconfig libstdc++ mesa-libEGL libglvnd-opengl libglvnd-glx libxkbcommon-x11 xcb-util-cursor

Name:           type-as-you-speak
# x-release-please-start-version
Version:        0.14.0
# x-release-please-end
Release:        1%{?dist}
Summary:        AI voice dictation - privacy-first local dictation for Linux (Wayland and X11)
License:        AGPL-3.0-only
URL:            https://github.com/iller7/type-as-you-speak
Source0:        tays-%{version}.tar.gz
Source1:        wheelhouse.tar.gz
# Wheel-private DSOs and optional Qt plugins are not system RPM capabilities.
# Their OS dependencies are declared below and checked in a clean runtime image.
%global __requires_exclude_from ^/opt/%{name}/pydeps/.*$
%global __provides_exclude_from ^/opt/%{name}/pydeps/.*$
BuildRequires:  libseccomp
BuildRequires:  python3-devel
BuildRequires:  python3-pip
BuildRequires:  python3-rpm-macros
BuildRequires:  %{native_system_requires}
%if 0%{?fedora} >= 45
BuildRequires:  python3-onnxruntime >= 1.26
BuildRequires:  python3-onnxruntime < 2
Requires:       python3-onnxruntime >= 1.26
Requires:       python3-onnxruntime < 2
%endif
Requires:       python(abi) = %{python3_version}
Requires:       %{native_system_requires}
Requires:       ydotool
Requires:       wl-clipboard
Requires:       xclip
Requires:       libseccomp
Requires:       uv
Requires:       ffmpeg-free
Requires:       pulseaudio-utils
Requires:       libnotify

%description
Local, streaming speech-to-text dictation using faster-whisper. Includes the
settings window and a locked Python dependency bundle. Audio stays on-device.

%prep
%setup -q -n tays-%{version}
mkdir wheelhouse
tar -xzf %{SOURCE1} -C wheelhouse

%build
# Dependencies and the application wheel were prepared before the offline RPM build.

%install
python3 -m pip install --no-compile --no-index --no-deps --require-hashes \
  --find-links=wheelhouse --target %{buildroot}/opt/%{name}/pydeps -r wheelhouse/requirements.txt
python3 -m pip install --no-compile --no-index --no-deps \
  --target %{buildroot}/opt/%{name}/pydeps wheelhouse/tays-*.whl
rm -rf %{buildroot}/opt/%{name}/pydeps/bin
install -Dm755 /dev/null %{buildroot}/usr/bin/tays
cat > %{buildroot}/usr/bin/tays <<'PY'
#!/usr/bin/python3
import sys
sys.path.insert(0, "/opt/type-as-you-speak/pydeps")
from type_as_you_speak.cli import main
sys.exit(main())
PY
install -Dm644 data/type-as-you-speak.desktop %{buildroot}/usr/share/applications/type-as-you-speak.desktop
# The tray icon (issue #207): the standard system-wide autostart default. A
# per-user entry (settings window / `tays setup`) shadows this — Hidden=true
# disables it.
install -Dm644 data/type-as-you-speak-tray.desktop %{buildroot}/etc/xdg/autostart/type-as-you-speak-tray.desktop
install -Dm644 data/type-as-you-speak.metainfo.xml %{buildroot}/usr/share/metainfo/type-as-you-speak.metainfo.xml
install -Dm644 man/tays.1 %{buildroot}%{_mandir}/man1/tays.1
# Opt-in shell completions (issue #531): the standard system completion
# locations, hardcoded like the rest of this bundled spec - bash-completion
# reads the exact command name, zsh reads site-functions.
install -Dm644 completions/tays.bash %{buildroot}/usr/share/bash-completion/completions/tays
install -Dm644 completions/_tays %{buildroot}/usr/share/zsh/site-functions/_tays
for size in 512 256 128 64 32; do
  install -Dm644 data/icons/type-as-you-speak-$size.png %{buildroot}/usr/share/icons/hicolor/${size}x${size}/apps/type-as-you-speak.png
done
# The scoped uinput udev rule (#548): vendor rules dir, applied at install
# time by %post. Hardcoded like the rest of this bundled spec.
install -Dm644 packaging/udev/99-ydotool-uinput.rules %{buildroot}/usr/lib/udev/rules.d/99-ydotool-uinput.rules
install -Dm644 README.md %{buildroot}/usr/share/doc/%{name}/README.md
%if 0%{?fedora} >= 45
rpm -q python3-onnxruntime > %{buildroot}/usr/share/doc/%{name}/native-onnx-build.txt
%endif
install -Dm644 LICENSE %{buildroot}/usr/share/licenses/%{name}/LICENSE
install -Dm644 NOTICE %{buildroot}/usr/share/licenses/%{name}/NOTICE
cp -R packaging/third-party-notices %{buildroot}/usr/share/licenses/%{name}/third-party
install -Dm644 COMMERCIAL.md %{buildroot}/usr/share/doc/%{name}/COMMERCIAL.md

%py3_shebang_fix %{buildroot}/opt/%{name}/pydeps

%check
# Keep the build tree bytecode-free: %files packs the whole /opt tree, and any
# .pyc written here would ship stale — the runtime's source-mtime check fails
# (Fedora clamps packaged mtimes to SOURCE_DATE_EPOCH while .pyc headers keep
# the compile-time source mtime), Python regenerates them, and post-install
# file checks (rpm -V in the container smoke) fail on files that should never
# have been packaged.
export PYTHONDONTWRITEBYTECODE=1
python3 scripts/check-third-party-notices.py --installed %{buildroot}/opt/%{name}/pydeps \
  --notices %{buildroot}/usr/share/licenses/%{name}/third-party
PYTHONPATH=%{buildroot}/opt/%{name}/pydeps python3 -c 'import numpy, onnxruntime, faster_whisper; from PySide6 import QtWidgets; from type_as_you_speak.cli import main; main(["--version"])'

%files
/opt/%{name}
/usr/bin/tays
/usr/share/applications/type-as-you-speak.desktop
/etc/xdg/autostart/type-as-you-speak-tray.desktop
/usr/share/metainfo/type-as-you-speak.metainfo.xml
/usr/share/icons/hicolor/*/apps/type-as-you-speak.png
/usr/lib/udev/rules.d/99-ydotool-uinput.rules
# The glob covers both forms: the build-time compression scripts may gzip
# the page, and an exact-name entry would miss the .gz.
%{_mandir}/man1/tays.1*
/usr/share/bash-completion/completions/tays
/usr/share/zsh/site-functions/_tays
%doc /usr/share/doc/%{name}
%license /usr/share/licenses/%{name}

%post
# Apply the scoped uinput udev rule at install time (#548). Tolerant of the
# device node being absent (the module loads on demand); `tays setup`'s
# consent-gated fixer covers that case for every installation method.
if command -v udevadm >/dev/null 2>&1; then
  udevadm control --reload-rules >/dev/null 2>&1 || :
  udevadm trigger /dev/uinput >/dev/null 2>&1 || :
fi

%changelog
* Tue Nov 24 2026 Faizal Sahebdin <2151114+iller7@users.noreply.github.com> - 0.5.3-1
- Fix the Plasma applet for Plasma 6: use Kirigami.LinkButton (the PC3 compat module does not export LinkButton).
* Tue Nov 24 2026 Faizal Sahebdin <2151114+iller7@users.noreply.github.com> - 0.5.2-1
- First AGPL-3.0-only release: strict offline dictation by default, telemetry opt-outs, expanded test suite and documentation.
* Tue Nov 24 2026 Faizal Sahebdin <2151114+iller7@users.noreply.github.com> - 0.5.1-1
- Build from a locked offline wheelhouse and check native imports.
