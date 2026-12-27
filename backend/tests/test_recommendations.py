import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.core.recommendations as recommendations_mod
from app.infrastructure.db.models.category import CategoryModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.user import UserModel
from app.infrastructure.db.models.watch_history import WatchHistoryModel
from app.infrastructure.db.session import Base


@pytest.fixture
async def rec_db(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def no_cache(*args, **kwargs):
        return None

    async def no_set(*args, **kwargs):
        return None

    monkeypatch.setattr(recommendations_mod, "async_session_factory", session_factory)
    monkeypatch.setattr(recommendations_mod, "get_cache", no_cache)
    monkeypatch.setattr(recommendations_mod, "set_cache", no_set)

    try:
        yield session_factory
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_completed_series_contributes_to_genre_scores_and_is_excluded(rec_db):
    async with rec_db() as session:
        user = UserModel(telegram_id=10001, first_name="Test")
        cat_drama = CategoryModel(name="Drama", slug="drama")
        cat_action = CategoryModel(name="Jangari", slug="jangari")
        session.add_all([user, cat_drama, cat_action])
        await session.flush()

        watched_series = SeriesModel(
            title="Watched Drama Series",
            publish_status="published",
            is_18_plus=False,
            imdb_rating=9.1,
        )
        watched_series.categories = [cat_drama]

        other_drama_series = SeriesModel(
            title="Recommended Drama Series",
            publish_status="published",
            is_18_plus=False,
            imdb_rating=8.2,
        )
        other_drama_series.categories = [cat_drama]

        drama_movies = [
            MovieModel(
                title=f"Recommended Drama Movie {i}",
                code=f"DRM0{i}",
                publish_status="published",
                is_18_plus=False,
                genres="Drama",
                imdb_rating=8.5 - (i * 0.1),
            )
            for i in range(1, 6)
        ]
        for dm in drama_movies:
            dm.categories = [cat_drama]

        action_movie = MovieModel(
            title="Unrelated Action Movie",
            code="ACT01",
            publish_status="published",
            is_18_plus=False,
            genres="Jangari",
            imdb_rating=9.5,
        )
        action_movie.categories = [cat_action]

        session.add_all([watched_series, other_drama_series, *drama_movies, action_movie])
        await session.flush()

        season = SeasonModel(series_id=watched_series.id, season_number=1)
        session.add(season)
        await session.flush()

        ep = EpisodeModel(
            season_id=season.id,
            episode_number=1,
            code="EP001",
            display_code="S1-E1",
        )
        session.add(ep)
        await session.flush()

        wh = WatchHistoryModel(user_id=user.id, episode_id=ep.id, status="completed")
        session.add(wh)
        await session.commit()
        user_id = user.id
        watched_series_id = watched_series.id

    recs = await recommendations_mod.get_user_recommendations(user_id)
    rec_series_ids = {r["id"] for r in recs if r["type"] == "series"}
    rec_titles = {r["title"] for r in recs}

    assert watched_series_id not in rec_series_ids
    assert "Recommended Drama Series" in rec_titles
    assert "Recommended Drama Movie 1" in rec_titles
    assert "Unrelated Action Movie" not in rec_titles


@pytest.mark.asyncio
async def test_recommendations_exclude_adult_media_in_genre_and_fallback(rec_db):
    async with rec_db() as session:
        genre_user = UserModel(telegram_id=20001, first_name="GenreUser")
        cold_user = UserModel(telegram_id=20002, first_name="ColdUser")
        cat_action = CategoryModel(name="Jangari", slug="jangari")
        cat_adult = CategoryModel(name="18+ Kattalar", slug="18-plus")
        session.add_all([genre_user, cold_user, cat_action, cat_adult])
        await session.flush()

        watched_movie = MovieModel(
            title="Watched Action",
            code="WACT1",
            publish_status="published",
            is_18_plus=False,
            genres="Jangari",
            imdb_rating=7.0,
        )
        watched_movie.categories = [cat_action]

        safe_movie = MovieModel(
            title="Safe Action Movie",
            code="SAFE1",
            publish_status="published",
            is_18_plus=False,
            genres="Jangari",
            imdb_rating=7.5,
        )
        safe_movie.categories = [cat_action]

        safe_series = SeriesModel(
            title="Safe Action Series",
            publish_status="published",
            is_18_plus=False,
            imdb_rating=7.6,
        )
        safe_series.categories = [cat_action]

        adult_flag_movie = MovieModel(
            title="Adult Flag Movie",
            code="ADL01",
            publish_status="published",
            is_18_plus=True,
            genres="Jangari",
            imdb_rating=9.9,
        )
        adult_flag_movie.categories = [cat_action]

        adult_cat_movie = MovieModel(
            title="Adult Category Movie",
            code="ADL02",
            publish_status="published",
            is_18_plus=False,
            genres="Jangari",
            imdb_rating=9.8,
        )
        adult_cat_movie.categories = [cat_action, cat_adult]

        adult_genre_movie = MovieModel(
            title="Adult Genre Movie",
            code="ADL03",
            publish_status="published",
            is_18_plus=False,
            genres="Erotika",
            imdb_rating=9.7,
        )
        adult_genre_movie.categories = [cat_action]

        adult_flag_series = SeriesModel(
            title="Adult Flag Series",
            publish_status="published",
            is_18_plus=True,
            imdb_rating=9.9,
        )
        adult_flag_series.categories = [cat_action]

        adult_cat_series = SeriesModel(
            title="Adult Category Series",
            publish_status="published",
            is_18_plus=False,
            imdb_rating=9.8,
        )
        adult_cat_series.categories = [cat_action, cat_adult]

        session.add_all(
            [
                watched_movie,
                safe_movie,
                safe_series,
                adult_flag_movie,
                adult_cat_movie,
                adult_genre_movie,
                adult_flag_series,
                adult_cat_series,
            ]
        )
        await session.flush()

        session.add(WatchHistoryModel(user_id=genre_user.id, movie_id=watched_movie.id, status="completed"))
        await session.commit()
        genre_uid = genre_user.id
        cold_uid = cold_user.id

    adult_titles = {
        "Adult Flag Movie",
        "Adult Category Movie",
        "Adult Genre Movie",
        "Adult Flag Series",
        "Adult Category Series",
    }

    genre_recs = await recommendations_mod.get_user_recommendations(genre_uid)
    genre_titles = {r["title"] for r in genre_recs}
    assert genre_titles.isdisjoint(adult_titles)
    assert {"Safe Action Movie", "Safe Action Series"}.issubset(genre_titles)

    cold_recs = await recommendations_mod.get_user_recommendations(cold_uid)
    cold_titles = {r["title"] for r in cold_recs}
    assert cold_titles.isdisjoint(adult_titles)
    assert {"Safe Action Movie", "Safe Action Series"}.issubset(cold_titles)


@pytest.mark.asyncio
async def test_adult_watch_history_does_not_leak_adult_recommendations(rec_db):
    async with rec_db() as session:
        user = UserModel(telegram_id=30001, first_name="AdultHistoryUser")
        cat_adult = CategoryModel(name="18+ Kattalar", slug="18-plus")
        cat_drama = CategoryModel(name="Drama", slug="drama")
        session.add_all([user, cat_adult, cat_drama])
        await session.flush()

        watched_adult = MovieModel(
            title="Watched Adult",
            code="WADL1",
            publish_status="published",
            is_18_plus=True,
            genres="Erotika",
            imdb_rating=8.0,
        )
        watched_adult.categories = [cat_adult]

        other_adult = MovieModel(
            title="Other Adult Movie",
            code="OADL1",
            publish_status="published",
            is_18_plus=False,
            genres="Erotika",
            imdb_rating=9.5,
        )
        other_adult.categories = [cat_adult]

        safe_movie = MovieModel(
            title="Safe Drama Movie",
            code="SDRM1",
            publish_status="published",
            is_18_plus=False,
            genres="Drama",
            imdb_rating=7.8,
        )
        safe_movie.categories = [cat_drama]

        session.add_all([watched_adult, other_adult, safe_movie])
        await session.flush()
        session.add(WatchHistoryModel(user_id=user.id, movie_id=watched_adult.id, status="completed"))
        await session.commit()
        user_id = user.id

    recs = await recommendations_mod.get_user_recommendations(user_id)
    rec_titles = {r["title"] for r in recs}
    assert "Other Adult Movie" not in rec_titles
    assert "Safe Drama Movie" in rec_titles
