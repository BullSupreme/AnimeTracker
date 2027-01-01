import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from scripts import fetch_anime_data as fetcher
from scripts.airing_window import TRACKER_ZONE, is_paused_past_season
from scripts.generate_html import airs_on


class DailyScheduleTests(unittest.TestCase):
    zone = ZoneInfo(TRACKER_ZONE)
    now = datetime.fromisoformat("2027-01-01T01:08:00+00:00").astimezone(zone)

    def test_december_premiere_after_episode_two_becomes_next(self):
        self.assertEqual(fetcher.get_current_season(self.now), "FALL")
        self.assertEqual(fetcher.get_next_season(self.now), ("WINTER", 2027))
        show = {
            "id": 213497, "format": "ONA", "popularity": 6264, "status": "RELEASING",
            "title": {"romaji": "Sudachi no Maoujou"}, "season": "WINTER", "seasonYear": 2027,
            "startDate": {"year": 2026, "month": 12, "day": 31},
            "nextAiringEpisode": {"episode": 2, "airingAt": 1799332200},
            "coverImage": {"medium": "poster"}, "siteUrl": "https://anilist.co/anime/213497",
        }
        slot = {"media": show, "episode": 1, "airingAt": 1798727400}
        with patch.object(fetcher, "fetch_pages", side_effect=[[show], [], [], [slot]]):
            result = fetcher.fetch_current_anime(self.now)
        anime, = fetcher.process_anime_data(result, self.now)
        self.assertFalse(is_paused_past_season(anime, self.now.date()))
        self.assertEqual((anime["episode"], anime["release_date"]), (1, "2026-12-31"))
        self.assertEqual((anime["next_episode_number"], anime["next_airing_date"]), (2, "2027-01-07"))
        self.assertTrue(airs_on(anime, "2026-12-31"))
        self.assertFalse(airs_on(dict(anime, end_date="2027-01-01"), "2027-01-01"))

    def test_schedule_uses_local_midnights_across_dst(self):
        for month, day, hours in [(3, 8, 47), (11, 1, 49)]:
            now = datetime(2026, month, day, 20, tzinfo=self.zone)
            with patch.object(fetcher, "fetch_pages", return_value=[]) as fetch:
                fetcher.fetch_daily_airings(now)
            bounds = fetch.call_args.args[1]
            self.assertEqual(bounds["after"] + 1, now.replace(hour=0).timestamp())
            self.assertEqual(bounds["before"] - bounds["after"] - 1, hours * 3600)

    def test_partial_page_cannot_publish_a_shorter_list(self):
        first = {"data": {"Page": {"media": [{"id": 1}],
                                   "pageInfo": {"currentPage": 1, "hasNextPage": True}}}}
        for failure in [None, {"errors": [{"message": "unavailable"}], "data": first["data"]}]:
            with patch.object(fetcher, "make_anilist_request", side_effect=[first, failure]):
                self.assertIsNone(fetcher.fetch_current_anime(self.now))


if __name__ == "__main__":
    unittest.main()
