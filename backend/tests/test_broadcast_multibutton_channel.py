"""Tests for multi-button inline keyboards and channel posting in broadcasts."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.domain.broadcasts.entities import Broadcast, BroadcastStatus


def test_build_reply_markup_multi_row_and_legacy_fallback():
    from app.application.broadcasts.sender import build_reply_markup

    # Multi-row buttons
    markup = build_reply_markup(
        buttons=[
            {"text": "Saytda qo'llab-quvvatlash", "url": "https://example.com/support", "row": 0},
            {"text": "Taps", "url": "https://taps.so/mediaplusofficialbot", "row": 1},
            {"text": "Telegram Stars", "url": "https://t.me/MediaPlusOfficialBot?start=stars", "row": 1},
        ],
        button_text="Legacy",
        button_url="https://example.com/legacy",
    )
    assert markup == {
        "inline_keyboard": [
            [{"text": "Saytda qo'llab-quvvatlash", "url": "https://example.com/support"}],
            [
                {"text": "Taps", "url": "https://taps.so/mediaplusofficialbot"},
                {"text": "Telegram Stars", "url": "https://t.me/MediaPlusOfficialBot?start=stars"},
            ],
        ]
    }

    # Legacy single-button fallback when buttons is empty/None
    legacy = build_reply_markup(
        buttons=None,
        button_text="Ochish",
        button_url="https://example.com",
    )
    assert legacy == {
        "inline_keyboard": [[{"text": "Ochish", "url": "https://example.com"}]]
    }

    # Unsafe scheme rejected
    assert build_reply_markup(
        buttons=[{"text": "Bad", "url": "javascript:alert(1)", "row": 0}],
    ) is None


def test_broadcast_create_schema_validates_buttons_and_channel():
    from pydantic import ValidationError
    from app.api.v1.broadcasts import BroadcastCreate

    payload = BroadcastCreate(
        message_text="Sayt pleeri uchun mablag' yig'ish boshlandi",
        media_type="photo",
        media_url="https://example.com/player.jpg",
        buttons=[
            {"text": "Qo'llab-quvvatlash", "url": "https://example.com/support", "row": 0},
            {"text": "Stars", "url": "https://t.me/MediaPlusOfficialBot?start=stars", "row": 1},
        ],
        target_channel_id="@MediaPlusOfficial",
        send_to_users=True,
    )
    assert payload.target_channel_id == "@MediaPlusOfficial"
    assert len(payload.buttons) == 2

    with pytest.raises(ValidationError):
        BroadcastCreate(
            message_text="Bad URL",
            buttons=[{"text": "Hack", "url": "ftp://example.com/file", "row": 0}],
        )


def test_broadcast_entity_supports_channel_and_buttons_fields():
    entity = Broadcast(
        id=7,
        message_text="Test",
        status=BroadcastStatus.DRAFT,
        buttons=[{"text": "Support", "url": "https://example.com/support", "row": 0}],
        target_channel_id="@MediaPlusOfficial",
        channel_message_id=42,
        channel_post_status="sent",
        channel_post_error=None,
        send_to_users=False,
    )
    assert entity.target_channel_id == "@MediaPlusOfficial"
    assert entity.channel_message_id == 42
    assert entity.send_to_users is False
    assert entity.buttons[0]["text"] == "Support"


@pytest.mark.asyncio
async def test_process_broadcast_channel_only_posts_with_multi_buttons_and_skips_users():
    from app.application.broadcasts.sender import process_broadcast

    fake_res = SimpleNamespace(success=True, error=None, is_unreachable=False, file_id="file_123", message_id=901)
    fake_session = AsyncMock()
    fake_ctx = AsyncMock()
    fake_ctx.__aenter__.return_value = fake_session
    fake_ctx.__aexit__.return_value = False

    fake_broadcast_repo = AsyncMock()
    fake_user_repo = AsyncMock()

    with (
        patch("app.infrastructure.db.session.async_session_factory", return_value=fake_ctx),
        patch("app.infrastructure.db.repositories.broadcast_repo.BroadcastRepositoryImpl", return_value=fake_broadcast_repo),
        patch("app.infrastructure.db.repositories.user_repo.UserRepositoryImpl", return_value=fake_user_repo),
        patch("app.application.broadcasts.sender.telegram_client") as mock_tg,
    ):
        mock_tg.send_photo_url_or_file = AsyncMock(return_value=fake_res)

        await process_broadcast(
            broadcast_id=10,
            message_text="<b>Pleer uchun yig'im</b>",
            media_type="photo",
            media_url="https://example.com/player.jpg",
            buttons=[
                {"text": "Taps", "url": "https://taps.so/mediaplusofficialbot", "row": 0},
                {"text": "Stars", "url": "https://t.me/MediaPlusOfficialBot?start=stars", "row": 0},
            ],
            target_channel_id="@MediaPlusOfficial",
            send_to_users=False,
        )

    mock_tg.send_photo_url_or_file.assert_awaited_once()
    call_kwargs = mock_tg.send_photo_url_or_file.await_args.kwargs
    assert call_kwargs["chat_id"] == "@MediaPlusOfficial"
    assert len(call_kwargs["reply_markup"]["inline_keyboard"][0]) == 2
    fake_user_repo.list_users.assert_not_awaited()
    fake_broadcast_repo.update_channel_result.assert_awaited_once_with(
        10, status="sent", message_id=901, error=None
    )
    fake_broadcast_repo.update_status.assert_any_await(10, BroadcastStatus.COMPLETED)
