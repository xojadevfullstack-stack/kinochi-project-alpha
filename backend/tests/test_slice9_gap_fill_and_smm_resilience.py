from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.core.smm_stats import fetch_youtube_video_stats, fetch_zernio_tiktok_stats
from app.infrastructure.db.models.series import EpisodeModel, SeasonModel, SeriesModel
from app.infrastructure.db.models.source import SourceModel
from app.infrastructure.db.models.smm import SmmClipJobModel, SmmSettingsModel
from app.infrastructure.db.models.translation import EpisodeTranslationModel
from scraper.queue_manager import QueueItem
import scraper.telethon_moderator_pipeline as tmp_mod
from scraper.smm_worker import _pick_partial_failed_retry_job
from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline


def _make_session_factory(db_session):
    """Wrap test AsyncSession without closing or committing across internal scopes."""

    @asynccontextmanager
    async def _ctx():
        orig_commit = db_session.commit
        db_session.commit = db_session.flush
        try:
            yield db_session
        finally:
            db_session.commit = orig_commit

    return _ctx


def test_missing_episodes_in_range_detects_interior_gaps_and_targets():
    from scraper.telethon_moderator_pipeline import _missing_episodes_in_range

    gapped = set(range(1, 18)) | set(range(19, 67))  # 65 eps, 18 missing
    assert _missing_episodes_in_range(gapped, ep_count=25) == {18}
    assert _missing_episodes_in_range(set(range(1, 26)), ep_count=25) == set()
    assert _missing_episodes_in_range(gapped, ep_count=25, target_episodes={18, 19}) == {18}


@pytest.mark.asyncio
async def test_anitoob_does_not_false_skip_gapped_series_even_when_len_exceeds_ep_count(db_session):
    src = SourceModel(name="Titanlar hujumi (Attack on Titan)", type="superguruh", chat_id=-1001, topic_id=420)
    db_session.add(src)
    await db_session.flush()
    ser = SeriesModel(
        title="Titanlar hujumi (Attack on Titan)",
        tmdb_id=142901,
        release_year=2013,
        source_type="anitoob",
        source_id=src.id,
    )
    db_session.add(ser)
    await db_session.flush()
    sea = SeasonModel(series_id=ser.id, season_number=1, title="1-fasl")
    db_session.add(sea)
    await db_session.flush()
    for ep_num in list(range(1, 18)) + list(range(19, 67)):
        ep = EpisodeModel(season_id=sea.id, episode_number=ep_num, code=f"s1063_{ep_num}", display_code=f"s1063_{ep_num}", title=f"{ep_num}-qism")
        db_session.add(ep)
        await db_session.flush()
        db_session.add(EpisodeTranslationModel(episode_id=ep.id, language="O'zbek tilida", storage_channel_message_id=9000 + ep_num))
    await db_session.commit()

    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline._last_card_msg = None
    pipeline._notify = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(return_value=SimpleNamespace(is_duplicate=False, is_incomplete=True, matched_type="series", matched_id=ser.id, matched_title="Titanlar hujumi (Attack on Titan)"))
    )

    card_msg = SimpleNamespace(id=10, text="🔑 Kod: 100\n🎬 Nomi: Titanlar hujumi\n🎬 Qismi: 25", buttons=None)
    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=5))
    qm = MagicMock()
    qm.update_status_async = AsyncMock()

    item = QueueItem(
        id="anitoob_100",
        source="anitoob",
        source_id="100",
        title="Titanlar hujumi s1",
        year=2013,
        media_type="series",
        url="https://t.me/ANITOOBUZ_BOT?start=100",
    )

    with patch.object(tmp_mod, "async_session_factory", new=_make_session_factory(db_session)), \
         patch.object(tmp_mod, "poll_new_messages", new=AsyncMock(return_value=[card_msg])), \
         patch.object(tmp_mod, "QueueManager", return_value=qm), \
         patch.object(tmp_mod, "enrich_movie_smart", new=AsyncMock(return_value={"title": "Titanlar hujumi (Attack on Titan)", "release_year": 2013, "tmdb_id": 1429, "tmdb_content_type": "tv"})):
        await pipeline.run_anitoob_anime(item)

    already_calls = [c for c in qm.update_status.call_args_list if len(c.args) >= 2 and c.args[1] == "already_exists"]
    assert already_calls == []


@pytest.mark.asyncio
async def test_anitoob_targeted_gap_fill_uploads_only_requested_missing_episode(db_session):
    src = SourceModel(name="Titanlar hujumi (Attack on Titan)", type="superguruh", chat_id=-1001, topic_id=420)
    db_session.add(src)
    await db_session.flush()
    ser = SeriesModel(
        title="Titanlar hujumi (Attack on Titan) GapTest",
        tmdb_id=142902,
        release_year=2013,
        source_type="anitoob",
        source_id=src.id,
    )
    db_session.add(ser)
    await db_session.flush()
    sea = SeasonModel(series_id=ser.id, season_number=1, title="1-fasl")
    db_session.add(sea)
    await db_session.flush()
    for ep_num in list(range(1, 18)) + list(range(19, 26)):
        ep = EpisodeModel(season_id=sea.id, episode_number=ep_num, code=f"s1063b_{ep_num}", display_code=f"s1063b_{ep_num}", title=f"{ep_num}-qism")
        db_session.add(ep)
        await db_session.flush()
        db_session.add(EpisodeTranslationModel(episode_id=ep.id, language="O'zbek tilida", storage_channel_message_id=9000 + ep_num))
    await db_session.commit()

    pipeline = object.__new__(TelethonModeratorPipeline)
    pipeline.copy_only = True
    pipeline.notify_user = False
    pipeline.client = AsyncMock()
    pipeline._last_card_msg = None
    pipeline._notify = AsyncMock()
    pipeline.handle_sponsor_lock = AsyncMock(return_value=None)
    pipeline.safe_click = AsyncMock(return_value=(True, 0))
    pipeline._save_and_publish_anime_episode = AsyncMock(return_value="saved")
    pipeline._finalize_anime_series_status = AsyncMock(return_value=(True, "published"))
    pipeline.dup_checker = SimpleNamespace(
        check=AsyncMock(return_value=SimpleNamespace(is_duplicate=True, is_incomplete=False, matched_type="series", matched_id=999, matched_title="Other Series"))
    )

    watch_btn = SimpleNamespace(text="Tomosha qilish", data=b"yuklanolish=100")
    card_msg = SimpleNamespace(
        id=10,
        text="🔑 Kod: 100\n🎬 Nomi: Titanlar hujumi\n🎬 Qismi: 25",
        buttons=[[watch_btn]],
    )
    bot_video_msgs = [
        SimpleNamespace(id=20 + ep, text=f"Titanlar hujumi 1-fasl {ep}-qism", message=f"Titanlar hujumi 1-fasl {ep}-qism", video=object(), document=None, media=object(), file=SimpleNamespace(mime_type="video/mp4", name=f"ep{ep}.mp4", size=50_000_000), buttons=None)
        for ep in (1, 17, 18, 19, 25)
    ]
    first_click_msg = bot_video_msgs[0]

    async def fake_poll(*args, **kwargs):
        if kwargs.get("min_id", 0) <= 5:
            return [card_msg]
        return [first_click_msg]

    pipeline.client.send_message = AsyncMock(return_value=SimpleNamespace(id=5))
    pipeline.client.get_messages = AsyncMock(return_value=list(reversed(bot_video_msgs)))

    qm = MagicMock()
    qm.update_status_async = AsyncMock()

    item = QueueItem(
        id="anitoob_100_gap18",
        source="anitoob",
        source_id="100",
        title="Titanlar hujumi s1",
        year=2013,
        media_type="series",
        url="https://t.me/ANITOOBUZ_BOT?start=100",
        payload={"target_series_id": ser.id, "target_episodes": [18], "season_number": 1},
    )

    with patch.object(tmp_mod, "async_session_factory", new=_make_session_factory(db_session)), \
         patch.object(tmp_mod, "poll_new_messages", new=AsyncMock(side_effect=fake_poll)), \
         patch.object(tmp_mod, "QueueManager", return_value=qm), \
         patch.object(tmp_mod, "localize_media_poster_safe", new=AsyncMock()), \
         patch.object(tmp_mod, "AUTO_TOPIC_CHAT_ID", -1001), \
         patch.object(tmp_mod, "STORAGE_CHANNEL_ID", -1002), \
         patch.object(tmp_mod, "enrich_movie_smart", new=AsyncMock(return_value={"title": "Titanlar hujumi (Attack on Titan)", "release_year": 2013, "tmdb_id": 142902, "tmdb_content_type": "tv"})):
        result = await pipeline.run_anitoob_anime(item, max_episodes=15)

    assert result is True
    assert pipeline._save_and_publish_anime_episode.await_count == 1
    call_kwargs = pipeline._save_and_publish_anime_episode.await_args.kwargs
    assert call_kwargs["current_ep"] == 18
    assert call_kwargs["series_id"] == ser.id


@pytest.mark.asyncio
async def test_smm_partial_failed_retry_picks_old_created_but_recently_updated_job(db_session):
    now = datetime(2026, 12, 6, 16, 0, tzinfo=timezone.utc)
    cfg = SmmSettingsModel(
        id=1,
        enabled_platforms=["telegram", "youtube"],
    )
    cfg = await db_session.merge(cfg)
    job = SmmClipJobModel(
        clip_number=123,
        media_type="movie",
        movie_code="101",
        title="Test Film",
        status="completed",
        created_at=now - timedelta(days=4),
        updated_at=now - timedelta(hours=2),
        platforms_status={
            "telegram": {"enabled": True, "status": "published", "post_id": "555"},
            "youtube": {"enabled": True, "status": "failed", "error": "invalid_grant"},
        },
    )
    db_session.add(job)
    await db_session.commit()

    since_utc = now - timedelta(days=2)
    picked = await _pick_partial_failed_retry_job(db_session, cfg, since_utc=since_utc)
    assert picked is not None
    assert picked.id == job.id


@pytest.mark.asyncio
async def test_smm_stats_fetchers_return_empty_dict_on_http_timeout():
    with patch("httpx.AsyncClient.get", new=AsyncMock(side_effect=httpx.ReadTimeout("timeout"))):
        tk = await fetch_zernio_tiktok_stats("test_zernio_key")
        yt = await fetch_youtube_video_stats(["vid123"], "test_yt_key")

    assert tk == {}
    assert yt == {}
