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
                    {"tmdb_id": 24428, "content_type": "movie", "title": "Мстители", "release_year": 2012, "poster_url": "https://img/a.jpg", "vote_average": 7.7}
                ]
            return [
                {"tmdb_id": 9999, "content_type": "series", "title": "Мстители: Сериал", "release_year": 2013, "poster_url": "https://img/b.jpg", "vote_average": 7.5}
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
            patch(
                "app.infrastructure.external.translator.translator_service.translate_titles_batch_to_uzbek",
                new=AsyncMock(return_value={}),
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
    assert mock_set.await_args.args[0].startswith("cache:ext_search:v6:")


@pytest.mark.asyncio
async def test_external_search_uzbek_apostrophe_prioritizes_translated_hits_over_stray_match():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _fake_tmdb(self, query, content_type="movie"):
        if query == "kalmar o'yini" and content_type == "movie":
            return [{"tmdb_id": 111, "content_type": "movie", "title": "Stray Hit", "release_year": 2001, "poster_url": "https://img/s.jpg", "vote_average": 5.0}]
        if query == "Squid Game" and content_type == "tv":
            return [{"tmdb_id": 93405, "content_type": "series", "title": "Игра в кальмара", "release_year": 2021, "poster_url": "https://img/sg.jpg", "vote_average": 7.9}]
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
            patch(
                "app.infrastructure.external.translator.translator_service.translate_titles_batch_to_uzbek",
                new=AsyncMock(return_value={}),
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
            {"tmdb_id": base + i, "content_type": "series" if content_type == "tv" else "movie", "title": f"Av {i}", "poster_url": f"https://img/{base + i}.jpg", "vote_average": 7.0}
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
            patch(
                "app.infrastructure.external.translator.translator_service.translate_titles_batch_to_uzbek",
                new=AsyncMock(return_value={}),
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
        return [{"tmdb_id": 777, "content_type": "series", "title": "Only Series", "poster_url": "https://img/os.jpg", "vote_average": 7.2}]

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
            patch(
                "app.infrastructure.external.translator.translator_service.translate_titles_batch_to_uzbek",
                new=AsyncMock(return_value={}),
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


@pytest.mark.asyncio
async def test_external_search_filters_adult_podcast_making_of_and_ghost_trash():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _fake_tmdb(self, query, content_type="movie"):
        if content_type == "movie":
            return [
                {
                    "tmdb_id": 912073,
                    "content_type": "movie",
                    "title": "Payton Preslee in Squid Game with Step Daughter - a Porn Parody",
                    "original_title": "Payton Preslee in Squid Game with Step Daughter - a Porn Parody",
                    "poster_url": "https://img/p1.jpg",
                    "vote_average": 7.5,
                    "vote_count": 20,
                    "popularity": 5.0,
                    "adult": False,
                },
                {
                    "tmdb_id": 1214667,
                    "content_type": "movie",
                    "title": "Игра в кальмара. Как создавался сериал: вызов",
                    "original_title": "Making Squid Game: The Challenge",
                    "poster_url": "https://img/p2.jpg",
                    "vote_average": 8.0,
                    "vote_count": 40,
                    "popularity": 10.0,
                },
                {
                    "tmdb_id": 555555,
                    "content_type": "movie",
                    "title": "Explicit Adult Film",
                    "poster_url": "https://img/p3.jpg",
                    "vote_average": 6.0,
                    "vote_count": 10,
                    "adult": True,
                },
            ]
        return [
            {
                "tmdb_id": 318540,
                "content_type": "series",
                "title": "Qardaş Andı",
                "poster_url": None,
                "vote_average": 0.0,
                "vote_count": 0,
                "popularity": 0.5,
            },
            {
                "tmdb_id": 321480,
                "content_type": "series",
                "title": "Squid Game: The Official Podcast",
                "poster_url": "https://img/p4.jpg",
                "vote_average": 0.0,
                "vote_count": 0,
                "popularity": 1.0,
            },
            {
                "tmdb_id": 93405,
                "content_type": "series",
                "title": "Игра в кальмара",
                "original_title": "Squid Game",
                "poster_url": "https://img/sg.jpg",
                "vote_average": 7.9,
                "vote_count": 15000,
                "popularity": 250.0,
            },
            {
                "tmdb_id": 204082,
                "content_type": "series",
                "title": "Игра в кальмара: вызов",
                "original_title": "Squid Game: The Challenge",
                "poster_url": "https://img/sgc.jpg",
                "vote_average": 6.5,
                "vote_count": 200,
                "popularity": 30.0,
            },
        ]

    async def _fake_batch(items):
        return {it["key"]: ("Kalmar o'yini" if it["key"] == "series:93405" else "Kalmar o'yini: Sinov") for it in items}

    async with sf() as s:
        with (
            patch.object(cr_mod, "get_cache", new=AsyncMock(return_value=None)),
            patch.object(cr_mod, "set_cache", new=AsyncMock(return_value=True)) as mock_set,
            patch.object(cr_mod, "search_kinopoisk", new=AsyncMock(return_value=[])),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.search", new=_fake_tmdb),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_search_queries_for_tmdb",
                new=AsyncMock(return_value=["Squid Game"]),
            ),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_titles_batch_to_uzbek",
                new=_fake_batch,
            ),
        ):
            res = await cr_mod.external_search(
                request=_make_request(), q="kalmar o'yini", media_type="all", limit=10, db=s
            )

    await engine.dispose()

    assert [r.tmdb_id for r in res.results] == [93405, 204082]
    assert res.results[0].title == "Kalmar o'yini"
    assert res.results[0].original_title == "Squid Game"
    assert mock_set.await_args.args[0].startswith("cache:ext_search:v6:")


@pytest.mark.asyncio
async def test_external_search_uses_uzbek_db_title_for_in_library_item():
    from app.infrastructure.db.models.movie import MovieModel

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with sf() as s:
        s.add(
            MovieModel(
                code="AV5071",
                title="Qasoskorlar: Doktor Dum",
                original_title="Avengers: Doomsday",
                tmdb_id=1003596,
                publish_status="published",
                release_year=2026,
            )
        )
        await s.commit()

    async def _fake_tmdb(self, query, content_type="movie"):
        if content_type == "movie":
            return [
                {
                    "tmdb_id": 1003596,
                    "content_type": "movie",
                    "title": "Мстители: Доктор Дум",
                    "original_title": "Avengers: Doomsday",
                    "poster_url": "https://img/doom.jpg",
                    "vote_average": 6.5,
                    "vote_count": 500,
                    "popularity": 100.0,
                }
            ]
        return []

    mock_batch = AsyncMock(return_value={})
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
            patch(
                "app.infrastructure.external.translator.translator_service.translate_titles_batch_to_uzbek",
                new=mock_batch,
            ),
        ):
            res = await cr_mod.external_search(
                request=_make_request(), q="avengers", media_type="all", limit=10, db=s
            )

    await engine.dispose()

    assert len(res.results) == 1
    assert res.results[0].in_library is True
    assert res.results[0].title == "Qasoskorlar: Doktor Dum"
    mock_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_translate_titles_batch_to_uzbek_gtx_fallback_and_cache():
    service = TranslatorService(api_key="")
    gtx_mock = AsyncMock(side_effect=["Qasoskorlar: Abadiyat jangi", "Qasoskorlar"])
    with (
        patch("app.infrastructure.external.translator.get_cache", AsyncMock(return_value=None)),
        patch("app.infrastructure.external.translator.set_cache", AsyncMock()) as mock_set,
        patch.object(service, "_translate_query_via_gtx", new=gtx_mock),
    ):
        out = await service.translate_titles_batch_to_uzbek(
            [
                {"key": "movie:299536", "title": "Мстители: Война бесконечности", "original_title": "Avengers: Infinity War"},
                {"key": "movie:24428", "title": "Мстители", "original_title": "The Avengers"},
            ]
        )

    assert out["movie:299536"] == "Qasoskorlar: Abadiyat jangi"
    assert out["movie:24428"] == "Qasoskorlar"
    assert mock_set.await_count == 2


@pytest.mark.asyncio
async def test_translate_titles_batch_never_leaks_dict_repr_from_gemini_or_cache():
    import json
    from unittest.mock import MagicMock

    service = TranslatorService(api_key="fake_key")

    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": json.dumps({"movie:584659": {"title": "Boyka"}, "movie:999": "{'title': 'Qasoskorlar'}"})}
                    ]
                }
            }
        ]
    }
    fake_client = AsyncMock()
    fake_client.post = AsyncMock(return_value=fake_resp)
    fake_cm = AsyncMock()
    fake_cm.__aenter__.return_value = fake_client
    fake_cm.__aexit__.return_value = None

    with (
        patch("app.infrastructure.external.translator.get_cache", AsyncMock(return_value="{'title': 'Poisoned'}")),
        patch("app.infrastructure.external.translator.set_cache", AsyncMock()) as mock_set,
        patch("app.infrastructure.external.translator.httpx.AsyncClient", return_value=fake_cm),
        patch.object(service, "_resolve_keys", return_value=["fake_key"]),
        patch("app.core.gemini_keys.is_key_model_cooled_down", return_value=False),
    ):
        out = await service.translate_titles_batch_to_uzbek(
            [
                {"key": "movie:584659", "title": "Бойка", "original_title": "Бойка"},
                {"key": "movie:999", "title": "Мстители", "original_title": "The Avengers"},
            ]
        )

    assert out["movie:584659"] == "Boyka"
    assert out["movie:999"] == "Qasoskorlar"
    assert "{" not in out["movie:584659"]
    assert "{" not in out["movie:999"]
    assert mock_set.await_count == 2


@pytest.mark.asyncio
async def test_external_search_filters_posterless_obscure_and_fireplace_and_junk_rating():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _fake_tmdb(self, query, content_type="movie"):
        if content_type == "movie":
            return [
                {
                    "tmdb_id": 584659,
                    "content_type": "movie",
                    "title": "Бойка",
                    "release_year": 1947,
                    "poster_url": None,
                    "vote_average": 6.7,
                    "vote_count": 2,
                    "popularity": 0.4,
                },
                {
                    "tmdb_id": 1408248,
                    "content_type": "movie",
                    "title": "Squid Game: Fireplace",
                    "original_title": "오징어 게임: 벽난로",
                    "release_year": 2024,
                    "poster_url": "https://img/fp.jpg",
                    "vote_average": 7.2,
                    "vote_count": 8,
                    "popularity": 2.0,
                },
                {
                    "tmdb_id": 1285639,
                    "content_type": "movie",
                    "title": "Squid Game Junk",
                    "release_year": 2024,
                    "poster_url": "https://img/junk.jpg",
                    "vote_average": 1.3,
                    "vote_count": 5,
                    "popularity": 1.0,
                },
                {
                    "tmdb_id": 348893,
                    "content_type": "movie",
                    "title": "Бойка: Неоспоримый 4",
                    "original_title": "Boyka: Undisputed IV",
                    "release_year": 2016,
                    "poster_url": "https://img/boyka4.jpg",
                    "vote_average": 7.2,
                    "vote_count": 2400,
                    "popularity": 45.0,
                },
            ]
        return []

    async with sf() as s:
        with (
            patch.object(cr_mod, "get_cache", new=AsyncMock(return_value=None)),
            patch.object(cr_mod, "set_cache", new=AsyncMock(return_value=True)) as mock_set,
            patch.object(cr_mod, "search_kinopoisk", new=AsyncMock(return_value=[])),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.search", new=_fake_tmdb),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_search_queries_for_tmdb",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_titles_batch_to_uzbek",
                new=AsyncMock(return_value={"movie:348893": "Boyka 4"}),
            ),
        ):
            res = await cr_mod.external_search(
                request=_make_request(), q="boyka", media_type="all", limit=10, db=s
            )

    await engine.dispose()

    assert [r.tmdb_id for r in res.results] == [348893]
    assert mock_set.await_args.args[0].startswith("cache:ext_search:v6:")


@pytest.mark.asyncio
async def test_external_search_expands_franchise_parts_for_boyka_and_sorts_newest_first():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _fake_tmdb(self, query, content_type="movie"):
        if content_type == "movie":
            return [
                {
                    "tmdb_id": 348893,
                    "content_type": "movie",
                    "title": "Boyka: Undisputed IV",
                    "original_title": "Boyka: Undisputed IV",
                    "release_year": 2016,
                    "poster_url": "https://img/u4.jpg",
                    "vote_average": 7.2,
                    "vote_count": 2400,
                    "popularity": 45.0,
                }
            ]
        return []

    async def _fake_details(self, tmdb_id, kind="movie", content_type=None):
        if tmdb_id == 348893:
            return {"tmdb_id": 348893, "belongs_to_collection": {"id": 19055, "name": "Undisputed Collection"}}
        return None

    async def _fake_collection(self, collection_id):
        assert collection_id == 19055
        return {
            "id": 19055,
            "name": "Undisputed",
            "parts": [
                {"tmdb_id": 1001, "content_type": "movie", "title": "Undisputed", "original_title": "Undisputed", "release_year": 2002, "release_date": "2002-08-23", "poster_url": "https://img/u1.jpg", "vote_average": 6.4, "vote_count": 600, "popularity": 20.0},
                {"tmdb_id": 1002, "content_type": "movie", "title": "Undisputed II", "original_title": "Undisputed II", "release_year": 2006, "release_date": "2006-04-11", "poster_url": "https://img/u2.jpg", "vote_average": 7.0, "vote_count": 900, "popularity": 25.0},
                {"tmdb_id": 1003, "content_type": "movie", "title": "Undisputed III: Redemption", "original_title": "Undisputed III: Redemption", "release_year": 2010, "release_date": "2010-05-01", "poster_url": "https://img/u3.jpg", "vote_average": 7.3, "vote_count": 1500, "popularity": 30.0},
                {"tmdb_id": 348893, "content_type": "movie", "title": "Boyka: Undisputed IV", "original_title": "Boyka: Undisputed IV", "release_year": 2016, "release_date": "2016-09-22", "poster_url": "https://img/u4.jpg", "vote_average": 7.2, "vote_count": 2400, "popularity": 45.0},
            ],
        }

    async with sf() as s:
        with (
            patch.object(cr_mod, "get_cache", new=AsyncMock(return_value=None)),
            patch.object(cr_mod, "set_cache", new=AsyncMock(return_value=True)) as mock_set,
            patch.object(cr_mod, "search_kinopoisk", new=AsyncMock(return_value=[])),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.search", new=_fake_tmdb),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.get_details", new=_fake_details),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.get_collection_details", new=_fake_collection),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_search_queries_for_tmdb",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_titles_batch_to_uzbek",
                new=AsyncMock(return_value={}),
            ),
        ):
            res = await cr_mod.external_search(
                request=_make_request(), q="boyka", media_type="all", limit=18, db=s
            )

    await engine.dispose()

    assert [r.tmdb_id for r in res.results] == [348893, 1003, 1002, 1001]
    assert [r.release_year for r in res.results] == [2016, 2010, 2006, 2002]
    assert res.results[1].vote_average == 7.3
    assert mock_set.await_args.args[0].startswith("cache:ext_search:v6:")


@pytest.mark.asyncio
async def test_external_search_sorts_selected_results_newest_to_oldest():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _fake_tmdb(self, query, content_type="movie"):
        if content_type == "movie":
            return [
                {"tmdb_id": 1, "content_type": "movie", "title": "Spider-Man", "release_year": 2002, "poster_url": "https://img/1.jpg", "vote_average": 7.4, "vote_count": 19000, "popularity": 90.0},
                {"tmdb_id": 2, "content_type": "movie", "title": "Spider-Man: No Way Home", "release_year": 2021, "poster_url": "https://img/2.jpg", "vote_average": 8.0, "vote_count": 20000, "popularity": 120.0},
                {"tmdb_id": 3, "content_type": "movie", "title": "Spider-Man: Homecoming", "release_year": 2017, "poster_url": "https://img/3.jpg", "vote_average": 7.3, "vote_count": 22000, "popularity": 85.0},
                {"tmdb_id": 4, "content_type": "movie", "title": "Spider-Man: Brand New Day", "release_year": 2026, "poster_url": "https://img/4.jpg", "vote_average": 8.4, "vote_count": 500, "popularity": 150.0},
            ]
        return []

    async with sf() as s:
        with (
            patch.object(cr_mod, "get_cache", new=AsyncMock(return_value=None)),
            patch.object(cr_mod, "set_cache", new=AsyncMock(return_value=True)),
            patch.object(cr_mod, "search_kinopoisk", new=AsyncMock(return_value=[])),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.search", new=_fake_tmdb),
            patch("app.infrastructure.external.tmdb_client.TMDbClient.get_details", new=AsyncMock(return_value=None)),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_search_queries_for_tmdb",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "app.infrastructure.external.translator.translator_service.translate_titles_batch_to_uzbek",
                new=AsyncMock(return_value={}),
            ),
        ):
            res = await cr_mod.external_search(
                request=_make_request(), q="spider-man", media_type="all", limit=18, db=s
            )

    await engine.dispose()

    assert [r.release_year for r in res.results] == [2026, 2021, 2017, 2002]

