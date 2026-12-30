# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Check the installed native Granite command. Only the manual CPU probe installs wheels.

#994: the command heads with the resolved uv path (resolved beyond PATH), and
a genuinely absent uv raises UvUnavailable instead of dead-ending. The QA
container images do not package uv (verified: the Ubuntu noble and resolute
archives), so with no real uv the shape is verified hermetically against a
planted stub, then the missing-uv contract — the real constraints probe still
needs a real uv.
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

_SHAPE_FAIL = "Expected the native CPU installer with a private target"


def _shape_ok(command: list[str], expected_uv: str, target: Path) -> bool:
    """The resolved-path command contract (#994): the head is the resolved
    uv, then pip install into the private target with the app's own python."""
    return (
        command[0] == expected_uv
        and command[1:3] == ["pip", "install"]
        and command[command.index("--target") + 1] == str(target)
        and command[command.index("--python") + 1] == sys.executable
        and command[command.index("--torch-backend") + 1] == "cpu"
        and "--system" not in command
        and "--break-system-packages" not in command
    )


def _check_stubbed(gui_download, target: Path) -> None:
    """No real uv on this machine: verify the shape hermetically against a
    planted stub, then the missing-uv contract (nothing resolvable →
    UvUnavailable — the guided step, not a dead end)."""
    with (
        tempfile.TemporaryDirectory() as stub_home,
        tempfile.TemporaryDirectory() as stub_bin,
    ):
        stub = Path(stub_bin) / "uv"
        stub.write_text("#!/bin/sh\nexit 0\n")
        stub.chmod(0o755)
        saved_path = os.environ.get("PATH", "")
        saved_home = os.environ.get("HOME", "")
        try:
            os.environ["PATH"] = f"{stub_bin}{os.pathsep}{saved_path}"
            command, _env = gui_download.install_tools_command("cpu")
            if not _shape_ok(command, str(stub), target):
                raise RuntimeError(_SHAPE_FAIL)
            os.environ["PATH"] = ""
            os.environ["HOME"] = stub_home
            try:
                gui_download.install_tools_command("cpu")
            except gui_download.UvUnavailable:
                pass
            else:
                raise RuntimeError(
                    "Expected UvUnavailable with no uv resolvable anywhere"
                )
        finally:
            os.environ["PATH"] = saved_path
            os.environ["HOME"] = saved_home
    print(
        "Verified private Granite install command for",
        sys.implementation.cache_tag,
        "(stubbed uv — none installed here)",
    )


def check(root: Path, constraints: Path | None) -> None:
    os.environ["XDG_DATA_HOME"] = str(root)
    from type_as_you_speak import granite_asr, gui_download, model_cache

    target = root / "type-as-you-speak" / "tools" / sys.implementation.cache_tag
    if sys.prefix != sys.base_prefix or granite_asr.native_tools_dir() != target:
        raise RuntimeError(_SHAPE_FAIL)

    real_uv = model_cache.resolve_uv()
    if real_uv is None:
        if constraints is not None:
            raise RuntimeError(
                "The constraints probe installs real wheels — it needs a real "
                "uv install on this machine"
            )
        _check_stubbed(gui_download, target)
        return

    command, env = gui_download.install_tools_command("cpu")
    if not _shape_ok(command, real_uv, target):
        raise RuntimeError(_SHAPE_FAIL)
    print("Verified private Granite install command for", sys.implementation.cache_tag)
    if constraints is None:
        return

    if target.exists():
        raise RuntimeError("The CPU check requires a fresh tools directory")
    subprocess.run([*command, "-c", str(constraints)], env=env, check=True)
    if granite_asr.missing_deps() or not granite_asr.cpu_torch_build():
        raise RuntimeError("The native CPU tools were not detected")
    granite_asr._packages()
    for name in ("torch", "torchaudio", "transformers"):
        if (
            not Path(sys.modules[name].__file__)
            .resolve()
            .is_relative_to(target.resolve())
        ):
            raise RuntimeError(f"{name} did not load from the private target")
    print("Loaded all three Granite dependencies from the private target")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install-with-constraints", type=Path)
    args = parser.parse_args()
    if args.install_with_constraints:
        check(Path(os.environ["XDG_DATA_HOME"]), args.install_with_constraints)
    else:
        with tempfile.TemporaryDirectory() as directory:
            check(Path(directory), None)
