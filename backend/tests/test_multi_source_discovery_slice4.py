"""TDD tests for Unified Autopilot Slice 4: Tavily fallback search & Telegram public channel discovery."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def test_extract_tme_channel_handles_valid_and_skips_reserved_paths():
    from scraper.multi_source_discovery import extract_tme_channel

    assert extract_tme_channel("https://t.me/kinobazabor_seriallar/4081") == "@kinobazabor_seriallar"
    assert extract_tme_channel("https://t.me/s/kinozoneuzru?q=test") == "@kinozoneuzru"
    assert extract_tme_channel("https://t.me/+AbCdEfGhIjK") is None
    assert extract_tme_channel("https://t.me/joinchat/AbCd") is None
    assert extract_tme_channel("https://t.me/c/1234567/99") is None
    assert extract_tme_channel("https://example.com/movie") is None


@pytest.mark.asyncio
async def test_search_tavily_skips_when_unset_and_parses_results_with_bearer(monkeypatch):
    from app.core.quota_budget import reset_budget_memory
    from scraper.multi_source_discovery import search_tavily_discovery

    reset_budget_memory()
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    assert await search_tavily_discovery("Interstellar 2014") == []

    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key-123")
    monkeypatch.setenv("QUOTA_TAVILY_SEARCH_DAILY", "2")

    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {
        "results": [
            {
                "title": "Interstellar O'zbekcha",
                "url": "https://t.me/sample_uz_kino/123",
                "content": "2014 720p O'zbek tilida",
                "score": 0.91,
            },
            {
                "title": "Interstellar Web Page",
                "url": "https://asilmedia.org/1234-interstellar.html",
                "content": "HD",
                "score": 0.77,
            },
        ]
    }
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_cm = AsyncMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_client)
    mock_cm.__aexit__ = AsyncMock(return_value=False)

    with patch("httpx.AsyncClient", return_value=mock_cm):
        res1 = await search_tavily_discovery("Interstellar 2014", max_results=5)
        res2 = await search_tavily_discovery("Inception 2010", max_results=5)
        # Third call exceeds QUOTA_TAVILY_SEARCH_DAILY=2 -> safely skipped!
        res3 = await search_tavily_discovery("Tenet 2020", max_results=5)

    assert len(res1) == 2
    assert res1[0]["tg_channel"] == "@sample_uz_kino"
    assert res1[1]["tg_channel"] is None
    assert len(res2) == 2
    assert res3 == []
    call_kw = mock_client.post.call_args.kwargs
    assert call_kw["headers"]["Authorization"] == "Bearer tvly-test-key-123"
    assert call_kw["json"]["search_depth"] == "basic"
    assert "api_key" not in call_kw["json"]


@pytest.mark.asyncio
async def test_search_telegram_global_public_filters_out_noforwards_and_private():
    from scraper.multi_source_discovery import search_telegram_global_public

    fake_chats = [
        SimpleNamespace(id=1, username="open_uz_cinema", title="Open UZ Cinema", noforwards=False, broadcast=True, megagroup=False),
        SimpleNamespace(id=2, username="locked_cinema", title="Locked", noforwards=True, broadcast=True, megagroup=False),
        SimpleNamespace(id=3, username=None, title="No Username", noforwards=False, broadcast=True, megagroup=False),
    ]
    mock_tg = AsyncMock(return_value=SimpleNamespace(chats=fake_chats))
    res = await search_telegram_global_public(mock_tg, "uzbek kino", limit=5)

    assert len(res) == 1
    assert res[0]["tg_channel"] == "@open_uz_cinema"
    assert res[0]["forwards_allowed"] is True


@pytest.mark.asyncio
async def test_discover_candidate_sources_saves_tavily_credits_when_local_found(monkeypatch):
    from scraper import multi_source_discovery as mod

    mock_tavily = AsyncMock(return_value=[{"source": "tavily", "url": "https://t.me/x/1", "title": "X", "tg_channel": "@x"}])
    with patch.object(mod, "search_tavily_discovery", mock_tavily):
        # Local match exists -> MUST NOT call Tavily
        res_local = await mod.discover_candidate_sources("Dune", year=2024, local_results=[{"source": "asilmedia", "title": "Dune"}])
        assert len(res_local) == 1
        mock_tavily.assert_not_awaited()

        # No local match -> calls Tavily fallback
        res_fb = await mod.discover_candidate_sources("Rare Film", year=2026, local_results=[])
        assert len(res_fb) == 1
        mock_tavily.assert_awaited_once()
