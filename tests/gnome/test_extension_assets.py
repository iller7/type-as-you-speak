"""Static gates for the GNOME Shell extension (issue #400).

The extension's JavaScript runs inside GNOME Shell; CI deliberately has
no headless Shell job, so the live session is where behaviour gets
verified. What CI can check cheaply is the static contract: metadata the
shell validates at load time, icon bytes identical to the canonical
grey/red pair, the uuid the installer enables matching the metadata, and
— when node is available — that the JavaScript parses as an ES module.
"""

import json
from pathlib import Path
import re
import shutil
import subprocess
import tomllib

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXTENSION = ROOT / "gnome-extension"


def _metadata():
    return json.loads((EXTENSION / "metadata.json").read_text(encoding="utf-8"))


def _extension_js():
    return (EXTENSION / "extension.js").read_text(encoding="utf-8")


def _docs_install_url():
    """The installation landing page the menu must open, derived from the
    docs site config (url + baseurl) so the extension and the site cannot
    drift to different pages silently."""
    config = (ROOT / "docs" / "_config.yml").read_text(encoding="utf-8")
    url = re.search(r"^url:\s*(\S+)", config, re.MULTILINE).group(1)
    baseurl = re.search(r"^baseurl:\s*(\S+)", config, re.MULTILINE).group(1)
    return f"{url.rstrip()}/{baseurl.strip('/')}/install.html"


def test_metadata_satisfies_the_shell_load_requirements():
    meta = _metadata()
    # The shell only loads an extension whose directory name equals the
    # uuid; the uuid itself is an email-like token (user@domain).
    assert re.fullmatch(r"[^@/\s]+@[^@/\s]+", meta["uuid"]), meta["uuid"]
    assert meta["name"].strip()
    assert meta["description"].strip()
    assert meta["url"].startswith("https://")
    # shell-version entries are major-version strings, gapless and
    # ascending, covering the shells the project supports (GNOME 45 on
    # Fedora 42+ through the current 51).
    versions = meta["shell-version"]
    assert versions and all(re.fullmatch(r"\d+", v) for v in versions)
    majors = [int(v) for v in versions]
    assert majors == sorted(majors)
    assert majors == list(range(majors[0], majors[-1] + 1))
    assert {"45", "51"} <= set(versions)


def test_icons_are_the_canonical_pair_byte_for_byte():
    """The panel icons must be byte-identical to the package's canonical
    grey/red status pair — the same files the Qt tray reads."""
    canonical = ROOT / "src/type_as_you_speak/icons"
    bundled = EXTENSION / "icons"
    assert sorted(path.name for path in bundled.iterdir()) == [
        "type-as-you-speak-active.svg",
        "type-as-you-speak-idle.svg",
    ]
    for name in ("type-as-you-speak-idle.svg", "type-as-you-speak-active.svg"):
        assert (bundled / name).read_bytes() == (canonical / name).read_bytes()


def test_installer_enables_the_metadata_uuid():
    """install.sh enables a hard-coded uuid; if it drifts from
    metadata.json the enable step silently targets the wrong extension."""
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    uuid = _metadata()["uuid"]
    assert f"gnome-extensions enable {uuid}" in text
    assert f"extensions/{uuid}" in text


def test_extension_version_matches_the_project():
    """Release-time sync is enforced by check-release.py's carrier; this
    gives the same drift a direct, local failure message."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert _metadata()["version"] == project["version"]


def test_install_entry_opens_the_docs_installation_page():
    """The standalone route can carry the extension without the app; the
    menu's install entry must open the site's Installation landing page so
    the user gets a real install path instead of a dead Start button."""
    js = _extension_js()
    assert _docs_install_url() in js, _docs_install_url()


def test_install_entry_uses_the_shell_sanctioned_uri_launch():
    """EGN review rejects privileged or spawned-command handoffs inside the
    shell (pkexec/xdg-open); the approved door is the default-URI launch.
    Lock the pattern so a future edit cannot regress it into a rejection."""
    js = _extension_js()
    assert "launch_default_for_uri" in js
    for forbidden in ("pkexec", "xdg-open", "spawn_command_line_sync", "spawn_sync"):
        assert forbidden not in js, forbidden


def test_not_installed_state_has_its_own_menu_wording():
    """'No such command' must not read as 'stopped' (#420): the extension
    needs a distinct not-installed label and an install entry."""
    js = _extension_js()
    assert "Not installed" in js
    assert "Install type-as-you-speak" in js


def test_cancel_item_sits_beside_stop_and_drives_the_cli():
    """Cancel (#458) is Stop's discard twin: the menu must expose it beside
    Stop with wording that tells the two apart, only while a session runs,
    and drive the same ``tays cancel`` command every other surface drives —
    the semantics live in the CLI, not in the shell extension."""
    js = _extension_js()
    assert "Cancel dictation" in js
    assert "['cancel']" in js
    assert re.search(
        r"this\._cancelItem\.visible = this\._installed && this\._running",
        js,
    ), "Cancel must show only while installed and a session runs"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_extension_javascript_parses(tmp_path):
    """GNOME Shell loads the extension as an ES module; node --check on a
    .mjs copy proves the syntax parses (the shell itself is not available
    in CI)."""
    target = tmp_path / "extension.mjs"
    shutil.copyfile(EXTENSION / "extension.js", target)
    result = subprocess.run(
        [shutil.which("node"), "--check", str(target)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
