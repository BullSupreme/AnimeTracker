#!/usr/bin/env python3
import json
import requests
from datetime import datetime, timedelta
import os
import time
try:
    from .continuation import continuation_metadata, RELATION_FIELDS
except ImportError:
    from continuation import continuation_metadata, RELATION_FIELDS
try:
    from .airing_window import TRACKER_ZONE, get_current_season, get_next_season, is_paused_past_season, tracker_now
except ImportError:
    from airing_window import TRACKER_ZONE, get_current_season, get_next_season, is_paused_past_season, tracker_now
try:
    from .content_warnings import content_metadata
except ImportError:
    from content_warnings import content_metadata

# Configuration
ANILIST_API_URL = "https://graphql.anilist.co"
TRACKED_FORMATS = ("TV", "ONA", "TV_SHORT", "SPECIAL")
CALENDAR_HISTORY_FILE = "data/calendar_history.json"
CALENDAR_HISTORY_DAYS = 30


def load_json_file(path, default):
    """Load a JSON file if it exists, otherwise return the provided default."""
    if not os.path.exists(path):
        return default

    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"Warning: Failed to load {path}: {e}")
        return default


def normalize_streaming_links(value):
    """Ensure streaming links always use the list shape expected by the site."""
    if isinstance(value, list):
        return [link for link in value if isinstance(link, dict)]
    return []


def normalize_media_trailer(value):
    """Keep supported AniList trailer metadata in a predictable shape."""
    if not isinstance(value, dict):
        return None

    trailer_id = value.get('id')
    site = value.get('site')
    if not trailer_id or not site:
        return None

    return {
        'id': str(trailer_id),
        'site': str(site).lower(),
        'thumbnail': value.get('thumbnail')
    }


def normalize_anime_entry(anime):
    """Normalize persisted/manual anime objects to the current schema."""
    normalized = dict(anime)
    normalized['streaming_links'] = normalize_streaming_links(anime.get('streaming_links'))
    normalized['trailer'] = normalize_media_trailer(anime.get('trailer'))
    return normalized


def rerank_anime(anime_list):
    """Sort anime by popularity and refresh popularity ranks after merges."""
    anime_list.sort(key=lambda x: x.get('popularity', 0), reverse=True)
    for rank, anime in enumerate(anime_list, 1):
        anime['popularity_rank'] = rank
    return anime_list


def parse_date(date_str):
    """Parse a YYYY-MM-DD date string."""
    try:
        return datetime.strptime(date_str, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def format_fuzzy_date(fuzzy_date):
    """Convert an AniList fuzzy date object to YYYY-MM-DD when possible."""
    if not fuzzy_date or not fuzzy_date.get('year'):
        return None

    month = fuzzy_date.get('month') or 1
    day = fuzzy_date.get('day') or 1
    return f"{fuzzy_date['year']}-{month:02d}-{day:02d}"


def manual_entry_is_expired(entry, today_date, recent_days=14):
    """Return True when a manual entry is too old to keep on the home page."""
    today = parse_date(today_date)
    if not today:
        return False

    end_date = parse_date(entry.get('end_date'))
    if end_date:
        return (today - end_date).days > recent_days

    dated_fields = [
        parse_date(entry.get('next_airing_date')),
        parse_date(entry.get('release_date')),
    ]
    dated_fields = [date for date in dated_fields if date]
    if not dated_fields:
        return False

    return max(dated_fields) < today - timedelta(days=recent_days)


MEDIA_FIELDS = """
    id idMal title { romaji english } averageScore episodes
    nextAiringEpisode { episode airingAt }
    coverImage { extraLarge large medium }
    trailer { id site thumbnail }
    siteUrl startDate { year month day } endDate { year month day }
    externalLinks { site url icon }
    genres isAdult tags { name rank } season seasonYear
    CONTINUATION_RELATIONS
    duration format popularity status
"""


def fetch_manual_anime_data(manual_entries):
    """Fetch current AniList records for manual entries so stale overrides age out."""
    ids = sorted({
        entry.get('id')
        for entry in manual_entries
        if isinstance(entry.get('id'), int)
    })
    if not ids:
        return None

    query = '''
    query ($ids: [Int]) {
        Page(page: 1, perPage: 50) {
            media(id_in: $ids, type: ANIME) { MEDIA_FIELDS }
        }
    }
    '''

    data = make_anilist_request(query.replace("MEDIA_FIELDS", MEDIA_FIELDS), {'ids': ids})
    if data and data.get('service_unavailable'):
        return None
    if not data or 'data' not in data:
        return None

    return {'data': {'Page': {'media': data['data']['Page']['media']}}}


def refreshed_manual_entries(manual_entries, existing_ids, today_date, now=None):
    """Refresh manual entries from AniList and return only entries still relevant."""
    pending_entries = [
        normalize_anime_entry(entry)
        for entry in manual_entries
        if entry.get('id') not in existing_ids
    ]
    if not pending_entries:
        return []

    live_data = fetch_manual_anime_data(pending_entries)
    if not live_data:
        return [
            entry for entry in pending_entries
            if not manual_entry_is_expired(entry, today_date)
        ]

    live_by_id = {
        anime.get('id'): anime
        for anime in live_data['data']['Page']['media']
    }
    processed_by_id = {
        anime.get('id'): anime
        for anime in process_anime_data(live_data, now)
    }

    refreshed_entries = []
    for entry in pending_entries:
        live_entry = live_by_id.get(entry.get('id'))
        if live_entry:
            live_end_date = format_fuzzy_date(live_entry.get('endDate'))
            live_status = live_entry.get('status')
            if live_status in {'FINISHED', 'CANCELLED'} and live_end_date:
                updated_entry = dict(entry)
                updated_entry['end_date'] = live_end_date
                if manual_entry_is_expired(updated_entry, today_date):
                    print(f"Skipped expired manual anime: {entry.get('name')} (ended {live_end_date})")
                    continue

        refreshed_entry = processed_by_id.get(entry.get('id'))
        if refreshed_entry:
            refreshed_entries.append(refreshed_entry)
        elif not manual_entry_is_expired(entry, today_date):
            refreshed_entries.append(entry)
        else:
            print(f"Skipped stale manual anime: {entry.get('name')}")

    return refreshed_entries

def make_anilist_request(query, variables, retry_count=3):
    """Makes a request to the AniList API with retries for transient errors."""
    query = query.replace('CONTINUATION_RELATIONS', RELATION_FIELDS)
    for attempt in range(retry_count):
        try:
            response = requests.post(ANILIST_API_URL, json={'query': query, 'variables': variables}, timeout=15)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.HTTPError as e:
            response = e.response
            if response is not None and response.status_code == 403:
                try:
                    error_payload = response.json()
                except ValueError:
                    error_payload = {'errors': [{'message': response.text}]}

                errors = error_payload.get('errors') or []
                if any('temporarily disabled' in (err.get('message') or '').lower() for err in errors):
                    print("AniList API is temporarily unavailable. Preserving the existing dataset.")
                    return {'service_unavailable': True, 'errors': errors}

            # Retry on 500-level errors or rate limiting
            if response.status_code >= 500 or response.status_code == 429:
                print(f"API Error ({response.status_code}). Retrying in {2**attempt}s...")
                time.sleep(2**attempt)
            else:
                print(f"HTTP Error: {e}")
                return None
        except requests.RequestException as e:
            print(f"Request Error: {e}. Retrying in {2**attempt}s...")
            time.sleep(2**attempt)
    
    print(f"Failed to fetch from AniList after {retry_count} attempts.")
    return None

def fetch_pages(query, variables, field="media"):
    """Never treat an interrupted page sequence as a complete snapshot."""
    rows = []
    page = 1
    while True:
        result = make_anilist_request(query, dict(variables, page=page, perPage=50))
        if not result or result.get("errors") or result.get("service_unavailable"):
            raise ValueError(f"AniList {field} request failed on page {page}")
        data = result["data"]["Page"]
        info = data["pageInfo"]
        if info["currentPage"] != page or not isinstance(info["hasNextPage"], bool):
            raise ValueError(f"Invalid pagination for {field} page {page}")
        rows.extend(data[field])
        if not info["hasNextPage"]:
            return rows
        page += 1


def fetch_daily_airings(now):
    # Include yesterday for missed premieres. Use local midnights across DST.
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    query = """
    query ($page: Int, $perPage: Int, $after: Int, $before: Int) {
        Page(page: $page, perPage: $perPage) {
            pageInfo { currentPage hasNextPage }
            airingSchedules(airingAt_greater: $after, airingAt_lesser: $before, sort: TIME) {
                episode airingAt media { MEDIA_FIELDS }
            }
        }
    }
    """
    return fetch_pages(query.replace("MEDIA_FIELDS", MEDIA_FIELDS), {
        "after": int((start - timedelta(days=1)).timestamp()) - 1,
        "before": int((start + timedelta(days=2)).timestamp()),
    }, "airingSchedules")


def fetch_current_anime(now=None):
    now = now or tracker_now()
    query = """
    query ($page: Int, $perPage: Int, $status: MediaStatus, $start: FuzzyDateInt,
           $end: FuzzyDateInt, $season: MediaSeason, $year: Int) {
        Page(page: $page, perPage: $perPage) {
            pageInfo { currentPage hasNextPage }
            media(status: $status, type: ANIME, format_in: [TRACKED_FORMATS],
                  sort: [POPULARITY_DESC], endDate_greater: $start, endDate_lesser: $end,
                  season: $season, seasonYear: $year) { MEDIA_FIELDS }
        }
    }
    """.replace("MEDIA_FIELDS", MEDIA_FIELDS).replace("TRACKED_FORMATS", ", ".join(TRACKED_FORMATS))
    try:
        media = fetch_pages(query, {"status": "RELEASING"})
        if not media:
            raise ValueError("No currently releasing titles returned")
        media.extend(fetch_pages(query, {
            "status": "FINISHED",
            "start": int((now - timedelta(days=15)).strftime("%Y%m%d")),
            "end": int((now + timedelta(days=3)).strftime("%Y%m%d")),
        }))
        media.extend(fetch_pages(query, {
            "status": "NOT_YET_RELEASED", "season": get_current_season(now), "year": now.year,
        }))
        by_id = {item["id"]: item for item in media}
        # A premiere can belong to next season, and nextAiringEpisode moves
        # forward as soon as the episode airs. Group same-day drops on one card.
        today = now.date().isoformat()
        for slot in fetch_daily_airings(now):
            item = slot.get("media")
            if not item or item.get("format") not in TRACKED_FORMATS:
                continue
            show = by_id.setdefault(item["id"], item)
            day = datetime.fromtimestamp(slot["airingAt"], now.tzinfo).date().isoformat()
            scheduled = show.get("scheduled_episode")
            # Sorted by time: never let yesterday displace today's or tomorrow's slot.
            if not scheduled or scheduled["date"] < today <= day:
                scheduled = show["scheduled_episode"] = {"date": day, "episodes": set()}
            if scheduled["date"] == day:
                scheduled["episodes"].add(slot["episode"])
        return {"data": {"Page": {"media": list(by_id.values())}}}
    except (KeyError, TypeError, ValueError) as exc:
        print(f"Could not fetch a complete AniList lineup: {exc}")
        return None


def fetch_upcoming_seasonal_anime(now=None):
    """Fetch upcoming seasonal anime from AniList API for the NEXT season"""
    next_season, next_year = get_next_season(now or tracker_now())
    
    query = '''
    query ($page: Int, $perPage: Int, $season: MediaSeason, $year: Int) {
        Page(page: $page, perPage: $perPage) {
            pageInfo {
                hasNextPage
                currentPage
            }
            media(status: NOT_YET_RELEASED, type: ANIME, format_in: [TRACKED_FORMATS], season: $season, seasonYear: $year, sort: [POPULARITY_DESC]) {
                id
                idMal
                title {
                    romaji
                    english
                }
                averageScore
                episodes
                coverImage {
                    extraLarge
                    large
                    medium
                }
                trailer {
                    id
                    site
                    thumbnail
                }
                siteUrl
                startDate {
                    year
                    month
                    day
                }
                season
                seasonYear
                genres
                isAdult
                tags { name rank }
                CONTINUATION_RELATIONS
                duration
                format
                popularity
                favourites
                studios {
                    nodes {
                        name
                    }
                }
            }
        }
    }
    '''
    
    try:
        query = query.replace("TRACKED_FORMATS", ", ".join(TRACKED_FORMATS))
        media = fetch_pages(query, {"season": next_season, "year": next_year})
        return {"data": {"Page": {"media": media}}}
    except (KeyError, TypeError, ValueError) as exc:
        print(f"Could not fetch the full upcoming season: {exc}")
        return None


def process_anime_data(api_data, now=None):
    """Process API data into our format"""
    if not api_data or 'data' not in api_data:
        return []
    
    processed_anime = []
    
    # Filter cutoff - only include anime from recent seasons
    now = now or tracker_now()
    today_date = now.date()
    cutoff_date = now - timedelta(days=365)
    
    # Kids anime blacklist - titles that are typically for children
    kids_anime_keywords = [
        'Maebashi Witches',
        'Shirobuta Kizoku',
        'Mashin Souzouden Wataru',
        'Crayon Shin-chan',
        'Doraemon',
        'Pokemon',
        'Pocket Monsters',
        'Beyblade',
        'Yu-Gi-Oh',
        'Digimon',
        'PreCure',
        'Pretty Cure',
        'Aikatsu',
        'PriPara',
        'Yokai Watch',
        'Hamtaro',
        'Anpanman'
    ]
    
    # Exception list for long-running anime we want to keep
    long_running_exceptions = [
        'ONE PIECE',
        'Naruto',
        'Detective Conan',
        'Boruto'
    ]
    
    for anime in api_data['data']['Page']['media']:
        scheduled = anime.get("scheduled_episode")
        if not scheduled and is_paused_past_season(anime, today_date):
            continue
        # Skip anime that started too long ago (unless it's in our exception list)
        start_year = anime.get('startDate', {}).get('year')
        anime_title = anime['title']['romaji']
        anime_title_english = anime['title'].get('english') or ''
        
        
        # Extract end date for various logic checks
        end_date = None
        if anime.get('endDate') and anime['endDate'].get('year'):
            month = anime['endDate'].get('month') or 1
            day = anime['endDate'].get('day') or 1
            end_date = f"{anime['endDate']['year']}-{month:02d}-{day:02d}"
        
        # Check if this is an exception anime
        is_exception = False
        for exception in long_running_exceptions:
            if (exception.lower() in anime_title.lower() or 
                (anime_title_english and exception.lower() in anime_title_english.lower())):
                is_exception = True
                break
        
        if start_year and start_year < cutoff_date.year and not is_exception:
            continue  # Skip this anime entirely
            
        # Skip kids anime
        
        # Check if title contains any kids anime keywords
        is_kids_anime = False
        for keyword in kids_anime_keywords:
            if (keyword.lower() in anime_title.lower() or 
                (anime_title_english and keyword.lower() in anime_title_english.lower())):
                is_kids_anime = True
                break
        
        if is_kids_anime:
            continue  # Skip kids anime
            
        # Skip low popularity anime (ONA threshold is lower since Chinese web anime have smaller global counts)
        popularity = anime.get('popularity', 0)
        anime_format = anime.get('format', '')
        pop_threshold = 2000 if anime_format == 'ONA' else 3000
        if popularity < pop_threshold:
            continue  # Skip unpopular anime
            
        # Skip short anime (less than 10 minutes per episode)
        episode_duration = anime.get('duration')
        anime_format = anime.get('format')
        
        if episode_duration and episode_duration < 10:
            continue  # Skip short format anime
        elif anime_format == 'TV_SHORT' and (not episode_duration or episode_duration < 10):
            continue  # Skip TV Short with unknown/short duration
            
        # Check if anime has a next airing episode or has aired recently
        has_next_episode = anime.get('nextAiringEpisode') is not None
        
        
        # If no next episode, check if it might be a final episode or finished series
        if not has_next_episode and not scheduled:
            # Check if this could be a final episode airing today/recently
            could_be_finale_today = False
            
            if start_year:
                start_month = anime.get('startDate', {}).get('month', 1)
                start_day = anime.get('startDate', {}).get('day', 1)
                try:
                    start_date_obj = datetime(start_year, start_month, start_day)
                    start_date_only = start_date_obj.date()
                    
                    # Calculate days since start
                    days_since_start = (today_date - start_date_only).days
                    weeks_since_start = days_since_start // 7
                    days_remainder = days_since_start % 7
                    
                    # If today is the same weekday as start date and it's been 7+ days
                    if days_remainder == 0 and days_since_start >= 7:
                        could_be_finale_today = True
                    
                    # Also check if it's within the last week (might have aired yesterday/recently)
                    if 0 <= days_since_start <= 7:
                        could_be_finale_today = True
                        
                except (ValueError, TypeError):
                    pass
            
            # For anime without next episodes, check if they're still relevant
            if not could_be_finale_today:
                # Check if anime is ending soon (within 7 days) - if so, keep it
                ending_soon = False
                if end_date:
                    try:
                        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
                        days_until_end = (end_date_obj - today_date).days
                        # If ending within a week, consider it relevant
                        if -3 <= days_until_end <= 7:  # Include anime that ended up to 3 days ago
                            ending_soon = True
                    except (ValueError, TypeError):
                        pass
                
                # Check if anime finished recently (within last 7 days)
                recently_finished = False
                recently_finished_2weeks = False
                if end_date:
                    try:
                        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
                        days_since_end = (today_date - end_date_obj).days
                        if 0 <= days_since_end <= 7:  # Finished within last week
                            recently_finished = True
                        elif 0 <= days_since_end <= 14:  # Finished within last 2 weeks
                            recently_finished_2weeks = True
                    except (ValueError, TypeError):
                        pass
                
                # If anime is neither ending soon nor recently finished, skip it
                if not ending_soon and not recently_finished and not recently_finished_2weeks:
                    continue

        # Get episode info - use nextAiringEpisode if available, otherwise estimate
        episode_number = 1
        release_date = None
        next_airing_date = None
        # Initialize next airing preservation variables
        original_next_episode = None
        original_next_date = None
        
        # Get start date first, as it's needed for the logic below
        start_date = None
        if anime.get('startDate') and anime['startDate'].get('year'):
            month = anime.get('startDate').get('month') or 1
            day = anime.get('startDate').get('day') or 1
            start_date = f"{anime['startDate']['year']}-{month:02d}-{day:02d}"
            
        if anime.get('nextAiringEpisode'):
            # Has confirmed next episode
            next_episode = anime['nextAiringEpisode']
            airing_timestamp = next_episode['airingAt']
            next_episode_number = next_episode['episode']
            
            # Convert timestamp to date objects/strings
            airing_date = datetime.fromtimestamp(airing_timestamp, now.tzinfo)
            next_airing_date_from_ts = airing_date.strftime('%Y-%m-%d')
            
            # Store the original next airing info separately (never modified)
            original_next_episode = next_episode_number
            original_next_date = next_airing_date_from_ts

            if next_episode_number == 1:
                episode_number = 1
                release_date = next_airing_date_from_ts
                next_airing_date = next_airing_date_from_ts
            else:
                # ORIGINAL LOGIC for subsequent episodes (Ep 2+)
                episode_number = next_episode_number
                release_date = next_airing_date_from_ts
                next_airing_date = next_airing_date_from_ts
                
                # Try to back-calculate for weekly shows first
                days_until_next = (airing_date.date() - today_date).days
                
                calculated_release_date = False
                if 0 < days_until_next <= 14:
                    today_weekday = today_date.weekday()
                    next_episode_weekday = airing_date.weekday()

                    if today_weekday == next_episode_weekday:
                        episode_number = episode_number - 1
                        release_date = today_date.strftime('%Y-%m-%d')
                        calculated_release_date = True
                    else:
                        # Try 1-week gap first
                        previous_ep_date = airing_date.date() - timedelta(days=7)
                        days_since_prev = (today_date - previous_ep_date).days
                        if 0 < days_since_prev <= 2:
                            episode_number = episode_number - 1
                            release_date = previous_ep_date.strftime('%Y-%m-%d')
                            calculated_release_date = True
                        # Try 2-week gap if 1-week didn't work
                        elif not calculated_release_date:
                            previous_ep_date_2w = airing_date.date() - timedelta(days=14)
                            days_since_prev_2w = (today_date - previous_ep_date_2w).days
                            if 0 < days_since_prev_2w <= 2:
                                episode_number = episode_number - 1
                                release_date = previous_ep_date_2w.strftime('%Y-%m-%d')
                                calculated_release_date = True
                
                # If we couldn't determine a weekly release, check if it's a long-running show
                if not calculated_release_date:
                    start_year = anime.get('startDate', {}).get('year')
                    start_month = anime.get('startDate', {}).get('month', 1)
                    
                    started_long_ago = False
                    if start_year:
                        try:
                            start_date_obj = datetime(start_year, start_month, 1)
                            three_months_ago = now.replace(tzinfo=None) - timedelta(days=90)
                            started_long_ago = start_date_obj < three_months_ago
                        except (ValueError, TypeError):
                            started_long_ago = False
                    
                    is_long_running = episode_number > 50
                    
                    is_exception_anime = False
                    for exception in long_running_exceptions:
                        if (exception.lower() in anime_title.lower() or 
                            (anime_title_english and exception.lower() in anime_title_english.lower())):
                            is_exception_anime = True
                            break
                    
                    if (started_long_ago or is_long_running) and not is_exception_anime:
                        release_date = None
        else:
            # No next episode data
            if anime['status'] == 'NOT_YET_RELEASED' and start_date:
                 episode_number = 1
                 release_date = start_date
                 next_airing_date = start_date
            else:
                episode_count = anime.get('episodes', 1) or 1
                
                recently_finished = False
                if end_date:
                    try:
                        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
                        days_until_end = (end_date_obj - today_date).days
                        
                        if 1 <= days_until_end <= 2:
                            episode_number = episode_count
                            release_date = today_date.strftime('%Y-%m-%d')
                            recently_finished = True
                    except (ValueError, TypeError):
                        pass
                
                if not recently_finished:
                    start_year = anime.get('startDate', {}).get('year')
                    start_month = anime.get('startDate', {}).get('month', 1)
                    
                    is_long_running = episode_count > 50
                    
                    if is_long_running:
                        episode_number = episode_count
                        release_date = None
                    else:
                        episode_number = episode_count
                        
                        if start_year and start_month:
                            try:
                                start_day = anime.get('startDate', {}).get('day') or 1
                                start_date_obj = datetime(start_year, start_month, start_day)
                                start_date_only = start_date_obj.date()
                                
                                days_since_start = (today_date - start_date_only).days
                                weeks_since_start = days_since_start // 7
                                days_remainder = days_since_start % 7
                                
                                if (days_remainder == 0 and days_since_start >= 7):
                                    expected_episode = weeks_since_start + 1
                                    if expected_episode <= episode_count:
                                        episode_number = expected_episode
                                        # Don't set release_date for today if the anime has already finished
                                        if not (end_date and end_date <= today_date.strftime('%Y-%m-%d')):
                                            release_date = today_date.strftime('%Y-%m-%d')
                                        else:
                                            release_date = None
                                    else:
                                        release_date = None
                                else:
                                    release_date = None
                            except (ValueError, TypeError):
                                release_date = None
                        else:
                            release_date = None

        # Process streaming links
        streaming_links = []
        streaming_sites = {
            'Crunchyroll', 'Funimation', 'Netflix', 'Hulu', 'Amazon Prime Video',
            'Prime Video', 'Amazon Video',
            'Disney Plus', 'HBO Max', 'VRV', 'Hidive', 'HIDIVE', 'AnimeLab', 'Wakanim',
            'Bilibili', 'iQiyi', 'Tencent Video', 'YouTube', 'Niconico',
            'AbemaTV', 'dAnime Store', 'U-NEXT', 'Muse Asia', 'OceanVeil', 'Crave',
            'Apple TV+', 'Apple TV Plus', 'Peacock'
        }
        
        site_domains = {
            'Crunchyroll': 'crunchyroll.com', 'Netflix': 'netflix.com', 'Hulu': 'hulu.com',
            'Amazon Prime Video': 'primevideo.com', 'Prime Video': 'primevideo.com',
            'Amazon Video': 'primevideo.com', 'Disney Plus': 'disneyplus.com',
            'HBO Max': 'hbomax.com', 'YouTube': 'youtube.com', 'Funimation': 'funimation.com',
            'VRV': 'vrv.co', 'Hidive': 'www.hidive.com', 'HIDIVE': 'www.hidive.com',
            'Bilibili': 'bilibili.com', 'AnimeLab': 'animelab.com', 'Wakanim': 'wakanim.tv',
            'OceanVeil': 'oceanveil.net', 'Crave': 'crave.ca', 'Apple TV+': 'tv.apple.com',
            'Apple TV Plus': 'tv.apple.com', 'Peacock': 'peacocktv.com'
        }
        
        if anime.get('externalLinks'):
            for link in anime['externalLinks']:
                site_name = link.get('site', '')
                link_url = link.get('url')
                # OceanVeil entries may omit a title URL; keep the provider link.
                if site_name.strip().casefold() == 'oceanveil':
                    site_name = 'OceanVeil'
                    link_url = 'https://oceanveil.net/'
                if site_name in streaming_sites and link_url:
                    domain = site_domains.get(site_name)
                    if not domain:
                        try:
                            from urllib.parse import urlparse
                            domain = urlparse(link_url).netloc
                            if domain.startswith('www.'):
                                domain = domain[4:]
                        except:
                            domain = link_url
                    icon_url = f"https://www.google.com/s2/favicons?domain={domain}&sz=32"
                    streaming_links.append({'site': site_name, 'url': link_url, 'icon': icon_url})
        
        episode_label = None
        if scheduled:
            numbers = sorted(scheduled["episodes"])
            episode_number = numbers[0]
            if len(numbers) > 1:
                span = (f"{numbers[0]}-{numbers[-1]}" if numbers[-1] - numbers[0] + 1 == len(numbers)
                        else ", ".join(map(str, numbers)))
                episode_label = f"Episodes {span}"
            release_date = scheduled["date"]

        # Always prioritize original next airing data when available
        final_next_airing_date = original_next_date if original_next_date is not None else next_airing_date
        final_next_episode = original_next_episode if original_next_episode is not None else episode_number
        
        # Check if recently finished (within 2 weeks)
        is_recently_finished = False
        if end_date:
            try:
                end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
                days_since_end = (today_date - end_date_obj).days
                # Mark as recently finished if ended within last 2 weeks (regardless of next episode status)
                if 0 <= days_since_end <= 14:
                    is_recently_finished = True
            except (ValueError, TypeError):
                pass
        
        processed_anime.append({
            'id': anime['id'],
            'mal_id': anime.get('idMal'),
            'name': anime['title']['romaji'],
            'english_title': anime['title'].get('english'),
            'episode': episode_number,
            **({'episode_label': episode_label} if episode_label else {}),
            **({'format': 'SPECIAL'} if anime_format == 'SPECIAL' else {}),
            'release_date': release_date,
            **({'scheduled_date': release_date} if scheduled else {}),
            'next_airing_date': final_next_airing_date,
            'next_episode_number': final_next_episode,
            'poster_url': anime['coverImage'].get('extraLarge') or anime['coverImage'].get('large') or anime['coverImage']['medium'],
            'trailer': normalize_media_trailer(anime.get('trailer')),
            'site_url': anime['siteUrl'],
            'start_date': start_date,
            'end_date': end_date,
            'streaming_links': streaming_links,
            'popularity': anime.get('popularity', 0),
            'anilist_score': anime.get('averageScore'),
            'recently_finished': is_recently_finished,
            **content_metadata(anime),
            **continuation_metadata(anime)
        })
    
    # Sort by popularity (highest first) to calculate rankings
    processed_anime.sort(key=lambda x: x['popularity'], reverse=True)
    
    # Add popularity ranking to each anime
    for rank, anime in enumerate(processed_anime, 1):
        anime['popularity_rank'] = rank
    
    return processed_anime

def process_upcoming_anime_data(api_data):
    """Process upcoming seasonal anime API data"""
    if not api_data or 'data' not in api_data:
        return []
    
    processed_anime = []
    
    # Kids anime blacklist - same as main function
    kids_anime_keywords = [
        'Maebashi Witches', 'Shirobuta Kizoku', 'Mashin Souzouden Wataru',
        'Crayon Shin-chan', 'Doraemon', 'Pokemon', 'Pocket Monsters',
        'Beyblade', 'Yu-Gi-Oh', 'Digimon', 'PreCure', 'Pretty Cure',
        'Aikatsu', 'PriPara', 'Yokai Watch', 'Hamtaro', 'Anpanman'
    ]
    
    for anime in api_data['data']['Page']['media']:
        anime_title = anime['title']['romaji']
        anime_title_english = anime['title'].get('english') or ''
        
        # Skip kids anime
        is_kids_anime = False
        for keyword in kids_anime_keywords:
            if (keyword.lower() in anime_title.lower() or 
                (anime_title_english and keyword.lower() in anime_title_english.lower())):
                is_kids_anime = True
                break
        
        if is_kids_anime:
            continue
            
        # Skip low popularity anime (less than 1000 for upcoming anime - lower threshold)
        popularity = anime.get('popularity', 0)
        if popularity < 1000:
            continue
            
        # Skip short anime (less than 10 minutes per episode)
        episode_duration = anime.get('duration')
        anime_format = anime.get('format')
        
        if episode_duration and episode_duration < 10:
            continue
        elif anime_format == 'TV_SHORT' and (not episode_duration or episode_duration < 10):
            continue
        
        # Get start date
        start_date = None
        start_date_display = "TBD"
        if anime.get('startDate') and anime['startDate'].get('year'):
            month = anime['startDate'].get('month') or 1
            day = anime['startDate'].get('day') or 1
            start_date = f"{anime['startDate']['year']}-{month:02d}-{day:02d}"
            start_date_display = start_date
        
        # Get studio info
        studios = []
        if anime.get('studios') and anime['studios'].get('nodes'):
            studios = [studio['name'] for studio in anime['studios']['nodes']]
        studio_display = ', '.join(studios[:2]) if studios else 'TBD'  # Show up to 2 studios
        
        processed_anime.append({
            'id': anime['id'],
            'mal_id': anime.get('idMal'),
            'name': anime['title']['romaji'],
            'english_title': anime['title'].get('english'),
            'episode': 1,  # First episode for upcoming anime
            'release_date': start_date_display,
            'poster_url': anime['coverImage'].get('extraLarge') or anime['coverImage'].get('large') or anime['coverImage']['medium'],
            'trailer': normalize_media_trailer(anime.get('trailer')),
            'site_url': anime['siteUrl'],
            'start_date': start_date,
            'season': anime.get('season', '').title(),
            'season_year': anime.get('seasonYear'),
            'studios': studio_display,
            'genres': anime.get('genres', []),
            **content_metadata(anime),
            **continuation_metadata(anime),
            'popularity': anime.get('popularity', 0),
            'favourites': anime.get('favourites', 0),
            'anilist_score': anime.get('averageScore'),
            'streaming_links': []  # Will be populated when anime starts airing
        })
    
    # Sort by popularity (highest first)
    processed_anime.sort(key=lambda x: x['popularity'], reverse=True)
    
    # Add popularity ranking
    for rank, anime in enumerate(processed_anime, 1):
        anime['popularity_rank'] = rank
    
    return processed_anime

def sort_other_anime(anime_list, today_date, tomorrow_date):
    """Sort other anime based on air dates"""
    other_anime = []
    recently_finished_anime = []
    today = datetime.strptime(today_date, '%Y-%m-%d').date()
    
    for anime in anime_list:
        # Skip anime that are in today or tomorrow sections
        if anime.get('release_date') == today_date or anime.get('release_date') == tomorrow_date:
            continue

        # Check if this is a recently finished anime
        if anime.get('recently_finished', False):
            recently_finished_anime.append(anime)
        else:
            # Add anime to other section
            other_anime.append(anime)
    
    # Sort other anime by priority
    def get_sort_priority(anime):
        release_date = anime.get('release_date')
        if not release_date:
            return (3, 0)  # Ongoing anime - medium priority, sorted by popularity rank
        
        try:
            air_date = datetime.strptime(release_date, '%Y-%m-%d').date()
            days_diff = (air_date - today).days
            
            if days_diff == 2:  # Airs in 2 days (day after tomorrow)
                return (0, anime.get('popularity_rank', 999))  # Highest priority
            elif days_diff == 3:  # Airs in 3 days
                return (1, anime.get('popularity_rank', 999))  # Second highest priority
            elif 4 <= days_diff <= 6:  # Airs in 4-6 days
                return (2, anime.get('popularity_rank', 999))  # Third priority
            elif days_diff >= 7:  # Airs in 7+ days (first episodes)
                return (4, anime.get('popularity_rank', 999))  # Lower priority
            elif days_diff == -1:  # Aired yesterday
                return (4, anime.get('popularity_rank', 999))  # Lower priority
            else:  # Other cases
                return (3, anime.get('popularity_rank', 999))  # Medium priority
        except (ValueError, TypeError):
            return (3, anime.get('popularity_rank', 999))  # Medium priority for invalid dates
    
    other_anime.sort(key=get_sort_priority)
    
    # Sort recently finished anime by end date (most recent first)
    recently_finished_anime.sort(key=lambda x: x.get('end_date', ''), reverse=True)
    
    return other_anime, recently_finished_anime

def load_calendar_history():
    """Load persisted calendar history if available."""
    if not os.path.exists(CALENDAR_HISTORY_FILE):
        return []

    try:
        with open(CALENDAR_HISTORY_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError) as e:
        print(f"Warning: Failed to load calendar history: {e}")
        return []

def update_calendar_history(anime_list, today_date, history_days=CALENDAR_HISTORY_DAYS):
    """Persist a rolling window of calendar entries for past release dates."""
    today = datetime.strptime(today_date, '%Y-%m-%d').date()
    window_start = today - timedelta(days=history_days)
    history_by_key = {}

    def parse_date(date_str):
        try:
            return datetime.strptime(date_str, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            return None

    def snapshot_from_anime(anime, release_date, episode_override=None):
        snapshot = {
            'id': anime.get('id'),
            'mal_id': anime.get('mal_id'),
            'name': anime.get('name'),
            'english_title': anime.get('english_title'),
            'episode': episode_override if episode_override is not None else anime.get('episode'),
            **({'episode_label': anime['episode_label']} if anime.get('episode_label')
               and release_date == anime.get('release_date') else {}),
            'release_date': release_date,
            'next_airing_date': anime.get('next_airing_date'),
            'next_episode_number': anime.get('next_episode_number'),
            'poster_url': anime.get('poster_url'),
            'trailer': normalize_media_trailer(anime.get('trailer')),
            'site_url': anime.get('site_url'),
            'start_date': anime.get('start_date'),
            'end_date': anime.get('end_date'),
            'streaming_links': anime.get('streaming_links', []),
            'popularity': anime.get('popularity', 0),
            'anilist_score': anime.get('anilist_score'),
            'recently_finished': anime.get('recently_finished', False),
            'popularity_rank': anime.get('popularity_rank'),
            **content_metadata(anime),
            **continuation_metadata(anime)
        }
        return snapshot

    def add_history_entry(anime, release_date, episode_override=None):
        parsed_date = parse_date(release_date)
        if not parsed_date or parsed_date < window_start or parsed_date > today:
            return

        anime_key = anime.get('id') or anime.get('name')
        if anime_key is None:
            return

        history_by_key[f"{anime_key}|{release_date}"] = snapshot_from_anime(
            anime,
            release_date,
            episode_override=episode_override
        )

    for entry in load_calendar_history():
        release_date = entry.get('release_date')
        parsed_date = parse_date(release_date)
        anime_key = entry.get('id') or entry.get('name')
        if parsed_date and anime_key is not None and window_start <= parsed_date <= today:
            history_by_key[f"{anime_key}|{release_date}"] = entry

    for anime in anime_list:
        release_date = anime.get('release_date')
        if release_date:
            add_history_entry(anime, release_date)

        # Specials do not follow a weekly cadence.
        if anime.get('format') == 'SPECIAL':
            continue

        reference_date = parse_date(release_date)
        reference_episode = anime.get('episode')

        if not reference_date or reference_date > today or not isinstance(reference_episode, int):
            next_airing_date = parse_date(anime.get('next_airing_date'))
            next_episode_number = anime.get('next_episode_number')
            if next_airing_date and next_airing_date > today and isinstance(next_episode_number, int) and next_episode_number > 1:
                reference_date = next_airing_date - timedelta(days=7)
                reference_episode = next_episode_number - 1

        while reference_date and reference_episode and reference_episode > 0 and reference_date >= window_start:
            if reference_date <= today:
                add_history_entry(anime, reference_date.strftime('%Y-%m-%d'), episode_override=reference_episode)
            reference_date -= timedelta(days=7)
            reference_episode -= 1

    calendar_history = sorted(
        history_by_key.values(),
        key=lambda entry: (entry.get('release_date', ''), entry.get('name', ''))
    )

    with open(CALENDAR_HISTORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(calendar_history, f, ensure_ascii=False, indent=2)

    print(f"Saved {len(calendar_history)} calendar history entries")
    return calendar_history

def main():
    """Main function to fetch and process anime data"""
    print("Fetching anime data from AniList API...")
    
    # Create data directory if it doesn't exist
    os.makedirs('data', exist_ok=True)
    
    # Fetch data from API
    now = tracker_now()
    api_data = fetch_current_anime(now)
    if not api_data:
        raise SystemExit(
            "Anime update failed: AniList live data is unavailable. "
            "Existing data was preserved; no fresh daily lineup was generated."
        )
    
    # Process the data
    processed_data = process_anime_data(api_data, now)
    if not processed_data:
        raise SystemExit(
            "Anime update failed: the processed dataset is empty. "
            "Existing data was preserved; no fresh daily lineup was generated."
        )

    print(f"Processed {len(processed_data)} anime")
    
    today = now.date().isoformat()
    tomorrow = (now.date() + timedelta(days=1)).isoformat()
    
    # Merge manual_anime.json entries (anime too obscure to be auto-fetched)
    manual_path = 'data/manual_anime.json'
    if os.path.exists(manual_path):
        manual_entries = load_json_file(manual_path, [])
        existing_ids = {a.get('id') for a in processed_data}
        added_entries = refreshed_manual_entries(manual_entries, existing_ids, today, now)
        added = len(added_entries)
        processed_data.extend(added_entries)
        if added:
            print(f"Merged {added} manual anime entries")

    rerank_anime(processed_data)

    # Sort other anime with custom logic after manual entries have been merged
    other_anime_sorted, recently_finished_sorted = sort_other_anime(processed_data, today, tomorrow)

    # Complete all required requests before replacing any snapshot files.
    next_season, next_year = get_next_season(now)
    upcoming_api_data = fetch_upcoming_seasonal_anime(now)
    if not upcoming_api_data:
        raise SystemExit("Incomplete upcoming season. Existing data was preserved.")
    scheduled_ids = {a['id'] for a in processed_data if a.get('scheduled_date')}
    upcoming_anime = [a for a in process_upcoming_anime_data(upcoming_api_data)
                      if a['id'] not in scheduled_ids]
    for day in (today, tomorrow):
        titles = [a['name'] for a in processed_data if a.get('release_date') == day]
        print(f"{day} ({TRACKER_ZONE}): {len(titles)} releases: {', '.join(titles)}")

    update_calendar_history(processed_data, today)

    # Save processed data
    with open('data/anime_data.json', 'w', encoding='utf-8') as f:
        json.dump(processed_data, f, ensure_ascii=False, indent=2)
    
    # Save other anime sorted data
    with open('data/other_anime_sorted.json', 'w', encoding='utf-8') as f:
        json.dump(other_anime_sorted, f, ensure_ascii=False, indent=2)
    
    # Save recently finished anime data
    with open('data/recently_finished_anime.json', 'w', encoding='utf-8') as f:
        json.dump(recently_finished_sorted, f, ensure_ascii=False, indent=2)
    
    with open('data/upcoming_seasonal_anime.json', 'w', encoding='utf-8') as f:
        json.dump(upcoming_anime, f, ensure_ascii=False, indent=2)
    
    # Save metadata
    metadata = {
        'last_updated': now.isoformat(),
        'total_anime': len(processed_data),
        'total_upcoming_anime': len(upcoming_anime),
        'current_season': get_current_season(now),
        'next_season': next_season,
        'next_season_year': next_year,
        'today_date': today,
        'tomorrow_date': tomorrow
    }
    
    with open('data/metadata.json', 'w', encoding='utf-8') as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
    
    print(f"Data saved to data/ directory")
    print(f"Last updated: {metadata['last_updated']}")
    print(f"Next season: {next_season.title()} {next_year}")

if __name__ == '__main__':
    main()
