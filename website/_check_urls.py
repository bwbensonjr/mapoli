#!/usr/bin/env python3
"""Check that the rendered site's URL surfaces agree with each other.

Runs offline against the rendered output directory (default ../docs) and
checks:

  1. docs/sitemap.xml lists exactly the published HTML pages
     (excluding site_libs/ and *_files/ support directories).
  2. Every sitemap <loc> is an absolute URL on the site origin, appears once,
     and uses the trailing-slash form for directory index pages.
  3. Every page that declares <link rel="canonical"> declares the same URL as
     its sitemap entry.
  4. The site origin agrees across _quarto.yml site-url, docs/CNAME, the
     robots.txt Sitemap: line, and the sitemap entries.
  5. Every og:image / twitter:image URL points to a file that exists in docs/.

Prints a summary and exits 1 if any check fails.

Usage (from website/):
    python3 _check_urls.py [--docs ../docs] [--quarto-yml _quarto.yml]
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
SUPPORT_DIRS = ("site_libs",)


class PageMeta(HTMLParser):
    """Collect the canonical link and social image URLs from one page."""

    def __init__(self):
        super().__init__()
        self.canonical = []
        self.images = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and (a.get("rel") or "").lower() == "canonical":
            self.canonical.append(a.get("href") or "")
        elif tag == "meta":
            key = a.get("property") or a.get("name") or ""
            if key in ("og:image", "twitter:image") and a.get("content"):
                self.images.append((key, a["content"]))


def is_support_path(rel_path):
    parts = rel_path.parts
    return parts[0] in SUPPORT_DIRS or any(p.endswith("_files") for p in parts[:-1])


def page_url(origin, rel_path):
    """URL a page is served at, using the trailing-slash form for index pages."""
    path = rel_path.as_posix()
    if path == "index.html":
        return origin + "/"
    if path.endswith("/index.html"):
        return f"{origin}/{path[: -len('index.html')]}"
    return f"{origin}/{path}"


def read_quarto_site_url(quarto_yml):
    m = re.search(r"^\s*site-url:\s*[\"']?([^\"'\s#]+)", quarto_yml.read_text(), re.M)
    return m.group(1).rstrip("/") if m else None


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Check that the rendered site's URL surfaces agree."
    )
    parser.add_argument("--docs", type=Path, default=here.parent / "docs")
    parser.add_argument("--quarto-yml", type=Path, default=here / "_quarto.yml")
    args = parser.parse_args()
    docs = args.docs.resolve()

    failures = []

    def fail(msg):
        failures.append(msg)

    # --- Origin agreement -------------------------------------------------
    site_url = read_quarto_site_url(args.quarto_yml)
    if not site_url:
        fail(f"{args.quarto_yml}: no site-url found")
    origin = site_url or ""

    cname_file = docs / "CNAME"
    if cname_file.exists():
        cname = cname_file.read_text().strip()
        if f"https://{cname}" != origin:
            fail(f"docs/CNAME host {cname!r} does not match site-url {origin!r}")
    else:
        fail("docs/CNAME is missing")

    robots_file = docs / "robots.txt"
    if robots_file.exists():
        m = re.search(r"^Sitemap:\s*(\S+)", robots_file.read_text(), re.M | re.I)
        expected = f"{origin}/sitemap.xml"
        if not m:
            fail("docs/robots.txt has no Sitemap: line")
        elif m.group(1) != expected:
            fail(f"docs/robots.txt Sitemap: {m.group(1)!r}, expected {expected!r}")
    else:
        fail("docs/robots.txt is missing")

    # --- Sitemap entries --------------------------------------------------
    sitemap_file = docs / "sitemap.xml"
    locs = []
    if sitemap_file.exists():
        root = ET.parse(sitemap_file).getroot()
        locs = [(el.text or "").strip() for el in root.iter(f"{SITEMAP_NS}loc")]
    else:
        fail("docs/sitemap.xml is missing")

    seen = set()
    for loc in locs:
        parsed = urlparse(loc)
        if f"{parsed.scheme}://{parsed.netloc}" != origin:
            fail(f"sitemap: {loc!r} is not an absolute URL on {origin}")
        if loc in seen:
            fail(f"sitemap: duplicate entry {loc}")
        seen.add(loc)
        if loc.endswith("/index.html"):
            fail(f"sitemap: {loc} should use the trailing-slash form")

    # --- Published pages --------------------------------------------------
    pages = {}
    for html_file in sorted(docs.rglob("*.html")):
        rel = html_file.relative_to(docs)
        if not is_support_path(rel):
            pages[page_url(origin, rel)] = html_file

    for url in sorted(set(pages) - seen):
        fail(f"page has no sitemap entry: {url}")
    for url in sorted(seen - set(pages)):
        fail(f"sitemap entry has no page: {url}")

    # --- Canonical and social image URLs ----------------------------------
    num_canonical = 0
    num_images = 0
    for url, html_file in pages.items():
        meta = PageMeta()
        meta.feed(html_file.read_text(errors="replace"))
        rel = html_file.relative_to(docs).as_posix()
        for canonical in meta.canonical:
            num_canonical += 1
            if canonical != url:
                fail(f"{rel}: canonical {canonical!r} differs from sitemap URL {url!r}")
        for key, image_url in meta.images:
            num_images += 1
            parsed = urlparse(image_url)
            if parsed.netloc and f"{parsed.scheme}://{parsed.netloc}" != origin:
                fail(f"{rel}: {key} {image_url!r} is not on {origin}")
                continue
            if parsed.netloc:
                target = docs / parsed.path.lstrip("/")
            else:
                target = html_file.parent / parsed.path
            if not target.exists():
                fail(f"{rel}: {key} {image_url!r} has no file in docs/")

    # --- Report -----------------------------------------------------------
    print(f"origin:           {origin}")
    print(f"sitemap entries:  {len(locs)}")
    print(f"published pages:  {len(pages)}")
    print(f"canonical links:  {num_canonical}")
    print(f"social images:    {num_images}")
    if failures:
        print(f"\nFAILED: {len(failures)} problem(s)")
        for msg in failures:
            print(f"  - {msg}")
        return 1
    print("\nOK: all URL checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
