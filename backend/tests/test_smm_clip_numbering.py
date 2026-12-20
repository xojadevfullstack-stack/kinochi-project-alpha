"""TDD tests for sequential SMM clip_number decoupled from PostgreSQL SERIAL id."""

from unittest.mock import patch

import pytest

from app.infrastructure.db.models.smm import SmmClipJobModel


@pytest.mark.asyncio
async def test_assign_clip_number_is_sequential_despite_id_gaps(db_session):
    """Clip numbers advance 1, 2, 3... without inheriting gaps from deleted/failed job IDs."""
    from scraper.smm_worker import assign_clip_number_if_missing

    j_failed = SmmClipJobModel(
        id=90,
        media_type="movie",
        movie_code="9001",
        title="Failed One",
        status="failed",
        clip_number=None,
    )
    j_first = SmmClipJobModel(
        id=100,
        media_type="movie",
        movie_code="9002",
        title="First Real Clip",
        status="generating",
        clip_number=None,
    )
    j_second = SmmClipJobModel(
        id=123,
        media_type="movie",
        movie_code="9003",
        title="Second Real Clip",
        status="generating",
        clip_number=None,
    )
    db_session.add_all([j_failed, j_first, j_second])
    await db_session.commit()

    n1 = await assign_clip_number_if_missing(db_session, j_first)
    n2 = await assign_clip_number_if_missing(db_session, j_second)
    # Re-calling on an already numbered job preserves its number
    n2_again = await assign_clip_number_if_missing(db_session, j_second)

    assert n1 == 1
    assert n2 == 2
    assert n2_again == 2
    assert j_failed.clip_number is None


@pytest.mark.asyncio
async def test_telegram_headers_use_clip_number_while_callbacks_use_job_id(tmp_path, monkeypatch):
    """Topic/admin preview captions show (#clip_number), while inline callbacks keep job_id."""
    monkeypatch.delenv("AUTO_TOPIC_CHAT_ID", raising=False)
    monkeypatch.delenv("SMM_ADMIN_DM_PREVIEWS", raising=False)
    from scraper.smm_publishers.telegram_pub import (
        send_admin_smm_preview,
        send_smm_topic_clip,
    )

    vid = tmp_path / "clip.mp4"
    vid.write_bytes(b"mp4bytes")

    captured: list[dict] = []

    async def fake_post(**kwargs):
        captured.append(kwargs)
        return True, "555", None

    with patch(
        "scraper.smm_publishers.telegram_pub._post_telegram_video",
        side_effect=fake_post,
    ):
        ok_topic = await send_smm_topic_clip(
            job_id=123,
            clip_number=42,
            title="O'rgimchak odam",
            movie_code="3968",
            video_path=str(vid),
            caption="Test caption",
            topic_chat_id="-100123",
            topic_id=10000,
            bot_token="123:abc",
        )
        ok_admin = await send_admin_smm_preview(
            job_id=123,
            clip_number=42,
            title="O'rgimchak odam",
            movie_code="3968",
            mode="SEMI_AUTO",
            video_path=str(vid),
            caption="Test caption",
            admin_telegram_id="999999",
            bot_token="123:abc",
        )

    assert ok_topic is True
    assert ok_admin is True
    assert "Yangi SMM Klipp (#42)" in captured[0]["caption"]
    assert "(#123)" not in captured[0]["caption"]
    assert "(#42)" in captured[1]["caption"]
    assert "(#123)" not in captured[1]["caption"]
    cb = captured[1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    assert cb == "smm_approve:123"
