"""TDD tests for Unified Autopilot Slice 3: Vision consensus retry_later, low-RAM relay, and SMM >=480p guard."""
from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.translation import MovieTranslationModel


def test_classify_vision_outcome_separates_publish_retry_later_and_reject():
    from scraper.autopilot_vision_gate import classify_vision_outcome

    assert classify_vision_outcome(True, None) == "publish"
    # Transient outages / 429 / unconfirmed strict frames MUST retry_later (never discard valid media)
    assert classify_vision_outcome(False, "vision_unavailable: HTTP 429 RESOURCE_EXHAUSTED") == "retry_later"
    assert classify_vision_outcome(False, "vision_unavailable: timeout") == "retry_later"
    assert classify_vision_outcome(False, "Vision Strict Identity Unconfirmed (4 frames): inconclusive") == "retry_later"
    # Confirmed mismatches MUST reject
    assert classify_vision_outcome(False, "Vision Mismatch (4 frames): Kutilgan 'The Boys', lekin kadrda 'Supernatural'") == "reject"
    assert classify_vision_outcome(False, "Vision Episode Mismatch (4 frames): S1E1 vs S1E6") == "reject"
    assert classify_vision_outcome(False, "Vision Season Mismatch (4 frames): S1 vs S2") == "reject"


def test_low_ram_relay_blocks_noforwards_and_enforces_ram_and_size_caps(monkeypatch):
    from scraper.low_ram_relay import build_low_ram_transfer_kwargs, validate_relay_eligibility

    kw = build_low_ram_transfer_kwargs()
    assert kw["connection_count"] == 1
    assert kw["part_size_kb"] <= 512

    monkeypatch.delenv("LOW_RAM_RELAY_MAX_MB", raising=False)
    ok, reason = validate_relay_eligibility(forwards_allowed=False, file_size_bytes=100_000_000, free_ram_mb=250.0)
    assert (ok, reason) == (False, "noforwards_blocked")

    ok, reason = validate_relay_eligibility(forwards_allowed=True, file_size_bytes=100_000_000, free_ram_mb=85.0)
    assert (ok, reason) == (False, "low_memory")

    ok, reason = validate_relay_eligibility(forwards_allowed=True, file_size_bytes=900 * 1024 * 1024, free_ram_mb=250.0)
    assert (ok, reason) == (False, "exceeds_relay_cap")

    ok, reason = validate_relay_eligibility(forwards_allowed=True, file_size_bytes=0, free_ram_mb=250.0)
    assert (ok, reason) == (False, "empty_file")

    ok, reason = validate_relay_eligibility(forwards_allowed=True, file_size_bytes=250 * 1024 * 1024, free_ram_mb=220.0)
    assert (ok, reason) == (True, "ok")


@pytest.mark.asyncio
async def test_smm_auto_pick_excludes_ts_camrip_and_240p_sources(setup_test_db, engine):
    from scraper.smm_worker import auto_pick_catalog_movie

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as db:
        await db.execute(text("DELETE FROM movie_translations WHERE movie_id IN (SELECT id FROM movies WHERE tmdb_id IN (9901, 9902))"))
        await db.execute(text("DELETE FROM movies WHERE tmdb_id IN (9901, 9902)"))

        ts_movie = MovieModel(
            title="High Rated TS Leak",
            tmdb_id=9901,
            code="9901",
            publish_status="published",
            imdb_rating=9.5,
            release_year=2026,
            genres="Jangari",
        )
        hd_movie = MovieModel(
            title="Clean HD Movie",
            tmdb_id=9902,
            code="9902",
            publish_status="published",
            imdb_rating=8.0,
            release_year=2025,
            genres="Jangari",
        )
        db.add_all([ts_movie, hd_movie])
        await db.flush()
        db.add(MovieTranslationModel(movie_id=ts_movie.id, language="O'zbekcha", quality="TS", storage_channel_message_id=101))
        db.add(MovieTranslationModel(movie_id=hd_movie.id, language="O'zbekcha", quality="720p", storage_channel_message_id=102))
        await db.commit()

        try:
            picked = await auto_pick_catalog_movie(db, include_series=False)
            assert picked is not None
            assert picked.movie_code == "9902"
        finally:
            await db.execute(text("DELETE FROM smm_clip_jobs WHERE movie_code IN ('9901', '9902')"))
            await db.execute(text("DELETE FROM movie_translations WHERE movie_id IN (SELECT id FROM movies WHERE tmdb_id IN (9901, 9902))"))
            await db.execute(text("DELETE FROM movies WHERE tmdb_id IN (9901, 9902)"))
            await db.commit()
