"""TDD tests for Variant 1 SMM Social Statistics (Zernio TikTok + Telegram + honest unconnected status)."""

from unittest.mock import AsyncMock, patch

import pytest

from app.api.deps import get_current_admin
from app.infrastructure.db.models.smm import SmmClipJobModel, SmmSettingsModel
from app.main import app


@pytest.fixture
def admin_client(client):
    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "username": "xojadevops", "role": "superadmin"}
    yield client
    app.dependency_overrides.pop(get_current_admin, None)


def test_parse_compact_count_handles_suffixes():
    from app.core.smm_stats import _parse_compact_count

    assert _parse_compact_count("7") == 7
    assert _parse_compact_count("1.2K") == 1200
    assert _parse_compact_count("2.5M") == 2500000
    assert _parse_compact_count("1 250") == 1250
    assert _parse_compact_count("") == 0


@pytest.mark.asyncio
async def test_sync_smm_social_stats_persists_tiktok_and_telegram_and_reports_unconnected(db_session, monkeypatch):
    from app.core.smm_stats import sync_smm_social_stats

    monkeypatch.setenv("ZERNIO_API_KEY", "test_zernio_key")
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    monkeypatch.delenv("META_ACCESS_TOKEN", raising=False)

    cfg = SmmSettingsModel(id=1, telegram_channel_id="@MediaPlusOfficial")
    await db_session.merge(cfg)
    job = SmmClipJobModel(
        clip_number=38,
        media_type="movie",
        movie_code="1272",
        title="Breaking Bad Clip",
        status="completed",
        platforms_status={
            "tiktok": {"enabled": True, "status": "published", "post_id": "late_121", "error": None},
            "telegram": {"enabled": True, "status": "published", "post_id": "38", "error": None},
            "youtube": {"enabled": True, "status": "published", "post_id": "yt_121", "error": None},
            "instagram": {"enabled": True, "status": "skipped", "post_id": None, "error": None},
            "facebook": {"enabled": True, "status": "published", "post_id": "Accepted", "error": None},
        },
    )
    db_session.add(job)
    await db_session.commit()

    zernio_map = {
        "late_121": {
            "views": 186,
            "likes": 8,
            "comments": 2,
            "shares": 1,
            "saves": 3,
            "completion_rate": 0.19,
        }
    }
    tg_stats = {"views": 42, "reactions": 5}

    try:
        with (
            patch("app.core.smm_stats.fetch_zernio_tiktok_stats", new=AsyncMock(return_value=zernio_map)),
            patch("app.core.smm_stats.resolve_telegram_channel_username", new=AsyncMock(return_value="MediaPlusOfficial")),
            patch("app.core.smm_stats.fetch_telegram_post_stats", new=AsyncMock(return_value=tg_stats)),
        ):
            summary = await sync_smm_social_stats(db_session, force=True)

        await db_session.refresh(job)
        assert job.platforms_status["tiktok"]["stats"]["views"] == 186
        assert job.platforms_status["tiktok"]["stats"]["likes"] == 8
        assert job.platforms_status["telegram"]["stats"]["views"] == 42
        assert job.platforms_status["telegram"]["stats"]["likes"] == 5

        assert summary["totals"]["views"] == 228
        assert summary["totals"]["likes"] == 13
        assert summary["platforms"]["tiktok"]["connected"] is True
        assert summary["platforms"]["telegram"]["connected"] is True
        assert summary["platforms"]["youtube"]["connected"] is False
        assert summary["platforms"]["instagram"]["connected"] is False
        assert summary["platforms"]["facebook"]["connected"] is False
    finally:
        await db_session.delete(job)
        await db_session.commit()


def test_smm_stats_endpoints_require_admin_and_return_summary(admin_client, client):
    app.dependency_overrides.pop(get_current_admin, None)
    unauth = client.get("/api/v1/smm/stats")
    assert unauth.status_code in (401, 403)

    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "username": "xojadevops", "role": "superadmin"}
    r = admin_client.get("/api/v1/smm/stats")
    assert r.status_code == 200
    body = r.json()
    assert "totals" in body
    assert "platforms" in body
    assert body["platforms"]["instagram"]["connected"] is False
