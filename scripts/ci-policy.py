"""Choose conservative PR validation and check required CI job outcomes."""

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess


ROOT_DOCUMENTS = {
    "README.md",
    "AGENTS.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "SUPPORT.md",
    "SECURITY.md",
    "CHANGELOG.md",
}
DOCUMENT_SUFFIXES = {
    ".md",
    ".html",
    ".css",
    ".js",
    ".scss",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".yml",
    ".yaml",
}
REGULAR_MODES = {"100644", "000000"}


SITE_BUILD_INPUTS = {
    "config/default.toml",
    "data/icons/type-as-you-speak.svg",
    "scripts/prepare-docs.py",
    "scripts/check-site.py",
    ".github/workflows/docs-build.yml",
    ".github/workflows/pages.yml",
}


def _is_repository_path(name: str) -> bool:
    if any(ord(char) < 32 or ord(char) == 127 for char in name) or "\\" in name:
        return False
    path = PurePosixPath(name)
    return bool(path.parts) and not (
        path.is_absolute() or ".." in path.parts or str(path) != name
    )


def _is_well_formed(old_mode: str, new_mode: str, name: str) -> bool:
    return (
        old_mode in REGULAR_MODES
        and new_mode in REGULAR_MODES
        and not old_mode == new_mode == "000000"
        and _is_repository_path(name)
    )


def _is_documentation(name: str) -> bool:
    if name in ROOT_DOCUMENTS or name in {"docs/Gemfile", "docs/Gemfile.lock"}:
        return True
    path = PurePosixPath(name)
    return (
        len(path.parts) > 1
        and path.parts[0] == "docs"
        and path.suffix in DOCUMENT_SUFFIXES
    )


def documentation_only(changes: list[tuple[str, str, str]]) -> bool:
    if not changes:
        return False
    return all(
        _is_well_formed(old_mode, new_mode, name) and _is_documentation(name)
        for old_mode, new_mode, name in changes
    )


def documentation_relevant(changes: list[tuple[str, str, str]]) -> bool:
    """Select the site build for its sources and generated inputs, regardless of Git file mode. Ambiguous paths conservatively require validation."""
    for _, _, name in changes:
        if not _is_repository_path(name):
            return True
        path = PurePosixPath(name)
        if (
            path.parts[0] == "docs"
            or path.parts[:2] == ("src", "type_as_you_speak")
            or name in SITE_BUILD_INPUTS
        ):
            return True
    return False


def parse_changes(raw: bytes) -> list[tuple[str, str, str]]:
    if not raw:
        return []
    if not raw.endswith(b"\0"):
        raise ValueError("Incomplete diff")
    tokens = raw[:-1].split(b"\0")
    if len(tokens) % 2:
        raise ValueError("Incomplete diff record")
    changes = []
    for offset in range(0, len(tokens), 2):
        fields = tokens[offset].split()
        if (
            len(fields) != 5
            or not re.fullmatch(rb":[0-7]{6}", fields[0])
            or not re.fullmatch(rb"[0-7]{6}", fields[1])
            or fields[4] not in {b"A", b"D", b"M", b"T"}
        ):
            raise ValueError("Unrecognized diff record")
        changes.append(
            (
                fields[0][1:].decode(),
                fields[1].decode(),
                tokens[offset + 1].decode("utf-8"),
            )
        )
    return changes


def classify(
    event: str, payload: dict | None, repository: Path | None = None
) -> tuple[bool, bool]:
    """Return ``(full_required, docs_relevant)`` for the change set.

    Non-PR events and anything that cannot be classified fall back to running the
    full matrix AND the docs build -- the conservative choice when we cannot tell
    what changed.
    """
    if event != "pull_request":
        return True, True
    try:
        base = payload["pull_request"]["base"]["sha"]
        head = payload["pull_request"]["head"]["sha"]
        if not all(
            isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha)
            for sha in (base, head)
        ):
            raise ValueError("Invalid commit identity")
        parents = (
            subprocess.check_output(
                ["git", "rev-list", "--parents", "-n", "1", "HEAD"],
                cwd=repository,
                timeout=20,
            )
            .decode()
            .split()
        )
        if len(parents) != 3 or parents[1:] != [base, head]:
            raise ValueError("Checkout does not match the event merge")
        raw = subprocess.check_output(
            [
                "git",
                "diff",
                "--raw",
                "--no-ext-diff",
                "--no-textconv",
                "--no-renames",
                "-z",
                "HEAD^1",
                "HEAD",
                "--",
            ],
            cwd=repository,
            timeout=20,
        )
        changes = parse_changes(raw)
        return not documentation_only(changes), documentation_relevant(changes)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        print(
            "::warning::CI changes could not be classified; selecting full validation."
        )
        return True, True


def full_validation(
    event: str, payload: dict | None, repository: Path | None = None
) -> bool:
    return classify(event, payload, repository)[0]


def gate_passes(
    full: str,
    required: list[str],
    conditional: list[str],
    docs: str | None = None,
    docs_conditional: str | None = None,
) -> bool:
    """A gate passes only if every required job succeeded and every gated job has
    the outcome its boolean flag demands: ``success`` when the flag is ``true``,
    ``skipped`` when it is ``false``.

    ``full`` gates each entry of ``conditional`` (typically the test matrix and
    its consolidated report). The optional ``docs``/``docs_conditional`` pair
    is a second, independent gate for the docs job; when omitted (e.g. from
    checks.yml, which has no docs job) the check is skipped entirely.
    """
    if not required or any(result != "success" for result in required):
        return False
    expected = {"true": "success", "false": "skipped"}.get(full)
    if expected is None or any(result != expected for result in conditional):
        return False
    if docs is not None:
        docs_expected = {"true": "success", "false": "skipped"}.get(docs)
        if docs_expected is None or docs_conditional != docs_expected:
            return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("select")
    gate = commands.add_parser("gate")
    gate.add_argument("--full", choices=["true", "false"], required=True)
    gate.add_argument("--required", action="append", required=True)
    gate.add_argument("--conditional", action="append", required=True)
    gate.add_argument("--docs", choices=["true", "false"], default=None)
    gate.add_argument("--docs-conditional", default=None)
    args = parser.parse_args()
    if args.command == "gate":
        if (args.docs is None) != (args.docs_conditional is None):
            parser.exit(2, "--docs and --docs-conditional must be provided together\n")
        if not gate_passes(
            args.full,
            args.required,
            args.conditional,
            args.docs,
            args.docs_conditional,
        ):
            parser.exit(1, "CI jobs did not complete with the required outcomes.\n")
        return
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    payload = None
    if event == "pull_request":
        try:
            payload = json.loads(
                Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8")
            )
        except (KeyError, OSError, ValueError):
            pass
    full, docs = classify(event, payload)
    full_flag = "true" if full else "false"
    docs_flag = "true" if docs else "false"
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8") as stream:
            stream.write(f"full={full_flag}\n")
            stream.write(f"docs={docs_flag}\n")
    print(
        "Validation mode: "
        + ("full" if full else "documentation")
        + "; docs build: "
        + ("yes" if docs else "no")
    )


if __name__ == "__main__":
    main()
