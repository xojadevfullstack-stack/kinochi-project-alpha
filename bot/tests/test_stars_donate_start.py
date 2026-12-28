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
    state = AsyncMock()

    with patch("bot.handlers.start.is_user_registered_cached", return_value=True):
        await cmd_start(message, command, state=state)

    message.answer.assert_awaited_once()
    text = message.answer.await_args.args[0]
    assert "Chek" in text or "chek" in text
    state.set_state.assert_awaited_once()


@pytest.mark.asyncio
async def test_donate_receipt_photo_forwards_to_configured_admin():
    from bot.handlers.start import handle_donate_receipt_photo

    message = MagicMock()
    message.from_user = SimpleNamespace(id=777, username="donor_user", first_name="Ali", last_name="Valiyev")
    message.photo = [SimpleNamespace(file_id="small_id"), SimpleNamespace(file_id="best_photo_id")]
    message.document = None
    message.caption = "Sayt pleeri uchun"
    message.answer = AsyncMock()
    message.bot = MagicMock()
    message.bot.send_photo = AsyncMock()
    state = AsyncMock()

    with patch.dict("os.environ", {"ADMIN_IDS": "1001, 1002"}, clear=False):
        await handle_donate_receipt_photo(message, state)

    assert message.bot.send_photo.await_count == 2
    first_call = message.bot.send_photo.await_args_list[0].kwargs
    assert first_call["chat_id"] == 1001
    assert first_call["photo"] == "best_photo_id"
    assert "777" in first_call["caption"]
    assert "donor_user" in first_call["caption"]
    state.clear.assert_awaited_once()
    message.answer.assert_awaited_once()
    assert "qabul qilindi" in message.answer.await_args.args[0].lower()


@pytest.mark.asyncio
async def test_donate_receipt_photo_warns_honestly_when_no_admin_configured():
    from bot.handlers.start import handle_donate_receipt_photo

    message = MagicMock()
    message.from_user = SimpleNamespace(id=777, username=None, first_name="Ali", last_name=None)
    message.photo = [SimpleNamespace(file_id="best_photo_id")]
    message.document = None
    message.caption = None
    message.answer = AsyncMock()
    message.bot = MagicMock()
    message.bot.send_photo = AsyncMock()
    state = AsyncMock()

    with patch.dict("os.environ", {"ADMIN_IDS": "", "SMM_ADMIN_TELEGRAM_ID": ""}, clear=False):
        await handle_donate_receipt_photo(message, state)

    message.bot.send_photo.assert_not_awaited()
    state.clear.assert_awaited_once()
    reply = message.answer.await_args.args[0].lower()
    assert "sozlanmagan" in reply or "yuborib bo'lmadi" in reply
