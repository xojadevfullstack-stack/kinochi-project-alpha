"""Regression tests: external_search series interleaving & bot api_client.search_series error return."""
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.requests import Request

import app.api.v1.content_requests as cr_mod
from app.infrastructure.db.session import Base


@pytest.mark.asyncio
async def test_external_search_all_interleaves_movies_and_series():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    movies = [
        {"tmdb_id": 100 + i, "title": f"Movie {i}", "release_year": 2020 + i, "vote_average": 7.0}
        for i in range(6)
    ]
    series = [
        {"tmdb_id": 200 + i, "title": f"Series {i}", "release_year": 2021 + i, "vote_average": 8.5}
        for i in range(6)
    ]

    async def _fake_tmdb(self, query, content_type="movie"):
        return movies if content_type == "movie" else series

    req = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/content-requests/external-search",
            "headers": [],
            "query_string": b"",
            "client": ("127.0.0.1", 12345),
        }
    )

    async with sf() as s:
        with patch.object(cr_mod, "get_cache", new=AsyncMock(return_value=None)), \
             patch.object(cr_mod, "set_cache", new=AsyncMock(return_value=True)), \
             patch.object(cr_mod, "search_kinopoisk", new=AsyncMock(return_value=[])), \
             patch("app.infrastructure.external.tmdb_client.TMDbClient.search", new=_fake_tmdb):
            res = await cr_mod.external_search(request=req, q="wednesday", media_type="all", limit=4, db=s)
            types = [item.media_type for item in res.results]
            assert len(res.results) == 4
            assert "series" in types, f"Series starved out: {types}"
            assert types == ["movie", "series", "movie", "series"]

            res_series = await cr_mod.external_search(request=req, q="wednesday", media_type="series", limit=4, db=s)
            assert len(res_series.results) == 4
            assert all(item.media_type == "series" for item in res_series.results)

    await engine.dispose()


@pytest.mark.asyncio
async def test_bot_search_series_returns_empty_dict_on_http_error():
    bot_dir = str(Path(__file__).resolve().parents[2] / "bot")
    if bot_dir not in sys.path:
        sys.path.insert(0, bot_dir)

    from services.api_client import APIClient

    client = APIClient()
    try:
        with patch.object(client.client, "get", side_effect=httpx.ConnectError("boom")):
            result = await client.search_series("vampir")
            assert result == {"items": [], "total": 0}
    finally:
        await client.close()
