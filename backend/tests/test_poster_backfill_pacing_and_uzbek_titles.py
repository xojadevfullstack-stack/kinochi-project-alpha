"""TDD tests for zero-waste poster backfill: Uzbek apostrophe guard, anime-first priority, pacing, and textless-first."""

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.infrastructure.db.models import CategoryModel, MovieModel, PageModel, SeriesModel
from app.infrastructure.db.session import Base


def test_uzbek_titles_with_apostrophes_not_flagged_as_english():
    from app.infrastructure.external.poster_localizer import _looks_untranslated_english

    assert _looks_untranslated_english("Zolushka va to'rt ritsar", original_title="신데렐라와 네명의 기사") is False
    assert _looks_untranslated_english("To'lqinlar, tinglang meni", original_title="波よ聞いてくれ") is False
    assert _looks_untranslated_english("Sening to abadiyating ildizlari", original_title=None) is False
    assert _looks_untranslated_english("Bola, ko'rsichqon, tulki va ot", original_title="The Boy, the Mole, the Fox and the Horse") is False
    # Real English titles still flagged
    assert _looks_untranslated_english("Sherlock and Daughter", original_title="Sherlock & Daughter") is True
    assert _looks_untranslated_english("The Runner", original_title="The Runner") is True


def test_clean_poster_display_title_keeps_uzbek_over_english_possessive_parens():
    from app.infrastructure.external.poster_localizer import _clean_poster_display_title

    assert (
        _clean_poster_display_title("Dunyo oxiridagi haram (World's End Harem)", original_title="終末のハーレム")
        == "Dunyo oxiridagi haram"
    )
    assert (
        _clean_poster_display_title("Ishlayotgan yovuz qirol (The Demon King Who Lost His Job)", original_title="失业魔王")
        == "Ishlayotgan yovuz qirol"
    )
    assert _clean_poster_display_title("A Silent Voice (Ovoz shakli)", original_title="映画 聲の形") == "Ovoz shakli"


@pytest.mark.asyncio
async def test_backfill_avoids_7d_skip_on_transient_network_failure(monkeypatch):
    from app.api.v1 import posters as posters_mod
    from app.core import gemini_keys
    from app.infrastructure.external import poster_localizer

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    posters_mod._BACKFILL_SKIP_CACHE.clear()
    posters_mod._BACKFILL_DAY_COUNTS.clear()
    posters_mod._BACKFILL_LAST_RUN_MONOTONIC = 0.0
    gemini_keys.clear_gemini_cooldowns()
    monkeypatch.setenv("POSTER_BACKFILL_DAILY_LIMIT", "10")
    monkeypatch.setenv("POSTER_BACKFILL_MIN_INTERVAL_SEC", "0")
    monkeypatch.setattr("app.core.cache.get_cache", AsyncMock(return_value=None))
    monkeypatch.setattr("app.core.cache.set_cache", AsyncMock(return_value=True))

    # Simulate _download_image_bytes hitting a network ConnectError inside poster_localizer
    import httpx
    class FailingAsyncClient:
        def __init__(self, *args, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def get(self, *args, **kwargs):
            raise httpx.ConnectError("All connection attempts failed")

    monkeypatch.setattr(poster_localizer.httpx, "AsyncClient", FailingAsyncClient)
    monkeypatch.setattr(poster_localizer.tmdb_client, "get_textless_poster", AsyncMock(return_value=None))

    async with Session() as db:
        anime_cat = CategoryModel(id=3, name="Anime", slug="anime")
        db.add(anime_cat)
        await db.flush()
        s_net = SeriesModel(
            id=1096,
            title="Sehrgar nazorati",
            tmdb_id=261868,
            publish_status="published",
            poster_url="https://image.tmdb.org/t/p/w500/test.jpg",
        )
        s_net.categories = [anime_cat]
        db.add(s_net)
        await db.commit()

        res = await posters_mod.backfill_one_unlocalized_poster(db, allow_in_testing=True)
        assert res["skipped"] == 1
        assert "poster:v10:skip:series:1096" not in posters_mod._BACKFILL_SKIP_CACHE

    await engine.dispose()


@pytest.mark.asyncio
async def test_localize_prefer_textless_skips_cloudflare_when_clean_textless_exists(monkeypatch):
    from app.infrastructure.external import poster_localizer

    monkeypatch.setattr(poster_localizer.settings, "CLOUDFLARE_ACCOUNT_ID", "cf_acc")
    monkeypatch.setattr(poster_localizer.settings, "CLOUDFLARE_API_TOKEN", "cf_tok")

    fake_bytes = b"fake-jpeg"
    with (
        patch.object(poster_localizer.tmdb_client, "get_textless_poster", new=AsyncMock(return_value="https://tmdb/textless.jpg")) as mock_tl,
        patch.object(poster_localizer, "_download_image_bytes", new=AsyncMock(return_value=fake_bytes)),
        patch.object(poster_localizer, "analyze_poster_style", new=AsyncMock(return_value={"_vision_ok": True, "placement": "bottom"})),
        patch.object(poster_localizer, "_detect_residual_text_boxes", new=AsyncMock(return_value=[])),
        patch.object(poster_localizer, "render_uzbek_title_on_poster", return_value=b"rendered-jpeg"),
        patch.object(poster_localizer, "_verify_rendered_poster_quality", new=AsyncMock(return_value=True)),
        patch.object(poster_localizer, "upload_poster_to_telegram", new=AsyncMock(return_value="https://api/posters/tg/ABC")),
        patch.object(poster_localizer, "edit_poster_with_cloudflare", new=AsyncMock()) as mock_cf,
    ):
        out = await poster_localizer.localize_poster_and_upload(
            title="Avatar: Aang haqida afsona",
            tmdb_id=246,
            content_type="tv",
            manual_poster_url="https://tmdb/en.jpg",
            prefer_textless=True,
        )

    assert out == "https://api/posters/tg/ABC"
    mock_tl.assert_awaited_once()
    mock_cf.assert_not_called()


@pytest.mark.asyncio
async def test_localize_prefer_textless_retries_unconstrained_textless_before_cloudflare(monkeypatch):
    import io
    from PIL import Image
    from app.infrastructure.external import poster_localizer
    from app.infrastructure.external.tmdb_client import tmdb_client

    buf = io.BytesIO()
    Image.new("RGB", (100, 150), (20, 30, 40)).save(buf, format="JPEG")
    sample_jpg = buf.getvalue()

    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc-test")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "tok-test")

    calls = []

    async def fake_tl(tmdb_id, content_type="movie", reference_bytes=None, placement="bottom"):
        calls.append(reference_bytes is None)
        return None if reference_bytes is not None else "https://tmdb/clean-alt.jpg"

    with (
        patch.object(poster_localizer, "_download_image_bytes", new=AsyncMock(return_value=sample_jpg)),
        patch.object(tmdb_client, "get_textless_poster", new=AsyncMock(side_effect=fake_tl)),
        patch.object(poster_localizer, "analyze_poster_style", new=AsyncMock(return_value={"_vision_ok": True, "placement": "top"})),
        patch.object(poster_localizer, "_detect_residual_text_boxes", new=AsyncMock(return_value=[])),
        patch.object(poster_localizer, "render_uzbek_title_on_poster", return_value=sample_jpg),
        patch.object(poster_localizer, "_verify_rendered_poster_quality", new=AsyncMock(return_value=True)),
        patch.object(poster_localizer, "upload_poster_to_telegram", new=AsyncMock(return_value="https://api/posters/tg/ALT")),
        patch.object(poster_localizer, "edit_poster_with_cloudflare", new=AsyncMock()) as mock_cf,
    ):
        out = await poster_localizer.localize_poster_and_upload(
            title="Avgust: Oseyj okrugi",
            tmdb_id=152737,
            content_type="movie",
            manual_poster_url="https://tmdb/orig.jpg",
            prefer_textless=True,
        )

    assert out == "https://api/posters/tg/ALT"
    assert calls == [False, True]
    mock_cf.assert_not_called()


@pytest.mark.asyncio
async def test_backfill_prioritizes_anime_respects_interval_and_avoids_skip_on_429(monkeypatch):
    from app.api.v1 import posters as posters_mod
    from app.core import gemini_keys

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    posters_mod._BACKFILL_SKIP_CACHE.clear()
    posters_mod._BACKFILL_DAY_COUNTS.clear()
    posters_mod._BACKFILL_LAST_RUN_MONOTONIC = 0.0
    gemini_keys.clear_gemini_cooldowns()
    monkeypatch.setenv("POSTER_BACKFILL_DAILY_LIMIT", "10")
    monkeypatch.setenv("POSTER_BACKFILL_MIN_INTERVAL_SEC", "300")
    monkeypatch.setenv("POSTER_BACKFILL_PREFER_TEXTLESS", "1")

    seen_titles: list[str] = []

    async def fake_localize(title, **kwargs):
        seen_titles.append(title)
        assert kwargs.get("prefer_textless") is True
        if title == "Anime Serial":
            # Simulate temporary 429 cooldown -> must NOT 7-day lock
            gemini_keys.mark_key_model_cooldown("k1", "gemini-flash-lite-latest", 429)
            return None
        return "https://api/posters/tg/OK123"

    monkeypatch.setattr("app.core.cache.get_cache", AsyncMock(return_value=None))
    monkeypatch.setattr("app.core.cache.set_cache", AsyncMock(return_value=True))
    monkeypatch.setattr("app.core.cache.delete_cache_pattern", AsyncMock(return_value=0))
    monkeypatch.setattr("app.infrastructure.external.poster_localizer.localize_poster_and_upload", fake_localize)

    async with Session() as db:
        anime_page = PageModel(id=1, title="Anime", slug="anime")
        anime_cat = CategoryModel(id=2, name="Anime", slug="anime")
        db.add_all([anime_page, anime_cat])
        await db.flush()

        s_regular = SeriesModel(
            id=200,
            title="Oddiy Serial",
            tmdb_id=200,
            publish_status="published",
            poster_url="https://tmdb/reg.jpg",
        )
        s_anime = SeriesModel(
            id=100,
            title="Anime Serial",
            tmdb_id=100,
            publish_status="published",
            poster_url="https://tmdb/ani.jpg",
        )
        s_anime.pages = [anime_page]
        s_anime.categories = [anime_cat]
        db.add_all([s_regular, s_anime, MovieModel(id=1, title="Draft", code="D1", publish_status="pending", tmdb_id=9, poster_url="https://tmdb/d.jpg")])
        await db.commit()

        # 1st run picks Anime Serial first, gets 429 -> NOT 7-day skipped
        res1 = await posters_mod.backfill_one_unlocalized_poster(db, allow_in_testing=True)
        assert res1["title"] == "Anime Serial"
        assert "poster:v10:skip:series:100" not in posters_mod._BACKFILL_SKIP_CACHE

        # Immediate 2nd run is paced out by min_interval_sec=300
        res_paced = await posters_mod.backfill_one_unlocalized_poster(db, allow_in_testing=True)
        assert res_paced.get("paced") is True

        # Reset monotonic timer & cooldown -> Anime Serial retries and succeeds!
        posters_mod._BACKFILL_LAST_RUN_MONOTONIC = 0.0
        gemini_keys.clear_gemini_cooldowns()
        seen_titles.clear()

        async def fake_ok(title, **kwargs):
            seen_titles.append(title)
            return "https://api/posters/tg/ANIME_OK"

        monkeypatch.setattr("app.infrastructure.external.poster_localizer.localize_poster_and_upload", fake_ok)
        res2 = await posters_mod.backfill_one_unlocalized_poster(db, allow_in_testing=True)
        assert res2["localized"] == 1
        assert seen_titles == ["Anime Serial"]

        # Deprecated 404 model entry in _COOLDOWNS must NOT block skipping genuine quality-gate rejections
        gemini_keys.mark_key_model_cooldown("k1", "gemini-deprecated-404", 404)
        posters_mod._BACKFILL_LAST_RUN_MONOTONIC = 0.0
        async def fake_reject(title, **kwargs):
            return None
        monkeypatch.setattr("app.infrastructure.external.poster_localizer.localize_poster_and_upload", fake_reject)
        res3 = await posters_mod.backfill_one_unlocalized_poster(db, allow_in_testing=True)
        assert res3["title"] == "Oddiy Serial"
        assert "poster:v10:skip:series:200" in posters_mod._BACKFILL_SKIP_CACHE

    await engine.dispose()
