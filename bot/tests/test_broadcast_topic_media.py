from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest


@pytest.mark.asyncio
async def test_broadcast_topic_photo_registers_file_id_and_replies():
    from bot.handlers.broadcast_media import handle_broadcast_topic_photo

    msg = MagicMock()
    msg.chat = SimpleNamespace(id=-1003847632555)
    msg.message_thread_id = 10002
    msg.message_id = 10500
    msg.from_user = SimpleNamespace(id=999, is_bot=False)
    msg.photo = [SimpleNamespace(file_id="small"), SimpleNamespace(file_id="AgAC_BEST_FILE_ID_123456")]
    msg.document = None
    msg.caption = "Player banner"
    msg.reply = AsyncMock()

    with (
        patch("bot.handlers.broadcast_media.settings") as mock_settings,
        patch("bot.handlers.broadcast_media.api_client") as mock_api,
    ):
        mock_settings.AUTO_TOPIC_CHAT_ID = -1003847632555
        mock_settings.BROADCASTS_TOPIC_ID = 10002
        mock_api.register_broadcast_topic_media = AsyncMock(return_value={"id": 1, "file_id": "AgAC_BEST_FILE_ID_123456"})

        await handle_broadcast_topic_photo(msg)

    mock_api.register_broadcast_topic_media.assert_awaited_once_with(
        file_id="AgAC_BEST_FILE_ID_123456",
        label="Player banner",
        message_id=10500,
        topic_id=10002,
    )
    msg.reply.assert_awaited_once()
    assert "AgAC_BEST_FILE_ID_123456" in msg.reply.await_args.args[0]


@pytest.mark.asyncio
async def test_broadcast_topic_ignores_other_topics_and_bots():
    from bot.handlers.broadcast_media import handle_broadcast_topic_photo

    msg = MagicMock()
    msg.chat = SimpleNamespace(id=-1003847632555)
    msg.message_thread_id = 9998  # Posters topic, NOT broadcasts topic
    msg.from_user = SimpleNamespace(id=999, is_bot=False)
    msg.photo = [SimpleNamespace(file_id="AgAC_OTHER")]
    msg.document = None
    msg.reply = AsyncMock()

    with (
        patch("bot.handlers.broadcast_media.settings") as mock_settings,
        patch("bot.handlers.broadcast_media.api_client") as mock_api,
    ):
        mock_settings.AUTO_TOPIC_CHAT_ID = -1003847632555
        mock_settings.BROADCASTS_TOPIC_ID = 10002
        mock_api.register_broadcast_topic_media = AsyncMock()

        await handle_broadcast_topic_photo(msg)

    mock_api.register_broadcast_topic_media.assert_not_awaited()
    msg.reply.assert_not_awaited()
