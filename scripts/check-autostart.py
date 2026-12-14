"""Verify the installed login launcher without opening a tray or microphone."""

import argparse
import configparser
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

from type_as_you_speak import __version__, autostart


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default=sys.executable)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="tays-autostart-") as directory:
        previous = os.environ.get("XDG_CONFIG_HOME")
        try:
            os.environ["XDG_CONFIG_HOME"] = directory
            entry = autostart.enable(args.python)
            desktop = configparser.ConfigParser(interpolation=None)
            desktop.read(entry, encoding="utf-8")
            command = shlex.split(desktop["Desktop Entry"]["Exec"])
            if command[-2:] != ["tray", "--detach"]:
                raise ValueError("Unexpected login launch arguments")
            # Native package paths contain no field codes or string escapes. Execute the same launcher, substituting only the noninteractive version command.
            if Path(command[0]).name != "tays":
                raise ValueError("Native login entry bypasses the installed launcher")
            environment = {
                key: value
                for key, value in os.environ.items()
                if key not in {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"}
            }
            result = subprocess.run(
                [command[0], "--version"],
                cwd=directory,
                env=environment,
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )
            if result.stdout.strip() != f"type-as-you-speak {__version__}":
                raise ValueError("Installed login launcher reports the wrong version")
            autostart.disable(args.python)
            desktop.read(entry, encoding="utf-8")
            if not desktop.getboolean("Desktop Entry", "Hidden"):
                raise ValueError("Tray opt-out did not disable login launch")
        finally:
            if previous is None:
                os.environ.pop("XDG_CONFIG_HOME", None)
            else:
                os.environ["XDG_CONFIG_HOME"] = previous
    print("Installed autostart launcher and opt-out verified")


if __name__ == "__main__":
    main()
