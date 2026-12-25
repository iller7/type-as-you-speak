"""Check rendered local links, fragments and automatically loaded resources offline."""

import argparse
from html.parser import HTMLParser
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.links = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.ids.add(values["id"])
        if tag == "a" and values.get("href"):
            self.links.append((values["href"], False))
        if tag in {"script", "img", "iframe", "source"} and values.get("src"):
            self.links.append((values["src"], True))
        if (
            tag == "link"
            and values.get("rel") in {"stylesheet", "icon", "preload"}
            and values.get("href")
        ):
            self.links.append((values["href"], True))


def check(root: Path, baseurl: str) -> tuple[int, list[str]]:
    """(page count, every error found). Never abort on the first error:
    a build with ten broken links should report all ten in one run."""
    root = root.resolve()
    pages = {path: Page(path.read_text()) for path in root.rglob("*.html")}
    if not pages:
        return 0, ["No generated HTML pages found"]
    errors: list[str] = []
    for path, page in pages.items():
        for link, resource in page.links:
            url = urlsplit(link)
            if url.scheme or url.netloc:
                if resource and url.scheme != "data":
                    errors.append(f"External resource: {link}")
                continue
            route = unquote(url.path)
            if route.startswith("/"):
                if baseurl and not (
                    route == baseurl or route.startswith(baseurl + "/")
                ):
                    errors.append(f"Broken link outside base URL: {link}")
                    continue
                target = root / route.removeprefix(baseurl).lstrip("/")
            else:
                target = path.parent / route if route else path
            target = target.resolve()
            if not target.is_relative_to(root):
                errors.append(f"Broken link outside site: {link}")
                continue
            if target.is_dir():
                target /= "index.html"
            if not target.is_file():
                errors.append(f"Broken link: {path.name} -> {link}")
                continue
            fragment = unquote(url.fragment)
            if fragment and target in pages and fragment not in pages[target].ids:
                errors.append(f"Broken anchor: {path.name} -> {link}")
    return len(pages), errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--baseurl", default="/type-as-you-speak")
    args = parser.parse_args()
    count, errors = check(args.directory, args.baseurl.rstrip("/"))
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        raise SystemExit(1)
    print(f"{count} pages: local links/fragments and HTML resource URLs verified")
