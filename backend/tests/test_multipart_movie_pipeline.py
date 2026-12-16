"""RED/GREEN tests for multi-part movie upload in scraper pipeline (Variant C - Slice 2)."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scraper.multipart_movie import extract_movie_part_buttons, format_part_language, run_multipart_movie_if_applicable
from scraper.queue_manager import QueueItem
from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline


def _btn(text: str):
    return SimpleNamespace(text=text)


def test_extract_movie_part_buttons_detects_split_movie_and_rejects_seasons():
    card_2 = SimpleNamespace(buttons=[[_btn("1-qism"), _btn("2-qism")], [_btn("Ortga")]])
    assert extract_movie_part_buttons(card_2) == {1: (0, 0, "1-qism"), 2: (0, 1, "2-qism")}

    card_season = SimpleNamespace(buttons=[[_btn("1-fasl")], [_btn("1-qism"), _btn("2-qism")]])
    assert extract_movie_part_buttons(card_season) == {}

    card_many = SimpleNamespace(buttons=[[_btn(f"{i}-qism") for i in range(1, 9)]])
    assert extract_movie_part_buttons(card_many) == {}
    assert format_part_language(1, "O'zbekcha", "720p") == "1-qism (720p)"


@pytest.mark.asyncio
async def test_run_multipart_movie_if_applicable_collects_parts_and_respects_tv_fallback():
    vid1 = SimpleNamespace(id=101, text="Dyuna 1-qism 720p", file=SimpleNamespace(name="d1_720p.mp4", size=900 * 1024 * 1024))
    vid2 = SimpleNamespace(id=102, text="Dyuna 2-qism 720p", file=SimpleNamespace(name="d2_720p.mp4", size=950 * 1024 * 1024))
    card = SimpleNamespace(id=50, text="Dyuna", buttons=[[_btn("1-qism"), _btn("2-qism")]])
    card.click = AsyncMock()

    pipeline = MagicMock()
    pipeline.client.get_messages = AsyncMock(return_value=card)
    pipeline.safe_click = AsyncMock(return_value=(True, 0))
    pipeline._process_pipeline = AsyncMock(return_value=True)

    poll_fn = AsyncMock(side_effect=[[vid1], [vid2], [vid1]])
    is_video_fn = lambda m: getattr(m, "file", None) is not None  # noqa: E731
    item = QueueItem(id="uzmovi_6122", source="uzmovi", source_id="uzmovi_6122", title="Dyuna", year=2021)

    with patch("scraper.multipart_movie.asyncio.sleep", new=AsyncMock()):
        res_movie = await run_multipart_movie_if_applicable(
            pipeline,
            item=item,
            target_bot="UzmovieTV_Bot",
            card_msg=card,
            part_btns={1: (0, 0, "1-qism"), 2: (0, 1, "2-qism")},
            poll_fn=poll_fn,
            is_video_fn=is_video_fn,
            enrich_fn=AsyncMock(return_value={"tmdb_content_type": "movie"}),
        )
        assert res_movie is True
        pipeline._process_pipeline.assert_awaited_once()
        kw = pipeline._process_pipeline.await_args.kwargs
        assert kw["primary_part_number"] == 1 and len(kw["extra_parts"]) == 1 and kw["extra_parts"][0][0] == 2

        res_tv = await run_multipart_movie_if_applicable(
            pipeline,
            item=item,
            target_bot="UzmovieTV_Bot",
            card_msg=card,
            part_btns={1: (0, 0, "1-qism"), 2: (0, 1, "2-qism")},
            poll_fn=poll_fn,
            is_video_fn=is_video_fn,
            enrich_fn=AsyncMock(return_value={"tmdb_content_type": "tv"}),
        )
        assert res_tv is None

        # When TMDb confirms movie but part 1 video is missing/oversized, return False (not series fallback)
        with patch("scraper.multipart_movie.QueueManager") as qm_cls:
            res_missing = await run_multipart_movie_if_applicable(
                pipeline,
                item=item,
                target_bot="UzmovieTV_Bot",
                card_msg=card,
                part_btns={1: (0, 0, "1-qism"), 2: (0, 1, "2-qism")},
                poll_fn=AsyncMock(return_value=[]),
                is_video_fn=is_video_fn,
                enrich_fn=AsyncMock(return_value={"tmdb_content_type": "movie"}),
            )
            assert res_missing is False
            assert item.status == "needs_review"
            qm_cls.return_value.update_status.assert_called_once()


@pytest.mark.asyncio
async def test_run_single_movie_uploads_2_parts_via_multipart_helper():
    pipeline = TelethonModeratorPipeline.__new__(TelethonModeratorPipeline)
    pipeline.client = MagicMock()
    pipeline.notify_user = False
    pipeline.dup_checker = MagicMock()
    pipeline.dup_checker.check = AsyncMock(
        return_value=SimpleNamespace(match_type=None, is_duplicate=False, reason=None, matched_id=None, matched_type=None, matched_title=None, matched_code=None)
    )
    pipeline._fetch_video = AsyncMock(return_value=None)
    pipeline._last_card_msg = SimpleNamespace(id=50, text="🎬 Dyuna", buttons=[[_btn("1-qism"), _btn("2-qism")]])
    pipeline.run_single_series = AsyncMock(return_value=False)

    item = QueueItem(id="uzmovi_inline_curated_6122", source="uzmovi", source_id="uzmovi_inline_curated_6122", title="Dyuna", year=2021, url="tg_inline://UzmovieTV_Bot/uzmovi_inline_curated_6122")
    with patch("scraper.telethon_moderator_pipeline.run_multipart_movie_if_applicable", new=AsyncMock(return_value=True)) as mp_mock:
        ok = await pipeline.run_single_movie(item, target_bot="UzmovieTV_Bot")

    assert ok is True
    assert mp_mock.await_count == 1
    assert pipeline.run_single_series.await_count == 0


@pytest.mark.asyncio
async def test_fetch_single_part_anchors_poll_above_stale_menu_message():
    from scraper.multipart_movie import _fetch_single_part

    card = SimpleNamespace(id=50, text="Dyuna", buttons=[[_btn("1-qism"), _btn("2-qism")]])
    stale_menu = SimpleNamespace(id=51, text="Filmlarni qidirish uchun quyidagilardan birini tanlang:", buttons=[[_btn("Nom orqali")]])
    vid1 = SimpleNamespace(id=52, text="Dyuna 1-qism", file=SimpleNamespace(name="d1_720p.mp4", size=900 * 1024 * 1024))

    async def _iter_top(*args, **kwargs):
        yield stale_menu

    pipeline = MagicMock()
    pipeline.client.get_messages = AsyncMock(return_value=card)
    pipeline.client.iter_messages = _iter_top
    pipeline.safe_click = AsyncMock(return_value=(True, 0))

    seen_after_ids = []

    async def _poll(client, bot, min_id, timeout=12.0, condition=None):
        seen_after_ids.append(min_id)
        msgs = [vid1] if min_id >= 51 else [stale_menu]
        if condition and not condition(msgs):
            return []
        return msgs

    msg, q = await _fetch_single_part(
        pipeline,
        "UzmovieTV_Bot",
        card,
        1,
        (0, 0, "1-qism"),
        poll_fn=_poll,
        is_video_fn=lambda m: getattr(m, "file", None) is not None,
    )
    assert seen_after_ids == [51]
    assert msg is vid1 and q == "720p"


@pytest.mark.asyncio
async def test_upload_video_to_chat_attempts_server_side_copy_for_3500mb_doc():
    from scraper.telethon_moderator_pipeline import TelethonModeratorPipeline

    mock_client = AsyncMock()
    mock_client.get_input_entity = AsyncMock(return_value=-100123)
    sent_doc = SimpleNamespace(id=777, media=object())
    mock_client.send_file = AsyncMock(return_value=sent_doc)

    pipeline = TelethonModeratorPipeline(client=mock_client, duplicate_checker=MagicMock(), copy_only=False)
    pipeline.get_max_file_size_mb = AsyncMock(return_value=1980.0)
    big_msg = SimpleNamespace(id=321370, file=SimpleNamespace(size=3535 * 1024 * 1024), media=SimpleNamespace(document=object()))

    res = await pipeline._upload_video_to_chat(big_msg, -100123, reply_to=None, caption="Dyuna")
    assert res is sent_doc
    mock_client.send_file.assert_awaited_once()


@pytest.mark.asyncio
async def test_fetch_single_part_clicks_keyingi_on_prev_part_video_when_present():
    from scraper.multipart_movie import _fetch_single_part

    card = SimpleNamespace(id=321380, text="Dyuna", buttons=[[_btn("1-qism"), _btn("2-qism")]])
    vid1 = SimpleNamespace(
        id=321382,
        text="Dyuna 1-qism / 2",
        buttons=[[_btn("➡️ Keyingi")], [_btn("📋 Barcha qismlar")]],
        file=SimpleNamespace(name="d1.mp4", size=900 * 1024 * 1024),
    )
    vid2 = SimpleNamespace(
        id=321383,
        text="Dyuna 2-qism / 2",
        file=SimpleNamespace(name="d2_720p.mp4", size=950 * 1024 * 1024),
    )

    pipeline = MagicMock()
    pipeline.client.get_messages = AsyncMock(return_value=card)
    pipeline.safe_click = AsyncMock(return_value=(True, 0))

    async def _iter_top(*args, **kwargs):
        yield vid1

    pipeline.client.iter_messages = _iter_top

    with patch("scraper.multipart_movie.asyncio.sleep", new=AsyncMock()):
        msg, q = await _fetch_single_part(
            pipeline,
            "UzmovieTV_Bot",
            card,
            2,
            (0, 1, "2-qism"),
            poll_fn=AsyncMock(return_value=[vid2]),
            is_video_fn=lambda m: getattr(m, "file", None) is not None,
            prev_part_msg=vid1,
        )
    assert msg is vid2 and q == "720p"
    pipeline.safe_click.assert_awaited_once_with(vid1, 0, 0)


def test_health_evaluator_allows_server_side_copy_up_to_4gb():
    from scraper.autopilot_v2 import autopilot_engine

    ok, msg, _ = autopilot_engine.process_incoming_media({
        "id": "uzmovi_479779",
        "title": "Dyuna",
        "original_title": "Dune",
        "tmdb_id": 438631,
        "source": "uzmovi",
        "poster_url": "https://image.tmdb.org/t/p/w500/x.jpg",
        "description": "Arrakis cho'l sayyorasi va Pol Atreydes taqdiri haqida epik film.",
        "genres": "Fantastika",
        "voiceover": "1-qism",
        "file_size": 3536 * 1024 * 1024,
        "quality": "1080p",
        "media_type": "movie",
    })
    assert ok is True, f"Rejected 3.5GB server-side copy candidate: {msg}"
