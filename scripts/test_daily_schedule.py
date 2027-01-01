import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from scripts import fetch_anime_data as fetcher
from scripts.airing_window import TRACKER_ZONE, is_paused_past_season
from scripts.generate_html import airs_on, episode_badge_text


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

    def test_special_episodes_share_a_card_and_keep_filters(self):
        show = {
            "id": 195448, "format": "SPECIAL", "popularity": 11902, "duration": 24,
            "status": "FINISHED", "title": {"romaji": "Karen Ogre"}, "episodes": 2,
            "startDate": {"year": 2026, "month": 12, "day": 31},
            "endDate": {"year": 2026, "month": 12, "day": 31},
            "coverImage": {"medium": "poster"}, "siteUrl": "https://anilist.co/anime/195448",
        }
        slots = [{"media": show, "episode": i, "airingAt": stamp}
                 for i, stamp in enumerate([1798718400, 1798720200], 1)]
        with patch.object(fetcher, "fetch_pages", side_effect=[[show], [], [], slots]):
            result = fetcher.fetch_current_anime(self.now)
        anime, = fetcher.process_anime_data(result, self.now)
        self.assertEqual(episode_badge_text(anime), "Episodes 1-2")
        self.assertEqual(anime["release_date"], "2026-12-31")
        for override in [{"popularity": 2999}, {"duration": 9}]:
            data = {"data": {"Page": {"media": [dict(show, **override)]}}}
            self.assertEqual(fetcher.process_anime_data(data, self.now), [])

    def test_midnight_japan_premiere_stays_on_previous_local_day(self):
        show = {
            "id": 202503, "format": "ONA", "popularity": 11131, "status": "RELEASING",
            "title": {"romaji": "Tensei Elf"}, "season": "WINTER", "seasonYear": 2027,
            "startDate": {"year": 2026, "month": 12, "day": 31},
            "nextAiringEpisode": {"episode": 2, "airingAt": 1799247600},
            "coverImage": {"medium": "poster"}, "siteUrl": "https://anilist.co/anime/202503",
        }
        slot = {"media": show, "episode": 1, "airingAt": 1798642800}
        with patch.object(fetcher, "fetch_pages", side_effect=[[show], [], [], [slot]]):
            result = fetcher.fetch_current_anime(self.now)
        anime, = fetcher.process_anime_data(result, self.now)
        self.assertFalse(is_paused_past_season(anime, self.now.date()))
        self.assertEqual(anime["release_date"], "2026-12-30")
        self.assertFalse(airs_on(anime, "2026-12-31"))

    def test_schedule_uses_local_midnights_across_dst(self):
        for month, day, hours in [(3, 8, 71), (11, 1, 73)]:
            now = datetime(2026, month, day, 20, tzinfo=self.zone)
            with patch.object(fetcher, "fetch_pages", return_value=[]) as fetch:
                fetcher.fetch_daily_airings(now)
            bounds = fetch.call_args.args[1]
            self.assertEqual(bounds["after"] + 1, (now.replace(hour=0) - timedelta(days=1)).timestamp())
            self.assertEqual(bounds["before"] - bounds["after"] - 1, hours * 3600)

    def test_partial_page_cannot_publish_a_shorter_list(self):
        first = {"data": {"Page": {"media": [{"id": 1}],
                                   "pageInfo": {"currentPage": 1, "hasNextPage": True}}}}
        for failure in [None, {"errors": [{"message": "unavailable"}], "data": first["data"]}]:
            with patch.object(fetcher, "make_anilist_request", side_effect=[first, failure]):
                self.assertIsNone(fetcher.fetch_current_anime(self.now))


if __name__ == "__main__":
    unittest.main()
