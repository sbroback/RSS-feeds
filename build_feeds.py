"""Build RSS feeds for sites that don't publish one.

For each entry in feeds.json, find article links on the listing page, then read
each new article's title, summary and date from its standard metadata tags.
The existing feed file is the only state: articles already in it are kept and
not fetched again.
"""

import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, time as clock, timezone
from email.utils import format_datetime, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urldefrag, urljoin

ROOT = Path(__file__).parent
OUTPUT = ROOT / "public"
BASE_URL = "https://sbroback.github.io/RSS-feeds/"
MAX_ITEMS = 50
# Some home pages link to far more articles than a feed keeps. Without a limit,
# the ones too old to be kept would be fetched again on every run.
MAX_LINKS = 30
ATOM = "http://www.w3.org/2005/Atom"
ET.register_namespace("atom", ATOM)
DC = "http://purl.org/dc/elements/1.1/"
ET.register_namespace("dc", DC)


class PageParser(HTMLParser):
    """Collect link targets and <meta> values from a page."""

    def __init__(self):
        super().__init__()
        self.links = []
        self.meta = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])
        elif tag == "meta":
            name = attrs.get("property") or attrs.get("name")
            if name and attrs.get("content"):
                self.meta.setdefault(name, attrs["content"].strip())


def parse(page):
    parser = PageParser()
    parser.feed(page)
    return parser


def fetch(url, attempts=3):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; rss-feed-builder)"})
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode("utf-8")
        except (urllib.error.URLError, OSError):
            if attempt == attempts:
                raise
            time.sleep(10 * attempt)


def find_articles(content, base, pattern):
    links = (urldefrag(urljoin(base, href)).url for href in parse(content).links)
    return list(dict.fromkeys(link for link in links if re.fullmatch(pattern, link)))


def parse_date(value, now):
    date = datetime.fromisoformat(value)
    if len(value) == 10:
        # A date with no time: noon UTC shows as the right day across the Americas and Europe.
        date = datetime.combine(date, clock(12))
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return min(date, now)


def find_labelled_date(content, label):
    """Return the ISO date after a visible label, such as "Published on Dec 23, 2026"."""
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", content)).split())
    match = re.search(re.escape(label) + r" ([A-Z][a-z]{2})[a-z]* (\d{1,2}), (\d{4})", text)
    if not match:
        return None
    return datetime.strptime(" ".join(match.groups()), "%b %d %Y").date().isoformat()


def find_structured_date(content):
    """Return the datePublished value from a page's JSON-LD data."""
    match = re.search(r'"datePublished"\s*:\s*"([^"]+)"', content)
    return match and match[1]


def find_author(content):
    """Return the name of the person credited in a page's JSON-LD data."""
    match = re.search(r'"author"\s*:\s*\{\s*"@type"\s*:\s*"Person"\s*,\s*"name"\s*:\s*("(?:[^"\\]|\\.)*")', content)
    return html.unescape(json.loads(match[1])).strip() if match else ""


def is_wanted(item, feed):
    """Leave out authors a feed excludes, unless the title matches its exception."""
    if item["author"] not in feed.get("exclude_authors", []):
        return True
    keep = feed.get("keep_title_pattern")
    return bool(keep and re.search(keep, item["title"]))


def read_article(content, url, now, date_label=None, title_suffix=" |"):
    meta = parse(content).meta
    if "article:published_time" not in meta and (date := find_structured_date(content)):
        meta["article:published_time"] = date
    if date_label and "article:published_time" not in meta:
        date = find_labelled_date(content, date_label)
        if not date:
            raise ValueError(f'{url} has no date after "{date_label}"')
        meta["article:published_time"] = date
    missing = [name for name in ("og:title", "article:published_time") if name not in meta]
    if missing:
        raise ValueError(f"{url} has no {' or '.join(missing)} tag")
    return {
        "title": " ".join(meta["og:title"].split()).removesuffix(title_suffix),
        "link": url,
        "description": meta.get("og:description", ""),
        "date": parse_date(meta["article:published_time"], now),
        "author": find_author(content),
    }


def load_items(path):
    if not path.exists():
        return []
    return [
        {
            "title": item.findtext("title"),
            "link": item.findtext("link"),
            "description": html.unescape(item.findtext("description") or ""),
            "date": parsedate_to_datetime(item.findtext("pubDate")),
            "author": item.findtext(f"{{{DC}}}creator") or "",
        }
        for item in ET.parse(path).iter("item")
    ]


def render(feed, items):
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = feed["title"]
    ET.SubElement(channel, "link").text = feed["page"]
    ET.SubElement(channel, "description").text = feed["description"]
    ET.SubElement(
        channel, f"{{{ATOM}}}link", href=BASE_URL + feed["file"], rel="self", type="application/rss+xml"
    )
    for item in items:
        node = ET.SubElement(channel, "item")
        ET.SubElement(node, "title").text = item["title"]
        ET.SubElement(node, "link").text = item["link"]
        ET.SubElement(node, "guid", isPermaLink="true").text = item["link"]
        # Readers treat descriptions as HTML, so a literal "<" has to be escaped.
        ET.SubElement(node, "description").text = html.escape(item["description"], quote=False)
        if item["author"]:
            ET.SubElement(node, f"{{{DC}}}creator").text = item["author"]
        ET.SubElement(node, "pubDate").text = format_datetime(item["date"])
    ET.indent(rss)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True) + b"\n"


def update(feed, output, now, fetch=fetch):
    """Rewrite one feed file and return a list of problems."""
    path = output / feed["file"]
    known = load_items(path)
    known_links = {item["link"] for item in known}
    links = find_articles(fetch(feed["page"]), feed["page"], feed["article_pattern"])
    if not links:
        raise ValueError(f"no article links found on {feed['page']}; the site may have been redesigned")

    new, problems, skipped = [], [], 0
    for link in links[:MAX_LINKS]:
        if link in known_links:
            continue
        try:
            item = read_article(fetch(link), link, now, feed.get("date_label"), feed.get("title_suffix", " |"))
        except (OSError, ValueError) as error:
            problems.append(f"{link}: {error}")
            continue
        # Skipped articles aren't saved anywhere, so they are read again on each
        # run until they leave the first MAX_LINKS links.
        if is_wanted(item, feed):
            new.append(item)
        else:
            skipped += 1

    items = sorted(new + known, key=lambda item: item["date"], reverse=True)[:MAX_ITEMS]
    if items:
        path.write_bytes(render(feed, items))
    print(f"{feed['file']}: {len(new)} new, {skipped} skipped, {len(items)} total")
    return problems


def main():
    OUTPUT.mkdir(exist_ok=True)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    problems = []
    for feed in json.loads((ROOT / "feeds.json").read_text()):
        try:
            problems += update(feed, OUTPUT, now)
        except (OSError, ValueError, ET.ParseError) as error:
            problems.append(f"{feed['file']}: {error}")
    for problem in problems:
        print(f"::error::{problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
