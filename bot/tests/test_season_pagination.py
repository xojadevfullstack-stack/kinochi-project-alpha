"""RED/GREEN tests for Telegram bot season episode pagination (Telegram 100-button limit)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.exceptions import TelegramBadRequest

from handlers.browsing import handle_show_season
from utils.info_sender import EPISODES_PER_PAGE, build_season_episodes_markup, send_season_info


def _make_episodes(count: int, skip_nums: set[int] | None = None) -> list[dict]:
    skip_nums = skip_nums or set()
    eps = []
    num = 1
    while len(eps) < count:
        if num not in skip_nums:
            eps.append({"id": num, "episode_number": num, "code": f"EP{num}"})
        num += 1
    return eps


def _all_buttons(markup):
    return [btn for row in markup.inline_keyboard for btn in row]


def test_long_season_paginates_under_telegram_100_button_limit():
    """One Piece (420+ eps) must paginate cleanly and never drop footer buttons."""
    episodes = _make_episodes(420, skip_nums={44, 55})
    markup, page, total_pages, page_eps = build_season_episodes_markup(
        series_id=1037,
        season_id=1415,
        episodes=episodes,
        page=1,
    )

    assert page == 1
    assert len(page_eps) == EPISODES_PER_PAGE
    assert total_pages == (len(episodes) + EPISODES_PER_PAGE - 1) // EPISODES_PER_PAGE

    btns = _all_buttons(markup)
    assert len(btns) <= 100

    # First page starts at episode 1, skips 44/55 naturally on page 2
    ep_cbs = [b.callback_data for b in btns if b.callback_data and b.callback_data.startswith("watch_e_")]
    assert len(ep_cbs) == EPISODES_PER_PAGE
    assert ep_cbs[0] == "watch_e_EP1"

    # Footer buttons must ALWAYS remain intact (never clipped by Telegram)
    footer_cbs = {b.callback_data for b in btns}
    assert "back_to_series:1037" in footer_cbs
    assert "menu_catalog" in footer_cbs
    assert "delete_msg" in footer_cbs

    # Pagination controls must exist for page 1 -> next/last
    assert "show_season_1037_1415_2" in footer_cbs
    assert f"show_season_1037_1415_{total_pages}" in footer_cbs
    assert f"cat_info:1:{total_pages}:420" in footer_cbs


def test_all_episodes_reachable_across_pages_without_duplicates():
    """Every episode in a 1100-episode anime must appear exactly once across all pages."""
    episodes = _make_episodes(1100)
    seen_codes: list[str] = []
    total_pages = (len(episodes) + EPISODES_PER_PAGE - 1) // EPISODES_PER_PAGE

    for p in range(1, total_pages + 1):
        markup, current_page, tp, _ = build_season_episodes_markup(
            series_id=999,
            season_id=888,
            episodes=episodes,
            page=p,
        )
        assert current_page == p
        assert tp == total_pages
        btns = _all_buttons(markup)
        assert len(btns) <= 100
        for b in btns:
            assert b.callback_data is not None
            assert len(b.callback_data.encode("utf-8")) <= 64
            if b.callback_data.startswith("watch_e_"):
                seen_codes.append(b.callback_data)

    assert len(seen_codes) == 1100
    assert len(set(seen_codes)) == 1100


def test_middle_and_last_page_navigation_buttons():
    episodes = _make_episodes(200)
    # Middle page
    markup_mid, page, total_pages, _ = build_season_episodes_markup(10, 20, episodes, page=3)
    assert page == 3
    assert total_pages == 5
    mid_cbs = {b.callback_data for b in _all_buttons(markup_mid)}
    assert "show_season_10_20_1" in mid_cbs
    assert "show_season_10_20_2" in mid_cbs
    assert "show_season_10_20_4" in mid_cbs
    assert "show_season_10_20_5" in mid_cbs

    # Last page
    markup_last, page, total_pages, _ = build_season_episodes_markup(10, 20, episodes, page=5)
    assert page == 5
    last_cbs = {b.callback_data for b in _all_buttons(markup_last)}
    assert "show_season_10_20_1" in last_cbs
    assert "show_season_10_20_4" in last_cbs
    assert "show_season_10_20_6" not in last_cbs


def test_short_season_has_no_pagination_row():
    episodes = _make_episodes(12)
    markup, page, total_pages, page_eps = build_season_episodes_markup(5, 6, episodes, page=1)
    assert page == 1
    assert total_pages == 1
    assert len(page_eps) == 12
    cbs = {b.callback_data for b in _all_buttons(markup)}
    assert not any(c and c.startswith("cat_info:") for c in cbs)
    assert "cat_noop" not in cbs
    assert "back_to_series:5" in cbs


def test_two_page_season_uses_prev_next_buttons():
    episodes = _make_episodes(EPISODES_PER_PAGE + 5)
    markup1, page1, tp1, _ = build_season_episodes_markup(7, 8, episodes, page=1)
    assert (page1, tp1) == (1, 2)
    texts1 = [b.text for b in _all_buttons(markup1)]
    assert any("Keyingi" in t for t in texts1)

    markup2, page2, tp2, _ = build_season_episodes_markup(7, 8, episodes, page=2)
    assert (page2, tp2) == (2, 2)
    texts2 = [b.text for b in _all_buttons(markup2)]
    assert any("Oldingi" in t for t in texts2)


def test_page_number_clamps_to_valid_range():
    episodes = _make_episodes(EPISODES_PER_PAGE * 3)
    _, p_low, tp_low, _ = build_season_episodes_markup(1, 2, episodes, page=0)
    _, p_high, tp_high, _ = build_season_episodes_markup(1, 2, episodes, page=999)
    assert (p_low, tp_low) == (1, 3)
    assert (p_high, tp_high) == (3, 3)


@pytest.mark.asyncio
async def test_handle_show_season_parses_legacy_and_paginated_callbacks():
    mock_series = {
        "id": 1037,
        "poster_url": "https://example.com/poster.jpg",
        "seasons": [{"id": 1415, "season_number": 1, "episodes": _make_episodes(120)}],
    }

    for data, expected_page, expected_is_page_turn in [
        ("show_season_1037_1415", 1, False),
        ("show_season_1037_1415_3", 3, True),
        ("show_season_1037_1415_invalid", 1, False),
    ]:
        cb = MagicMock()
        cb.data = data
        cb.from_user = SimpleNamespace(id=555)
        cb.bot = MagicMock()
        cb.message = MagicMock(message_id=42)
        cb.message.answer = AsyncMock()
        cb.answer = AsyncMock()

        with (
            patch("handlers.browsing.api_client.get_series_by_id", new=AsyncMock(return_value=mock_series)),
            patch("handlers.browsing.send_season_info", new=AsyncMock(return_value=True)) as send_mock,
        ):
            await handle_show_season(cb)

        assert send_mock.await_args.kwargs["page"] == expected_page
        assert send_mock.await_args.kwargs["is_page_turn"] is expected_is_page_turn


@pytest.mark.asyncio
async def test_send_season_info_page_turn_uses_edit_caption_and_handles_not_modified():
    bot = MagicMock()
    bot.edit_message_caption = AsyncMock(side_effect=TelegramBadRequest(method=MagicMock(), message="message is not modified"))
    bot.edit_message_media = AsyncMock()
    bot.edit_message_text = AsyncMock()

    season = {
        "id": 1415,
        "series_id": 1037,
        "season_number": 1,
        "episodes": _make_episodes(120),
    }

    ok = await send_season_info(
        bot,
        123,
        season,
        edit_message_id=99,
        series_poster="https://example.com/p.jpg",
        page=2,
        is_page_turn=True,
    )
    assert ok is True
    assert bot.edit_message_caption.called
    assert not bot.edit_message_media.called
    caption = bot.edit_message_caption.await_args.kwargs["caption"]
    assert "41" in caption and "80" in caption
    assert "120" in caption
    assert "2/3" in caption
