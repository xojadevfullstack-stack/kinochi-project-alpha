"""RED/GREEN tests for Slice C: 3-language search, apostrophes, Cyrillic<->Latin, codes, genres, starvation, external published filter."""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.requests import Request

from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
from app.infrastructure.db.repositories.series_repository import SeriesRepository
from app.infrastructure.db.session import Base
import app.api.v1.content_requests as cr_mod
import app.api.v1.search as search_mod


@pytest.mark.asyncio
async def test_slice_c_multilingual_apostrophes_cyrillic_codes_genres_and_starvation():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with sf() as s:
        c_act = CategoryModel(name="Jangari", slug="jangari")
        c_dor = CategoryModel(name="Dorama", slug="dorama")
        c_ani = CategoryModel(name="Anime", slug="anime")
        s.add_all([c_act, c_dor, c_ani])
        await s.flush()

        m_spdr = MovieModel(
            title="O'rgimchak odam: Uyga yo'l yo'q",
            original_title="Spider-Man: No Way Home",
            title_ru="Человек-паук: Нет пути домой",
            title_en="Spider-Man: No Way Home",
            genres="Jangari, Fantastika",
            code="SPDR01",
            short_code="1001",
            tmdb_id=634649,
            release_year=2021,
            imdb_rating=8.2,
            publish_status="published",
        )
        m_spdr.categories = [c_act]

        m_avng = MovieModel(
            title="Qasoskorlar: Intiho",
            original_title="Avengers: Endgame",
            title_ru="Мстители: Финал",
            title_en="Avengers: Endgame",
            search_aliases=None,
            genres="Jangari",
            code="AVNG01",
            short_code="1002",
            tmdb_id=299534,
            release_year=2019,
            imdb_rating=8.4,
            publish_status="published",
        )
        m_apos = MovieModel(
            title="Ko\u2018rkam bo\u02bcron",
            original_title="Beautiful Storm",
            title_ru="Красивый шторм",
            title_en="Beautiful Storm",
            code="STRM01",
            short_code="1003",
            release_year=2023,
            imdb_rating=7.0,
            publish_status="published",
        )
        m_pending = MovieModel(
            title="Kutilayotgan Film",
            original_title="Pending Film",
            title_ru="Ожидаемый фильм",
            title_en="Pending Film",
            code="PND001",
            short_code="1004",
            tmdb_id=888001,
            release_year=2026,
            publish_status="pending",
        )
        extra_movies = [
            MovieModel(title=f"Qahramon {i}", code=f"HR00{i}", short_code=str(2000 + i), release_year=2022, imdb_rating=7.0 + i * 0.1, publish_status="published")
            for i in range(1, 7)
        ]

        s_kalmar = SeriesModel(
            title="Kalmar o'yini",
            original_title="오징어 게임",
            title_ru="Игра в кальмара",
            title_en="Squid Game",
            tmdb_id=93405,
            release_year=2021,
            imdb_rating=8.0,
            publish_status="published",
        )
        s_kalmar.categories = [c_dor]

        s_hero = SeriesModel(
            title="Qahramon",
            original_title="Hero",
            title_ru="Герой",
            title_en="Hero",
            tmdb_id=777099,
            release_year=2024,
            imdb_rating=9.5,
            publish_status="published",
        )
        s.add_all([m_spdr, m_avng, m_apos, m_pending, *extra_movies, s_kalmar, s_hero])
        await s.flush()
        sn = SeasonModel(series_id=s_kalmar.id, season_number=1, title="1-mavsum")
        s.add(sn)
        await s.flush()
        s.add(EpisodeModel(season_id=sn.id, episode_number=1, title="1-qism", code="s_1_e1", display_code="S1-CH1", short_code="3955"))
        await s.commit()

        req = Request({"type": "http", "method": "GET", "path": "/api/v1/search/live", "headers": [], "query_string": b"", "client": ("127.0.0.1", 12345)})
        m_repo = MovieRepositoryImpl(s)
        s_repo = SeriesRepository(s)

        with patch.object(search_mod, "get_cache", new=AsyncMock(return_value=None)), \
             patch.object(search_mod, "set_cache", new=AsyncMock(return_value=True)):
            # 1. U+2018 & U+02BC apostrophe stripping in SQL
            r_apos = await search_mod.live_search(request=req, q="korkam boron", limit=5, include_adult=True, db=s)
            assert any(x.id == m_apos.id for x in r_apos.results)

            # 2. UZ Cyrillic -> DB Latin
            r_uzc = await search_mod.live_search(request=req, q="Ўргимчак одам", limit=5, include_adult=True, db=s)
            assert any(x.id == m_spdr.id for x in r_uzc.results)
            r_kal_c = await search_mod.live_search(request=req, q="Калмар ўйини", limit=5, include_adult=True, db=s)
            assert any(x.id == s_kalmar.id for x in r_kal_c.results)

            # 3. RU translit Latin without search_aliases
            r_ru_lat = await search_mod.live_search(request=req, q="Mstiteli", limit=5, include_adult=True, db=s)
            assert any(x.id == m_avng.id for x in r_ru_lat.results)

            # 4. Lowercase movie code
            r_code = await search_mod.live_search(request=req, q="spdr01", limit=5, include_adult=True, db=s)
            assert any(x.id == m_spdr.id for x in r_code.results)

            # 5. Genre tags in live & repo search
            r_genre = await search_mod.live_search(request=req, q="Jangari", limit=5, include_adult=True, db=s)
            assert any(x.id == m_spdr.id for x in r_genre.results)
            r_dor = await search_mod.live_search(request=req, q="Dorama", limit=5, include_adult=True, db=s)
            assert any(x.id == s_kalmar.id for x in r_dor.results)
            m_g, _ = await m_repo.search_by_title("Jangari", publish_status="published")
            assert any(x.id == m_spdr.id for x in m_g)
            s_d, _ = await s_repo.search_series("Dorama", publish_status="published")
            assert any(x.id == s_kalmar.id for x in s_d)

            # 6. Repository short_code & episode short_code
            m_sc, _ = await m_repo.search_by_title("1001", publish_status="published")
            assert any(x.id == m_spdr.id for x in m_sc)
            s_ep, _ = await s_repo.search_series("3955", publish_status="published")
            assert any(x.id == s_kalmar.id for x in s_ep)

            # 7. Anti-starvation: exact-match series must appear alongside movies within limit=5
            r_hero = await search_mod.live_search(request=req, q="Qahramon", limit=5, include_adult=True, db=s)
            assert any(x.type == "series" and x.id == s_hero.id for x in r_hero.results), r_hero.results

        # 8. external-search must NOT mark pending media as in_library=True
        ext_req = Request({"type": "http", "method": "GET", "path": "/api/v1/content-requests/external-search", "headers": [], "query_string": b"", "client": ("127.0.0.1", 12345)})

        async def _fake_tmdb(self, query, content_type="movie"):
            if content_type == "movie":
                return [{"tmdb_id": 888001, "title": "Ожидаемый фильм", "original_title": "Pending Film", "release_year": 2026, "vote_average": 7.1}]
            return []

        with patch.object(cr_mod, "get_cache", new=AsyncMock(return_value=None)), \
             patch.object(cr_mod, "set_cache", new=AsyncMock(return_value=True)), \
             patch.object(cr_mod, "search_kinopoisk", new=AsyncMock(return_value=[])), \
             patch("app.infrastructure.external.tmdb_client.TMDbClient.search", new=_fake_tmdb):
            ext = await cr_mod.external_search(request=ext_req, q="Pending Film", media_type="all", limit=10, db=s)
            assert ext.total == 1
            assert ext.results[0].in_library is False
            assert ext.results[0].library_code is None

    await engine.dispose()
