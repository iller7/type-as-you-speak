"""Source-level deep-link parity (#586): every relative `.md#fragment`
link in the docs must resolve to a heading in its target file, using
kramdown's heading-id rule (the site's renderer).

kramdown folds non-ASCII letters out entirely (verified against the
pinned kramdown: "Câblage" -> "cblage", "l'installation" -> "linstallation")
and turns spaces into hyphens — so a link written with the English
fragment only resolves where a compat `<a id>` anchor preserves it.
Generated
pages (`reference.md`) are excluded: their headings come from the
generated include, not the source file.
"""

import re
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"

LINK = re.compile(r"\]\(([^)\s#]+)#([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)
GENERATED = {"reference.md"}


def _kramdown_id(heading: str) -> str:
    """The id kramdown assigns a heading: downcased, spaces to hyphens,
    everything outside ASCII [a-z0-9_-] dropped."""
    hyphenated = heading.strip().lower().replace(" ", "-")
    return re.sub(r"[^a-z0-9_-]", "", hyphenated)


def _heading_ids(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    ids = {_kramdown_id(h) for h in HEADING.findall(text)}
    # Explicit compat anchors (`<a id="english-fragment">`) placed above
    # translated headings are valid targets too — the French pages keep
    # them so English fragments keep resolving.
    ids.update(re.findall(r'<a id="([^"]+)">', text))
    return ids


def test_doc_deep_links_resolve_to_headings():
    broken = []
    for source in sorted(DOCS.rglob("*.md")):
        if "_includes" in source.parts or "_site" in source.parts:
            continue
        for target, fragment in LINK.findall(source.read_text(encoding="utf-8")):
            if "://" in target or target in GENERATED:
                continue
            dest = (source.parent / target).resolve()
            if not dest.is_file():
                continue
            if unquote(fragment) not in _heading_ids(dest):
                broken.append(f"{source.relative_to(ROOT)} -> {target}#{fragment}")
    assert not broken, "broken deep links:\n" + "\n".join(broken)
