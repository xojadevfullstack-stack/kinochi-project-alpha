from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from aiogram.types import Chat, InlineQuery, Message, User

from handlers.search import handle_inline_search, handle_search_query
from services.api_client import APIConnectionError, APIClient


@pytest.mark.asyncio
async def test_api_client_live_search_raises_on_timeout_instead_of_empty():
    client = APIClient()
    try:
        with patch.object(
            client.client,
            "get",
            new=AsyncMock(side_effect=httpx.ReadTimeout("timed out")),
        ):
            with pytest.raises(APIConnectionError):
                await client.live_search("one piece", limit=5)
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_handle_search_query_reports_delay_on_live_search_error_without_calling_external():
    message = MagicMock(spec=Message)
    message.from_user = User(id=12345, is_bot=False, first_name="Test", username="test")
    message.chat = Chat(id=12345, type="private")
    message.text = "one piece"
    message.bot = MagicMock()
    message.answer = AsyncMock()

    ext_mock = AsyncMock(return_value={"results": []})
    with (
        patch("utils.code_resolver.resolve_and_send_content", new=AsyncMock(return_value=False)),
        patch(
            "services.api_client.api_client.live_search",
            new=AsyncMock(side_effect=APIConnectionError("timeout")),
        ),
        patch("services.api_client.api_client.external_search", new=ext_mock),
    ):
        await handle_search_query(message)

    assert not ext_mock.called, "Must not call TMDB external_search when backend live_search failed!"
    assert message.answer.called
    text = message.answer.call_args.args[0].lower()
    assert "vaqtinchalik" in text or "qayta urinib" in text
    assert "mavjud emas" not in text


@pytest.mark.asyncio
async def test_handle_inline_search_does_not_claim_missing_on_live_search_error():
    inline_query = MagicMock(spec=InlineQuery)
    inline_query.query = "one piece"
    inline_query.from_user = User(id=12345, is_bot=False, first_name="Test", username="test")
    inline_query.answer = AsyncMock()

    ext_mock = AsyncMock(return_value={"results": []})
    with (
        patch(
            "services.api_client.api_client.live_search",
            new=AsyncMock(side_effect=APIConnectionError("timeout")),
        ),
        patch("services.api_client.api_client.search_movies", new=AsyncMock(return_value={"items": []})),
        patch("services.api_client.api_client.search_series", new=AsyncMock(return_value={"items": []})),
        patch("services.api_client.api_client.external_search", new=ext_mock),
    ):
        await handle_inline_search(inline_query)

    assert not ext_mock.called, "Inline search must not hit TMDB when live_search raised APIConnectionError!"
    assert inline_query.answer.called
    articles = inline_query.answer.call_args.kwargs.get("results", inline_query.answer.call_args.args[0] if inline_query.answer.call_args.args else None)
    assert articles == []
