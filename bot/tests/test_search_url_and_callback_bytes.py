from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import quote_plus

import pytest
from aiogram.types import Chat, InlineQuery, Message, User

from handlers.search import handle_inline_search, handle_search_query


@pytest.mark.asyncio
async def test_handle_search_query_url_encodes_full_search_button():
    query = "O'rgimchak odam & Do'stlar #1"
    message = MagicMock(spec=Message)
    message.from_user = User(id=12345, is_bot=False, first_name="Test", username="test")
    message.chat = Chat(id=12345, type="private")
    message.text = query
    message.bot = MagicMock()
    message.answer = AsyncMock()

    with (
        patch("utils.code_resolver.resolve_and_send_content", new=AsyncMock(return_value=False)),
        patch(
            "services.api_client.api_client.live_search",
            new=AsyncMock(
                return_value={
                    "results": [
                        {"type": "movie", "title": "O'rgimchak odam", "code": "101", "year": 2021}
                    ]
                }
            ),
        ),
    ):
        await handle_search_query(message)

    assert message.answer.called
    markup = message.answer.call_args.kwargs["reply_markup"]
    search_urls = [
        btn.url
        for row in markup.inline_keyboard
        for btn in row
        if getattr(btn, "url", None) and "/search?q=" in btn.url
    ]
    assert len(search_urls) == 1
    assert search_urls[0].endswith(f"/search?q={quote_plus(query)}")


@pytest.mark.asyncio
async def test_handle_search_query_req_tmdb_callback_data_fits_64_utf8_bytes():
    message = MagicMock(spec=Message)
    message.from_user = User(id=12345, is_bot=False, first_name="Test", username="test")
    message.chat = Chat(id=12345, type="private")
    message.text = "Удивительный мир"
    message.bot = MagicMock()
    message.answer = AsyncMock()

    with (
        patch("utils.code_resolver.resolve_and_send_content", new=AsyncMock(return_value=False)),
        patch("services.api_client.api_client.live_search", new=AsyncMock(return_value={"results": []})),
        patch(
            "services.api_client.api_client.external_search",
            new=AsyncMock(
                return_value={
                    "results": [
                        {
                            "tmdb_id": 1234567890,
                            "title": "ПриключенияШерлокаХолмсаИДоктораВатсона",
                            "release_year": 2011,
                            "media_type": "series",
                            "request_count": 3,
                        }
                    ]
                }
            ),
        ),
    ):
        await handle_search_query(message)

    assert message.answer.called
    markup = message.answer.call_args.kwargs["reply_markup"]
    callbacks = [
        btn.callback_data
        for row in markup.inline_keyboard
        for btn in row
        if getattr(btn, "callback_data", None) and btn.callback_data.startswith("req_tmdb:")
    ]
    assert len(callbacks) == 1
    cb = callbacks[0]
    assert len(cb.encode("utf-8")) <= 64, f"Callback exceeds 64 UTF-8 bytes ({len(cb.encode('utf-8'))}): {cb!r}"
    assert cb.startswith("req_tmdb:series:1234567890:")
    assert ":" not in cb.split(":", 3)[3]
    assert len(cb.split(":", 3)[3]) > 0


@pytest.mark.asyncio
async def test_handle_inline_search_req_tmdb_callback_data_fits_64_utf8_bytes():
    inline_query = MagicMock(spec=InlineQuery)
    inline_query.query = "Человек паук"
    inline_query.from_user = User(id=12345, is_bot=False, first_name="Test", username="test")
    inline_query.answer = AsyncMock()

    with (
        patch("services.api_client.api_client.live_search", new=AsyncMock(return_value={"results": []})),
        patch("services.api_client.api_client.search_movies", new=AsyncMock(return_value={"items": []})),
        patch("services.api_client.api_client.search_series", new=AsyncMock(return_value={"items": []})),
        patch(
            "services.api_client.api_client.external_search",
            new=AsyncMock(
                return_value={
                    "results": [
                        {
                            "tmdb_id": 987654321,
                            "title": "ВозвращениеТемногоРыцаряНадГородом",
                            "release_year": 2023,
                            "media_type": "movie",
                            "request_count": 5,
                        }
                    ]
                }
            ),
        ),
    ):
        await handle_inline_search(inline_query)

    assert inline_query.answer.called
    articles = inline_query.answer.call_args[0][0]
    assert len(articles) == 1
    markup = articles[0].reply_markup
    callbacks = [
        btn.callback_data
        for row in markup.inline_keyboard
        for btn in row
        if getattr(btn, "callback_data", None) and btn.callback_data.startswith("req_tmdb:")
    ]
    assert len(callbacks) == 1
    cb = callbacks[0]
    assert len(cb.encode("utf-8")) <= 64, f"Inline callback exceeds 64 UTF-8 bytes ({len(cb.encode('utf-8'))}): {cb!r}"
    assert cb.startswith("req_tmdb:movie:987654321:")
