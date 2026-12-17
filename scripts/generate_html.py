#!/usr/bin/env python3
import html as html_lib
import json
from datetime import datetime, timedelta
import os
import re
try:
    from .recent_days import build_recent_days
except ImportError:
    from recent_days import build_recent_days
try:
    from .airing_window import is_paused_past_season
except ImportError:
    from airing_window import is_paused_past_season
try:
    from .season_countdown import season_start, countdown_label
except ImportError:
    from season_countdown import season_start, countdown_label
try:
    from .continuation import continuation_html, get_continuation_badges
except ImportError:
    from continuation import continuation_html, get_continuation_badges
try:
    from .content_warnings import content_warning_html
except ImportError:
    from content_warnings import content_warning_html
try:
    from .season_rankings import build_season_rankings, rarity_attrs
except ImportError:
    from season_rankings import build_season_rankings, rarity_attrs

NINE_ANIME_SEARCH_BASE = "https://9anime.me.uk/"
PRIME_VIDEO_SEARCH_BASE = "https://www.primevideo.com/region/na/search/ref=atv_nb_sug"
PRIME_VIDEO_ICON = "https://www.google.com/s2/favicons?domain=primevideo.com&sz=32"
ICON_BASE = "assets/icons"


def is_prime_streaming_link(link):
    site = str(link.get('site') or '').lower()
    url = str(link.get('url') or '').lower()
    return 'prime' in site or 'amazon' in site or 'primevideo' in url or 'amazon.' in url


def choose_streaming_search_title(anime_name, english_title):
    title = english_title or anime_name
    if anime_name and english_title:
        english_lower = str(english_title).lower()
        name_lower = str(anime_name).lower()
        if english_lower.startswith(f"{name_lower}:"):
            title = anime_name
    return title or ""


def create_prime_video_search_url(anime_name, english_title):
    search_title = sanitize_9anime_search_title(choose_streaming_search_title(anime_name, english_title))
    if not search_title:
        return ""

    from urllib.parse import urlencode
    return f"{PRIME_VIDEO_SEARCH_BASE}?{urlencode({'ie': 'UTF8', 'phrase': search_title})}"


def normalize_streaming_links(value, anime_name="", english_title=""):
    """Ensure streaming links always use the list shape expected by the UI."""
    if not isinstance(value, list):
        return []

    normalized = []
    for link in value:
        if not isinstance(link, dict):
            continue

        link_copy = dict(link)
        if is_prime_streaming_link(link_copy):
            prime_url = create_prime_video_search_url(anime_name, english_title)
            if prime_url:
                link_copy['site'] = 'Prime Video'
                link_copy['url'] = prime_url
                link_copy['icon'] = PRIME_VIDEO_ICON

        normalized.append(link_copy)
    return normalized


def normalize_media_trailer(value):
    """Ensure trailer data is usable before rendering a poster player."""
    if not isinstance(value, dict):
        return None

    trailer_id = value.get('id')
    site = value.get('site')
    if not trailer_id or not site:
        return None

    site = str(site).lower()
    if site not in {'youtube', 'dailymotion'}:
        return None

    return {
        'id': str(trailer_id),
        'site': site,
        'thumbnail': value.get('thumbnail')
    }


def normalize_anime_list(anime_list):
    """Normalize anime objects loaded from disk."""
    normalized = []
    for anime in anime_list or []:
        anime_copy = dict(anime)
        anime_copy['streaming_links'] = normalize_streaming_links(
            anime.get('streaming_links'),
            anime.get('name', ''),
            anime.get('english_title', ''),
        )
        anime_copy['trailer'] = normalize_media_trailer(anime.get('trailer'))
        normalized.append(anime_copy)
    return normalized


def escape_attr(value):
    return html_lib.escape("" if value is None else str(value), quote=True)


def trailer_data_attrs(anime):
    attrs = rarity_attrs(anime.get('season_ranking'))
    trailer = normalize_media_trailer(anime.get('trailer'))
    if not trailer:
        return attrs
    return attrs + (
        f' data-trailer-site="{escape_attr(trailer["site"])}"'
        f' data-trailer-id="{escape_attr(trailer["id"])}"'
    )


def build_trailer_overlay(anime):
    warnings = content_warning_html(anime) + continuation_html(anime)
    trailer = normalize_media_trailer(anime.get('trailer'))
    if not trailer:
        return warnings

    title = anime.get('english_title') or anime.get('name') or 'anime'
    return warnings + f"""
                                <button class="trailer-play-btn" type="button" aria-label="Play trailer for {escape_attr(title)}">
                                    <span class="trailer-play-icon"></span>
                                </button>"""


def icon_img(name, label="", extra_class=""):
    classes = "ui-icon"
    if extra_class:
        classes += f" {extra_class}"
    alt = escape_attr(label)
    return f'<img class="{classes}" src="{ICON_BASE}/{escape_attr(name)}.png" alt="{alt}" loading="lazy">'


def build_recent_days_ui(days, rankings, manual_links, custom_links, nine_links):
    buttons, panels = [], []
    for offset, day in enumerate(days):
        day_date = datetime.strptime(day['date'], '%Y-%m-%d')
        label = 'Today' if offset == 0 else 'Yesterday' if offset == 1 else day_date.strftime('%A')
        heading = f'{label} - {day_date.strftime("%b %d, %Y")}'
        posters = ''.join(f'<img src="{escape_attr(a.get("poster_url", ""))}" alt="" loading="lazy">'
                          for a in day['anime'][:4])
        remainder = len(day['anime']) - 4
        if remainder > 0:
            posters += f'<span class="recent-day-more">+{remainder}</span>'
        if not day['anime']:
            posters = '<span class="recent-day-empty">No saved releases</span>'
        buttons.append(f'''<button class="recent-day-button" type="button" data-recent-day="{day['date']}"
            data-day-title="{escape_attr(heading)}" aria-expanded="false" aria-controls="recent-lineup-{day['date']}"
            aria-label="{escape_attr(heading)}: {len(day['anime'])} anime">
            <span class="recent-day-label"><strong>{label}</strong><small>{day_date.strftime('%b %d')}</small></span>
            <span class="recent-day-posters">{posters}</span></button>''')
        cards = []
        for anime in day['anime']:
            anime = dict(anime, season_ranking=rankings.get(anime['id']))
            anime['continuation_badges'] = get_continuation_badges(anime, day_date.date())
            name = anime.get('name') or ''
            english = anime.get('english_title') or ''
            site = anime.get('site_url') or f'https://anilist.co/anime/{anime["id"]}'
            link = custom_links.get(name) or site
            nine = find_9anime_link(name, english, nine_links)
            nine_button = f'<a href="{escape_attr(nine)}" target="_blank" rel="noopener noreferrer" class="nine-anime-btn">9anime</a>' if nine else ''
            streams = normalize_streaming_links(anime.get('streaming_links'), name, english)
            streams += normalize_streaming_links(manual_links.get(name), name, english)
            seen = set()
            stream_html = ''
            for stream in streams:
                if not stream.get('url') or stream.get('site') in seen:
                    continue
                seen.add(stream.get('site'))
                stream_html += (f'<a href="{escape_attr(stream["url"])}" target="_blank" rel="noopener noreferrer"'
                                f' data-tooltip="{escape_attr(stream.get("site"))}" class="streaming-link">'
                                f'<img src="{escape_attr(stream.get("icon"))}" alt="{escape_attr(stream.get("site"))}"></a>')
            stream_html = f'<div class="streaming-links-overlay">{stream_html}</div>' if stream_html else ''
            english_html = f'<div class="anime-english-title">{html_lib.escape(english)}</div>' if english else ''
            ranking = anime.get('season_ranking') or {}
            rank = ranking.get('rank') or anime.get('popularity_rank')
            rank_badge = (f'<div class="popularity-rank-badge" data-tooltip="Season popularity rank #{rank}">#{rank}</div>') if rank else ''
            cards.append('\n'.join(line.rstrip() for line in f'''<div class="anime-card other-anime-card recent-lineup-card" data-name="{escape_attr(name)}"
                data-anime-id="{anime['id']}" data-link="{escape_attr(link)}" data-site-url="{escape_attr(site)}"
                data-release="{day['date']}" data-poster="{escape_attr(anime.get('poster_url'))}"{trailer_data_attrs(anime)}>
                <div class="card-image-wrapper">
                    <img class="anime-poster" src="{escape_attr(anime.get('poster_url'))}" alt="{escape_attr(name)} poster" loading="lazy">
                    {build_trailer_overlay(anime)}
                    <div class="card-overlay"><button class="favorite-btn" type="button" data-anime-id="{anime['id']}" aria-label="Favorite {escape_attr(name)}"><span class="favorite-icon" aria-hidden="true"></span></button>{rank_badge}</div>
                    <div class="custom-link-badge" style="display:none"><span class="custom-favicon"></span></div>
                    {stream_html}</div>
                <div class="card-info">{english_html}<h3 class="anime-title">{html_lib.escape(name)}</h3>
                    <div class="episode-info"><span class="episode-badge">Episode {escape_attr(anime.get('episode') or '?')}</span>
                        <a href="{escape_attr(site)}" target="_blank" rel="noopener noreferrer" class="main-link-btn">anilist.co</a>{nine_button}
                    </div>
                </div>
            </div>'''.splitlines()))
        content = '<div class="anime-grid recent-day-grid">' + ''.join(cards) + '</div>' if cards else '<p class="recent-day-no-data">No releases saved for this day.</p>'
        panels.append(f'<section id="recent-lineup-{day["date"]}" data-recent-lineup="{day["date"]}" hidden>{content}</section>')
    return ('''<button id="recent-days-toggle" class="recent-days-toggle" type="button" aria-expanded="false" aria-controls="recent-days-rail">Last 7 days</button>
        <aside id="recent-days-rail" class="recent-days-rail" aria-label="Recent seven days" hidden><h2>Recently aired</h2>'''
        + ''.join(buttons) + '''</aside>
        <section id="recent-day-popup" class="recent-day-popup" role="dialog" aria-modal="false" aria-labelledby="recent-day-title" hidden>
            <div class="recent-day-popup-header"><h2 id="recent-day-title">Day lineup</h2><button class="recent-day-close" type="button" aria-label="Close day lineup">Close</button></div>'''
        + ''.join(panels) + '</section>')


def normalize_title(title):
    """Normalize anime title for fuzzy matching"""
    if not title:
        return ""
    # Remove common variations and normalize
    title = title.lower()
    # Remove special characters and extra spaces
    title = title.replace("'", "").replace(":", "").replace("-", " ")
    title = " ".join(title.split())  # Normalize whitespace
    return title

def sanitize_9anime_search_title(title):
    """Clean AniList titles that produce poor 9anime search results."""
    if not title:
        return ""

    search_title = " ".join(str(title).split())

    def strip_trailing_symbols(value):
        return re.sub(r"""[\s!"#$%&'*+,./:;<=>?@^_`{|}~\\-]+$""", "", value).strip()

    search_title = strip_trailing_symbols(search_title)

    # Remove dashed Japanese honorifics only when they are the final title suffix.
    search_title = re.sub(
        r"(?i)\s*-\s*(?:kun|chan|san|sama|senpai|sensei|dono)$",
        "",
        search_title,
    ).strip()

    search_title = strip_trailing_symbols(search_title)

    # Remove glued final season markers like "Season2", "S2", "Part2", or "Cour2".
    search_title = re.sub(
        r"(?i)(?:^|\s)(?:s|season|series|part|cour)\d+(?:st|nd|rd|th)?$",
        "",
        search_title,
    ).strip()

    # For odd AniList titles like "Rotten2", keep the word and remove the glued number.
    search_title = re.sub(r"(?i)(?<=[a-z])\d+(?:st|nd|rd|th)?$", "", search_title).strip()

    return strip_trailing_symbols(search_title)

def create_9anime_search_url(english_title):
    """Create a 9anime.me.uk search URL from the title."""
    if not english_title:
        return ""

    search_title = sanitize_9anime_search_title(english_title)
    if not search_title:
        return ""

    from urllib.parse import urlencode
    return f"{NINE_ANIME_SEARCH_BASE}?{urlencode({'s': search_title})}"

def normalize_9anime_url(url):
    """Map legacy 9anime domains to the current base domain."""
    if not url:
        return ""
    for legacy_base in ("https://9animetv.to/", "https://9anime.to/"):
        if url.startswith(legacy_base):
            return url.replace(legacy_base, NINE_ANIME_SEARCH_BASE, 1)
    return url

def find_9anime_link(anime_name, english_title, nine_anime_links):
    """Find 9anime link using fuzzy title matching, fallback to search URL"""
    # Try exact match first (original and English titles)
    for title in [anime_name, english_title]:
        if title and title in nine_anime_links:
            return normalize_9anime_url(nine_anime_links[title])

    # Normalize titles for fuzzy matching
    normalized_anime = normalize_title(anime_name)
    normalized_english = normalize_title(english_title) if english_title else ""

    # Try fuzzy matching on all 9anime link keys
    for link_title, link_url in nine_anime_links.items():
        normalized_link = normalize_title(link_title)

        # Check if normalized titles match
        if normalized_anime == normalized_link or normalized_english == normalized_link:
            return normalize_9anime_url(link_url)

        # Check if one title contains the other (for partial matches)
        # This helps with "Boku no Hero Academia" vs "My Hero Academia"
        if (normalized_anime and normalized_link and
            (normalized_anime in normalized_link or normalized_link in normalized_anime)):
            # Additional check: ensure they share significant words
            words_anime = set(normalized_anime.split())
            words_link = set(normalized_link.split())
            # Remove common filler words
            filler_words = {'the', 'a', 'an', 'and', 'or', 'of', 'to', 'in', 'is', 'are', 'was', 'were'}
            words_anime -= filler_words
            words_link -= filler_words

            # If they share at least 60% of words, consider it a match
            if words_anime and words_link:
                intersection = len(words_anime & words_link)
                union = len(words_anime | words_link)
                if intersection / union >= 0.6:
                    return normalize_9anime_url(link_url)

    # Fallback: Create a 9anime search URL — prefer English title, fall back to Japanese
    search_title = english_title or anime_name
    if search_title:
        return create_9anime_search_url(search_title)

    return ""

def load_data():
    """Load anime data and metadata"""
    try:
        with open('data/anime_data.json', 'r', encoding='utf-8') as f:
            anime_data = normalize_anime_list(json.load(f))
        
        with open('data/other_anime_sorted.json', 'r', encoding='utf-8') as f:
            other_anime_sorted = normalize_anime_list(json.load(f))
        
        with open('data/metadata.json', 'r', encoding='utf-8') as f:
            metadata = json.load(f)
        
        # Load upcoming seasonal anime
        upcoming_anime = []
        upcoming_path = 'data/upcoming_seasonal_anime.json'
        if os.path.exists(upcoming_path):
            with open(upcoming_path, 'r', encoding='utf-8') as f:
                upcoming_anime = normalize_anime_list(json.load(f))
        
        # Load manual streaming links
        manual_streaming_links = {}
        manual_streaming_path = 'data/manual_streaming_links.json'
        if os.path.exists(manual_streaming_path):
            with open(manual_streaming_path, 'r', encoding='utf-8') as f:
                manual_streaming_links = json.load(f)
        
        # Load recently finished anime
        recently_finished_anime = []
        recently_finished_path = 'data/recently_finished_anime.json'
        if os.path.exists(recently_finished_path):
            with open(recently_finished_path, 'r', encoding='utf-8') as f:
                recently_finished_anime = normalize_anime_list(json.load(f))

        # Load calendar history
        calendar_history = []
        calendar_history_path = 'data/calendar_history.json'
        if os.path.exists(calendar_history_path):
            with open(calendar_history_path, 'r', encoding='utf-8') as f:
                calendar_history = normalize_anime_list(json.load(f))

        # Load 9anime links
        nine_anime_links = {}
        nine_anime_path = 'data/9anime_links.json'
        if os.path.exists(nine_anime_path):
            with open(nine_anime_path, 'r', encoding='utf-8') as f:
                nine_anime_links = json.load(f)

        return anime_data, other_anime_sorted, metadata, upcoming_anime, manual_streaming_links, recently_finished_anime, calendar_history, nine_anime_links
    except FileNotFoundError as e:
        print(f"Data file not found: {e}")
        return [], [], {}, [], {}, [], [], {}

def get_season_icon(season):
    """Get icon asset name for a given season."""
    season_icons = {
        'SPRING': 'spring',
        'SUMMER': 'summer',
        'FALL': 'fall',
        'AUTUMN': 'fall',
        'WINTER': 'winter'
    }
    return season_icons.get(season.upper(), 'theater')

def filter_recently_finished(anime_list, today_date, days=14):
    """Keep only anime that finished within the recent window."""
    try:
        today = datetime.strptime(today_date, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return anime_list

    filtered = []
    for anime in anime_list:
        end_date = anime.get('end_date')
        if not end_date:
            continue

        try:
            end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
        except (TypeError, ValueError):
            continue

        days_since_end = (today - end_date_obj).days
        if 0 <= days_since_end <= days:
            filtered.append(anime)

    filtered.sort(key=lambda x: x.get('end_date', ''), reverse=True)
    return filtered

def generate_html():
    """Generate static HTML file"""
    anime_data, other_anime_sorted, metadata, upcoming_anime, manual_streaming_links, recently_finished_anime, calendar_history, nine_anime_links = load_data()
    today_date = metadata.get('today_date', datetime.now().strftime('%Y-%m-%d'))
    airing_today = datetime.strptime(today_date, '%Y-%m-%d').date()
    # Apply the same rule to saved snapshots, including after a failed API refresh.
    anime_data = [anime for anime in anime_data if not is_paused_past_season(anime, airing_today)]
    other_anime_sorted = [anime for anime in other_anime_sorted if not is_paused_past_season(anime, airing_today)]
    catalog_path = 'data/all_anime_catalog.json'
    season_rankings = {}
    if os.path.exists(catalog_path):
        with open(catalog_path, encoding='utf-8') as f:
            season_rankings = build_season_rankings(json.load(f))
        for anime in anime_data + other_anime_sorted + recently_finished_anime + upcoming_anime:
            anime['season_ranking'] = season_rankings.get(anime['id'])
    
    
    if not anime_data:
        print("No anime data found")
        return

    # Build a map of anime_id -> 9anime URL for use in JS modal
    nine_anime_by_id = {}
    for anime in anime_data + other_anime_sorted + recently_finished_anime:
        aid = anime.get('id')
        if aid:
            url = find_9anime_link(anime.get('name', ''), anime.get('english_title', ''), nine_anime_links)
            if url:
                nine_anime_by_id[str(aid)] = url

    for anime in anime_data + other_anime_sorted + recently_finished_anime + upcoming_anime:
        anime['continuation_badges'] = get_continuation_badges(anime, datetime.strptime(today_date, '%Y-%m-%d').date())
    tomorrow_date = metadata.get('tomorrow_date', (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d'))
    last_updated = metadata.get('last_updated', datetime.now().isoformat())
    recently_finished_anime = filter_recently_finished(recently_finished_anime, today_date)
    
    # Load custom links if they exist
    custom_links = {}
    if os.path.exists('data/custom_links.json'):
        with open('data/custom_links.json', 'r', encoding='utf-8') as f:
            custom_links = json.load(f)

    recent_days = build_recent_days(calendar_history, anime_data + other_anime_sorted + recently_finished_anime, today_date)
    recent_days_html = build_recent_days_ui(recent_days, season_rankings, manual_streaming_links, custom_links, nine_anime_links)
    
    html_content = f"""<!DOCTYPE html>
<html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Anime Tracker</title>
        <link rel="stylesheet" href="css/style.css">
        <link rel="stylesheet" href="css/brand.css">
        <link rel="icon" href="assets/brand/anime-tracker-favicon.png" type="image/png" sizes="64x64">
        <link rel="stylesheet" href="css/season-rarity.css">
        <link rel="stylesheet" href="css/content-warnings.css">
        <link rel="stylesheet" href="css/continuation.css">
        <link rel="stylesheet" href="css/recent-days.css">
    </head>
    <body>
        <header>
            <div class="header-left">
                <h1 class="site-brand"><img src="assets/brand/anime-tracker-mascot.png" alt="AnimeTracker" width="2172" height="724"></h1>
            </div>
            <nav class="nav-tabs">
                <button class="nav-tab active" data-tab="list">{icon_img('list', 'List')} List View</button>
                <button class="nav-tab" data-tab="calendar">{icon_img('calendar', 'Calendar')} Calendar</button>
                <button class="nav-tab" onclick="window.location.href='all-anime.html'">{icon_img('clapper', 'All anime')} All Anime</button>
            </nav>
            <div class="header-right">
                <div class="anime-count">({len(anime_data)} anime)</div>
            </div>
        </header>
        <main>
            <!-- List View Section -->
            <div id="list-view" class="tab-content active">
                <div class="time-section">
                    <h2 class="section-title section-title-controls">
                        <div class="filter-controls">
                            <button class="list-tab active" data-list-tab="all">{icon_img('clapper', 'All')} Anime</button>
                            <button class="list-tab" data-list-tab="favorites"><span class="favorite-icon favorite-icon-gold" aria-hidden="true"></span> Only</button>
                        </div>
                        <div class="section-title-left">
                            <span class="section-icon">{icon_img('sparkle', 'Today')}</span>
                            Today's Releases
                            <span class="date-label">{today_date}</span>
                        </div>
                        <div class="layout-controls">
                            <label for="layout-selector">Layout:</label>
                            <select id="layout-selector" class="layout-selector">
                                <option value="grid">Grid View</option>
                                <option value="compact">Compact List</option>
                                <option value="table">Table View</option>
                                <option value="poster">Poster Wall</option>
                            </select>
                        </div>
                    </h2>
                    <div class="anime-grid today-grid">
"""
    
    # Add today's releases
    for anime in anime_data:
        # Include anime if release_date is today OR if end_date is today (for final episodes)
        if anime.get('release_date') == today_date or anime.get('end_date') == today_date:
            custom_link = custom_links.get(anime['name'], anime['site_url'])
            link_domain = custom_link.split('//')[1].split('/')[0] if '//' in custom_link else 'anilist.co'

            # Get manual streaming links if they exist
            manual_links = normalize_streaming_links(
                manual_streaming_links.get(anime['name'], []),
                anime.get('name', ''),
                anime.get('english_title', ''),
            )
            all_streaming_links = anime.get('streaming_links', []) + manual_links

            # Remove duplicates based on site name
            seen_sites = set()
            unique_links = []
            for link in all_streaming_links:
                if link['site'] not in seen_sites:
                    seen_sites.add(link['site'])
                    unique_links.append(link)

            # Build streaming links HTML
            streaming_links_html = ""
            if unique_links:
                streaming_links_html = '<div class="streaming-links-overlay">'
                for link in unique_links:
                    streaming_links_html += f'<a href="{link["url"]}" target="_blank" data-tooltip="{link["site"]}" class="streaming-link"><img src="{link["icon"]}" alt="{link["site"]}"></a>'
                streaming_links_html += '</div>'

            html_content += f"""                        <div class="anime-card today-card" data-name="{escape_attr(anime['name'])}" data-link="{escape_attr(custom_link)}" data-anime-id="{anime['id']}" data-release="{escape_attr(anime.get('release_date', ''))}" data-site-url="{escape_attr(anime['site_url'])}" data-poster="{escape_attr(anime['poster_url'])}"{trailer_data_attrs(anime)}>
                            <div class="card-image-wrapper">
                                <img class="anime-poster" src="{escape_attr(anime['poster_url'])}" alt="{escape_attr(anime['name'])} poster">
                                {build_trailer_overlay(anime)}
                                <div class="card-overlay">
                                    <button class="favorite-btn" data-anime-id="{anime['id']}">
                                        <span class="favorite-icon" aria-hidden="true"></span>
                                    </button>
                                    <div class="popularity-rank-badge" data-tooltip="Popularity rank #{anime['popularity_rank']} • {anime['popularity']:,} users tracking">
                                        #{anime['popularity_rank']}
                                    </div>
                                </div>
                                <div class="custom-link-badge" style="display: none;">
                                    <span class="custom-favicon"></span>
                                </div>
                                {streaming_links_html}
                            </div>
                            <div class="card-info">"""

            if anime.get('english_title'):
                html_content += f"""                                <div class="anime-english-title">{anime['english_title']}</div>"""

            # Check if 9anime link exists for Today's section
            nine_anime_url = find_9anime_link(anime['name'], anime.get('english_title'), nine_anime_links)
            nine_anime_button = ''
            if nine_anime_url:
                nine_anime_button = f"""
                                    <a href="{nine_anime_url}" target="_blank" class="nine-anime-btn">
                                        9anime
                                    </a>"""

            html_content += f"""                                <h3 class="anime-title">{anime['name']}</h3>
                                <div class="episode-info">
                                    <span class="episode-badge">Episode {anime['episode']}</span>
                                    <a href="{custom_link}" target="_blank" class="main-link-btn">
                                        {link_domain}
                                    </a>{nine_anime_button}
                                </div>
                            </div>
                        </div>"""
    
    html_content += f"""                    </div>
                </div>
                <div class="time-section">
                    <h2 class="section-title">
                        <span class="section-icon">{icon_img('calendar', 'Tomorrow')}</span>
                        Tomorrow's Releases
                    <span class="date-label">{tomorrow_date}</span>
                    </h2>
                    <div class="anime-grid tomorrow-grid">
"""
    
    # Add tomorrow's releases
    for anime in anime_data:
        # Include anime if release_date is tomorrow OR if end_date is tomorrow (for final episodes)
        if anime.get('release_date') == tomorrow_date or anime.get('end_date') == tomorrow_date:
            custom_link = custom_links.get(anime['name'], anime['site_url'])
            link_domain = custom_link.split('//')[1].split('/')[0] if '//' in custom_link else 'anilist.co'

            # Get manual streaming links if they exist
            manual_links = normalize_streaming_links(
                manual_streaming_links.get(anime['name'], []),
                anime.get('name', ''),
                anime.get('english_title', ''),
            )
            all_streaming_links = anime.get('streaming_links', []) + manual_links

            # Remove duplicates based on site name
            seen_sites = set()
            unique_links = []
            for link in all_streaming_links:
                if link['site'] not in seen_sites:
                    seen_sites.add(link['site'])
                    unique_links.append(link)

            # Build streaming links HTML
            streaming_links_html = ""
            if unique_links:
                streaming_links_html = '<div class="streaming-links-overlay">'
                for link in unique_links:
                    streaming_links_html += f'<a href="{link["url"]}" target="_blank" data-tooltip="{link["site"]}" class="streaming-link"><img src="{link["icon"]}" alt="{link["site"]}"></a>'
                streaming_links_html += '</div>'

            # Add special class if 4+ streaming links
            many_links_class = " many-streaming-links" if len(unique_links) >= 4 else ""

            html_content += f"""                        <div class="anime-card tomorrow-card{many_links_class}" data-name="{escape_attr(anime['name'])}" data-link="{escape_attr(custom_link)}" data-anime-id="{anime['id']}" data-release="{escape_attr(anime.get('release_date', ''))}" data-site-url="{escape_attr(anime['site_url'])}" data-poster="{escape_attr(anime['poster_url'])}"{trailer_data_attrs(anime)}>
                            <div class="card-image-wrapper">
                                <img class="anime-poster" src="{escape_attr(anime['poster_url'])}" alt="{escape_attr(anime['name'])} poster">
                                {build_trailer_overlay(anime)}
                                <div class="card-overlay">
                                    <button class="favorite-btn" data-anime-id="{anime['id']}">
                                        <span class="favorite-icon" aria-hidden="true"></span>
                                    </button>
                                    <div class="popularity-rank-badge" data-tooltip="Popularity rank #{anime['popularity_rank']} • {anime['popularity']:,} users tracking">
                                        #{anime['popularity_rank']}
                                    </div>
                                </div>
                                <div class="custom-link-badge" style="display: none;">
                                    <span class="custom-favicon"></span>
                                </div>
                                {streaming_links_html}
                            </div>
                            <div class="card-info">"""

            if anime.get('english_title'):
                html_content += f"""                                <div class="anime-english-title">{anime['english_title']}</div>"""

            # Check if 9anime link exists for Tomorrow's section
            nine_anime_url = find_9anime_link(anime['name'], anime.get('english_title'), nine_anime_links)
            nine_anime_button = ''
            if nine_anime_url:
                nine_anime_button = f"""
                                    <a href="{nine_anime_url}" target="_blank" class="nine-anime-btn">
                                        9anime
                                    </a>"""

            html_content += f"""                                <h3 class="anime-title">{anime['name']}</h3>
                                <div class="episode-info">
                                    <span class="episode-badge">Episode {anime['episode']}</span>
                                    <a href="{custom_link}" target="_blank" class="main-link-btn">
                                        {link_domain}
                                    </a>{nine_anime_button}
                                </div>
                            </div>
                        </div>"""
    
    html_content += """                    </div>
                </div>"""
    
    # Add other seasonal anime section with current season icon
    current_season = metadata.get('current_season', 'Spring').title()
    current_season_year = datetime.strptime(today_date, '%Y-%m-%d').year
    current_season_icon = get_season_icon(current_season)
    
    html_content += f"""                <div class="time-section">
                    <h2 class="section-title">
                        <span class="section-icon">{icon_img(current_season_icon, current_season)}</span>
                        {current_season} {current_season_year} Anime
                
                    </h2>
                    <div class="anime-grid other-grid">
"""
    
    # Pre-group anime by date so each date gets exactly one banner
    from collections import OrderedDict
    groups_by_date = OrderedDict()
    for anime in other_anime_sorted:
        card_date = anime.get('next_airing_date') or anime.get('release_date') or ''
        if card_date not in groups_by_date:
            groups_by_date[card_date] = []
        groups_by_date[card_date].append(anime)

    # Add other anime (sorted), grouped by release date for visual banding
    group_index = 0
    for card_date, anime_group in groups_by_date.items():
        group_label = card_date if card_date else ''
        html_content += f'                        <div class="day-group day-group-{group_index % 2}" data-date="{group_label}">'
        group_index += 1
        for anime in anime_group:
            custom_link = custom_links.get(anime['name'], anime['site_url'])
            link_domain = custom_link.split('//')[1].split('/')[0] if '//' in custom_link else 'anilist.co'

            # Build streaming links HTML
            streaming_links_html = ""
            streaming_link_count = 0
            if anime.get('streaming_links'):
                streaming_links_html = '<div class="streaming-links-overlay">'
                for link in anime.get('streaming_links', []):
                    streaming_links_html += f'<a href="{link["url"]}" target="_blank" data-tooltip="{link["site"]}" class="streaming-link"><img src="{link["icon"]}" alt="{link["site"]}"></a>'
                    streaming_link_count += 1
                streaming_links_html += '</div>'

            # Add special class if 4+ streaming links
            many_links_class = " many-streaming-links" if streaming_link_count >= 4 else ""

            html_content += f"""                        <div class="anime-card other-anime-card{many_links_class}" data-name="{escape_attr(anime['name'])}" data-link="{escape_attr(custom_link)}" data-anime-id="{anime['id']}" data-release="{escape_attr(anime.get('release_date', ''))}" data-site-url="{escape_attr(anime['site_url'])}" data-poster="{escape_attr(anime['poster_url'])}"{trailer_data_attrs(anime)}>
                            <div class="card-image-wrapper">
                                <img class="anime-poster" src="{escape_attr(anime['poster_url'])}" alt="{escape_attr(anime['name'])} poster">
                                {build_trailer_overlay(anime)}
                                <div class="card-overlay">
                                    <button class="favorite-btn" data-anime-id="{anime['id']}">
                                        <span class="favorite-icon" aria-hidden="true"></span>
                                    </button>
                                    <div class="popularity-rank-badge" data-tooltip="Popularity rank #{anime['popularity_rank']} • {anime['popularity']:,} users tracking">
                                        #{anime['popularity_rank']}
                                    </div>
                                </div>
                                <div class="custom-link-badge" style="display: none;">
                                    <span class="custom-favicon"></span>
                                </div>
                                {streaming_links_html}
                            </div>
                            <div class="card-info">"""

            if anime.get('english_title'):
                html_content += f"""                                <div class="anime-english-title">{anime['english_title']}</div>"""

            # Use next airing date if available, otherwise use release date
            next_airing = anime.get('next_airing_date')
            next_episode_num = anime.get('next_episode_number', anime['episode'])
            if next_airing:
                release_date_display = f"Next: {next_airing}"
                episode_display = f"Episode {next_episode_num}"
            else:
                release_date_display = anime.get('release_date', 'Ongoing')
                episode_display = f"Episode {anime['episode']}"

            # Check if 9anime link exists for Other Anime section
            nine_anime_url = find_9anime_link(anime['name'], anime.get('english_title'), nine_anime_links)
            nine_anime_button = ''
            if nine_anime_url:
                nine_anime_button = f"""
                                    <a href="{nine_anime_url}" target="_blank" class="nine-anime-btn">
                                        9anime
                                    </a>"""

            html_content += f"""                                <h3 class="anime-title">{anime['name']}</h3>
                                <div class="episode-info">
                                    <span class="episode-badge">{episode_display}</span>
                                    <a href="{custom_link}" target="_blank" class="main-link-btn">
                                        {link_domain}
                                    </a>{nine_anime_button}
                                    <span class="release-date">{release_date_display}</span>
                                </div>
                            </div>
                        </div>"""
        html_content += '                        </div>'  # close day group
    
    html_content += """                    </div>
                </div>"""

    # Add recently finished anime section if we have data
    if recently_finished_anime:
        html_content += f"""                <div class="time-section recently-finished-section">
                    <h2 class="section-title">
                        <span class="section-icon">{icon_img('check', 'Finished')}</span>
                        Recently Finished (Last 2 Weeks)
                    </h2>
                    <div class="anime-grid recently-finished-grid">
"""
        
        # Add recently finished anime
        for anime in recently_finished_anime:
            custom_link = custom_links.get(anime['name'], anime['site_url'])
            link_domain = custom_link.split('//')[1].split('/')[0] if '//' in custom_link else 'anilist.co'

            # Display the total episodes and end date
            total_episodes = anime.get('episode', '?')
            end_date_display = f"Finished: {anime.get('end_date', 'Unknown')}"

            # Get manual streaming links if they exist
            manual_links = normalize_streaming_links(
                manual_streaming_links.get(anime['name'], []),
                anime.get('name', ''),
                anime.get('english_title', ''),
            )
            all_streaming_links = anime.get('streaming_links', []) + manual_links

            # Remove duplicates based on site name
            seen_sites = set()
            unique_links = []
            for link in all_streaming_links:
                if link['site'] not in seen_sites:
                    seen_sites.add(link['site'])
                    unique_links.append(link)

            # Build streaming links HTML
            streaming_links_html = ""
            if unique_links:
                streaming_links_html = '<div class="streaming-links-overlay">'
                for link in unique_links:
                    streaming_links_html += f'<a href="{link["url"]}" target="_blank" data-tooltip="{link["site"]}" class="streaming-link"><img src="{link["icon"]}" alt="{link["site"]}"></a>'
                streaming_links_html += '</div>'

            html_content += f"""                        <div class="anime-card recently-finished-card" data-name="{escape_attr(anime['name'])}" data-link="{escape_attr(custom_link)}" data-anime-id="{anime['id']}" data-release="{escape_attr(anime.get('end_date', ''))}" data-site-url="{escape_attr(anime['site_url'])}" data-poster="{escape_attr(anime['poster_url'])}"{trailer_data_attrs(anime)}>
                            <div class="card-image-wrapper">
                                <img class="anime-poster" src="{escape_attr(anime['poster_url'])}" alt="{escape_attr(anime['name'])} poster">
                                {build_trailer_overlay(anime)}
                                <div class="card-overlay">
                                    <button class="favorite-btn" data-anime-id="{anime['id']}">
                                        <span class="favorite-icon" aria-hidden="true"></span>
                                    </button>
                                    <div class="popularity-rank-badge" data-tooltip="Popularity rank #{anime['popularity_rank']} • {anime['popularity']:,} users tracking">
                                        #{anime['popularity_rank']}
                                    </div>
                                </div>
                                <div class="custom-link-badge" style="display: none;">
                                    <span class="custom-favicon"></span>
                                </div>
                                {streaming_links_html}
                            </div>
                            <div class="card-info">"""

            if anime.get('english_title'):
                html_content += f"""                                <div class="anime-english-title">{anime['english_title']}</div>"""

            # Check if 9anime link exists for Recently Finished section
            nine_anime_url = find_9anime_link(anime['name'], anime.get('english_title'), nine_anime_links)
            nine_anime_button = ''
            if nine_anime_url:
                nine_anime_button = f"""
                                    <a href="{nine_anime_url}" target="_blank" class="nine-anime-btn">
                                        9anime
                                    </a>"""

            html_content += f"""                                <h3 class="anime-title">{anime['name']}</h3>
                                <div class="episode-info">
                                    <span class="episode-badge">Total: {total_episodes} Episodes</span>
                                    <a href="{custom_link}" target="_blank" class="main-link-btn">
                                        {link_domain}
                                    </a>{nine_anime_button}
                                    <span class="release-date">{end_date_display}</span>
                                </div>
                            </div>
                        </div>"""
        
        html_content += """                    </div>
                </div>"""
    
    # Add upcoming seasonal anime section if we have data
    if upcoming_anime:
        next_season = metadata.get('next_season', 'Summer').title()
        next_season_year = metadata.get('next_season_year', 2025)
        season_icon = get_season_icon(next_season)
        start = season_start(next_season, next_season_year)
        countdown = (f'<span class="season-countdown" data-season-start="{start.isoformat()}"'
                     f' title="Calendar season starts {start.isoformat()}; individual premiere dates vary">'
                     f'{countdown_label(start)}</span>') if start else ''
        
        html_content += f"""                <div class="time-section next-seasonal-section">
                    <h2 class="section-title">
                        <span class="section-icon">{icon_img(season_icon, next_season)}</span>
                        Next Seasonal Anime ({next_season} {next_season_year})
                        {countdown}
                    </h2>
                    <div class="anime-grid upcoming-grid">
"""
        
        # Add all upcoming anime with show more functionality
        for i, anime in enumerate(upcoming_anime):
            # Add visibility class for items beyond the first 20
            visibility_class = "" if i < 20 else " hidden-upcoming"
            
            html_content += f"""                        <div class="anime-card upcoming-card{visibility_class}" data-name="{escape_attr(anime['name'])}" data-link="{escape_attr(anime['site_url'])}" data-anime-id="{anime['id']}" data-release="{escape_attr(anime.get('release_date', 'TBD'))}" data-site-url="{escape_attr(anime['site_url'])}" data-poster="{escape_attr(anime['poster_url'])}"{trailer_data_attrs(anime)}>
                            <div class="card-image-wrapper">
                                <img class="anime-poster" src="{escape_attr(anime['poster_url'])}" alt="{escape_attr(anime['name'])} poster">
                                {build_trailer_overlay(anime)}
                                <div class="card-overlay">
                                    <button class="favorite-btn" data-anime-id="{anime['id']}">
                                        <span class="favorite-icon" aria-hidden="true"></span>
                                    </button>
                                    <div class="popularity-rank-badge" data-tooltip="Upcoming popularity rank #{anime['popularity_rank']} • {anime['popularity']:,} users tracking">
                                        #{anime['popularity_rank']}
                                    </div>
                                </div>
                            </div>
                            <div class="card-info">"""
            
            if anime.get('english_title'):
                html_content += f"""                                <div class="anime-english-title">{anime['english_title']}</div>"""

            # Check if 9anime link exists for Upcoming Anime section
            nine_anime_url = find_9anime_link(anime['name'], anime.get('english_title'), nine_anime_links)
            nine_anime_button = ''
            if nine_anime_url:
                nine_anime_button = f"""
                                    <a href="{nine_anime_url}" target="_blank" class="nine-anime-btn">
                                        9anime
                                    </a>"""

            html_content += f"""                                <h3 class="anime-title">{anime['name']}</h3>
                                <div class="episode-info">
                                    <span class="episode-badge">Episode 1</span>
                                    <a href="{anime['site_url']}" target="_blank" class="main-link-btn">
                                        anilist.co
                                    </a>{nine_anime_button}
                                    <span class="release-date">{anime.get('release_date', 'TBD')}</span>
                                </div>
                                <div class="anime-details">
                                    <div class="studio-info">{anime.get('studios', 'TBD')}</div>
                                </div>
                            </div>
                        </div>"""
        
        # Add show more button if there are more than 20 anime
        if len(upcoming_anime) > 20:
            html_content += f"""                    </div>
                    <div class="show-more-container">
                        <button class="show-more-btn" id="show-more-upcoming" data-target="upcoming">
                            <span class="show-more-text">Show More ({len(upcoming_anime) - 20} more)</span>
                            <span class="show-less-text" style="display: none;">Show Less</span>
                            <span class="show-more-icon" aria-hidden="true"></span>
                        </button>
                    </div>
                </div>"""
        else:
            html_content += """                    </div>
                </div>"""
    
    html_content += """            </div>
            <!-- Calendar View Section -->
            <div id="calendar-view" class="tab-content">
                <div class="calendar-controls">
                    <button class="calendar-tab active" data-calendar-tab="all">All Anime</button>
                    <button class="calendar-tab" data-calendar-tab="favorites">Favorites Only</button>
                </div>
                <div class="calendar-container">
                    <div class="calendar-grid" id="calendar-all">
                    <!-- Calendar will be populated by JavaScript -->
                    </div>
                    <div class="calendar-grid" id="calendar-favorites" style="display: none;">
                    <!-- Favorites calendar will be populated by JavaScript -->
                    </div>
                </div>
            </div>
        </main>
        """ + recent_days_html + """
        <!-- Expanded Anime Modal -->
        <div id="anime-modal" class="modal">
            <div class="modal-content">
                <button class="modal-close">&times;</button>
                <div class="modal-body">
                <!-- Modal content will be populated by JavaScript -->
                </div>
            </div>
        </div>
        <!-- Context Menu -->
        <div id="context-menu" class="context-menu">
            <div class="context-item" id="edit-link">
                <span class="context-icon">""" + icon_img('play', 'Link') + """</span>
                Edit Link            
            </div>
            <div class="context-separator"></div>
            <div class="context-item" id="copy-main-title">
                <span class="context-icon">""" + icon_img('list', 'Main title') + """</span>
                Copy: Main Title
            </div>
            <div class="context-item" id="copy-english-title">
                <span class="context-icon">""" + icon_img('calendar', 'English title') + """</span>
                Copy: English Title
            </div>
        </div>
        <!-- Footer with last updated info -->
        <footer style="text-align: center; padding: 2rem; color: var(--text-secondary); font-size: 0.875rem;">
            Last updated: """ + last_updated.split('T')[0] + """ at """ + last_updated.split('T')[1][:8] + """ UTC
        </footer>
        <!-- Pass anime data to JavaScript -->
        <script>
            window.animeData = """ + json.dumps(anime_data) + """;
            window.upcomingAnime = """ + json.dumps(upcoming_anime) + """;
            window.otherAnime = """ + json.dumps(other_anime_sorted) + """;
            window.recentlyFinished = """ + json.dumps(recently_finished_anime) + """;
            window.calendarHistory = """ + json.dumps(calendar_history) + """;
            window.nineAnimeUrls = """ + json.dumps(nine_anime_by_id) + """;
            window.customLinks = """ + json.dumps(custom_links) + """;
            window.todayDate = \"""" + today_date + """\";
            window.tomorrowDate = \"""" + tomorrow_date + """\";
        </script>
        <script src="js/favorites.js"></script>
        <script src="js/script.js"></script>
        <script src="js/season-countdown.js"></script>
        <script src="js/recent-days.js"></script>
    </body>
</html>"""
    
    # Write the HTML file
    with open('index.html', 'w', encoding='utf-8') as f:
        f.write(html_content)
    
    print("Generated index.html successfully")

def main():
    """Main function"""
    generate_html()

if __name__ == '__main__':
    main()
