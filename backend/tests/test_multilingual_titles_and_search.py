import importlib.util
from pathlib import Path
import pytest

from app.api.v1.movies import MovieCreate, MovieResponse, MovieUpdate
from app.domain.movies.entities import Movie
from app.domain.series.entities import SeriesCreate, SeriesSummary, SeriesUpdate
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel


def test_movie_and_series_models_have_multilingual_columns():
    for col in ("title", "original_title", "title_ru", "title_en", "search_aliases"):
        assert hasattr(MovieModel, col), f"MovieModel missing {col}"
        assert hasattr(SeriesModel, col), f"SeriesModel missing {col}"


def test_domain_and_api_schemas_support_multilingual_fields():
    m = Movie(
        id=1,
        title="Po'lat alximik: Birodarlik",
        original_title="鋼の錬金術師 FULLMETAL ALCHEMIST",
        title_ru="Стальной алхимик: Братство",
        title_en="Fullmetal Alchemist: Brotherhood",
        search_aliases="Metal alximik aka uka | Stalnoy alximik",
        code="TEST1",
    )
    assert m.title_ru == "Стальной алхимик: Братство"
    assert m.title_en == "Fullmetal Alchemist: Brotherhood"
    assert "Metal alximik aka uka" in (m.search_aliases or "")

    mc = MovieCreate(
        title="Po'lat alximik",
        title_ru="Стальной алхимик",
        title_en="Fullmetal Alchemist",
        search_aliases="stalnoy alximik",
    )
    mu = MovieUpdate(title_ru="Стальной алхимик", title_en="Fullmetal Alchemist", search_aliases="alias")
    mr = MovieResponse.model_validate(m)
    assert mc.title_en == "Fullmetal Alchemist"
    assert mu.title_ru == "Стальной алхимик"
    assert mr.title_en == "Fullmetal Alchemist: Brotherhood"

    sc = SeriesCreate(
        title="Po'lat alximik: Birodarlik",
        original_title="Hagane no Renkinjutsushi",
        title_ru="Стальной алхимик: Братство",
        title_en="Fullmetal Alchemist: Brotherhood",
        search_aliases="Metal alximik aka uka | Stalnoy alximik",
    )
    su = SeriesUpdate(original_title="Hagane", title_ru="Стальной", title_en="Fullmetal", search_aliases="x")
    assert sc.original_title == "Hagane no Renkinjutsushi"
    assert sc.title_en == "Fullmetal Alchemist: Brotherhood"
    assert su.title_ru == "Стальной"
    assert "title_ru" in SeriesSummary.model_fields
    assert "title_en" in SeriesSummary.model_fields
    assert "original_title" in SeriesSummary.model_fields
    assert "search_aliases" in SeriesSummary.model_fields


def test_multilingual_alembic_migration_branches_from_j0e1f2a3b4c5():
    versions_dir = Path(__file__).resolve().parent.parent / "alembic" / "versions"
    matches = list(versions_dir.glob("*add_multilingual_title_fields*.py"))
    assert len(matches) == 1, f"Expected 1 multilingual migration, found {matches}"
    spec = importlib.util.spec_from_file_location("multilingual_mig", str(matches[0]))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.down_revision == "j0e1f2a3b4c5"


@pytest.fixture
async def search_db(monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from app.infrastructure.db.session import Base
    import app.api.v1.search as search_mod

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def no_cache(*args, **kwargs):
        return None

    async def no_set(*args, **kwargs):
        return None

    monkeypatch.setattr(search_mod, "get_cache", no_cache)
    monkeypatch.setattr(search_mod, "set_cache", no_set)
    try:
        yield session_factory
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_multilingual_live_and_repo_search_for_series_and_movies(search_db):
    from starlette.requests import Request
    from app.api.v1.search import live_search
    from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl
    from app.infrastructure.db.repositories.series_repository import SeriesRepository

    async with search_db() as session:
        s = SeriesModel(
            title="Po'lat alximik: Birodarlik",
            original_title="Hagane no Renkinjutsushi",
            title_ru="Стальной алхимик: Братство",
            title_en="Fullmetal Alchemist: Brotherhood",
            search_aliases="Metal alximik aka uka | Stalnoy alximik | polat alximik birodarlik",
            release_year=2009,
            imdb_rating=8.7,
            publish_status="published",
        )
        m = MovieModel(
            title="O'rgimchak odam: Uyga yo'l yo'q",
            original_title="Spider-Man: No Way Home",
            title_ru="Человек-паук: Нет пути домой",
            title_en="Spider-Man: No Way Home",
            search_aliases="Chelovek pauk net puti domoy | orgimchak odam uyga yol yoq",
            code="SPDR1",
            release_year=2021,
            imdb_rating=8.2,
            publish_status="published",
        )
        session.add_all([s, m])
        await session.commit()

        req = Request({"type": "http", "method": "GET", "path": "/api/v1/search/live", "headers": [], "query_string": b"", "client": ("127.0.0.1", 12345)})

        for q in ("Fullmetal Alchemist", "Стальной алхимик", "Hagane no Renkinjutsushi", "stalnoy alximik", "metal alximik"):
            res = await live_search(request=req, q=q, limit=5, db=session)
            assert any(r.type == "series" and r.id == s.id for r in res.results), f"live_search missed series for {q!r}"
            matched = next(r for r in res.results if r.type == "series" and r.id == s.id)
            assert matched.original_title == "Hagane no Renkinjutsushi"

        for q in ("Человек-паук", "chelovek pauk", "No Way Home"):
            res = await live_search(request=req, q=q, limit=5, db=session)
            assert any(r.type == "movie" and r.id == m.id for r in res.results), f"live_search missed movie for {q!r}"

        s_repo = SeriesRepository(session)
        s_items, s_total = await s_repo.search_series("Стальной алхимик", publish_status="published")
        assert s_total >= 1 and any(x.id == s.id for x in s_items)
        s_items2, s_total2 = await s_repo.get_all_series(search="Fullmetal", publish_status="published")
        assert s_total2 >= 1 and any(x.id == s.id for x in s_items2)

        m_repo = MovieRepositoryImpl(session)
        m_items, m_total = await m_repo.search_by_title("Человек-паук", publish_status="published")
        assert m_total >= 1 and any(x.id == m.id for x in m_items)


@pytest.mark.asyncio
async def test_translator_handles_gemma4_thought_parts_and_normalizes_uzbek(monkeypatch):
    from unittest.mock import patch, MagicMock
    from app.infrastructure.external.translator import TranslatorService

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Thinking: Fullmetal Alchemist translates to...", "thought": True},
                        {"text": "Po‘lat alximik: Birodarlik"},
                    ]
                }
            }
        ]
    }
    svc = TranslatorService(api_key="mock_key")
    with patch("httpx.AsyncClient.post", return_value=mock_resp), \
         patch("app.infrastructure.external.translator.get_cache", return_value=None), \
         patch("app.infrastructure.external.translator.set_cache", return_value=True):
        title, ok = await svc.translate_title_to_uzbek(
            "Стальной алхимик: Братство",
            original_title="Hagane no Renkinjutsushi",
            en_title="Fullmetal Alchemist: Brotherhood",
            media_type="series",
            genres="Anime, Jangari",
            release_year=2009,
        )
    assert ok is True
    assert title == "Po'lat alximik: Birodarlik"


@pytest.mark.asyncio
async def test_enrich_movie_smart_populates_multilingual_titles_and_canonical_alchemist(monkeypatch):
    import scraper.smart_enricher as se

    async def fake_cats():
        return {"anime": 2, "jangari": 1}

    async def fake_search(query, content_type="movie"):
        return [
            {
                "id": 31911,
                "title": "Стальной алхимик: Братство",
                "original_title": "鋼の錬金術師 FULLMETAL ALCHEMIST",
                "release_year": 2009,
                "poster_url": "https://image.tmdb.org/t/p/w500/fmab.jpg",
                "vote_average": 8.7,
                "genre_ids": [16, 10759],
                "content_type": "tv",
            }
        ]

    async def fake_details(tmdb_id, content_type="tv", **kwargs):
        return {
            "id": 31911,
            "title": "Стальной алхимик: Братство",
            "title_en": "Fullmetal Alchemist: Brotherhood",
            "original_title": "鋼の錬金術師 FULLMETAL ALCHEMIST",
            "overview": "",
            "release_year": 2009,
            "runtime": 24,
            "vote_average": 8.7,
            "poster_url": "https://image.tmdb.org/t/p/w500/fmab.jpg",
            "genres_raw": [{"id": 16, "name": "Мультфильм"}, {"id": 10759, "name": "Боевик и Приключения"}],
        }

    async def fake_gemini(*args, **kwargs):
        return None

    monkeypatch.setattr(se, "get_all_categories_map", fake_cats)
    monkeypatch.setattr(se.tmdb_client, "search", fake_search)
    monkeypatch.setattr(se.tmdb_client, "get_details", fake_details)
    monkeypatch.setattr(se, "gemini_identify_movie", fake_gemini)

    meta = await se.enrich_movie_smart(
        raw_title="Metal alximik aka uka",
        year=2009,
        media_type="series",
        source="anitoob",
    )
    assert meta["title"] == "Po'lat alximik: Birodarlik"
    assert meta["title_ru"] == "Стальной алхимик: Братство"
    assert meta["title_en"] == "Fullmetal Alchemist: Brotherhood"
    assert meta["original_title"] == "鋼の錬金術師 FULLMETAL ALCHEMIST"
    aliases = (meta.get("search_aliases") or "").lower()
    assert "metal alximik aka uka" in aliases
    assert "stalnoy alximik" in aliases
    assert "polat alximik" in aliases


@pytest.mark.asyncio
async def test_movie_service_create_movie_persists_multilingual_fields(search_db):
    from app.application.movies.service import MovieService
    from app.infrastructure.db.repositories.movie_repo import MovieRepositoryImpl

    async with search_db() as session:
        svc = MovieService(MovieRepositoryImpl(session))
        created = await svc.create_movie(
            title="Po'lat alximik",
            original_title="Hagane no Renkinjutsushi",
            title_ru="Стальной алхимик",
            title_en="Fullmetal Alchemist",
            search_aliases="Metal alximik | Stalnoy alximik",
            publish_status="published",
        )
        assert created.title_ru == "Стальной алхимик"
        assert created.title_en == "Fullmetal Alchemist"
        assert created.search_aliases == "Metal alximik | Stalnoy alximik"


@pytest.mark.asyncio
async def test_search_matches_uzbek_apostrophe_titles_without_aliases(search_db):
    from app.domain.series.entities import SeriesCreate
    from app.infrastructure.db.repositories.series_repository import SeriesRepository

    async with search_db() as session:
        repo = SeriesRepository(session)
        await repo.create_series(
            SeriesCreate(
                title="Ko'rkam yigitlar",
                original_title="화랑",
                publish_status="published",
                search_aliases=None,
            )
        )
        await session.commit()
        items, total = await repo.search_series(title_query="korkam", publish_status="published")
        assert total == 1
        assert items[0].title == "Ko'rkam yigitlar"

