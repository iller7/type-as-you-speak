"""The native Granite command check (#994): the resolved-path shape
contract and the hermetic stubbed-uv verification the QA containers use
(their archives do not package uv).

The script is imported from its file — it is CI glue, not an installed
module. The stub tests drive the real resolver through PATH/HOME, so they
hold on any machine regardless of the uv it happens to have installed.
"""

import importlib.util
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from type_as_you_speak import model_cache

ROOT = Path(__file__).resolve().parents[2]


def _load_script():
    spec = importlib.util.spec_from_file_location(
        "check_granite_tools", ROOT / "scripts" / "check-granite-tools.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def script():
    return _load_script()


def _fake_gui(target: Path):
    """A gui_download stand-in with the real resolver: the check's job is
    the env dance and the expectations, not resolve_uv itself (unit-tested
    in tests/gui/test_model_download.py)."""

    class UvUnavailable(RuntimeError):
        pass

    def install_tools_command(device="auto", *, force_torch=False):
        found = model_cache.resolve_uv()
        if found is None:
            raise UvUnavailable
        return (
            [
                found,
                "pip",
                "install",
                "--target",
                str(target),
                "--python",
                sys.executable,
                "--torch-backend",
                "cpu",
                "granite[speech]",
            ],
            {},
        )

    return SimpleNamespace(
        install_tools_command=install_tools_command, UvUnavailable=UvUnavailable
    )


def test_shape_ok_pins_the_resolved_path_contract(script):
    target = Path("/tmp/tools-target")
    good = [
        "/home/user/.local/bin/uv",
        "pip",
        "install",
        "--target",
        str(target),
        "--python",
        sys.executable,
        "--torch-backend",
        "cpu",
        "granite[speech]",
    ]
    assert script._shape_ok(good, "/home/user/.local/bin/uv", target)
    # A bare "uv" head is the pre-#994 contract — no longer accepted.
    assert not script._shape_ok(["uv", *good[1:]], "/home/user/.local/bin/uv", target)
    assert not script._shape_ok(
        [*good[:-1], "--break-system-packages"], "/home/user/.local/bin/uv", target
    )


def test_stubbed_check_verifies_the_shape_and_the_missing_uv_contract(
    script, monkeypatch, tmp_path
):
    """No uv on PATH and an empty HOME: the planted stub satisfies the
    shape, then the contract requires UvUnavailable once nothing resolves."""
    target = tmp_path / "target"
    stub_bin = tmp_path / "stub-bin"
    stub_bin.mkdir()
    stub = stub_bin / "uv"
    stub.write_text("#!/bin/sh\nexit 0\n")
    stub.chmod(0o755)
    empty_home = tmp_path / "empty-home"
    empty_home.mkdir()
    # The stub must win over any real uv the machine happens to have.
    monkeypatch.setenv("PATH", f"{stub_bin}{os.pathsep}" + os.environ.get("PATH", ""))
    monkeypatch.setenv("HOME", str(empty_home))
    script._check_stubbed(_fake_gui(target), target)
    # Env restored for whatever runs next.
    assert os.environ["HOME"] == str(empty_home)


def test_stubbed_check_refuses_a_wrong_command_head(script, monkeypatch, tmp_path):
    target = tmp_path / "target"
    stub_bin = tmp_path / "stub-bin"
    stub_bin.mkdir()
    stub = stub_bin / "uv"
    stub.write_text("#!/bin/sh\nexit 0\n")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stub_bin}{os.pathsep}" + os.environ.get("PATH", ""))
    monkeypatch.setenv("HOME", str(tmp_path / "empty-home"))
    (tmp_path / "empty-home").mkdir()

    fake = _fake_gui(target)
    real_install = fake.install_tools_command

    def wrong_head(device="auto", *, force_torch=False):
        command, env = real_install(device, force_torch=force_torch)
        return ["uv", *command[1:]], env

    fake.install_tools_command = wrong_head
    with pytest.raises(RuntimeError):
        script._check_stubbed(fake, target)
