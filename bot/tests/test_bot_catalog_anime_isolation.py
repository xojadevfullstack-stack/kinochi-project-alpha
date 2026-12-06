"""Tests ensuring Telegram bot Kinolar/Seriallar exclude anime and paged content."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from handlers.catalog import handle_catalog_all_movies, handle_catalog_all_series
from handlers.recommendation import handle_get_recommendation


def _make_callback(data: str):
    msg = SimpleNamespace(
        photo=None,
        video=None,
        delete=AsyncMock(),
        answer=AsyncMock(),
        edit_text=AsyncMock(),
    )
    return SimpleNamespace(
        data=data,
        from_user=SimpleNamespace(id=1001),
        message=msg,
        answer=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_bot_catalog_movies_and_series_exclude_anime():
    cb_movies = _make_callback("catalog_all_movies")
    cb_series = _make_callback("catalog_all_series")

    with (
        patch("handlers.catalog.api_client.get_movies", new_callable=AsyncMock) as mock_movies,
        patch("handlers.catalog.api_client.get_series", new_callable=AsyncMock) as mock_series,
    ):
        mock_movies.return_value = {"items": [{"id": 1, "code": "m1", "title": "Film"}], "total": 1}
        mock_series.return_value = {"items": [{"id": 2, "title": "Serial"}], "total": 1}

        await handle_catalog_all_movies(cb_movies)
        await handle_catalog_all_series(cb_series)

        mock_movies.assert_awaited_once()
        m_kwargs = mock_movies.await_args.kwargs
        assert m_kwargs.get("exclude_paged") is True
        assert m_kwargs.get("exclude_anime") is True

        mock_series.assert_awaited_once()
        s_kwargs = mock_series.await_args.kwargs
        assert s_kwargs.get("exclude_paged") is True
        assert s_kwargs.get("exclude_anime") is True


@pytest.mark.asyncio
async def test_bot_recommendation_movies_and_series_exclude_anime():
    cb_rec_m = _make_callback("rec_cat:movie:0")
    cb_rec_s = _make_callback("rec_cat:series:0")
    cb_rec_anime = _make_callback("rec_cat:page_1:0")

    with (
        patch("handlers.recommendation.api_client.get_movies", new_callable=AsyncMock) as mock_movies,
        patch("handlers.recommendation.api_client.get_series", new_callable=AsyncMock) as mock_series,
    ):
        mock_movies.return_value = {"items": [{"id": 1, "code": "m1", "title": "Film"}]}
        mock_series.return_value = {"items": [{"id": 2, "title": "Serial"}]}

        await handle_get_recommendation(cb_rec_m)
        assert mock_movies.await_args.kwargs.get("exclude_paged") is True
        assert mock_movies.await_args.kwargs.get("exclude_anime") is True

        await handle_get_recommendation(cb_rec_s)
        assert mock_series.await_args.kwargs.get("exclude_paged") is True
        assert mock_series.await_args.kwargs.get("exclude_anime") is True

        mock_movies.reset_mock()
        mock_series.reset_mock()
        await handle_get_recommendation(cb_rec_anime)
        assert mock_movies.await_args.kwargs.get("page_id") == 1
        assert mock_movies.await_args.kwargs.get("exclude_anime", False) is False
        assert mock_series.await_args.kwargs.get("page_id") == 1
        assert mock_series.await_args.kwargs.get("exclude_anime", False) is False
