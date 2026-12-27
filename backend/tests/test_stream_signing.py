import pytest
from httpx import AsyncClient, ASGITransport

from app.core.config import settings
from app.core.stream_token import create_stream_token, verify_stream_token
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.series import SeriesModel, SeasonModel, EpisodeModel
from app.infrastructure.db.models.translation import MovieTranslationModel, EpisodeTranslationModel
from app.main import app


def test_stream_token_roundtrip_and_tamper():
    secret = "test-stream-secret-123"
    token = create_stream_token(
        secret=secret,
        chat_id=-1001234567890,
        message_id=42,
        media_type="movie",
        translation_id=7,
        ttl_seconds=3600,
        now=1_700_000_000,
    )
    payload = verify_stream_token(secret, token, now=1_700_000_100)
    assert payload["c"] == "-1001234567890"
    assert payload["m"] == 42
    assert payload["t"] == "movie"
    assert payload["tid"] == 7

    # Tampered token must fail
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    with pytest.raises(ValueError):
        verify_stream_token(secret, tampered, now=1_700_000_100)

    # Wrong secret must fail
    with pytest.raises(ValueError):
        verify_stream_token("wrong-secret", token, now=1_700_000_100)

    # Expired token must fail
    with pytest.raises(ValueError):
        verify_stream_token(secret, token, now=1_700_004_000)


@pytest.mark.asyncio
async def test_stream_url_endpoint_movie_and_episode(db_session, monkeypatch):
    movie = MovieModel(
        title="Stream Test Movie",
        code="STM001",
        publish_status="published",
    )
    draft_movie = MovieModel(
        title="Draft Movie",
        code="STM002",
        publish_status="pending",
    )
    series = SeriesModel(title="Stream Test Series", publish_status="published")
    db_session.add_all([movie, draft_movie, series])
    await db_session.flush()

    season = SeasonModel(series_id=series.id, season_number=1)
    db_session.add(season)
    await db_session.flush()

    ep = EpisodeModel(season_id=season.id, episode_number=1, code="STMEP1", display_code="S1E1", title="Ep 1")
    db_session.add(ep)
    await db_session.flush()

    m_trans = MovieTranslationModel(
        movie_id=movie.id,
        language="O'zbekcha",
        storage_channel_message_id=555,
    )
    m_trans_no_msg = MovieTranslationModel(
        movie_id=movie.id,
        language="Ruscha",
        storage_channel_message_id=None,
    )
    draft_trans = MovieTranslationModel(
        movie_id=draft_movie.id,
        language="O'zbekcha",
        storage_channel_message_id=777,
    )
    ep_trans = EpisodeTranslationModel(
        episode_id=ep.id,
        language="O'zbekcha",
        storage_channel_message_id=888,
    )
    db_session.add_all([m_trans, m_trans_no_msg, draft_trans, ep_trans])
    await db_session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 503 when not configured
        monkeypatch.setattr(settings, "STREAM_SERVICE_URL", "")
        monkeypatch.setattr(settings, "STREAM_SIGNING_SECRET", "")
        resp_unconfigured = await ac.get(
            f"/api/v1/stream/url?media_type=movie&translation_id={m_trans.id}"
        )
        assert resp_unconfigured.status_code == 503

        # Configure stream service
        monkeypatch.setattr(settings, "STREAM_SERVICE_URL", "https://stream.example.com/")
        monkeypatch.setattr(settings, "STREAM_SIGNING_SECRET", "super-secret-stream-key")
        monkeypatch.setattr(settings, "STREAM_TOKEN_TTL_SECONDS", 7200)

        # Published movie translation -> 200 with verifiable token
        resp_movie = await ac.get(
            f"/api/v1/stream/url?media_type=movie&translation_id={m_trans.id}"
        )
        assert resp_movie.status_code == 200
        body = resp_movie.json()
        assert body["stream_url"].startswith("https://stream.example.com/s/")
        assert body["expires_in"] == 7200
        assert body["translation_id"] == m_trans.id
        assert body["language"] == "O'zbekcha"
        token = body["stream_url"].rsplit("/s/", 1)[-1]
        claims = verify_stream_token("super-secret-stream-key", token)
        assert claims["m"] == 555
        assert claims["t"] == "movie"

        # Published episode translation -> 200
        resp_ep = await ac.get(
            f"/api/v1/stream/url?media_type=episode&translation_id={ep_trans.id}"
        )
        assert resp_ep.status_code == 200
        ep_token = resp_ep.json()["stream_url"].rsplit("/s/", 1)[-1]
        assert verify_stream_token("super-secret-stream-key", ep_token)["m"] == 888

        # Missing storage_channel_message_id -> 404
        resp_no_msg = await ac.get(
            f"/api/v1/stream/url?media_type=movie&translation_id={m_trans_no_msg.id}"
        )
        assert resp_no_msg.status_code == 404

        # Unpublished movie -> 404
        resp_draft = await ac.get(
            f"/api/v1/stream/url?media_type=movie&translation_id={draft_trans.id}"
        )
        assert resp_draft.status_code == 404

        # Non-existent translation -> 404
        resp_missing = await ac.get(
            "/api/v1/stream/url?media_type=movie&translation_id=999999"
        )
        assert resp_missing.status_code == 404
