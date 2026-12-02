"""TDD tests for Slice 3: AI Director episode selector & anti-series-repeat rotation."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import delete

from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.smm import SmmClipJobModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel


@pytest.mark.asyncio
async def test_pick_top_series_episode_avoids_repeating_recent_series(db_session):
    from scraper.smm_worker import _pick_top_series_episode

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(EpisodeTranslationModel))
    await db_session.execute(delete(EpisodeModel))
    await db_session.execute(delete(SeasonModel))
    await db_session.execute(delete(SeriesModel))

    s_bb = SeriesModel(title="Mashaqqatlar sari", release_year=2008, imdb_rating=9.5, publish_status="published")
    s_got = SeriesModel(title="Taxtlar o'yini", release_year=2011, imdb_rating=9.2, publish_status="published")
    db_session.add_all([s_bb, s_got])
    await db_session.flush()

    se_bb = SeasonModel(series_id=s_bb.id, season_number=1)
    se_got = SeasonModel(series_id=s_got.id, season_number=7)
    db_session.add_all([se_bb, se_got])
    await db_session.flush()

    ep_bb = EpisodeModel(season_id=se_bb.id, episode_number=2, code="BB9891", short_code="9891", display_code="S1-CH2")
    ep_got = EpisodeModel(season_id=se_got.id, episode_number=4, code="GOT9892", short_code="9892", display_code="S7-CH4")
    db_session.add_all([ep_bb, ep_got])
    await db_session.flush()

    db_session.add_all([
        EpisodeTranslationModel(episode_id=ep_bb.id, language="O'zbekcha", storage_channel_message_id=101),
        EpisodeTranslationModel(episode_id=ep_got.id, language="O'zbekcha", storage_channel_message_id=102),
        SmmClipJobModel(movie_code="9890", title="Mashaqqatlar sari S01E01", media_type="episode", clip_mode="scene", status="scheduled"),
    ])
    await db_session.commit()

    picked = await _pick_top_series_episode(db_session)
    assert picked is not None
    assert picked.movie_code == "9892"
    assert "Taxtlar o'yini" in picked.title

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(EpisodeTranslationModel))
    await db_session.execute(delete(EpisodeModel))
    await db_session.execute(delete(SeasonModel))
    await db_session.execute(delete(SeriesModel))
    await db_session.commit()


@pytest.mark.asyncio
async def test_pick_top_series_episode_uses_ai_director_for_climax_episode(db_session):
    from scraper import smm_worker as worker_mod

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(EpisodeTranslationModel))
    await db_session.execute(delete(EpisodeModel))
    await db_session.execute(delete(SeasonModel))
    await db_session.execute(delete(SeriesModel))

    s_got = SeriesModel(title="Taxtlar o'yini", release_year=2011, imdb_rating=9.2, publish_status="published")
    db_session.add(s_got)
    await db_session.flush()

    se1 = SeasonModel(series_id=s_got.id, season_number=1)
    se6 = SeasonModel(series_id=s_got.id, season_number=6)
    se7 = SeasonModel(series_id=s_got.id, season_number=7)
    db_session.add_all([se1, se6, se7])
    await db_session.flush()

    e11 = EpisodeModel(season_id=se1.id, episode_number=1, code="E9893", short_code="9893", display_code="S1-CH1")
    e69 = EpisodeModel(season_id=se6.id, episode_number=9, code="E9894", short_code="9894", display_code="S6-CH9")
    e74 = EpisodeModel(season_id=se7.id, episode_number=4, code="E9895", short_code="9895", display_code="S7-CH4")
    db_session.add_all([e11, e69, e74])
    await db_session.flush()

    db_session.add_all([
        EpisodeTranslationModel(episode_id=e11.id, language="O'zbekcha", storage_channel_message_id=201),
        EpisodeTranslationModel(episode_id=e69.id, language="O'zbekcha", storage_channel_message_id=202),
        EpisodeTranslationModel(episode_id=e74.id, language="O'zbekcha", storage_channel_message_id=203),
    ])
    await db_session.commit()

    with patch.object(worker_mod, "_choose_best_viral_episode", new=AsyncMock(return_value=(7, 4))):
        picked = await worker_mod._pick_top_series_episode(db_session)

    assert picked is not None
    assert picked.movie_code == "9895"
    assert "S07E04" in picked.title

    await db_session.execute(delete(SmmClipJobModel))
    await db_session.execute(delete(EpisodeTranslationModel))
    await db_session.execute(delete(EpisodeModel))
    await db_session.execute(delete(SeasonModel))
    await db_session.execute(delete(SeriesModel))
    await db_session.commit()


@pytest.mark.asyncio
async def test_fetch_storage_message_safe_reconnects_and_retries_on_tl_or_socket_error():
    from scraper.smm_worker import _fetch_storage_message_safe

    calls = {"n": 0}
    fake_msg = object()

    class FakeClient:
        def __init__(self):
            self.disconnected = 0
            self.connected = 0

        async def disconnect(self):
            self.disconnected += 1

        async def connect(self):
            self.connected += 1

        async def get_messages(self, chat_id, ids=None):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ValueError("Constructor ID 7ad15240")
            return fake_msg

    client = FakeClient()
    res = await _fetch_storage_message_safe(client, -1003762157591, 1761)
    assert res is fake_msg
    assert calls["n"] == 2
    assert client.disconnected == 1
    assert client.connected == 1
