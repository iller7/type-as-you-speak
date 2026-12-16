"""Write a PKGBUILD to stdout after verifying the matching release source."""

import argparse
import hashlib
from pathlib import Path
import re

TEMPLATE = Path(__file__).resolve().parents[1] / "packaging/aur/PKGBUILD.in"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="Directory with the sdist and SHA256SUMS"
    )
    args = parser.parse_args()
    recipe = TEMPLATE.read_text()
    match = re.search(r"^pkgver=(\d+\.\d+\.\d+)\s", recipe, re.MULTILINE)
    if not match or recipe.count("@SOURCE_SHA256@") != 1:
        parser.error("Invalid PKGBUILD template")
    name = f"type_as_you_speak-{match[1]}.tar.gz"
    lines = (args.directory / "SHA256SUMS").read_text().splitlines()
    pattern = re.compile(r"([0-9a-f]{64}) [ *]" + re.escape(name))
    entries = [match[1] for line in lines if (match := pattern.fullmatch(line))]
    with (args.directory / name).open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if entries != [digest]:
        parser.error(f"Expected one matching checksum for {name}")
    print(recipe.replace("@SOURCE_SHA256@", digest), end="")


if __name__ == "__main__":
    main()
