"""TDD tests for Unified Autopilot Slice 5: trend-aware balancer scoring."""
from __future__ import annotations


def test_compute_trend_balanced_priority_boosts_fresh_feeds_and_respects_anime_cap():
    from scraper.catalog_worker import compute_trend_balanced_priority

    counts = {"movie": 100, "series": 80, "dorama": 10, "multfilm": 10, "anime": 90}

    day_score = compute_trend_balanced_priority("trending_day", "movie", counts, anime_over_cap=False)
    top_score = compute_trend_balanced_priority("top_rated", "movie", counts, anime_over_cap=False)
    upcoming_score = compute_trend_balanced_priority("upcoming", "movie", counts, anime_over_cap=False)
    air_score = compute_trend_balanced_priority("tv_on_the_air", "series", counts, anime_over_cap=False)
    anime_capped = compute_trend_balanced_priority("trending_day", "anime", counts, anime_over_cap=True)
    anime_uncapped = compute_trend_balanced_priority("trending_day", "anime", counts, anime_over_cap=False)

    assert day_score > top_score
    assert upcoming_score > top_score
    assert air_score > top_score
    assert anime_capped < 0
    assert anime_capped < anime_uncapped
    # Deficit bucket (dorama) scores higher than over-represented bucket (movie) on same feed
    dorama_score = compute_trend_balanced_priority("trending_week", "dorama", counts, anime_over_cap=False)
    movie_score = compute_trend_balanced_priority("trending_week", "movie", counts, anime_over_cap=False)
    assert dorama_score > movie_score
