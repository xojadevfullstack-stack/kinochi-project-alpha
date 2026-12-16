"""RED/GREEN tests for Telegram bot multi-part movie keyboard and next-part shortcut."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from keyboards.translations import build_movie_parts_nav_keyboard, get_translations_keyboard
from utils.movie_sender import send_movie_to_user


def test_translations_keyboard_orders_and_labels_movie_parts():
    trs = [
        {"id": 22, "language": "2-qism (720p)", "part_number": 2},
        {"id": 21, "language": "O'zbekcha", "part_number": 1},
    ]
    kb = get_translations_keyboard("M", "DUNE01", trs)
    texts = [btn.text for row in kb.inline_keyboard for btn in row]
    datas = [btn.callback_data for row in kb.inline_keyboard for btn in row]
    assert texts == ["🎞 1-qism · O'zbekcha", "🎞 2-qism (720p)"]
    assert datas == ["tr_M_DUNE01_21", "tr_M_DUNE01_22"]

    nav1 = build_movie_parts_nav_keyboard("DUNE01", trs[1], trs)
    assert nav1 is not None
    assert [(b.text, b.callback_data) for row in nav1.inline_keyboard for b in row] == [
        ("⏭ Keyingi (2-qism)", "tr_M_DUNE01_22")
    ]
    nav2 = build_movie_parts_nav_keyboard("DUNE01", trs[0], trs)
    assert nav2 is not None
    assert [(b.text, b.callback_data) for row in nav2.inline_keyboard for b in row] == [
        ("⏮ Oldingi (1-qism)", "tr_M_DUNE01_21")
    ]


@pytest.mark.asyncio
async def test_send_movie_to_user_prompts_for_part_selection_when_multipart():
    bot = MagicMock()
    bot.send_message = AsyncMock()
    movie = {
        "id": 99,
        "code": "DUNE01",
        "title": "Dyuna",
        "translations": [
            {"id": 21, "language": "1-qism (720p)", "part_number": 1, "telegram_file_id": "f1"},
            {"id": 22, "language": "2-qism (720p)", "part_number": 2, "telegram_file_id": "f2"},
        ],
    }
    ok = await send_movie_to_user(bot, 12345, movie)
    assert ok is True
    assert "qismini" in bot.send_message.await_args.kwargs["text"].lower()


@pytest.mark.asyncio
async def test_translation_callback_attaches_next_part_keyboard_for_movie():
    from handlers.translation_callback import process_translation_selection

    cb = MagicMock()
    cb.data = "tr_M_DUNE01_21"
    cb.from_user = SimpleNamespace(id=777)
    cb.bot = MagicMock()
    cb.answer = AsyncMock()

    movie = {
        "id": 99,
        "code": "DUNE01",
        "title": "Dyuna",
        "description": "Arrakis",
        "translations": [
            {"id": 21, "language": "1-qism (720p)", "part_number": 1, "telegram_file_id": "f1"},
            {"id": 22, "language": "2-qism (720p)", "part_number": 2, "telegram_file_id": "f2"},
        ],
    }
    with (
        patch("handlers.translation_callback.api_client.get_movie_by_code", new=AsyncMock(return_value=movie)),
        patch("handlers.translation_callback.send_video_translation", new=AsyncMock(return_value=True)) as send_mock,
    ):
        await process_translation_selection(cb)

    markup = send_mock.await_args.kwargs["reply_markup"]
    assert markup is not None
    assert markup.inline_keyboard[0][0].callback_data == "tr_M_DUNE01_22"
