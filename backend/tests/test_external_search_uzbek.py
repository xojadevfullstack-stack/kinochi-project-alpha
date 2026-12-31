"""RED/GREEN tests for user-facing Uzbek TMDB search expansion & GTX source_lang='uz'."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.requests import Request

import app.api.v1.content_requests as cr_mod
from app.infrastructure.db.session import Base
from app.infrastructure.external.translator import TranslatorService


def _make_request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/content-requests/external-search",
            "headers": [],
            "query_string": b"",
            "client": ("127.0.0.1", 12345),
        }
    )


@pytest.mark.asyncio
async def test_external_search_translates_uzbek_query_without_apostrophe():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    calls: list[tuple[str, str]] = []

    async def _fake_tmdb(self, query, content_type="movie"):
        calls.append((query, content_type))
        if query == "Avengers":
            if content_type == "movie":
                return [
                    {"tmdb_id": 24428, "content_type": "movie", "title": "Мстители", "release_year": 2012, "vote_average": 7.7}
                ]
            return [
                {"tmdb_id": 9999, "content_type": "series", "title": "Мстители: Сериал", "release_year": 2013, "vote_average": 7.5}
            ]
        return []

    async def _fake_translate(q: str):
        assert q == "qasoskorlar"
        return ["Avengers", "Мстители"]

    async with sf() as s:
        with (
            patch.object(cr_mod, "get_cache", new=AsyncMock(return_value=None)),
            patch.object(cr_mod, "set_cache", new=AsyncMock(return_value=True)) as mock_set,
            patch.object(cr_mod, "search_kinopoisk", new=AsyncMock(return_value=[])),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.search", new=_fake_tmdb),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_search_queries_for_tmdb",
                new=_fake_translate,
            ),
        ):
            res = await cr_mod.external_search(
                request=_make_request(), q="qasoskorlar", media_type="all", limit=10, db=s
            )

    await engine.dispose()

    assert [r.tmdb_id for r in res.results] == [24428, 9999]
    assert [r.media_type for r in res.results] == ["movie", "series"]
    assert ("Avengers", "movie") in calls
    assert ("Avengers", "tv") in calls
    assert mock_set.await_args.args[0].startswith("cache:ext_search:v3:")


@pytest.mark.asyncio
async def test_external_search_uzbek_apostrophe_prioritizes_translated_hits_over_stray_match():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _fake_tmdb(self, query, content_type="movie"):
        if query == "kalmar o'yini" and content_type == "movie":
            return [{"tmdb_id": 111, "content_type": "movie", "title": "Stray Hit", "release_year": 2001}]
        if query == "Squid Game" and content_type == "tv":
            return [{"tmdb_id": 93405, "content_type": "series", "title": "Игра в кальмара", "release_year": 2021}]
        return []

    async with sf() as s:
        with (
            patch.object(cr_mod, "get_cache", new=AsyncMock(return_value=None)),
            patch.object(cr_mod, "set_cache", new=AsyncMock(return_value=True)),
            patch.object(cr_mod, "search_kinopoisk", new=AsyncMock(return_value=[])),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.search", new=_fake_tmdb),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_search_queries_for_tmdb",
                new=AsyncMock(return_value=["Squid Game", "Игра в кальмара"]),
            ),
        ):
            res = await cr_mod.external_search(
                request=_make_request(), q="kalmar o'yini", media_type="all", limit=10, db=s
            )

    await engine.dispose()

    assert res.results[0].tmdb_id == 93405
    assert res.results[0].media_type == "series"
    assert len([r for r in res.results if r.tmdb_id == 93405]) == 1


@pytest.mark.asyncio
async def test_external_search_skips_translator_for_rich_english_results():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _fake_tmdb(self, query, content_type="movie"):
        base = 100 if content_type == "movie" else 200
        return [
            {"tmdb_id": base + i, "content_type": "series" if content_type == "tv" else "movie", "title": f"Av {i}"}
            for i in range(4)
        ]

    mock_translate = AsyncMock(return_value=["ShouldNotRun"])
    async with sf() as s:
        with (
            patch.object(cr_mod, "get_cache", new=AsyncMock(return_value=None)),
            patch.object(cr_mod, "set_cache", new=AsyncMock(return_value=True)),
            patch.object(cr_mod, "search_kinopoisk", new=AsyncMock(return_value=[])),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.search", new=_fake_tmdb),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_search_queries_for_tmdb",
                new=mock_translate,
            ),
        ):
            res = await cr_mod.external_search(
                request=_make_request(), q="avengers", media_type="all", limit=10, db=s
            )

    await engine.dispose()

    assert len(res.results) == 8
    mock_translate.assert_not_awaited()


@pytest.mark.asyncio
async def test_external_search_preserves_series_content_type_on_tmdb_fallback():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _fake_tmdb(self, query, content_type="movie"):
        # Simulate tmdb.search("...", content_type="movie") falling back to tv
        return [{"tmdb_id": 777, "content_type": "series", "title": "Only Series"}]

    async with sf() as s:
        with (
            patch.object(cr_mod, "get_cache", new=AsyncMock(return_value=None)),
            patch.object(cr_mod, "set_cache", new=AsyncMock(return_value=True)),
            patch.object(cr_mod, "search_kinopoisk", new=AsyncMock(return_value=[])),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.search", new=_fake_tmdb),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_search_queries_for_tmdb",
                new=AsyncMock(return_value=[]),
            ),
        ):
            res = await cr_mod.external_search(
                request=_make_request(), q="onlyseries", media_type="all", limit=10, db=s
            )

    await engine.dispose()

    assert len(res.results) == 1
    assert res.results[0].media_type == "series"


@pytest.mark.asyncio
async def test_translate_search_queries_uses_uz_source_lang_for_uzbek_gtx_fallback():
    service = TranslatorService(api_key="")
    gtx_mock = AsyncMock(side_effect=["Squid Game", "Игра в кальмара"])
    with (
        patch("app.infrastructure.external.translator.get_cache", AsyncMock(return_value=None)),
        patch("app.infrastructure.external.translator.set_cache", AsyncMock()) as mock_set,
        patch.object(service, "_translate_query_via_gtx", new=gtx_mock),
    ):
        res = await service.translate_search_queries_for_tmdb("kalmar o'yini")

    assert res == ["Squid Game", "Игра в кальмара"]
    assert gtx_mock.await_args_list[0].args == ("kalmar o'yini", "en")
    assert gtx_mock.await_args_list[0].kwargs.get("source_lang") == "uz"
    assert gtx_mock.await_args_list[1].kwargs.get("source_lang") == "uz"
    assert mock_set.await_args.args[0].startswith("cache:tmdb:q_expand:v2:")
