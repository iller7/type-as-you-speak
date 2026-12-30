# Source-only qualification candidate. Keep the bundled release spec independent.
Name:           type-as-you-speak
Version:        @VERSION@
Release:        0.1.copr%{?dist}
Summary:        AI voice dictation - privacy-first local dictation for Linux (Wayland and X11)
License:        AGPL-3.0-only
URL:            https://github.com/iller7/type-as-you-speak
Source0:        tays-%{version}.tar.gz
BuildArch:      noarch

%if 0%{?fedora} == 44
%global qt_floor 6.11
%elif 0%{?fedora} == 45
%global qt_floor 6.12
%else
%error Unsupported Fedora qualification target
%endif
%global qt_requires (python3-pyside6 >= %{qt_floor} and python3-pyside6 < 7)
%global toml_requires (python3-tomlkit >= 0.13.2 and python3-tomlkit < 1)

BuildRequires:  python3-devel
BuildRequires:  pyproject-rpm-macros
BuildRequires:  python3-setuptools >= 80
BuildRequires:  python3-pytest
BuildRequires:  python3-numpy
BuildRequires:  %{qt_requires}
BuildRequires:  %{toml_requires}
BuildRequires:  qt6-qtsvg
BuildRequires:  libseccomp
Requires:       %{qt_requires}
Requires:       %{toml_requires}
Requires:       qt6-qtsvg
Requires:       ydotool wl-clipboard xclip libseccomp ffmpeg-free pulseaudio-utils libnotify

%description
Local, streaming speech-to-text dictation using Fedora system packages.

%prep
%autosetup -n tays-%{version}
# Fedora provides the full PySide6 bindings. Fail on changed upstream constraints
# so new requirements are reviewed before applying the distro overrides.
grep -Fq '"setuptools>=84.2.1"' pyproject.toml
grep -Fq 'gui = ["PySide6-Essentials>=6.12,<7", "tomlkit>=0.15.3,<1"]' pyproject.toml
sed -i -e 's/"setuptools>=84\.2\.1"/"setuptools>=80"/' \
       -e 's/PySide6-Essentials>=6\.12,/PySide6>=%{qt_floor},/' \
       -e 's/tomlkit>=0\.15\.3,/tomlkit>=0.13.2,/' pyproject.toml

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files -l type_as_you_speak
install -Dm644 data/%{name}.desktop %{buildroot}%{_datadir}/applications/%{name}.desktop
install -Dm644 data/%{name}-tray.desktop %{buildroot}%{_sysconfdir}/xdg/autostart/%{name}-tray.desktop
install -Dm644 data/%{name}.metainfo.xml %{buildroot}%{_datadir}/metainfo/%{name}.metainfo.xml
install -Dm644 man/tays.1 %{buildroot}%{_mandir}/man1/tays.1
# Opt-in shell completions (issue #531): the standard bash-completion and
# zsh completion directories, under the shared data tree like the entries
# above. %{_datadir} is a base macro, so this does not depend on the
# shell-completion packaging macros being defined in the buildroot.
install -Dpm 0644 completions/tays.bash %{buildroot}%{_datadir}/bash-completion/completions/tays
install -Dpm 0644 completions/_tays %{buildroot}%{_datadir}/zsh/site-functions/_tays
for size in 512 256 128 64 32; do
  install -Dm644 data/icons/%{name}-$size.png %{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/%{name}.png
done
# The scoped uinput udev rule (#548): vendor rules dir, applied at install
# time by %post. %{_prefix} is a base macro, so this does not depend on the
# udev packaging macros being defined in the buildroot.
install -Dm644 packaging/udev/99-ydotool-uinput.rules %{buildroot}%{_prefix}/lib/udev/rules.d/99-ydotool-uinput.rules

%check
export QT_QPA_PLATFORM=offscreen
export PYTHONPATH=%{buildroot}%{python3_sitelib}
%{buildroot}%{_bindir}/tays --version
# Clear pytest's checkout-first path so these tests exercise the staged wheel.
%pytest -o pythonpath= tests/gui/test_gui_save.py

%files -f %{pyproject_files}
%doc README.md
%{_bindir}/tays
%{_datadir}/applications/%{name}.desktop
%{_sysconfdir}/xdg/autostart/%{name}-tray.desktop
%{_datadir}/metainfo/%{name}.metainfo.xml
%{_mandir}/man1/tays.1*
%{_datadir}/bash-completion/completions/tays
%{_datadir}/zsh/site-functions/_tays
%{_datadir}/icons/hicolor/*/apps/%{name}.png
%{_prefix}/lib/udev/rules.d/99-ydotool-uinput.rules

%post
# Apply the scoped uinput udev rule at install time (#548). Tolerant of the
# device node being absent (the module loads on demand); `tays setup`'s
# consent-gated fixer covers that case for every installation method.
if command -v udevadm >/dev/null 2>&1; then
  udevadm control --reload-rules >/dev/null 2>&1 || :
  udevadm trigger /dev/uinput >/dev/null 2>&1 || :
fi

# Fixed-date template entry (issue #532): Fedora's reproducible-builds
# macro source_date_epoch_from_changelog takes SOURCE_DATE_EPOCH from the
# newest changelog entry. This template has no release cadence of its
# own, so the date stays fixed; the version placeholder in the entry
# keeps it in step with any version, because scripts/check-copr.sh
# substitutes the first occurrence per line from the checkout's version.
# Per-release history lives in the bundled type-as-you-speak.spec.
%changelog
* Wed Dec 23 2026 Faizal Sahebdin <2151114+iller7@users.noreply.github.com> - @VERSION@-0.1.copr
- Source-only Copr qualification build of the current checkout.
