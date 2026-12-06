"""Tests enforcing strict isolation between Kinolar/Seriallar and Anime/Paged sections."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_db_session
from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.page import PageModel
from app.infrastructure.db.models.series import SeriesModel
from app.infrastructure.db.session import Base
from app.main import app


@pytest.fixture
async def catalog_isolation_db():
    """Seed an isolated in-memory database covering movies, series, anime, dorama, and cartoons."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as db:
        cat_action = CategoryModel(id=1, name="Jangari", slug="action")
        cat_anime = CategoryModel(id=2, name="Anime", slug="anime")
        cat_scifi = CategoryModel(id=7, name="Ilmiy fantastika", slug="Science Fiction (Sci-Fi)")
        cat_cartoon = CategoryModel(id=22, name="Animatsiya", slug="Animation")
        cat_dorama = CategoryModel(id=40, name="Doramalar", slug="doramalar")

        page_anime = PageModel(id=1, title="Anime", slug="anime", is_active=True)
        page_dorama = PageModel(id=5, title="Doramalar", slug="Dorama", is_active=True)
        page_cartoon = PageModel(id=8, title="Multfilm", slug="Cartoon", is_active=True)

        db.add_all(
            [
                cat_action,
                cat_anime,
                cat_scifi,
                cat_cartoon,
                cat_dorama,
                page_anime,
                page_dorama,
                page_cartoon,
            ]
        )
        await db.flush()

        m_regular = MovieModel(
            id=101,
            code="m101",
            title="Qasoskorlar",
            genres="Jangari, Fantastika",
            release_year=2024,
            publish_status="published",
        )
        m_regular.categories.append(cat_action)

        m_anime_paged = MovieModel(
            id=102,
            code="m102",
            title="Naruto: Qonli qamoqxona",
            genres="Jangari, Animatsiya",
            release_year=2024,
            publish_status="published",
        )
        m_anime_paged.categories.extend([cat_anime, cat_action, cat_cartoon])
        m_anime_paged.pages.append(page_anime)

        m_anime_genre_only = MovieModel(
            id=103,
            code="m103",
            title="Jodugarlar jangi 0",
            genres="Anime, Jangari",
            release_year=2024,
            publish_status="published",
        )
        m_anime_genre_only.categories.append(cat_action)

        m_cartoon = MovieModel(
            id=104,
            code="m104",
            title="Shrek 2",
            genres="Animatsiya, Oilaviy",
            release_year=2024,
            publish_status="published",
        )
        m_cartoon.categories.append(cat_cartoon)
        m_cartoon.pages.append(page_cartoon)

        s_regular = SeriesModel(
            id=201,
            title="Yigitlar",
            description="Oddiy serial",
            release_year=2024,
            publish_status="published",
        )
        s_regular.categories.extend([cat_action, cat_scifi])

        s_anime_paged = SeriesModel(
            id=202,
            title="Po'lat alximik",
            description="Anime serial",
            release_year=2024,
            publish_status="published",
        )
        s_anime_paged.categories.extend([cat_anime, cat_action, cat_cartoon])
        s_anime_paged.pages.append(page_anime)

        # Matches real-DB bug: anime series with cat_id=2 but no page_id=1
        s_anime_cat_only = SeriesModel(
            id=203,
            title="One Piece",
            description="Sarguzasht anime",
            release_year=2024,
            publish_status="published",
        )
        s_anime_cat_only.categories.extend([cat_anime, cat_action])

        s_dorama = SeriesModel(
            id=204,
            title="Orol",
            description="Koreya doramasi",
            release_year=2024,
            publish_status="published",
        )
        s_dorama.categories.append(cat_dorama)
        s_dorama.pages.append(page_dorama)

        s_cartoon = SeriesModel(
            id=205,
            title="Ajoyib raqamli sirk",
            description="Multserial",
            release_year=2024,
            publish_status="published",
        )
        s_cartoon.categories.append(cat_cartoon)
        s_cartoon.pages.append(page_cartoon)

        db.add_all(
            [
                m_regular,
                m_anime_paged,
                m_anime_genre_only,
                m_cartoon,
                s_regular,
                s_anime_paged,
                s_anime_cat_only,
                s_dorama,
                s_cartoon,
            ]
        )
        await db.commit()

    yield session_factory
    await engine.dispose()


@pytest.mark.asyncio
async def test_movies_exclude_anime_even_with_genre_search_and_category_filters(catalog_isolation_db):
    """Kinolar endpoints with exclude_paged/exclude_anime must never leak anime movies."""
    session_factory = catalog_isolation_db

    async def override_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = override_db
    client = TestClient(app)
    try:
        # 1. Default Movies page query (exclude_paged + exclude_anime) -> only regular movie 101
        r1 = client.get("/api/v1/movies?exclude_paged=true&exclude_anime=true")
        assert r1.status_code == 200
        assert [m["id"] for m in r1.json()["items"]] == [101]

        # 2. Genre filter (e.g. Jangari/action) must NOT bypass anime exclusion
        r2 = client.get("/api/v1/movies?exclude_paged=true&exclude_anime=true&genre=action")
        assert r2.status_code == 200
        assert [m["id"] for m in r2.json()["items"]] == [101]

        # 3. Search inside Movies page must NOT return anime movie
        r3 = client.get("/api/v1/movies?exclude_paged=true&exclude_anime=true&search=Naruto")
        assert r3.status_code == 200
        assert r3.json()["items"] == []

        # 4. Genre=anime inside Movies page must return 0 items when exclude_anime=true
        r4 = client.get("/api/v1/movies?exclude_paged=true&exclude_anime=true&genre=anime")
        assert r4.status_code == 200
        assert r4.json()["items"] == []

        # 5. Category=1 (Jangari) with exclude_anime=true must exclude anime movies
        r5 = client.get("/api/v1/movies?category_id=1&exclude_anime=true")
        assert r5.status_code == 200
        assert [m["id"] for m in r5.json()["items"]] == [101]

        # 6. Catalog "Barchasi" (no exclude flags) returns all 4 movies
        r6 = client.get("/api/v1/movies")
        assert r6.status_code == 200
        assert {m["id"] for m in r6.json()["items"]} == {101, 102, 103, 104}

        # 7. Anime page (category_id=2) includes anime movies
        r7 = client.get("/api/v1/movies?category_id=2")
        assert r7.status_code == 200
        assert {m["id"] for m in r7.json()["items"]} == {102, 103}

        # 8. Cartoon page (category_id=22) returns only cartoon 104 (not anime 102)
        r8 = client.get("/api/v1/movies?category_id=22")
        assert r8.status_code == 200
        assert [m["id"] for m in r8.json()["items"]] == [104]
    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_series_exclude_anime_even_with_filters_and_missing_page(catalog_isolation_db):
    """Seriallar endpoints must exclude all anime series (even without page_id=1) under any filter."""
    session_factory = catalog_isolation_db

    async def override_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = override_db
    client = TestClient(app)
    try:
        # 1. Series page query -> only regular series 201
        r1 = client.get("/api/v1/series?exclude_paged=true&exclude_anime=true")
        assert r1.status_code == 200
        assert [s["id"] for s in r1.json()["items"]] == [201]

        # 2. Genre=action on Seriallar must STILL exclude 202 and 203
        r2 = client.get("/api/v1/series?exclude_paged=true&exclude_anime=true&genre=action")
        assert r2.status_code == 200
        assert [s["id"] for s in r2.json()["items"]] == [201]

        # 3. Genre=scifi maps via genre_map to Science Fiction (Sci-Fi) / Fantastika
        r3 = client.get("/api/v1/series?exclude_paged=true&exclude_anime=true&genre=scifi")
        assert r3.status_code == 200
        assert [s["id"] for s in r3.json()["items"]] == [201]

        # 4. Search inside Seriallar excludes One Piece / Po'lat alximik
        r4 = client.get("/api/v1/series?exclude_paged=true&exclude_anime=true&search=One%20Piece")
        assert r4.status_code == 200
        assert r4.json()["items"] == []

        # 5. Anime page (category_id=2 and page_id=1) includes both 202 and 203
        r5 = client.get("/api/v1/series?category_id=2")
        assert r5.status_code == 200
        assert {s["id"] for s in r5.json()["items"]} == {202, 203}

        r6 = client.get("/api/v1/series?page_id=1")
        assert r6.status_code == 200
        assert {s["id"] for s in r6.json()["items"]} == {202, 203}

        # 6. Cartoons (category_id=22) returns only 205 (not anime 202)
        r7 = client.get("/api/v1/series?category_id=22")
        assert r7.status_code == 200
        assert [s["id"] for s in r7.json()["items"]] == [205]

        # 7. Doramas (category_id=40 and page_id=5) return only 204
        r8 = client.get("/api/v1/series?category_id=40")
        assert r8.status_code == 200
        assert [s["id"] for s in r8.json()["items"]] == [204]
        r9 = client.get("/api/v1/series?page_id=5")
        assert r9.status_code == 200
        assert [s["id"] for s in r9.json()["items"]] == [204]
    finally:
        app.dependency_overrides.pop(get_db_session, None)
