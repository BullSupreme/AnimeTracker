"""Shared release clock and season boundaries for the tracker."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TRACKER_ZONE = "America/New_York"
SEASONS = ("WINTER", "SPRING", "SUMMER", "FALL")


def tracker_now():
    return datetime.now(ZoneInfo(TRACKER_ZONE))


def get_current_season(now):
    return SEASONS[(now.month - 1) // 3]


def get_next_season(now):
    quarter = (now.month - 1) // 3
    return SEASONS[(quarter + 1) % 4], now.year + (quarter == 3)


def is_paused_past_season(anime, today):
    if anime.get("scheduled_date") in ((today + timedelta(days=offset)).isoformat() for offset in (-1, 0, 1)):
        return False
    status = anime.get('status')
    next_episode = anime.get('nextAiringEpisode') or {}
    episode_number = next_episode.get('episode', anime.get('next_episode_number'))
    # Older snapshots may lack status; only infer ongoing when episodes already aired.
    if status != 'RELEASING' and not (
            status is None and isinstance(episode_number, int) and episode_number > 1):
        return False

    next_date = None
    timestamp = next_episode.get('airingAt')
    if isinstance(timestamp, (int, float)):
        try:
            next_date = datetime.fromtimestamp(timestamp, ZoneInfo(TRACKER_ZONE)).date()
        except (ValueError, OverflowError, OSError):
            return False
    else:
        try:
            next_date = date.fromisoformat(anime.get('next_airing_date') or '')
        except (TypeError, ValueError):
            return False

    next_month = ((today.month - 1) // 3 + 1) * 3 + 1
    next_season = date(today.year + 1, 1, 1) if next_month == 13 else date(today.year, next_month, 1)
    return next_date > next_season - timedelta(days=1)
