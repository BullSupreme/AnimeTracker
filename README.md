<h1 align="center">
  <img src="assets/brand/anime-tracker-favicon.png" width="48" alt=""><br>
  AnimeTracker
</h1>

<p align="center">
  See what airs today, catch up on missed episodes, and plan next season.
</p>

<p align="center">
  <a href="https://bullsupreme.github.io/AnimeTracker/"><img alt="Open AnimeTracker" src="https://img.shields.io/badge/Open_tracker-2563eb?style=for-the-badge&amp;logo=githubpages&amp;logoColor=white"></a>
  <a href="https://github.com/BullSupreme/AnimeTracker/actions/workflows/update-anime-data.yml"><img alt="Daily release update status" src="https://img.shields.io/github/actions/workflow/status/BullSupreme/AnimeTracker/update-anime-data.yml?branch=main&amp;style=for-the-badge&amp;label=Releases&amp;logo=githubactions&amp;logoColor=white&amp;labelColor=202b41"></a>
  <a href="https://github.com/BullSupreme/AnimeTracker/actions/workflows/update-all-anime-catalog.yml"><img alt="Monthly catalog update status" src="https://img.shields.io/github/actions/workflow/status/BullSupreme/AnimeTracker/update-all-anime-catalog.yml?branch=main&amp;style=for-the-badge&amp;label=Catalog&amp;logo=githubactions&amp;logoColor=white&amp;labelColor=202b41"></a>
  <a href="https://anilist.co/"><img alt="Data from AniList" src="https://img.shields.io/badge/Data-AniList-0284c7?style=for-the-badge&amp;logo=anilist&amp;logoColor=white&amp;labelColor=202b41"></a>
</p>

<p align="center">
  <a href="https://bullsupreme.github.io/AnimeTracker/">Today's releases</a> &nbsp;·&nbsp;
  <a href="https://bullsupreme.github.io/AnimeTracker/#calendar">Calendar</a> &nbsp;·&nbsp;
  <a href="https://bullsupreme.github.io/AnimeTracker/all-anime.html">All Anime</a>
</p>

[![Today's releases with episode numbers, streaming links, and the Last 7 days sidebar](assets/screenshots/tracker-releases.jpg)](https://bullsupreme.github.io/AnimeTracker/)

## Follow the season

**Missed a day?** Open **Last 7 days** and select a date to see its full lineup without leaving the list. Turn on the heart filter to show just your favorites in the lineup.

- **Today's and tomorrow's releases** include episode numbers, streaming links and trailers when available. Choose a grid, compact list, table or poster wall.
- **Seasonal highlights** mark sequels and returning shows. Animated borders highlight the 15 most popular titles in each season. Gold marks your favorites.
- **Between seasons**, check what finished in the last two weeks and preview the next season with its countdown.
- **[All Anime](https://bullsupreme.github.io/AnimeTracker/all-anime.html)** lets you search and sort across seasons. Open a title for AniList and MyAnimeList ratings, score history from its original season, and community recommendations where available.

## Your release calendar

Browse the full schedule in **All Anime** or switch to **Favorites Only** to see just your picks. Select a day to open its lineup. The tracker keeps 30 days of release history, even as the upcoming schedule changes.

[![December release calendar with All Anime selected and the Last 7 days sidebar open](assets/screenshots/tracker-calendar.jpg)](https://bullsupreme.github.io/AnimeTracker/#calendar)

### Back up your favorites

Select the heart on any show to save it. The tracker and catalog share one list across seasons in the same browser profile. No account is required, and favorites have no scheduled expiration.

**Save Favorites** downloads a JSON file with your entire list, including shows outside the current season. **Import** merges a backup with your existing picks and skips duplicates. Back up before clearing site data or switching browsers or devices.

## How updates work

GitHub Pages serves the generated HTML, CSS and JavaScript. Two GitHub Actions workflows refresh the data from AniList. Both can also be run manually from the **Actions** tab.

| Workflow | Schedule (UTC) | What changes |
| --- | --- | --- |
| [Update Anime Data](.github/workflows/update-anime-data.yml) | Daily at 08:00 and 20:00 | Refreshes releases and calendar history, then rebuilds the tracker and catalog pages. |
| [Update All Anime Catalog](.github/workflows/update-all-anime-catalog.yml) | First of each month at 06:00 | Updates the catalog incrementally and rebuilds All Anime. |

[Update AniWave Links](.github/workflows/update-aniwave.yml) runs Mondays at 06:23 UTC, or manually from Actions. It checks airing and upcoming listings, keeps previously matched links, and updates only [the link list](data/aniwave_links.js). The AniWave button searches by English title (main title if unavailable) unless a direct series link has been matched.

If AniWave moves, change the domain in `ANIWAVE_HOME` in [js/aniwave.js](js/aniwave.js), keeping `/home`. Both pages and the weekly job use that address.

## Run locally

The generated pages are included in the repository. From the project root, start a local server with Python:

```bash
python -m http.server 8000 --bind 127.0.0.1
```

Open [the local tracker](http://127.0.0.1:8000/). Local favorites are separate from GitHub Pages favorites. Use a JSON backup to transfer them.

<details>
<summary>Refresh data and rebuild the pages</summary>

The workflows use Python 3.11. Install the dependencies once:

```bash
python -m pip install -r requirements.txt
```

Refresh the seasonal schedule and regenerate the pages:

```bash
python scripts/fetch_anime_data.py
python scripts/generate_html.py
python scripts/generate_all_anime_html.py
```

To refresh the catalog itself, run:

```bash
python scripts/fetch_all_anime.py
python scripts/generate_all_anime_html.py
```

Use `python scripts/fetch_all_anime.py --full` only when rebuilding the entire catalog. To change page markup, edit the [tracker generator](scripts/generate_html.py) or [catalog generator](scripts/generate_all_anime_html.py) so the next refresh keeps your changes.

</details>
