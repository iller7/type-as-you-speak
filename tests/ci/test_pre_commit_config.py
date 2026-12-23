"""The pre-commit config must mirror the `make lint` quality gates (#437).

Contributors should be able to run locally, before pushing, the same checks
CI runs after: the same tools over the same file scopes and — for the
uv-managed tools — the same locked versions. These tests pin that contract
so a change to either side cannot silently diverge.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

# `uv run --locked` prefixes a command with the locked dev-group invocation;
# the first token outside that prefix is the tool being run.
UV_PREFIX = ["uv", "run", "--locked"]
# Tools the Makefile and CI run from uv.lock; a hook must invoke them through
# the same locked environment so hook and CI cannot drift in version.
LOCKED_TOOLS = {"ruff", "mypy", "zizmor"}


def make_lint_commands():
    """The command lines of the Makefile's `lint:` target (tab-indented)."""
    commands = []
    in_lint = False
    for line in (ROOT / "Makefile").read_text().splitlines():
        if in_lint:
            if not line.strip():
                break
            assert line.startswith("\t"), f"unexpected lint line: {line!r}"
            commands.append(line.strip())
        elif line.rstrip() == "lint:":
            in_lint = True
    return commands


def config_hooks():
    config = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text())
    return [hook for repo in config["repos"] for hook in repo["hooks"]]


def invoked_tool(command):
    """The tool a command invokes, past any `uv run --locked` prefix."""
    for token in command.split():
        if token not in {"uv", "run", "--locked"}:
            return token
    return None


def test_pre_commit_config_exists():
    assert (ROOT / ".pre-commit-config.yaml").is_file()


def test_every_make_lint_tool_has_a_pre_commit_hook():
    lint_tools = {invoked_tool(command) for command in make_lint_commands()}
    assert lint_tools, "could not parse any tool from the Makefile lint target"
    hook_tools = {invoked_tool(hook["entry"]) for hook in config_hooks()}
    missing = lint_tools - hook_tools
    assert not missing, f"make lint tools without a hook: {sorted(missing)}"


def test_locked_tools_run_through_the_locked_environment():
    for hook in config_hooks():
        tool = invoked_tool(hook["entry"])
        if tool in LOCKED_TOOLS:
            assert hook["entry"].split()[:3] == UV_PREFIX, (
                f"{hook['id']} must run {tool} via `uv run --locked` so the "
                "hook and CI use the same locked version"
            )
