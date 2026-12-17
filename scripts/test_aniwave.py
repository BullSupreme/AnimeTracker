import json
import unittest
from unittest.mock import patch

try:
    from . import update_aniwave as wave
except ImportError:
    import update_aniwave as wave


class AniWaveTests(unittest.TestCase):
    def test_pages_load_saved_links_first(self):
        raw = wave.OUTPUT.read_text(encoding="utf-8").strip()
        self.assertTrue(raw.startswith(wave.PREFIX) and raw.endswith(";"))
        links = json.loads(raw[len(wave.PREFIX):-1])
        self.assertTrue(links)
        for aid, slug in links.items():
            self.assertTrue(aid.isdecimal() and wave.SLUG.fullmatch(slug))
        for filename in ("index.html", "all-anime.html"):
            page = (wave.ROOT / filename).read_text(encoding="utf-8")
            self.assertLess(page.index('src="data/aniwave_links.js'), page.index('src="js/aniwave.js'))
            self.assertIn("aniwave-btn", page)
            self.assertIn("aniWaveUrl(", page if filename == "all-anime.html" else
                          (wave.ROOT / "js/script.js").read_text(encoding="utf-8"))

    def test_only_unique_matches(self):
        shows = [{"id": 1, "name": "Ken"}, {"id": 2, "name": "Ken 2nd Season",
                  "english_title": "Sword Season 2"}]
        listings = {"sword-2": ("Ken 2nd Season", "Ken 2nd Season")}
        self.assertEqual(wave.match_links(shows, listings), {"2": "sword-2"})
        listings["other-3"] = ("Sword Season 2", None)
        self.assertEqual(wave.match_links(shows, listings), {})
        self.assertEqual(wave.match_links(shows, {"wrong-4": ("Ken", "Sword Season 2")}), {})

    def test_public_listings_only(self):
        listing = wave.Listings()
        listing.feed('<a class="dynamic-name" href="/watch/side-7" title="Other"></a>'
                     '<a class="dynamic-name" href="/abc-12" title="A &amp; B" data-jname="AB"></a>'
                     '<a class="page-link" href="/browse?page=3">Last</a>')
        self.assertEqual(listing.entries, {"abc-12": ("A & B", "AB")})
        self.assertEqual(listing.last, 3)

    def test_missing_page_stops_refresh(self):
        with patch.object(wave, "fetch", return_value="<html></html>"):
            with self.assertRaises(ValueError):
                wave.browse("https://example.org", "releasing")


if __name__ == "__main__":
    unittest.main()
