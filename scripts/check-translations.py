"""Locale integrity and staleness checks for the documentation site (#182).

English is the source language (docs/*.md); each translation lives in
docs/<locale>/ and declares, in its front matter, the English page it was
translated from. This script enforces the contract that keeps translations
honest:

- every locale page declares its own ``lang`` and a ``translated_from``
  source that exists;
- every English page declares ``lang: en``;
- coverage is enforced, not just reported: every English page has a
  translation in every locale the site offers (a locale is offered when
  its index page exists), unless the page is declared in
  ``docs/_data/translation-exclusions.yml`` — the reviewed list of pages
  that intentionally stay untranslated (#507);
- a translation whose English source was committed after the translation
  itself was last committed is stale. Stale is a warning by default — an
  English fix must never be blocked by translations — and ``--strict``
  turns it into an error for release checks;
- staleness is also content-aware: a translation whose heading structure
  or fenced code blocks no longer match its source is stale even when
  commit timestamps would say it is fresh (a re-committed translation
  clears the timestamp test without translating anything).

Usage: python3 scripts/check-translations.py [--root PATH] [--strict]
"""

import argparse
from pathlib import Path
import re
import subprocess
import sys


def front_matter(path: Path) -> dict[str, str]:
    """The page's YAML front matter, parsed as flat key: value pairs."""
    text = path.read_text()
    if not text.startswith("---\n"):
        return {}
    block = text.split("---\n", 2)[1]
    values = {}
    for line in block.splitlines():
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$", line)
        if match:
            values[match.group(1)] = match.group(2).strip().strip("\"'")
    return values


def locale_codes(docs: Path) -> list[str]:
    """The registered locales, in registry order, from _data/i18n.yml."""
    registry = (docs / "_data" / "i18n.yml").read_text()
    return re.findall(r"^\s+-\s+code:\s*(\S+)\s*$", registry, re.M)


def excluded_pages(docs: Path) -> set[Path]:
    """Read the site's flat list of literal exclusions before opening any page.

    The only shape this parser understands is a top-level ``exclude:`` key
    followed by ``- item`` lines. Any other YAML form — an inline value, a
    nested list, mapping entries — would silently stop excluding pages, so it
    fails loudly instead (#379).
    """
    config = docs / "_config.yml"
    if not config.exists():
        return set()
    shape = "use a top-level 'exclude:' key followed by '- item' lines"
    excluded = set()
    in_list = False
    for lineno, line in enumerate(config.read_text().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            in_list = line.strip() == "exclude:"
            if not in_list and line.split(":", 1)[0].strip() == "exclude":
                raise ValueError(
                    f"_config.yml:{lineno}: exclude takes no inline value — {shape}"
                )
        elif in_list:
            item = line.strip()
            if not item.startswith("- "):
                raise ValueError(
                    f"_config.yml:{lineno}: exclude does not support {item!r} — {shape}"
                )
            name = item[2:].strip().strip("'\"")
            if name.startswith("- ") or re.match(r"[^:]+:(\s|$)", name):
                raise ValueError(
                    f"_config.yml:{lineno}: exclude does not support nested entries — {shape}"
                )
            excluded.add(docs / name)
    return excluded


def translation_exemptions(docs: Path) -> set[str]:
    """Read the reviewed list of English pages that stay untranslated.

    Coverage is strict by default (#507): every English page needs a
    translation in every locale the site offers, unless the page is
    declared here. The only shape this parser understands is a top-level
    ``exclusions:`` key followed by ``- page.md`` lines; reasons belong in
    a comment line above the entry. Any other YAML form — an inline value,
    a nested list, mapping entries, an inline comment — would silently
    exempt nothing, so it fails loudly instead (the #379 exclude-shape
    rule applied to the new list).
    """
    path = docs / "_data" / "translation-exclusions.yml"
    if not path.exists():
        return set()
    shape = "use a top-level 'exclusions:' key followed by '- page.md' lines"
    exempted = set()
    in_list = False
    for lineno, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            in_list = line.strip() == "exclusions:"
            if not in_list and line.split(":", 1)[0].strip() == "exclusions":
                raise ValueError(
                    f"{path.name}:{lineno}: exclusions takes no inline value — {shape}"
                )
        elif in_list:
            item = line.strip()
            if not item.startswith("- "):
                raise ValueError(
                    f"{path.name}:{lineno}: exclusions does not support {item!r} — {shape}"
                )
            name = item[2:].strip().strip("'\"")
            if name.startswith("- ") or re.match(r"[^:]+:(\s|$)", name):
                raise ValueError(
                    f"{path.name}:{lineno}: exclusions does not support nested entries — {shape}"
                )
            if "#" in name:
                raise ValueError(
                    f"{path.name}:{lineno}: exclusions does not support inline "
                    "comments — put the reason on its own line"
                )
            exempted.add(name)
    return exempted


def full_history(root: Path) -> bool:
    if not (root / ".git").exists():
        return False
    result = subprocess.run(
        ["git", "rev-parse", "--is-shallow-repository"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.returncode == 0 and result.stdout.strip() == "false"


def heading_levels(text: str) -> list[int]:
    """The sequence of heading levels, ignoring the (translated) words."""
    return [len(match.group(1)) for match in re.finditer(r"^(#{1,6})\s+\S", text, re.M)]


def _code_skeleton(block: str) -> str:
    """A code block minus its translated prose: translations translate
    comments and mermaid node labels, but never commands, config keys
    or shell. Comment-only lines drop out; trailing comments after code
    drop too; quoted mermaid labels blank out — the remaining skeleton
    must match exactly."""
    if block.lstrip().startswith(("flowchart", "graph ", "classDiagram")):
        return re.sub(r'"[^"]*"', '""', block)
    if block.lstrip().startswith("sequenceDiagram"):
        lines = []
        for line in block.splitlines():
            line = re.sub(r"\s+as\s+.*$", "", line)
            line = re.sub(r"(:)\s*.*$", r"\1", line)
            line = re.sub(
                r"^(\s*(?:alt|else|loop|opt|par|break|critical|option))\s+.*$",
                r"\1",
                line,
            )
            lines.append(line)
        return "\n".join(lines)
    kept = []
    for line in block.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        kept.append(line.split(" #", 1)[0].rstrip())
    return "\n".join(kept)


def code_blocks(text: str) -> list[str]:
    """The fenced code blocks as comment-free skeletons, in order."""
    blocks = []
    current: list[str] | None = None
    for line in text.splitlines():
        if line.startswith("```"):
            if current is None:
                current = []
            else:
                blocks.append(_code_skeleton("\n".join(current)))
                current = None
        elif current is not None:
            current.append(line)
    return blocks


def content_drift(source: Path, translation: Path) -> str | None:
    """Why the translation's structure no longer matches its source, or
    None when the shape still agrees. Content-based, so it catches drift
    that commit timestamps cannot: a translation re-committed after an
    English change, without being updated, looks fresh by time alone."""
    source_text = source.read_text()
    translation_text = translation.read_text()
    reasons = []
    if heading_levels(source_text) != heading_levels(translation_text):
        reasons.append("heading structure differs from the English source")
    if code_blocks(source_text) != code_blocks(translation_text):
        reasons.append("code blocks differ from the English source")
    return "; ".join(reasons) if reasons else None


def last_commit_seconds(root: Path, relative: str) -> int | None:
    """When the path was last committed — None when it has no commit yet,
    because a brand-new file cannot be judged stale."""
    result = subprocess.run(
        ["git", "log", "-1", "--format=%ct", "--", relative],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    value = result.stdout.strip()
    return int(value) if value else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the docs site locales.")
    parser.add_argument(
        "--root",
        default=None,
        help="repository root (default: the checkout containing this script)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="treat stale translations as errors",
    )
    args = parser.parse_args()
    root = (
        Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[1]
    )
    docs = root / "docs"
    locales = [code for code in locale_codes(docs) if code != "en"]

    errors: list[str] = []
    stale: list[str] = []
    coverage = {"en": 0}
    try:
        excluded = excluded_pages(docs)
        exemptions = translation_exemptions(docs)
    except ValueError as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 1
    history = full_history(root)
    unknown = not history

    english_pages: list[Path] = []
    for page in sorted(docs.glob("*.md")):
        if page in excluded:
            continue
        if front_matter(page).get("lang") != "en":
            errors.append(
                f"{page.relative_to(root)}: English pages must declare lang: en"
            )
        coverage["en"] += 1
        english_pages.append(page)

    for code in locales:
        directory = docs / code
        if directory in excluded or not directory.is_dir():
            continue
        translated = 0
        for page in sorted(directory.glob("*.md")):
            if page in excluded:
                continue
            relative = page.relative_to(root).as_posix()
            meta = front_matter(page)
            if meta.get("lang") != code:
                errors.append(f"{relative}: must declare lang: {code}")
                continue
            source_name = meta.get("translated_from")
            if not source_name:
                errors.append(f"{relative}: missing translated_from")
                continue
            source = docs / source_name
            if source in excluded or not source.is_file():
                errors.append(
                    f"{relative}: translated_from {source_name} does not exist"
                )
                continue
            if Path(source_name).name != page.name:
                errors.append(
                    f"{relative}: translated_from {source_name} must name the "
                    "same page in English"
                )
                continue
            translated += 1
            drift = content_drift(source, page)
            if drift:
                stale.append(f"{relative}: {drift}")
            if not history:
                continue
            source_ct = last_commit_seconds(root, source.relative_to(root).as_posix())
            page_ct = last_commit_seconds(root, relative)
            if source_ct is None or page_ct is None:
                unknown = True
            elif source_ct > page_ct:
                stale.append(
                    f"{relative}: English source {source_name} changed after it was translated"
                )
        coverage[code] = translated

    # Coverage is enforced, not just reported (#507): every English page
    # needs a counterpart in every locale the site offers. A locale is
    # offered when its index page exists — the availability rule the
    # language selector and docs/_data/i18n.yml already use — so a locale
    # that has not been activated yet does not fail the check. Pages
    # declared in the reviewed exclusion list are exempt.
    for code in locales:
        directory = docs / code
        index = directory / "index.md"
        if directory in excluded or index in excluded or not index.is_file():
            continue
        for page in english_pages:
            if page.name in exemptions:
                continue
            counterpart = directory / page.name
            if counterpart in excluded or not counterpart.is_file():
                errors.append(
                    f"{page.relative_to(root)}: no {code} translation; add "
                    f"docs/{code}/{page.name} or list the page in "
                    "docs/_data/translation-exclusions.yml"
                )

    summary = ", ".join(f"{code}: {count}" for code, count in sorted(coverage.items()))
    print(f"translated pages per locale — {summary} (of {coverage['en']} English)")
    if unknown:
        print(
            "UNKNOWN translation freshness: full Git history is required for every translated page"
        )
    for message in stale:
        print(f"STALE {message}")
    for message in errors:
        print(f"ERROR {message}", file=sys.stderr)
    if errors or (args.strict and (stale or unknown)):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
