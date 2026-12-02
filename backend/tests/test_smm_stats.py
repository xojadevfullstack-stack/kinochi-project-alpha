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


def test_extract_movie_code_from_caption():
    from app.core.smm_stats import _extract_movie_code_from_caption

    assert _extract_movie_code_from_caption("🎬 Zo'r sahna\n🔑 Kino kodi: #3968\n#kino #uzbekkino") == "3968"
    assert _extract_movie_code_from_caption("🎬 Kod: PJH3KH\n#kino") == "PJH3KH"
    assert _extract_movie_code_from_caption("#kino #uzbekkino #serial") is None


@pytest.mark.asyncio
async def test_sync_make_router_stats_updates_fb_and_ig_by_movie_code(db_session, monkeypatch):
    from app.core.smm_stats import sync_smm_social_stats

    monkeypatch.setenv("MAKE_FACEBOOK_WEBHOOK_URL", "https://hook.eu2.make.com/fb_test")
    monkeypatch.setenv("MAKE_WEBHOOK_URL", "https://hook.eu2.make.com/ig_test")
    monkeypatch.delenv("ZERNIO_API_KEY", raising=False)
    monkeypatch.delenv("BOT_TOKEN", raising=False)

    job = SmmClipJobModel(
        clip_number=42,
        media_type="movie",
        movie_code="3968",
        title="Spider-Man",
        status="completed",
        platforms_status={
            "facebook": {"enabled": True, "status": "published", "post_id": "Accepted", "error": None},
            "instagram": {"enabled": True, "status": "published", "post_id": "Accepted", "error": None},
        },
    )
    db_session.add(job)
    await db_session.commit()

    async def fake_fetch_make(url: str, platform: str, limit: int = 20):
        if platform == "facebook":
            return True, [
                {
                    "post_id": "fb_post_991",
                    "caption": "🎬 Sahna\n🔑 Kino kodi: #3968\n#kino",
                    "views": 540,
                    "likes": 31,
                    "comments": 4,
                    "shares": 7,
                }
            ]
        return False, []  # Simulate Make returning plain "Accepted" on IG (Router not added yet)

    try:
        with patch("app.core.smm_stats.fetch_make_platform_stats", side_effect=fake_fetch_make):
            summary = await sync_smm_social_stats(db_session, force=True, include_make=True)

        await db_session.refresh(job)
        assert job.platforms_status["facebook"]["post_id"] == "fb_post_991"
        assert job.platforms_status["facebook"]["stats"]["views"] == 540
        assert job.platforms_status["facebook"]["stats"]["likes"] == 31
        assert summary["platforms"]["facebook"]["connected"] is True
        assert summary["platforms"]["facebook"]["views"] == 540
        assert summary["platforms"]["instagram"]["connected"] is False
    finally:
        await db_session.delete(job)
        await db_session.commit()


def test_make_stats_ingest_endpoint_auth_and_update(client):
    from app.core.config import settings

    unauth = client.post(
        "/api/v1/smm/stats/make-ingest",
        json={"platform": "instagram", "items": []},
    )
    assert unauth.status_code in (401, 403)

    ok = client.post(
        "/api/v1/smm/stats/make-ingest",
        headers={"X-Bot-Secret": settings.BOT_API_SECRET},
        json={
            "platform": "instagram",
            "items": [
                {"post_id": "ig_777", "movie_code": "3968", "views": 910, "likes": 45, "comments": 3, "shares": 2}
            ],
        },
    )
    assert ok.status_code == 200
    assert ok.json()["updated"] >= 0


def test_extract_make_items_unwraps_nested_facebook_bundles():
    from app.core.smm_stats import _extract_make_items

    nested = [
        {"items": [{"post_id": "1321_111", "caption": "🔑 Kino kodi: #1149", "likes": 4, "views": 120}]},
        {"items": [{"post_id": "1321_222", "caption": "🔑 Kino kodi: #1272", "likes": 7, "views": 250}]},
    ]
    out = _extract_make_items(nested)
    assert len(out) == 2
    assert out[0]["post_id"] == "1321_111"
    assert out[1]["likes"] == 7


def test_extract_make_items_parses_malformed_double_encoded_fb_string():
    from app.core.smm_stats import _extract_make_items

    raw_str = (
        '{"items": '
        '{"likes":2,"views":0,"shares":1,"caption":"🔑 Kino kodi: #1149","post_id":"1321_1","comments":0}, '
        '{"likes":5,"views":0,"shares":0,"caption":"🔑 Kino kodi: #1272","post_id":"1321_2","comments":1}'
        "}"
    )
    out = _extract_make_items(raw_str)
    assert len(out) == 2
    assert out[0]["post_id"] == "1321_1"
    assert out[0]["likes"] == 2
    assert out[1]["post_id"] == "1321_2"
    assert out[1]["comments"] == 1


@pytest.mark.asyncio
async def test_match_merges_multi_bundle_metrics_without_overwriting_or_cloning(db_session):
    from app.core.smm_stats import _match_and_apply_external_items

    j1 = SmmClipJobModel(clip_number=1, media_type="movie", movie_code="1020", title="M1", status="completed", platforms_status={})
    j2 = SmmClipJobModel(clip_number=2, media_type="movie", movie_code="1075", title="M2", status="completed", platforms_status={})
    db_session.add_all([j1, j2])
    await db_session.commit()

    # 2 bundles per post where later bundle has 0s: should keep non-zero views/likes from earlier bundle
    items = [
        {"post_id": "ig_1", "caption": "🔑 Kino kodi: #1020", "views": 18, "likes": 1, "comments": 0, "shares": 0, "saves": 0},
        {"post_id": "ig_1", "caption": "🔑 Kino kodi: #1020", "views": 0, "likes": 0, "comments": 0, "shares": 0, "saves": 2},
        {"post_id": "ig_2", "caption": "🔑 Kino kodi: #1075", "views": 44, "likes": 3, "comments": 1, "shares": 0, "saves": 0},
        {"post_id": "ig_2", "caption": "🔑 Kino kodi: #1075", "views": 0, "likes": 0, "comments": 0, "shares": 1, "saves": 0},
    ]
    try:
        updated = _match_and_apply_external_items([j1, j2], "instagram", items, "2026-12-03T00:00:00+00:00")
        assert updated == 2
        assert j1.platforms_status["instagram"]["stats"]["views"] == 18
        assert j1.platforms_status["instagram"]["stats"]["saves"] == 2
        assert j2.platforms_status["instagram"]["stats"]["views"] == 44
        assert j2.platforms_status["instagram"]["stats"]["shares"] == 1
    finally:
        await db_session.delete(j1)
        await db_session.delete(j2)
        await db_session.commit()


@pytest.mark.asyncio
async def test_smm_stats_supports_period_days_and_per_platform_daily_trend(admin_client, db_session):
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    old_dt = now - timedelta(days=12)
    j_today = SmmClipJobModel(
        clip_number=70,
        media_type="movie",
        movie_code="7070",
        title="Today Hit",
        status="completed",
        updated_at=now,
        created_at=now,
        platforms_status={
            "tiktok": {"enabled": True, "status": "published", "post_id": "tt_today", "stats": {"views": 120, "likes": 10}},
            "telegram": {"enabled": True, "status": "published", "post_id": "1", "stats": {"views": 50, "likes": 4}},
        },
    )
    j_old = SmmClipJobModel(
        clip_number=71,
        media_type="movie",
        movie_code="7071",
        title="Old Hit",
        status="completed",
        updated_at=now,  # Even after today's metrics sync bumped updated_at, created_at stays historical
        created_at=old_dt,
        platforms_status={
            "tiktok": {"enabled": True, "status": "published", "post_id": "tt_old", "stats": {"views": 400, "likes": 30}},
            "telegram": {"enabled": True, "status": "published", "post_id": "tg_pub_today", "published_at": now.isoformat(), "stats": {"views": 25, "likes": 2}},
        },
    )
    db_session.add_all([j_today, j_old])
    await db_session.commit()

    try:
        r_7 = admin_client.get("/api/v1/smm/stats?days=7")
        assert r_7.status_code == 200
        d7 = r_7.json()
        assert d7["days"] == 7
        assert d7["platforms"]["tiktok"]["views"] == 120
        assert len(d7["platforms"]["tiktok"]["daily_trend"]) == 7
        assert sum(pt["views"] for pt in d7["platforms"]["tiktok"]["daily_trend"]) == 120

        r_30 = admin_client.get("/api/v1/smm/stats?days=30")
        assert r_30.status_code == 200
        d30 = r_30.json()
        assert d30["platforms"]["tiktok"]["views"] == 520
        assert len(d30["platforms"]["tiktok"]["daily_trend"]) == 30

        r_1 = admin_client.get("/api/v1/smm/stats?days=1")
        assert r_1.status_code == 200
        d1 = r_1.json()
        # Both j_today (50) and j_old's telegram post published today (25) count under Bugun
        assert d1["platforms"]["telegram"]["views"] == 75
        assert len(d1["platforms"]["telegram"]["daily_trend"]) == 1
    finally:
        await db_session.delete(j_today)
        await db_session.delete(j_old)
        await db_session.commit()

