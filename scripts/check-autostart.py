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
        system_owned = False
        try:
            os.environ["XDG_CONFIG_HOME"] = directory
            entry = autostart.enable(args.python)
            system_owned = entry is None
            if system_owned:
                # #585: a distro package's system entry owns login — verify
                # that entry instead of the per-user copy setup skips.
                entry = autostart.system_tray_entry()
                if entry is None:
                    raise ValueError("enable() skipped but no system entry exists")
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
            if result.stdout.strip() != f"tays Dictation {__version__}":
                raise ValueError("Installed login launcher reports the wrong version")
            autostart.disable(args.python)
            # The opt-out is the user-side entry even when the system entry
            # owns login: Hidden=true there shadows the system entry.
            desktop.read(autostart.entry_path(), encoding="utf-8")
            if not desktop.getboolean("Desktop Entry", "Hidden"):
                raise ValueError("Tray opt-out did not disable login launch")
        finally:
            if previous is None:
                os.environ.pop("XDG_CONFIG_HOME", None)
            else:
                os.environ["XDG_CONFIG_HOME"] = previous
    print(
        "System autostart entry and opt-out verified"
        if system_owned
        else "Installed autostart launcher and opt-out verified"
    )


if __name__ == "__main__":
    main()
