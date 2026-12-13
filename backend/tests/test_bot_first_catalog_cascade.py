"""RED/GREEN tests for Bot-First year cascade, deep page cursor, soft-cooldown, and Uzmovi inline fallback."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_refresh_forward_queues_skips_uzmovi_site_by_default_and_advances_asilmedia_pages():
    from scraper import catalog_worker

    catalog_worker._SCAN_PAGE_CURSOR = 1
    seen_uz = []
    seen_asil = []

    async def _fake_uz(_session, url, **_kw):
        seen_uz.append(url)
        return []

    async def _fake_asil(_session, url, **_kw):
        seen_asil.append(url)
        if "/page/7/" in url:
            return [SimpleNamespace(id="asilmedia_7001", source_id="asilmedia_7001", media_type="movie")]
        return []

    fake_qm = MagicMock()
    fake_qm.add_items_batch_async = AsyncMock(return_value=1)

    with (
        patch("scraper.site_parser.parse_uzmovi_page_async", new=_fake_uz),
        patch("scraper.site_parser.parse_asilmedia_page_async", new=_fake_asil),
        patch("scraper.anitoob_parser.parse_anitoob_page_async", new=AsyncMock(return_value=[])),
    ):
        added = await catalog_worker._refresh_forward_queues_if_empty(fake_qm)

    assert added == 1
    assert seen_uz == []
    assert any("/page/7/" in u for u in seen_asil)


@pytest.mark.asyncio
async def test_soft_cooldown_after_4_failures_switches_source_immediately():
    from scraper import catalog_worker

    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
    catalog_worker._SOURCE_FAIL_STREAK.clear()

    for _ in range(4):
        catalog_worker.record_source_outcome("uzmovi", published=0)

    assert catalog_worker._SOURCE_COOLDOWN_UNTIL.get("uzmovi", 0.0) > 0

    claimed_sources = []

    async def _fake_claim(worker_id="render_forward", source=None, media_type=None):
        claimed_sources.append((source, media_type))
        if source == "anitoob":
            return MagicMock(id="anitoob_1", source="anitoob")
        return None

    fake_qm = MagicMock(claim_next_async=AsyncMock(side_effect=_fake_claim))
    item = await catalog_worker._claim_forward_item(
        fake_qm,
        prefer_idx=0,
        media_order=["multfilm", "dorama", "series", "movie", "anime"],
        allow_generic_fallback=True,
    )
    assert item is not None and item.source == "anitoob"
    assert all(src != "uzmovi" for src, _ in claimed_sources)
    catalog_worker._SOURCE_COOLDOWN_UNTIL.clear()
    catalog_worker._SOURCE_FAIL_STREAK.clear()


def test_detect_inline_media_type_classifies_multfilm_dorama_and_series():
    from scraper.catalog_worker import _detect_inline_media_type

    assert _detect_inline_media_type("Kung Fu Panda 2", "Multfilm | Sarguzasht") == "multfilm"
    assert _detect_inline_media_type("Samoviy Idol", "Janubiy Koreya dorama | 12 qism") == "dorama"
    assert _detect_inline_media_type("Yovuzlar", "Serial | 1-fasl 8-qism") == "series"
    assert _detect_inline_media_type("O'rgimchak odam", "Ekshn | Fantastika") == "movie"


@pytest.mark.asyncio
async def test_sync_inline_year_cascade_rotates_years_and_refreshes_duplicate_cache(monkeypatch):
    from scraper import catalog_worker

    catalog_worker._INLINE_YEAR_INDEX = 0
    monkeypatch.setenv("TELEGRAM_API_ID", "12345")
    monkeypatch.setenv("TELEGRAM_API_HASH", "hash_ok")
    monkeypatch.setenv("CATALOG_TELEGRAM_STRING_SESSION", "cat_sess")

    fake_tg = AsyncMock()
    fake_tg.connect = AsyncMock()
    fake_tg.disconnect = AsyncMock()
    fake_tg.inline_query = AsyncMock(
        return_value=[
            SimpleNamespace(title="Test Multik", description="Multfilm | 2026"),
        ]
    )

    from scraper.duplicate_checker import DuplicateChecker

    real_dup = DuplicateChecker()
    real_dup._movies = [{"id": 1, "title": "Existing Movie", "release_year": 2026}]
    real_dup._series = []
    real_dup.refresh_cache = AsyncMock()

    added_items = []
    fake_qm = MagicMock()
    fake_qm.add_item_async = AsyncMock(side_effect=lambda it: added_items.append(it) or True)

    with (
        patch.object(catalog_worker, "_build_telethon_client", return_value=fake_tg),
        patch("scraper.duplicate_checker.DuplicateChecker", return_value=real_dup),
        patch("scraper.queue_manager.QueueManager", return_value=fake_qm),
    ):
        cnt1 = await catalog_worker._sync_inline_year_step(year=None, limit=10)
        cnt2 = await catalog_worker._sync_inline_year_step(year=None, limit=10)

    assert cnt1 >= 1
    assert cnt2 >= 1
    real_dup.refresh_cache.assert_awaited()
    assert added_items[0].media_type == "multfilm"
    years_queried = [call.args[1] for call in fake_tg.inline_query.call_args_list]
    assert "2026" in years_queried
    assert "2025" in years_queried
