# SPDX-FileCopyrightText: 2026 Faizal Sahebdin
# SPDX-License-Identifier: AGPL-3.0-only
"""Check the installed native Granite command. Only the manual CPU probe installs wheels."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def check(root: Path, constraints: Path | None) -> None:
    os.environ["XDG_DATA_HOME"] = str(root)
    from type_as_you_speak import granite_asr, gui_download

    target = root / "type-as-you-speak" / "granite" / sys.implementation.cache_tag
    command, env = gui_download.install_tools_command("cpu")
    if (
        sys.prefix != sys.base_prefix
        or granite_asr.native_tools_dir() != target
        or command[:3] != ["uv", "pip", "install"]
        or command[command.index("--target") + 1] != str(target)
        or command[command.index("--python") + 1] != sys.executable
        or command[command.index("--torch-backend") + 1] != "cpu"
        or "--system" in command
        or "--break-system-packages" in command
    ):
        raise RuntimeError("Expected the native CPU installer with a private target")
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
