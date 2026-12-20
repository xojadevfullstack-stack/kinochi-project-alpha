"""Tests for routing SMM clips and bot/worker/report errors strictly to forum topics instead of admin DM."""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import settings
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.smm import SmmSettingsModel
from app.infrastructure.db.models.translation import MovieTranslationModel
from app.infrastructure.telegram.telegram_client import TelegramClient
from scraper.smm_publishers.telegram_pub import send_admin_alert, send_smm_topic_clip
from scraper.smm_worker import enqueue_smm_clip_job, process_generating_job
from scraper.telegram_notifier import notify_admin_user, send_photo_to_user


def test_config_exposes_errors_and_smm_clips_topic_defaults():
    assert settings.BOT_ERRORS_TOPIC_ID == 13514
    assert settings.SMM_CLIPS_TOPIC_ID == 10000
    assert settings.POSTERS_TOPIC_ID == 9998


@pytest.mark.asyncio
async def test_send_admin_alert_routes_to_bot_errors_topic_when_supergroup_set(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123:BOT")
    monkeypatch.setenv("AUTO_TOPIC_CHAT_ID", "-1003847632555")
    monkeypatch.setenv("BOT_ERRORS_TOPIC_ID", "13514")
    monkeypatch.setenv("ADMIN_TELEGRAM_ID", "777888999")

    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = {"ok": True, "result": {"message_id": 11}}
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = mock_resp

    with patch("scraper.smm_publishers.telegram_pub.httpx.AsyncClient", return_value=mock_client):
        ok = await send_admin_alert("k_topic", "⚠️ Xato matni", admin_telegram_id="777888999")

    assert ok is True
    sent = mock_client.post.call_args.kwargs["json"]
    assert str(sent["chat_id"]) == "-1003847632555"
    assert sent["message_thread_id"] == 13514


@pytest.mark.asyncio
async def test_send_smm_topic_clip_attaches_buttons_for_semi_auto(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTO_TOPIC_CHAT_ID", "-1003847632555")
    monkeypatch.setenv("SMM_CLIPS_TOPIC_ID", "10000")
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"mp4")

    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = {"ok": True, "result": {"message_id": 22}}
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = mock_resp

    with patch("scraper.smm_publishers.telegram_pub.httpx.AsyncClient", return_value=mock_client):
        ok_semi = await send_smm_topic_clip(
            job_id=42, title="Logan", movie_code="5089", video_path=str(video), caption="Cap", bot_token="123:BOT", mode="SEMI_AUTO"
        )
        ok_auto = await send_smm_topic_clip(
            job_id=43, title="Venom", movie_code="5079", video_path=str(video), caption="Cap", bot_token="123:BOT", mode="FULL_AUTO"
        )

    assert ok_semi is True and ok_auto is True
    semi_data = mock_client.post.call_args_list[0].kwargs["data"]
    assert semi_data["chat_id"] == "-1003847632555"
    assert semi_data["message_thread_id"] == "10000"
    kb = json.loads(semi_data["reply_markup"])["inline_keyboard"]
    assert any(b.get("callback_data") == "smm_approve:42" for row in kb for b in row)

    auto_data = mock_client.post.call_args_list[1].kwargs["data"]
    assert auto_data["message_thread_id"] == "10000"
    assert "reply_markup" not in auto_data


@pytest.mark.asyncio
async def test_send_admin_smm_preview_suppresses_dm_when_topic_active(tmp_path, monkeypatch):
    from scraper.smm_publishers.telegram_pub import send_admin_smm_preview

    monkeypatch.setenv("BOT_TOKEN", "123:BOT")
    monkeypatch.setenv("AUTO_TOPIC_CHAT_ID", "-1003847632555")
    monkeypatch.setenv("SMM_CLIPS_TOPIC_ID", "10000")
    monkeypatch.delenv("SMM_ADMIN_DM_PREVIEWS", raising=False)
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"mp4")

    mock_client = AsyncMock()
    with patch("scraper.smm_publishers.telegram_pub.httpx.AsyncClient", return_value=mock_client):
        ok = await send_admin_smm_preview(
            job_id=44,
            title="Logan",
            movie_code="5089",
            mode="SEMI_AUTO",
            video_path=str(video),
            caption="Cap",
            admin_telegram_id="777888999",
            bot_token="123:BOT",
        )

    assert ok is True
    mock_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_process_generating_job_routes_clip_to_topic_with_mode(db_session, tmp_path, monkeypatch):
    monkeypatch.setenv("AUTO_TOPIC_CHAT_ID", "-1003847632555")
    monkeypatch.setenv("SMM_CLIPS_TOPIC_ID", "10000")
    monkeypatch.delenv("BOT_TOKEN", raising=False)

    movie = MovieModel(title="Topic Test", code="TOP1", short_code="9901", imdb_rating=8.1)
    db_session.add(movie)
    await db_session.flush()
    db_session.add(MovieTranslationModel(movie_id=movie.id, language="O'zbekcha", storage_channel_message_id=9851))
    cfg = await db_session.merge(SmmSettingsModel(id=1, mode="SEMI_AUTO", enabled_platforms=["telegram"], admin_telegram_id="777888999"))
    await db_session.commit()

    job = await enqueue_smm_clip_job(db_session, movie_code="TOP1", title="Topic Test", media_id=movie.id)
    tg = AsyncMock()
    tg.get_messages = AsyncMock(return_value=MagicMock(id=9851))
    fake_meta = {"output_path": str(tmp_path / f"clip_{job.id}.mp4"), "start_sec": 100.0, "duration_sec": 30.0}
    (tmp_path / f"clip_{job.id}.mp4").write_bytes(b"mp4")

    with (
        patch("scraper.smm_worker.create_smart_smm_clip", new=AsyncMock(return_value=fake_meta)),
        patch("scraper.smm_worker._post_telegram_video", new=AsyncMock(return_value=(True, "777", None))),
        patch("scraper.smm_worker.send_smm_topic_clip", new=AsyncMock(return_value=True)) as mock_topic,
    ):
        await process_generating_job(db_session, job, cfg, tg, storage_chat_id=-100999, uploads_dir=str(tmp_path))

    assert mock_topic.await_count == 1
    assert mock_topic.await_args.kwargs["mode"] == "SEMI_AUTO"


@pytest.mark.asyncio
async def test_telegram_notifier_routes_errors_to_bot_errors_topic(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123:BOT")
    monkeypatch.setenv("AUTO_TOPIC_CHAT_ID", "-1003847632555")
    monkeypatch.setenv("BOT_ERRORS_TOPIC_ID", "13514")
    img = tmp_path / "err.jpg"
    img.write_bytes(b"jpg")

    mock_resp = MagicMock(status_code=200)
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = mock_resp

    with patch("scraper.telegram_notifier.httpx.AsyncClient", return_value=mock_client):
        ok_msg = await notify_admin_user(777888999, "Bot xatosi")
        ok_img = await send_photo_to_user(777888999, str(img), "Skrinshot")

    assert ok_msg is True and ok_img is True
    msg_json = mock_client.post.call_args_list[0].kwargs["json"]
    assert msg_json["chat_id"] == -1003847632555
    assert msg_json["message_thread_id"] == 13514
    img_data = mock_client.post.call_args_list[1].kwargs["data"]
    assert img_data["chat_id"] == -1003847632555
    assert img_data["message_thread_id"] == 13514


@pytest.mark.asyncio
async def test_telegram_client_send_message_supports_message_thread_id():
    tc = TelegramClient()
    tc.bot_token = "123:BOT"
    tc.base_url = "https://api.telegram.org/bot123:BOT"

    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = {"ok": True}
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = mock_resp

    with patch("app.infrastructure.telegram.telegram_client.httpx.AsyncClient", return_value=mock_client):
        res = await tc.send_message(chat_id=-1003847632555, text="Report", message_thread_id=13514)

    assert res.success is True
    payload = mock_client.post.call_args.kwargs["json"]
    assert payload["chat_id"] == -1003847632555
    assert payload["message_thread_id"] == 13514
