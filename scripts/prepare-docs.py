"""Generate public reference material from repository sources, without ML dependencies."""

import argparse
import json
from pathlib import Path
import shutil
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/iller7/type-as-you-speak"


def prepare(output: Path, release: dict) -> None:
    includes = output / "_includes/generated"
    data = output / "_data"
    assets = output / "assets/generated"
    for directory in (includes, data, assets):
        directory.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT / "src"))
    from type_as_you_speak.cli import build_parser

    cli = build_parser()
    command_help = []
    # argparse exposes registered commands through its subparser action.
    for action in cli._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, command in action.choices.items():
                command_help.extend(
                    [
                        f"### tays {name}",
                        "",
                        "```text",
                        command.format_help().rstrip(),
                        "```",
                        "",
                    ]
                )
    help_text = cli.format_help()
    defaults = tomllib.loads((ROOT / "config/default.toml").read_text())
    lines = [
        "## Command-line reference",
        "",
        "```text",
        help_text.rstrip(),
        "```",
        "",
        "## Configuration defaults",
        "",
        "These values come from the shipped sample configuration. [Download the complete sample](assets/generated/default.toml).",
        "",
        "| Option | Default |",
        "| --- | --- |",
    ]
    lines[6:6] = command_help
    for key, value in defaults.items():
        if isinstance(value, list):
            rendered = f"{len(value)} entries; see the sample"
        else:
            rendered = json.dumps(value, ensure_ascii=False).replace("|", "&#124;")
        lines.append(f"| `{key}` | `{rendered}` |")
    (includes / "reference.md").write_text("\n".join(lines) + "\n")
    (data / "build.json").write_text(
        json.dumps(
            {
                "release_tag": release.get("tag_name") or "Latest release",
                "release_url": release.get("html_url")
                or f"{REPOSITORY}/releases/latest",
            },
            indent=2,
        )
        + "\n"
    )
    shutil.copy2(
        ROOT / "src/type_as_you_speak/icons/type-as-you-speak.svg",
        assets / "app-icon.svg",
    )
    shutil.copy2(ROOT / "config/default.toml", assets / "default.toml")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "docs")
    parser.add_argument("--release-json", type=Path)
    args = parser.parse_args()
    release = json.loads(args.release_json.read_text()) if args.release_json else {}
    prepare(args.output_dir, release)
    print("Public CLI/defaults references and site assets generated")
