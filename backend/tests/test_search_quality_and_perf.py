"""RED/GREEN regression tests for live search relevance, word boundaries, whitespace cache key, and SQL clause count."""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.requests import Request

import app.api.v1.search as search_mod
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.query_filters import build_multilingual_title_conditions
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_live_search_short_word_excludes_midword_substrings_and_ranks_title_en():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with sf() as s:
        s_op = SeriesModel(
            title="One Piece",
            original_title="ONE PIECE",
            title_ru="Ван-Пис",
            title_en="One Piece",
            release_year=1999,
            imdb_rating=8.9,
            publish_status="published",
        )
        s_opm = SeriesModel(
            title="Bir zarbali odam",
            original_title="ワンパンマン",
            title_ru="Ванпанчмен",
            title_en="One-Punch Man",
            release_year=2015,
            imdb_rating=8.7,
            publish_status="published",
        )
        m_last = MovieModel(
            title="So'nggi o'q",
            original_title="One Last Shot",
            title_en="One Last Shot",
            code="LST001",
            release_year=2026,
            imdb_rating=5.6,
            publish_status="published",
        )
        s_got = SeriesModel(
            title="Taxtlar o\u02bbyini",
            original_title="Game of Thrones",
            title_ru="Игра престолов",
            title_en="Game of Thrones",
            release_year=2011,
            imdb_rating=9.2,
            publish_status="published",
        )
        s_stone = SeriesModel(
            title="Doktor Stoun",
            original_title="Dr.STONE",
            title_ru="Доктор Стоун",
            title_en="Dr.STONE",
            release_year=2019,
            imdb_rating=8.1,
            publish_status="published",
        )
        s_nar = SeriesModel(
            title="Naruto",
            original_title="NARUTO",
            title_en="Naruto",
            release_year=2002,
            imdb_rating=8.4,
            publish_status="published",
        )
        m_hp = MovieModel(
            title="Garri Potter",
            original_title="Harry Potter",
            title_en="Harry Potter",
            code="HP0001",
            release_year=2001,
            imdb_rating=7.6,
            publish_status="published",
        )
        s.add_all([s_op, s_opm, m_last, s_got, s_stone, s_nar, m_hp])
        await s.commit()

        req = Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/api/v1/search/live",
                "headers": [],
                "query_string": b"",
                "client": ("127.0.0.1", 12345),
            }
        )

        with (
            patch.object(search_mod, "get_cache", new=AsyncMock(return_value=None)),
            patch.object(search_mod, "set_cache", new=AsyncMock(return_value=True)),
        ):
            r_one = await search_mod.live_search(request=req, q="one", limit=5, include_adult=True, db=s)
            titles = [x.title for x in r_one.results]
            assert "One Piece" in titles
            assert "Bir zarbali odam" in titles
            assert "So'nggi o'q" in titles
            assert "Taxtlar o\u02bbyini" not in titles, f"Mid-word match leaked: {titles}"
            assert "Doktor Stoun" not in titles, f"Mid-word match leaked: {titles}"
            assert titles[0] == "One Piece"
            assert titles[1] == "Bir zarbali odam"

            # Word-prefix typing still works
            r_nar = await search_mod.live_search(request=req, q="nar", limit=5, include_adult=True, db=s)
            assert any(x.title == "Naruto" for x in r_nar.results)
            r_pot = await search_mod.live_search(request=req, q="pot", limit=5, include_adult=True, db=s)
            assert any(x.title == "Garri Potter" for x in r_pot.results)

    await engine.dispose()


@pytest.mark.asyncio
async def test_live_search_normalizes_extra_whitespace_for_cache_key():
    mock_db = AsyncMock()
    req = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/search/live",
            "headers": [],
            "query_string": b"",
            "client": ("127.0.0.1", 12345),
        }
    )
    cached_payload = {"query": "one piece", "total": 1, "results": []}
    get_cache_mock = AsyncMock(return_value=cached_payload)
    with patch.object(search_mod, "get_cache", new=get_cache_mock):
        await search_mod.live_search(request=req, q="  one   piece  ", limit=5, include_adult=True, db=mock_db)

    get_cache_mock.assert_awaited_once_with("cache:search:live:one piece:5:True")


def test_multilingual_conditions_avoid_redundant_capitalize_and_subset_patterns():
    conds = build_multilingual_title_conditions(SeriesModel, "one piece")
    # Previously 60 conditions (5 cols * 3 variants * 2 patterns * 2 raw/norm)
    assert len(conds) <= 25, f"Too many ILIKE clauses ({len(conds)}), slows down Postgres full scans"
    compiled = [str(c.compile(compile_kwargs={"literal_binds": True})) for c in conds]
    assert not any("%Оне" in sql for sql in compiled), f"Redundant capitalized Cyrillic variant: {compiled}"
