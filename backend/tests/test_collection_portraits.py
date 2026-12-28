import pytest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.collection_portraits import (
    PERSON_COLLECTION_TYPES,
    resolve_person_portrait_from_credits,
    run_collection_portraits_backfill_tick,
    _ATTEMPTED_PORTRAIT_IDS,
)


def test_resolve_person_portrait_picks_common_actor_despite_uzbek_spelling():
    credits_lists = [
        [
            {"id": 12835, "name": "Вин Дизель", "role": "Aktyor", "order": 2, "photo_url": "https://image.tmdb.org/t/p/w500/vin.jpg"},
            {"id": 8167, "name": "Пол Уокер", "role": "Aktyor", "order": 2, "photo_url": "https://image.tmdb.org/t/p/w500/paul.jpg"},
        ],
        [
            {"id": 12835, "name": "Вин Дизель", "role": "Aktyor", "order": 2, "photo_url": "https://image.tmdb.org/t/p/w500/vin.jpg"},
            {"id": 18918, "name": "Дуэйн Джонсон", "role": "Aktyor", "order": 2, "photo_url": "https://image.tmdb.org/t/p/w500/rock.jpg"},
        ],
        [
            {"id": 12835, "name": "Vin Diesel", "role": "Aktyor", "order": 2, "photo_url": "https://image.tmdb.org/t/p/w500/vin.jpg"},
            {"id": 17647, "name": "Мишель Родригес", "role": "Aktyor", "order": 2, "photo_url": "https://image.tmdb.org/t/p/w500/michelle.jpg"},
        ],
    ]
    assert "actor" in PERSON_COLLECTION_TYPES
    assert (
        resolve_person_portrait_from_credits("actor", "Vin Dizel", credits_lists)
        == "https://image.tmdb.org/t/p/w500/vin.jpg"
    )


def test_resolve_person_portrait_tiebreaks_by_name_and_respects_role():
    credits_lists = [
        [
            {"id": 1, "name": "Том Холланд", "role": "Aktyor", "order": 2, "photo_url": "https://image.tmdb.org/t/p/w500/tom.jpg"},
            {"id": 2, "name": "Зендая", "role": "Aktyor", "order": 2, "photo_url": "https://image.tmdb.org/t/p/w500/zen.jpg"},
            {"id": 3, "name": "Сэм Рэйми", "role": "Rejissyor", "order": 1, "photo_url": "https://image.tmdb.org/t/p/w500/raimi.jpg"},
        ],
        [
            {"id": 1, "name": "Том Холланд", "role": "Aktyor", "order": 2, "photo_url": "https://image.tmdb.org/t/p/w500/tom.jpg"},
            {"id": 2, "name": "Зендая", "role": "Aktyor", "order": 2, "photo_url": "https://image.tmdb.org/t/p/w500/zen.jpg"},
            {"id": 3, "name": "Сэм Рэйми", "role": "Rejissyor", "order": 1, "photo_url": "https://image.tmdb.org/t/p/w500/raimi.jpg"},
        ],
    ]
    assert (
        resolve_person_portrait_from_credits("director", "Sem Reymi", credits_lists)
        == "https://image.tmdb.org/t/p/w500/raimi.jpg"
    )
    assert (
        resolve_person_portrait_from_credits("actor", "Tom Xolland", credits_lists)
        == "https://image.tmdb.org/t/p/w500/tom.jpg"
    )


@pytest.mark.asyncio
async def test_backfill_tick_persists_poster_url_and_skips_attempted():
    _ATTEMPTED_PORTRAIT_IDS.clear()
    col = SimpleNamespace(
        id=35,
        name="Vin Dizel",
        category_type="actor",
        poster_url=None,
        is_active=True,
    )
    rows = [(35, 1001, None), (35, 1002, None)]

    col_result = MagicMock()
    col_result.scalars.return_value.all.return_value = [col]
    item_result = MagicMock()
    item_result.all.return_value = rows

    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[col_result, item_result])
    session.commit = AsyncMock()

    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(return_value=session)
    cm.__aexit__ = AsyncMock(return_value=False)
    factory = MagicMock(return_value=cm)

    fake_tmdb = AsyncMock()
    fake_tmdb.get_credits_and_details = AsyncMock(
        return_value={
            "items": [
                {
                    "id": 12835,
                    "name": "Вин Дизель",
                    "role": "Aktyor",
                    "photo_url": "https://image.tmdb.org/t/p/w500/vin.jpg",
                }
            ]
        }
    )
    fake_tmdb.search_person = AsyncMock(return_value=[])

    with (
        patch("app.core.collection_portraits.tmdb_client", fake_tmdb),
        patch("app.core.collection_portraits.delete_cache_pattern", AsyncMock()) as mock_del,
    ):
        updated = await run_collection_portraits_backfill_tick(factory, batch=10)

    assert updated == 1
    assert col.poster_url == "https://image.tmdb.org/t/p/w500/vin.jpg"
    session.commit.assert_awaited_once()
    mock_del.assert_awaited_once_with("cache:collections:*")
    assert 35 in _ATTEMPTED_PORTRAIT_IDS
