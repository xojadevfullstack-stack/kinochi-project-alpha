from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from bot.handlers.start import cmd_start


@pytest.mark.asyncio
async def test_cmd_start_stars_sends_stars_keyboard():
    message = MagicMock()
    message.from_user = SimpleNamespace(id=12345, username="xoja", first_name="Xoja", last_name=None)
    message.answer = AsyncMock()
    command = SimpleNamespace(args="stars")

    with patch("bot.handlers.start.is_user_registered_cached", return_value=True):
        await cmd_start(message, command)

    message.answer.assert_awaited_once()
    text = message.answer.await_args.args[0]
    assert "Stars" in text
    markup = message.answer.await_args.kwargs["reply_markup"]
    callbacks = [btn.callback_data for row in markup.inline_keyboard for btn in row]
    assert "donate_stars:25" in callbacks
    assert "donate_stars:100" in callbacks


@pytest.mark.asyncio
async def test_cmd_start_donate_explains_receipt_submission():
    message = MagicMock()
    message.from_user = SimpleNamespace(id=12345, username="xoja", first_name="Xoja", last_name=None)
    message.answer = AsyncMock()
    command = SimpleNamespace(args="donate")

    with patch("bot.handlers.start.is_user_registered_cached", return_value=True):
        await cmd_start(message, command)

    message.answer.assert_awaited_once()
    text = message.answer.await_args.args[0]
    assert "Chek" in text or "chek" in text
