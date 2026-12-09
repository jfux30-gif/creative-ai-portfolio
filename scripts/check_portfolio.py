"""Check local links and packaged deliverables in a built portfolio."""
from html.parser import HTMLParser
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile


class LinkCheck(HTMLParser):
    def __init__(self, root, page):
        super().__init__()
        self.root = root
        self.page = page
        self.archives = set()

    def handle_starttag(self, tag, attrs):
        for attr, value in attrs:
            if attr not in {"href", "src", "poster"} or not value:
                continue
            url = urlsplit(value)
            if url.scheme or url.netloc or not url.path:
                continue
            target = (self.page.parent / unquote(url.path)).resolve()
            if target.is_dir():
                target /= "index.html"
            if not target.is_relative_to(self.root) or not target.is_file():
                raise ValueError(f"{self.page.relative_to(self.root)}: broken local link {value}")
            if target.parent == self.root / "portfolio" / "deliverables":
                self.archives.add(target)


def check(root):
    pages = [root / "index.html", *root.glob("portfolio/*.html"), *root.glob("assignments/**/*.html")]
    archives = set()
    for page in pages:
        parser = LinkCheck(root, page)
        parser.feed(page.read_text(encoding="utf-8"))
        archives.update(parser.archives)
    if not archives:
        raise ValueError("No deliverable ZIPs are linked")
    for archive in sorted(archives):
        with ZipFile(archive) as bundle:
            if not bundle.namelist():
                raise ValueError(f"{archive.name}: empty ZIP")
            for name in bundle.namelist():
                source = (root / "assignments" / name).resolve()
                if not source.is_relative_to(root / "assignments") or not source.is_file():
                    raise ValueError(f"{archive.name}: missing source for {name}")
                if bundle.read(name) != source.read_bytes():
                    raise ValueError(f"{archive.name}: stale entry {name}")
    print(f"Checked {len(pages)} HTML pages and {len(archives)} deliverable ZIPs.")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
