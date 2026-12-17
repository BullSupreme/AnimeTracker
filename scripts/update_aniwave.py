"""Refresh AniWave links from public browse pages, not one request per show."""
from collections import defaultdict
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import time
import unicodedata
from urllib.parse import parse_qs, urlencode, urlsplit


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUTPUT = DATA / "aniwave_links.js"
PREFIX = "window.aniWaveLinks = "
SLUG = re.compile(r"[a-z0-9-]+-[0-9]+")


def origin():
    config = (ROOT / "js/aniwave.js").read_text(encoding="utf-8")
    return re.search(r"const ANIWAVE_HOME = '(https://[a-zA-Z0-9.-]+)/home'", config)[1]


class Listings(HTMLParser):
    def __init__(self):
        super().__init__()
        self.entries = {}
        self.last = 1

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        attrs = dict(attrs)
        link = urlsplit(attrs.get("href") or "")
        classes = (attrs.get("class") or "").split()
        if "page-link" in classes:
            self.last = max(self.last, int(parse_qs(link.query).get("page", ["1"])[0]))
        # Only detail links. Sidebar recommendations use /watch/... paths.
        slug = link.path.lstrip("/")
        if "dynamic-name" in classes and SLUG.fullmatch(slug):
            self.entries[slug] = (attrs.get("title"), attrs.get("data-jname"))


def fetch(url):
    time.sleep(1)
    return subprocess.check_output(
        ["curl", "--fail", "--silent", "--show-error", "--max-time", "25", url],
        encoding="utf-8",
    )


def browse(base, status):
    entries = {}
    for page in range(1, 41):
        query = urlencode({"status[]": status, "page": page})
        listing = Listings()
        listing.feed(fetch(f"{base}/browse?{query}"))
        if not listing.entries.keys() - entries.keys():
            raise ValueError(f"Empty or repeated AniWave page: {status} {page}")
        entries.update(listing.entries)
        if page >= listing.last:
            print(f"{status}: {len(entries)} listings on {page} pages")
            return entries
    raise ValueError("Unexpected AniWave page count")


def key(title):
    return "".join(c for c in unicodedata.normalize("NFKC", title or "").casefold() if c.isalnum())


def match_links(anime, listings):
    by_title = defaultdict(set)
    for show in anime:
        for title in (show["name"], show.get("english_title")):
            if key(title):
                by_title[key(title)].add(str(show["id"]))

    # Require a unique match in both directions, preserving all season numbers.
    candidates = defaultdict(set)
    for slug, titles in listings.items():
        ids = set().union(*(by_title.get(key(t), set()) for t in titles))
        if len(ids) == 1:
            candidates[ids.pop()].add(slug)
    return {aid: next(iter(slugs)) for aid, slugs in candidates.items() if len(slugs) == 1}


def main():
    anime = []
    for name in ("all_anime_catalog", "anime_data", "other_anime_sorted", "upcoming_seasonal_anime"):
        anime.extend(json.loads((DATA / f"{name}.json").read_text(encoding="utf-8")))

    base = origin()
    listings = browse(base, "releasing") | browse(base, "not_yet_aired")
    matches = match_links(anime, listings)
    if not matches:
        raise ValueError("No matching titles; preserving previous links")
    saved = {}
    if OUTPUT.exists():
        raw = OUTPUT.read_text(encoding="utf-8").strip()
        saved = json.loads(raw.removeprefix(PREFIX).removesuffix(";"))
    # Finished titles leave the browse pages; keep their previously matched URLs.
    saved.update(matches)
    if not all(k.isdecimal() and SLUG.fullmatch(v) for k, v in saved.items()):
        raise ValueError("Invalid AniWave mapping")
    OUTPUT.write_text(PREFIX + json.dumps(saved, indent=2, sort_keys=True) + ";\n", encoding="utf-8")
    print(f"Matched {len(matches)} titles; {len(saved)} saved in total.")


if __name__ == "__main__":
    main()
