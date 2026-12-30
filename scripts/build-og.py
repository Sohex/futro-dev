"""Render and verify the Open Graph card advertised by each Hugo page."""
from html.parser import HTMLParser
from pathlib import Path
import struct
import subprocess


class OpenGraph(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = {}
        self.redirect = False

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            attrs = dict(attrs)
            if (attrs.get("http-equiv") or "").strip().lower() == "refresh":
                self.redirect = True
            if (attrs.get("property") or "").startswith("og:"):
                self.tags[attrs["property"]] = attrs.get("content")


root = Path("public")
for page in sorted(root.rglob("index.html")):
    parser = OpenGraph()
    parser.feed(page.read_text(encoding="utf-8"))
    if parser.redirect:  # Hugo aliases point to the canonical page's card.
        continue
    tags = parser.tags
    for key in ("og:image", "og:url", "og:site_name", "og:image:alt", "og:image:width", "og:image:height"):
        if not (tags.get(key) or "").strip():
            raise SystemExit(f"{page}: missing or empty {key}")
    card = page.with_name("og.png")
    section = page.relative_to(root).parts[0] if page.parent != root else "home"
    if tags["og:image"] != tags["og:url"] + card.name:
        raise SystemExit(f"{page}: incorrect og:image URL")
    subprocess.run([
        "typst", "compile", "--root", ".", "--font-path", "tools/font/masters",
        "--ppi", "72", "--input", f"section={section}",
        "--input", f'author={tags["og:site_name"]}',
        "--input", f'title={tags["og:image:alt"]}', "typst/og.typ", card,
    ], check=True)
    with card.open("rb") as image:
        width, height = struct.unpack(">II", image.read(24)[16:])
    if (width, height) != (1200, 630) or (str(width), str(height)) != (
        tags["og:image:width"], tags["og:image:height"]
    ):
        raise SystemExit(f"{card}: incorrect Open Graph image dimensions")
