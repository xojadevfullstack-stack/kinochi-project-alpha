"""TDD tests for Slice 1: TMDb ongoing metadata + channel_announcements model & migration."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest


def test_resolve_series_status_from_meta():
    from scraper.telethon_moderator_pipeline import resolve_series_status_from_meta

    assert resolve_series_status_from_meta({"tmdb_status": "Ended", "in_production": False}) == "completed"
    assert resolve_series_status_from_meta({"tmdb_status": "Canceled", "in_production": False}) == "completed"
    assert resolve_series_status_from_meta({"tmdb_status": "Returning Series", "in_production": True}) == "ongoing"
    assert resolve_series_status_from_meta({"tmdb_status": "Ended", "in_production": True}) == "ongoing"
    assert resolve_series_status_from_meta({"series_status": "completed"}) == "completed"
    assert resolve_series_status_from_meta({}) == "ongoing"


@pytest.mark.asyncio
async def test_tmdb_get_details_tv_exposes_status_and_air_dates():
    from app.infrastructure.external.tmdb_client import TMDbClient

    client = TMDbClient(api_key="dummy-test-key")
    tv_ru = {
        "id": 1429,
        "name": "Атака титанов",
        "original_name": "進撃の巨人",
        "first_air_date": "2013-04-07",
        "last_air_date": "2023-11-05",
        "status": "Ended",
        "in_production": False,
        "overview": "Описание",
        "genres": [{"id": 16, "name": "Мультфильм"}],
        "seasons": [{"season_number": 1, "name": "Сезон 1", "episode_count": 25}],
        "vote_average": 8.7,
        "vote_count": 6000,
        "translations": {"translations": []},
        "videos": {"results": []},
        "credits": {"crew": [], "cast": []},
        "external_ids": {},
    }
    tv_en = {
        "name": "Attack on Titan",
        "poster_path": "/aot.jpg",
        "credits": {"crew": [], "cast": []},
    }

    with patch("app.infrastructure.external.tmdb_client.get_cache", new=AsyncMock(return_value=None)), \
         patch("app.infrastructure.external.tmdb_client.set_cache", new=AsyncMock()), \
         patch.object(client, "_request_with_retry", new=AsyncMock(side_effect=[tv_ru, tv_en])):
        details = await client.get_details(1429, content_type="tv")

    assert details is not None
    assert details["tmdb_status"] == "Ended"
    assert details["in_production"] is False
    assert details["last_air_date"] == "2023-11-05"
    assert details["first_air_date"] == "2013-04-07"


@pytest.mark.asyncio
async def test_channel_announcement_model_persists_in_db(db_session):
    from app.infrastructure.db.models.channel_announcement import ChannelAnnouncementModel

    now = datetime.now(timezone.utc)
    ann = ChannelAnnouncementModel(
        media_type="series",
        media_id=101,
        season_number=1,
        episode_numbers=[1, 2, 3],
        last_episode_code="4003",
        status="pending",
        scheduled_at=now,
    )
    db_session.add(ann)
    await db_session.commit()
    await db_session.refresh(ann)

    assert ann.id is not None
    assert ann.episode_numbers == [1, 2, 3]
    assert ann.status == "pending"
    assert ann.last_episode_code == "4003"
