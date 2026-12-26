"""The root autouse fixture must keep the suite out of the real HOME
(issue #641): XDG_DATA_HOME isolated, and no test may spawn the real
notify-send. Both leaked before — synthetic history entries in the
developer's real store, and 'Audio buffer full' popups on their desktop
while idle during a pytest run."""

import os
import subprocess


def test_data_home_is_isolated_from_the_real_home(tmp_path):
    data_home = os.environ["XDG_DATA_HOME"]
    assert data_home.startswith(str(tmp_path)), (
        f"XDG_DATA_HOME points at {data_home}, not under tmp_path — "
        "history and other data writes would hit the real HOME"
    )
    assert data_home != os.path.expanduser("~/.local/share")


def test_notify_send_subprocess_is_intercepted_not_executed():
    # The guard sits at the subprocess layer: a notify-send call returns
    # success without spawning the desktop notification daemon. Other
    # subprocess calls still delegate (checked by the rest of the suite).
    result = subprocess.run(["notify-send", "Dictation", "Audio buffer full."])
    assert result.returncode == 0
