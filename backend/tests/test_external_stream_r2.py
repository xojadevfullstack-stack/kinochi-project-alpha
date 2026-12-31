"""Tests for Cloudflare R2 external_stream_url support (migration, signing fallback, admin PATCH)."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_admin
from app.core.config import settings
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel, MovieTranslationModel
from app.main import app

MIGRATION_PATH = (
    Path(__file__).resolve().parent.parent
    / "alembic"
    / "versions"
    / "z6c7d8e9f0a1_add_external_stream_url_columns.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("mig_ext_stream", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None, f"Missing migration: {MIGRATION_PATH}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_external_stream_url_migration_chain_and_sql():
    mod = _load_migration()
    assert mod.revision == "z6c7d8e9f0a1"
    assert mod.down_revision == "y5b6c7d8e9f0"
    mock_op = MagicMock()
    with patch.object(mod, "op", mock_op):
        mod.upgrade()
        up_sql = [c.args[0] for c in mock_op.execute.call_args_list]
        for table in ("movie_translations", "episode_translations"):
            assert any(
                f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS external_stream_url VARCHAR(1024)" in s
                for s in up_sql
            )
        mock_op.execute.reset_mock()
        mod.downgrade()
        down_sql = [c.args[0] for c in mock_op.execute.call_args_list]
        for table in ("movie_translations", "episode_translations"):
            assert f"ALTER TABLE {table} DROP COLUMN IF EXISTS external_stream_url" in down_sql


@pytest.mark.asyncio
async def test_stream_url_prefers_external_r2_without_vps(db_session, monkeypatch):
    movie = MovieModel(title="R2 Movie", code="R2M001", publish_status="published")
    draft = MovieModel(title="R2 Draft", code="R2M002", publish_status="pending")
    series = SeriesModel(title="R2 Series", publish_status="published")
    db_session.add_all([movie, draft, series])
    await db_session.flush()

    season = SeasonModel(series_id=series.id, season_number=1)
    db_session.add(season)
    await db_session.flush()

    ep = EpisodeModel(season_id=season.id, episode_number=1, code="R2EP1", display_code="S1E1", title="Ep 1")
    db_session.add(ep)
    await db_session.flush()

    m_r2 = MovieTranslationModel(
        movie_id=movie.id,
        language="O'zbekcha",
        storage_channel_message_id=None,
        external_stream_url="https://pub-demo.r2.dev/movies/r2-movie.mp4",
    )
    m_draft_r2 = MovieTranslationModel(
        movie_id=draft.id,
        language="O'zbekcha",
        external_stream_url="https://pub-demo.r2.dev/movies/draft.mp4",
    )
    ep_r2 = EpisodeTranslationModel(
        episode_id=ep.id,
        language="O'zbekcha",
        external_stream_url="https://pub-demo.r2.dev/series/s1e1.mp4",
    )
    m_no_r2 = MovieTranslationModel(
        movie_id=movie.id,
        language="Ruscha",
        storage_channel_message_id=900,
    )
    db_session.add_all([m_r2, m_draft_r2, ep_r2, m_no_r2])
    await db_session.commit()

    monkeypatch.setattr(settings, "STREAM_SERVICE_URL", "")
    monkeypatch.setattr(settings, "STREAM_SIGNING_SECRET", "")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_movie = await ac.get(f"/api/v1/stream/url?media_type=movie&translation_id={m_r2.id}")
        assert r_movie.status_code == 200
        body = r_movie.json()
        assert body["stream_url"] == "https://pub-demo.r2.dev/movies/r2-movie.mp4"
        assert body["source"] == "external"
        assert body["expires_in"] == 0

        r_ep = await ac.get(f"/api/v1/stream/url?media_type=episode&translation_id={ep_r2.id}")
        assert r_ep.status_code == 200
        assert r_ep.json()["stream_url"] == "https://pub-demo.r2.dev/series/s1e1.mp4"

        # Draft media with R2 URL must NOT be exposed publicly
        r_draft = await ac.get(f"/api/v1/stream/url?media_type=movie&translation_id={m_draft_r2.id}")
        assert r_draft.status_code == 503

        # No R2 URL and no VPS stream service -> 503
        r_vps = await ac.get(f"/api/v1/stream/url?media_type=movie&translation_id={m_no_r2.id}")
        assert r_vps.status_code == 503


@pytest.mark.asyncio
async def test_admin_patch_external_stream_url_validation_and_clear(db_session):
    movie = MovieModel(title="Patch R2 Movie", code="R2M003", publish_status="published")
    db_session.add(movie)
    await db_session.flush()
    trans = MovieTranslationModel(movie_id=movie.id, language="O'zbekcha")
    db_session.add(trans)
    await db_session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Unauthorized without admin token
        r_unauth = await ac.patch(
            f"/api/v1/stream/translations/movie/{trans.id}",
            json={"external_stream_url": "https://pub-demo.r2.dev/a.mp4"},
        )
        assert r_unauth.status_code == 401

        fake_admin = MagicMock(id=1, role="admin")
        app.dependency_overrides[get_current_admin] = lambda: fake_admin
        try:
            # Reject insecure/invalid URLs
            for bad_url in ("http://pub-demo.r2.dev/a.mp4", "javascript:alert(1)", "not-a-url"):
                r_bad = await ac.patch(
                    f"/api/v1/stream/translations/movie/{trans.id}",
                    json={"external_stream_url": bad_url},
                )
                assert r_bad.status_code == 400, f"Expected 400 for {bad_url!r}, got {r_bad.status_code}"

            # Save valid HTTPS URL
            r_ok = await ac.patch(
                f"/api/v1/stream/translations/movie/{trans.id}",
                json={"external_stream_url": "https://pub-demo.r2.dev/movies/ok.mp4"},
            )
            assert r_ok.status_code == 200
            assert r_ok.json()["external_stream_url"] == "https://pub-demo.r2.dev/movies/ok.mp4"

            # Clear URL with empty string
            r_clr = await ac.patch(
                f"/api/v1/stream/translations/movie/{trans.id}",
                json={"external_stream_url": ""},
            )
            assert r_clr.status_code == 200
            assert r_clr.json()["external_stream_url"] is None
        finally:
            app.dependency_overrides.clear()
