"""Select shared package caches from the endpoints of a master push."""

import json
import os
from pathlib import Path
import re
import subprocess

# None uses the full DEB matrix from packages.yml. An empty list skips the job.
ALL = (None, True)
SHARED = (
    ".github/workflows/toolchain-cache.yml",
    ".github/workflows/packages.yml",
    "scripts/select-toolchains.py",
    ".dockerignore",
)
PROFILES = "packaging/containers/deb-profiles.json"
SPEC = "packaging/fedora/type-as-you-speak.spec"


def select(before):
    if not re.fullmatch("[0-9a-f]{40}", before):
        return ALL

    def previous(path):
        return subprocess.check_output(
            ["git", "show", f"{before}:{path}"], timeout=10, stderr=subprocess.DEVNULL
        )

    def toolchain(contents):
        # Both Dockerfiles end their cacheable stages at this exact boundary.
        prefix, _ = contents.split(b"\nFROM toolchain AS build\n")
        return prefix

    def changed(family):
        path = f"packaging/containers/{family}.Dockerfile"
        return toolchain(previous(path)) != toolchain(Path(path).read_bytes())

    try:
        if any(previous(path) != Path(path).read_bytes() for path in SHARED):
            return ALL
        old = json.loads(previous(PROFILES))
        new = json.loads(Path(PROFILES).read_bytes())
        if (
            not isinstance(new, dict)
            or not new
            or not isinstance(old, dict)
            or old.keys() != new.keys()
        ):
            return ALL
        deb = (
            None if changed("debian") else [key for key in new if new[key] != old[key]]
        )
        rpm = changed("fedora") or previous(SPEC) != Path(SPEC).read_bytes()
        return deb, rpm
    except (OSError, ValueError, subprocess.SubprocessError):
        # Missing push base, changed stage layout or unreadable inputs.
        return ALL


if __name__ == "__main__":
    push = os.environ.get("GITHUB_EVENT_NAME") == "push"
    deb, rpm = select(os.environ.get("BEFORE", "")) if push else ALL
    targets = "all" if deb is None else ", ".join(deb) or "none"
    print(f"DEB profiles: {targets}. Fedora: {'yes' if rpm else 'no'}.")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print("deb=" + ("" if deb is None else json.dumps(deb)), file=output)
        print("rpm=" + json.dumps(rpm), file=output)
