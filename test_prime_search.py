#!/usr/bin/env python3
"""Regression checks for the title cleanup used by Prime Video."""
from scripts.generate_html import create_prime_video_search_url, sanitize_prime_search_title


search_cleanup_cases = {
    "The Angel Next Door Spoils Me Rotten2": "The Angel Next Door Spoils Me Rotten",
    "The Angel Next Door Spoils Me Rotten Season2": "The Angel Next Door Spoils Me Rotten",
    "The Angel Next Door Spoils Me Rotten S2": "The Angel Next Door Spoils Me Rotten",
    "The Angel Next Door Spoils Me Rotten Season 2": "The Angel Next Door Spoils Me Rotten Season 2",
    "Go For It, Nakamura-kun!!": "Go For It, Nakamura",
    "Go For It, Nakamura - kun!!": "Go For It, Nakamura",
    "Go For It, Nakamura kun": "Go For It, Nakamura kun",
    "The strongest job is an appraiser (provisional)!": "The strongest job is an appraiser (provisional)",
}

for raw_title, expected_title in search_cleanup_cases.items():
    actual_title = sanitize_prime_search_title(raw_title)
    assert actual_title == expected_title, f"{raw_title!r}: expected {expected_title!r}, got {actual_title!r}"

assert create_prime_video_search_url("The Angel Next Door Spoils Me Rotten2", "").endswith(
    "&phrase=The+Angel+Next+Door+Spoils+Me+Rotten"
)
assert create_prime_video_search_url("", "Go For It, Nakamura-kun!!").endswith(
    "&phrase=Go+For+It%2C+Nakamura"
)
