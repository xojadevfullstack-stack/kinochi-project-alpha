from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def test_parse_channel_video_post_movies_series_and_filters():
    from scraper.telegram_channel_parser import parse_channel_video_post

    movie = parse_channel_video_post(
        text="🎬 Nomi: Qasoskorlar: Intiho (2019)\n📼 Sifat: 1080p\n🔊 Til: O'zbek tilida\n@somechannel",
        filename="Avengers_Endgame_1080p.mp4",
        duration_sec=10800,
        media_type_hint="auto",
        min_year=2018,
    )
    assert movie["skip_reason"] is None
    assert movie["media_type"] == "movie"
    assert "Qasoskorlar" in movie["title"]
    assert movie["year"] == 2019
    assert movie["quality"] == "1080p"

    trailer = parse_channel_video_post(
        text="🔥 Yangi Treyler! Tez kunda 2026",
        duration_sec=110,
        media_type_hint="auto",
    )
    assert trailer["skip_reason"] == "trash_or_trailer"

    short_clip = parse_channel_video_post(
        text="Film lavhasi (2026)",
        duration_sec=600,
        media_type_hint="movie",
    )
    assert short_clip["skip_reason"] == "too_short_for_movie"

    old_film = parse_channel_video_post(
        text="Matritsa (1999)",
        duration_sec=8100,
        min_year=2024,
    )
    assert old_film["skip_reason"] == "year_below_min:1999"

    ep = parse_channel_video_post(
        text="Mentalist (2008) 2-mavsum 5-qism",
        filename="Mentalist_S02E05_720p.mp4",
        duration_sec=2600,
    )
    assert ep["skip_reason"] is None
    assert ep["media_type"] == "series"
    assert ep["season_number"] == 2
    assert ep["episode_number"] == 5
    assert ep["quality"] == "720p"


def test_resolve_series_post_context_inherits_previous_series_title():
    from scraper.telegram_channel_parser import parse_channel_video_post, resolve_series_post_context

    p1 = parse_channel_video_post("🎬 ➺ Super Kuchlar | 🎞 ➺ 2-fasl 18-qism", duration_sec=2429)
    p1["msg_id"] = 4617
    assert p1["title"] == "Super Kuchlar"

    p2 = parse_channel_video_post("2-fasl 19-qism", filename="2,19.mp4", duration_sec=2500)
    p2["msg_id"] = 4618
    assert p2["title"] == ""
    ctx2 = resolve_series_post_context(p2, prev_series_ctx=p1)
    assert ctx2["title"] == "Super Kuchlar"
    assert ctx2["season_number"] == 2
    assert ctx2["episode_number"] == 19

    p_next_season = parse_channel_video_post("3-fasl 1-qism", filename="3,1.mp4", duration_sec=2500)
    p_next_season["msg_id"] = 4622
    ctx2["msg_id"] = 4621
    ctx2["episode_number"] = 22
    ctx3 = resolve_series_post_context(p_next_season, prev_series_ctx=ctx2)
    assert ctx3["title"] == "Super Kuchlar"
    assert ctx3["season_number"] == 3
    assert ctx3["episode_number"] == 1

    # Must NOT inherit across unrelated earlier season or large message gap (> 5)
    p_unrelated = parse_channel_video_post("1-fasl 1-qism", filename="1,1.mp4", duration_sec=2500)
    p_unrelated["msg_id"] = 4623
    blocked_season = resolve_series_post_context(p_unrelated, prev_series_ctx=ctx3)
    assert blocked_season["title"] == ""

    p_far = parse_channel_video_post("3-fasl 2-qism", filename="3,2.mp4", duration_sec=2500)
    p_far["msg_id"] = 4640
    blocked_gap = resolve_series_post_context(p_far, prev_series_ctx=ctx3)
    assert blocked_gap["title"] == ""


@pytest.mark.asyncio
async def test_scan_blocks_runtime_mismatch_and_possible_duplicate():
    from app.infrastructure.db.models.donor_channel import DonorChannelModel
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = DonorChannelModel(id=3, channel_ref="guard_chan", media_type_hint="movie", forwards_allowed=True)
    entity = SimpleNamespace(id=777111, title="Guard Chan", noforwards=False)
    msg_bad_dur = SimpleNamespace(
        id=201,
        text="🎬 Nomi: Gladiyator 2 (2024)",
        file=SimpleNamespace(name="gladiator2.mp4", mime_type="video/mp4", size=900_000_000, duration=5100),  # 85m vs 148m
        media=object(),
        video=object(),
    )
    msg_pos_dup = SimpleNamespace(
        id=202,
        text="🎬 Nomi: Duna 2 (2024)",
        file=SimpleNamespace(name="dune2.mp4", mime_type="video/mp4", size=900_000_000, duration=9900),  # 165m
        media=object(),
        video=object(),
    )

    async def _fake_iter(*args, **kwargs):
        for m in (msg_pos_dup, msg_bad_dur):
            yield m

    client = MagicMock()
    client.get_entity = AsyncMock(return_value=entity)
    client.iter_messages = _fake_iter
    client.send_file = AsyncMock()

    async def _fake_dup(title="", **kwargs):
        if "Duna" in title or "Dune" in title:
            return SimpleNamespace(is_duplicate=False, match_type="possible_duplicate", reason="O'xshash nom")
        return SimpleNamespace(is_duplicate=False, match_type=None, reason="")

    fake_dup = MagicMock()
    fake_dup.check = AsyncMock(side_effect=_fake_dup)

    async def _fake_enrich(title, year=None, **kwargs):
        if "Duna" in title:
            return {"tmdb_id": 693134, "title": "Dune: Part Two", "release_year": 2024, "runtime": 166}
        return {"tmdb_id": 558449, "title": "Gladiator II", "release_year": 2024, "runtime": 148}

    with patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock(side_effect=_fake_enrich)):
        res = await scan_donor_channel_with_client(client, donor, db=None, dup_checker=fake_dup, limit=10, dry_run=False)

    statuses = {it["msg_id"]: it["status"] for it in res["items"]}
    assert statuses[201] == "runtime_mismatch"
    assert statuses[202] == "possible_duplicate"
    client.send_file.assert_not_awaited()


def test_parse_russian_series_and_markdown_movie_posts():
    from scraper.telegram_channel_parser import parse_channel_video_post

    ru_ep = parse_channel_video_post(
        text="**Гравити Фолз** (Дублированный [1080p])\n2 сезон 21 серия",
        duration_sec=1300,
    )
    assert ru_ep["skip_reason"] is None
    assert ru_ep["media_type"] == "series"
    assert ru_ep["season_number"] == 2
    assert ru_ep["episode_number"] == 21
    assert "Гравити Фолз" in ru_ep["title"]
    assert ru_ep["quality"] == "1080p"

    kz_mov = parse_channel_video_post(
        text="**Porlash / Shu'la (1980)**\n**Video:** 1080p | Blu-Ray",
        duration_sec=8628,
    )
    assert kz_mov["skip_reason"] is None
    assert kz_mov["media_type"] == "movie"
    assert kz_mov["year"] == 1980
    assert kz_mov["quality"] == "1080p"

    sensiz = parse_channel_video_post(text="📹 **Sensiz 43-qism (3 Mavsum)**", duration_sec=2500)
    assert sensiz["title"] == "Sensiz"
    assert sensiz["season_number"] == 3
    assert sensiz["episode_number"] == 43

    assasin = parse_channel_video_post(text="🎥 ASSASINLAR IBTIDO 11-QISM 2024", duration_sec=3200)
    assert assasin["title"] == "ASSASINLAR IBTIDO"
    assert assasin["year"] == 2024
    assert assasin["episode_number"] == 11


@pytest.mark.asyncio
async def test_scan_blocks_tv_matched_to_movie_tmdb_and_caches_series_meta():
    from app.infrastructure.db.models.donor_channel import DonorChannelModel
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = DonorChannelModel(id=4, channel_ref="series_guard", media_type_hint="auto", forwards_allowed=True)
    entity = SimpleNamespace(id=555222, title="Series Guard", noforwards=False)
    msg_bad_tv = SimpleNamespace(
        id=301,
        text="Nomi: Hukm 66 qism",
        file=SimpleNamespace(name="hukm_66.mp4", mime_type="video/mp4", size=500_000_000, duration=8400),
        media=object(),
        video=object(),
    )

    async def _fake_iter(*args, **kwargs):
        yield msg_bad_tv

    client = MagicMock()
    client.get_entity = AsyncMock(return_value=entity)
    client.iter_messages = _fake_iter
    client.send_file = AsyncMock()
    fake_dup = MagicMock()
    fake_dup.check = AsyncMock(return_value=SimpleNamespace(is_duplicate=False, match_type=None, reason=""))

    # TMDb wrongly returned a 1986 Soviet 19-min comedy MOVIE for "Hukm"
    with patch(
        "scraper.telegram_channel_parser.enrich_movie_smart",
        new=AsyncMock(
            return_value={
                "tmdb_id": 966606,
                "title": "Hukm",
                "release_year": 1986,
                "runtime": 19,
                "tmdb_content_type": "movie",
            }
        ),
    ):
        res = await scan_donor_channel_with_client(client, donor, db=None, dup_checker=fake_dup, limit=5, dry_run=True)

    assert res["items"][0]["status"] == "tmdb_type_mismatch"
    client.send_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_publish_forwarded_series_episode_creates_and_publishes_cleanly():
    from scraper.telegram_channel_parser import _publish_forwarded_series_episode

    client = MagicMock()
    client.get_input_entity = AsyncMock(return_value=MagicMock())
    client.send_file = AsyncMock(return_value=SimpleNamespace(id=99001, media=MagicMock()))
    msg = SimpleNamespace(id=4077, media=MagicMock())
    parsed = {
        "title": "Ko'rkam yigitlar",
        "year": 2016,
        "media_type": "series",
        "season_number": 1,
        "episode_number": 1,
        "quality": "720p",
        "language": "O'zbekcha",
        "duration_minutes": 57,
        "duration_seconds": 3440,
        "file_size_bytes": 400_000_000,
    }
    meta = {"tmdb_id": 66496, "title": "Hwarang", "release_year": 2016, "tmdb_content_type": "series"}

    with (
        patch("telethon.utils.pack_bot_file_id", return_value="BAAC_TEST_SER_1"),
        patch("scraper.telegram_channel_parser._ensure_and_send_topic", new=AsyncMock(return_value=(None, None))),
        patch("scraper.telegram_channel_parser._notify_backend_cache_invalidate", new=AsyncMock()),
        patch("scraper.telegram_channel_parser._verify_vision_match", new=AsyncMock(return_value=None)),
    ):
        sid, created_ep = await _publish_forwarded_series_episode(client, msg, parsed, meta, "tg:kinobazabor_seriallar")
        assert sid > 0
        assert created_ep is True

    # Vision mismatch must abort and delete uploaded storage message
    client.send_file = AsyncMock(return_value=SimpleNamespace(id=99002, media=MagicMock()))
    client.delete_messages = AsyncMock()
    meta_bad = {"tmdb_id": 66497, "title": "Hwarang Bad", "release_year": 2016, "tmdb_content_type": "series"}
    with (
        patch("telethon.utils.pack_bot_file_id", return_value="BAAC_TEST_BAD_1"),
        patch("scraper.telegram_channel_parser._verify_vision_match", new=AsyncMock(side_effect=ValueError("vision_mismatch:Wrong series"))),
    ):
        with pytest.raises(ValueError, match="vision_mismatch"):
            await _publish_forwarded_series_episode(client, msg, parsed, meta_bad, "tg:kinobazabor_seriallar")
    client.delete_messages.assert_awaited_once()


@pytest.mark.asyncio
async def test_topic_not_created_if_db_commit_fails():
    from scraper.telegram_channel_parser import _publish_forwarded_series_episode

    client = MagicMock()
    client.get_input_entity = AsyncMock(return_value=MagicMock())
    client.send_file = AsyncMock(return_value=SimpleNamespace(id=99005, media=MagicMock()))
    client.delete_messages = AsyncMock()
    msg = SimpleNamespace(id=4090, media=MagicMock())
    parsed = {
        "title": "Crash Test Series",
        "year": 2024,
        "media_type": "series",
        "season_number": 1,
        "episode_number": 1,
        "quality": "720p",
        "language": "O'zbekcha",
        "duration_minutes": 45,
        "duration_seconds": 2700,
        "file_size_bytes": 300_000_000,
    }
    meta = {"tmdb_id": 66499, "title": "Crash Test", "release_year": 2024, "tmdb_content_type": "series"}

    with (
        patch("telethon.utils.pack_bot_file_id", return_value="BAAC_CRASH_1"),
        patch("scraper.telegram_channel_parser._ensure_and_send_topic", new=AsyncMock(return_value=(-1001, 555))) as mock_topic,
        patch("scraper.telegram_channel_parser._verify_vision_match", new=AsyncMock(return_value=None)),
        patch("app.core.admission_gate.promote_to_published", new=AsyncMock(side_effect=RuntimeError("db_boom"))),
    ):
        with pytest.raises(RuntimeError, match="db_boom"):
            await _publish_forwarded_series_episode(client, msg, parsed, meta, "tg:crash_test")
    mock_topic.assert_not_awaited()


@pytest.mark.asyncio
async def test_render_safe_donor_tick_guards_flag_memory_and_daily_limit(monkeypatch):
    from scraper.telegram_channel_parser import is_render_donor_auto_enabled, run_donor_channels_tick

    monkeypatch.delenv("RENDER_DONOR_AUTO_ENABLED", raising=False)
    assert is_render_donor_auto_enabled() is False
    res_off = await run_donor_channels_tick()
    assert res_off["skipped"] == "donor_auto_disabled"

    monkeypatch.setenv("RENDER_DONOR_AUTO_ENABLED", "true")
    with patch("app.core.quota_budget.ensure_render_memory_headroom", return_value=(False, 64.0)):
        res_mem = await run_donor_channels_tick()
    assert res_mem["skipped"] == "low_memory"

    monkeypatch.setenv("RENDER_DONOR_DAILY_LIMIT", "5")
    with (
        patch("app.core.quota_budget.ensure_render_memory_headroom", return_value=(True, 260.0)),
        patch("scraper.telegram_channel_parser._count_today_donor_published", new=AsyncMock(return_value=5)),
    ):
        res_cap = await run_donor_channels_tick()
    assert res_cap["skipped"] == "donor_daily_limit"

    # Default (unset RENDER_DONOR_DAILY_LIMIT) must have NO daily cap
    monkeypatch.delenv("RENDER_DONOR_DAILY_LIMIT", raising=False)
    with (
        patch("app.core.quota_budget.ensure_render_memory_headroom", return_value=(True, 260.0)),
        patch("scraper.telegram_channel_parser._count_today_donor_published", new=AsyncMock(return_value=100)) as mock_cnt,
        patch("app.infrastructure.db.session.async_session_factory") as mock_sf,
    ):
        fake_db = MagicMock()
        fake_db.execute = AsyncMock(return_value=MagicMock(scalars=lambda: MagicMock(all=lambda: [])))
        mock_sf.return_value.__aenter__ = AsyncMock(return_value=fake_db)
        mock_sf.return_value.__aexit__ = AsyncMock(return_value=None)
        res_unlim = await run_donor_channels_tick()
    assert res_unlim.get("skipped") != "donor_daily_limit"
    mock_cnt.assert_not_awaited()


@pytest.mark.asyncio
async def test_scan_donor_channel_respects_noforwards_and_dry_run():
    from app.infrastructure.db.models.donor_channel import DonorChannelModel
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = DonorChannelModel(
        id=1,
        channel_ref="locked_chan",
        media_type_hint="movie",
        forwards_allowed=True,
    )
    entity_locked = SimpleNamespace(id=123456, title="Locked", noforwards=True)
    client = MagicMock()
    client.get_entity = AsyncMock(return_value=entity_locked)

    res_locked = await scan_donor_channel_with_client(client, donor, db=None, limit=10, dry_run=True)
    assert res_locked["forwards_allowed"] is False
    assert res_locked["status"] == "noforwards"
    assert donor.forwards_allowed is False
    assert donor.last_status == "noforwards"

    donor_ok = DonorChannelModel(
        id=2,
        channel_ref="open_chan",
        media_type_hint="movie",
        forwards_allowed=True,
        newest_message_id=100,
    )
    entity_ok = SimpleNamespace(id=999888, title="Open Kino", noforwards=False)
    msg_vid = SimpleNamespace(
        id=105,
        text="🎬 Nomi: Gladiyator 2 (2024)\n📼 Sifat: 1080p",
        file=SimpleNamespace(name="gladiator_2_1080p.mp4", mime_type="video/mp4", size=900_000_000, duration=8800),
        media=object(),
        video=object(),
    )
    msg_ad = SimpleNamespace(id=104, text="Reklama!", file=None, media=None, video=None)

    async def _fake_iter(*args, **kwargs):
        for m in (msg_vid, msg_ad):
            yield m

    client.get_entity = AsyncMock(return_value=entity_ok)
    client.iter_messages = _fake_iter
    fake_dup = MagicMock()
    fake_dup.check = AsyncMock(return_value=SimpleNamespace(is_duplicate=False, match_type=None, reason=""))
    fake_dup.refresh_cache = AsyncMock()

    with patch(
        "scraper.telegram_channel_parser.enrich_movie_smart",
        new=AsyncMock(return_value={"tmdb_id": 558449, "title": "Gladiator II", "release_year": 2024, "runtime": 148}),
    ):
        res_dry = await scan_donor_channel_with_client(
            client, donor_ok, db=None, dup_checker=fake_dup, limit=10, dry_run=True
        )
    assert res_dry["scanned"] == 1
    assert res_dry["forwarded"] == 1
    assert res_dry["items"][0]["status"] == "dry_run_ready"
    assert res_dry["items"][0]["tmdb_id"] == 558449


def test_parse_channel_video_post_auto_detects_all_media_categories():
    from scraper.telegram_channel_parser import parse_channel_video_post

    anime_movie = parse_channel_video_post(
        text="🎬 Nomi: Sening isming (2016)\n#anime\n📼 1080p",
        duration_sec=6360,
        media_type_hint="auto",
    )
    assert anime_movie["skip_reason"] is None
    assert anime_movie["media_type"] == "movie"
    assert anime_movie["category_hint"] == "anime"

    anime_ep = parse_channel_video_post(
        text="Naruto: Shippuden 1-fasl 5-qism\n#anime",
        duration_sec=1440,
        media_type_hint="auto",
    )
    assert anime_ep["skip_reason"] is None
    assert anime_ep["media_type"] == "series"
    assert anime_ep["category_hint"] == "anime"
    assert anime_ep["episode_number"] == 5

    cartoon_movie = parse_channel_video_post(
        text="Shrek (2001)\n#multfilm\n📼 720p",
        duration_sec=5400,
        media_type_hint="auto",
    )
    assert cartoon_movie["skip_reason"] is None
    assert cartoon_movie["media_type"] == "movie"
    assert cartoon_movie["category_hint"] == "multfilm"

    cartoon_ep = parse_channel_video_post(
        text="Avatar: Aang 2-qism #multfilm",
        duration_sec=1380,
        media_type_hint="auto",
    )
    assert cartoon_ep["skip_reason"] is None
    assert cartoon_ep["media_type"] == "series"
    assert cartoon_ep["category_hint"] == "multfilm"

    dorama_ep = parse_channel_video_post(
        text="Ko'rkam yigitlar 1-fasl 1-qism\n#dorama",
        duration_sec=3600,
        media_type_hint="auto",
    )
    assert dorama_ep["skip_reason"] is None
    assert dorama_ep["media_type"] == "series"
    assert dorama_ep["category_hint"] == "dorama"


@pytest.mark.asyncio
async def test_scan_donor_auto_mode_enriches_movies_series_anime_cartoons_and_doramas():
    from app.infrastructure.db.models.donor_channel import DonorChannelModel
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = DonorChannelModel(
        id=5,
        channel_ref="mixed_auto_chan",
        media_type_hint="auto",
        forwards_allowed=True,
        newest_message_id=200,
    )
    entity = SimpleNamespace(id=777666, title="Mixed Media", noforwards=False)
    msgs = [
        SimpleNamespace(
            id=201,
            text="🎬 Nomi: Sening isming (2016)\n#anime",
            file=SimpleNamespace(name="your_name_1080p.mp4", mime_type="video/mp4", size=800_000_000, duration=6360),
            media=object(),
            video=object(),
        ),
        SimpleNamespace(
            id=202,
            text="Naruto: Shippuden 1-fasl 5-qism #anime",
            file=SimpleNamespace(name="naruto_s01e05.mp4", mime_type="video/mp4", size=250_000_000, duration=1440),
            media=object(),
            video=object(),
        ),
        SimpleNamespace(
            id=203,
            text="Shrek (2001) #multfilm",
            file=SimpleNamespace(name="shrek_2001.mp4", mime_type="video/mp4", size=700_000_000, duration=5400),
            media=object(),
            video=object(),
        ),
    ]

    async def _fake_iter(*args, **kwargs):
        for m in msgs:
            yield m

    client = MagicMock()
    client.get_entity = AsyncMock(return_value=entity)
    client.iter_messages = _fake_iter
    fake_dup = MagicMock()
    fake_dup.check = AsyncMock(return_value=SimpleNamespace(is_duplicate=False, match_type=None, reason=""))
    fake_dup.refresh_cache = AsyncMock()

    enrich_calls = []

    async def _fake_enrich(title, year=None, **kwargs):
        enrich_calls.append({"title": title, "year": year, **kwargs})
        if "Naruto" in title:
            return {"tmdb_id": 31910, "title": "Naruto: Shippuden", "release_year": 2007, "tmdb_content_type": "series"}
        if "Shrek" in title:
            return {"tmdb_id": 808, "title": "Shrek", "release_year": 2001, "runtime": 90, "tmdb_content_type": "movie"}
        return {"tmdb_id": 372058, "title": "Sening isming", "release_year": 2016, "runtime": 106, "tmdb_content_type": "movie"}

    with patch("scraper.telegram_channel_parser.enrich_movie_smart", new=_fake_enrich):
        res = await scan_donor_channel_with_client(client, donor, db=None, dup_checker=fake_dup, limit=10, dry_run=True)

    assert res["forwarded"] == 3
    by_title = {c["title"]: c for c in enrich_calls}
    assert by_title["Sening isming"]["media_type"] == "movie"
    assert by_title["Sening isming"]["source_genres"] == "Anime"
    assert "#anime" in by_title["Sening isming"]["caption"]
    assert by_title["Naruto: Shippuden"]["media_type"] == "anime"
    assert by_title["Shrek"]["media_type"] == "multfilm"
    assert "Multfilm" in by_title["Shrek"]["source_genres"]


def test_parse_language_and_ts_camrip_filters_on_mixed_captions():
    from scraper.telegram_channel_parser import parse_channel_video_post

    # False-positive traps in Uzbek captions: "Eng sara", "@kinorus", "subscribe"
    uz_traps = parse_channel_video_post(
        text="🔥 Eng sara kinolar faqat bizda!\n🎬 Nomi: Qasoskorlar (2025)\nSubscribe @kinorus",
        duration_sec=6200,
    )
    assert uz_traps["skip_reason"] is None
    assert uz_traps["language"] == "O'zbekcha"

    # Explicit Til: line must override noisy channel handles
    uz_explicit = parse_channel_video_post(
        text="🎬 Nomi: Matritsa (1999)\n🔊 Til: O'zbek tilida\n@rus_english_films",
        duration_sec=8100,
    )
    assert uz_explicit["language"] == "O'zbekcha"

    # Real Russian, English, Subtitle signals
    ru_post = parse_channel_video_post(
        text="🎬 Nomi: Сияние (1980)\n🔊 Til: Ruscha (Дубляж)",
        duration_sec=8600,
    )
    assert ru_post["language"] == "Ruscha"

    en_post = parse_channel_video_post(
        text="🎬 Dune 2 (2024) [ENG] 1080p",
        duration_sec=9900,
    )
    assert en_post["language"] == "Inglizcha"

    sub_post = parse_channel_video_post(
        text="🎬 Ovoz shakli (2016) Subtitr 1080p",
        duration_sec=7800,
    )
    assert sub_post["language"] == "Subtitr"

    # Full-length (95+ min) TS / CAMRip must still be rejected
    full_ts = parse_channel_video_post(
        text="🎬 Yangi kino (2026) TS 720p",
        duration_sec=5700,
    )
    assert full_ts["skip_reason"] == "camrip_or_ts"

    full_cam = parse_channel_video_post(
        text="🎬 Premyera (2026) CAMRip",
        duration_sec=6400,
    )
    assert full_cam["skip_reason"] == "camrip_or_ts"

    # Channel CTA ("obuna bo'ling") on a full 90-min clean movie must NOT reject it
    clean_with_cta = parse_channel_video_post(
        text="🎬 Toza kino (2025) 1080p\nKanalga obuna bo'ling!",
        duration_sec=5400,
    )
    assert clean_with_cta["skip_reason"] is None


def test_runtime_preflight_matches_final_check_10_percent_and_topic_confirmation():
    from scraper.telegram_channel_parser import _is_movie_runtime_compatible

    # 90m vs 105m (diff=15m > 10.5m) must be rejected BEFORE storage upload
    assert _is_movie_runtime_compatible(90, 105) is False
    assert _is_movie_runtime_compatible(144, 144) is True


@pytest.mark.asyncio
async def test_ensure_and_send_topic_posts_indexed_confirmation_reply():
    from scraper.telegram_channel_parser import _ensure_and_send_topic

    client = MagicMock()
    client.get_input_entity = AsyncMock(return_value="peer")
    client.send_file = AsyncMock(return_value=SimpleNamespace(id=7771))
    client.send_message = AsyncMock(return_value=SimpleNamespace(id=7772))

    chat_id, tid = await _ensure_and_send_topic(
        client,
        "Ko'rkam yigitlar",
        2016,
        "media_obj",
        "📺 <b>Ko'rkam yigitlar</b> (1-mavsum, 3-qism)",
        existing_chat_id=-1003847632555,
        existing_topic_id=14688,
        is_series=True,
        code_label="s_1196",
    )
    assert (chat_id, tid) == (-1003847632555, 14688)
    client.send_message.assert_awaited_once()
    msg_kw = client.send_message.await_args.kwargs
    assert msg_kw["reply_to"] == 7771
    assert "s_1196" in client.send_message.await_args.args[1]
    assert "Bazaga avtomatik indekslandi" in client.send_file.await_args.kwargs["caption"]


@pytest.mark.asyncio
async def test_existing_db_series_skips_tmdb_and_cursor_stops_before_error():
    from app.infrastructure.db.models.donor_channel import DonorChannelModel
    from scraper import telegram_channel_parser
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    telegram_channel_parser._DONOR_MSG_FAIL_COUNTS.clear()
    donor = DonorChannelModel(
        id=9,
        channel_ref="ser_chan",
        media_type_hint="series",
        forwards_allowed=True,
        newest_message_id=4080,
    )
    entity = SimpleNamespace(id=9911, title="Series Chan", noforwards=False)
    m_ep5 = SimpleNamespace(
        id=4081,
        text="🎬 Ko'rkam yigitlar\n📂 5-qism",
        file=SimpleNamespace(name="ep5.mp4", mime_type="video/mp4", size=250_000_000, duration=3600),
        media=object(),
        video=object(),
    )
    m_ep6 = SimpleNamespace(
        id=4082,
        text="🎬 Ko'rkam yigitlar\n📂 6-qism",
        file=SimpleNamespace(name="ep6.mp4", mime_type="video/mp4", size=200_000_000, duration=3400),
        media=object(),
        video=object(),
    )

    async def _fake_iter(*args, **kwargs):
        for m in (m_ep5, m_ep6):
            yield m

    client = MagicMock()
    client.get_entity = AsyncMock(return_value=entity)
    client.iter_messages = _fake_iter
    fake_dup = MagicMock()
    fake_dup.check = AsyncMock(
        return_value=SimpleNamespace(
            is_duplicate=True,
            match_type="exact_slug",
            matched_id=1196,
            matched_title="Ko'rkam yigitlar",
            matched_year=2016,
            reason="exists",
        )
    )

    seen_pub = []

    async def _fake_pub(_c, m, _p, meta, _src, **_kw):
        seen_pub.append((m.id, meta.get("existing_series_id")))
        if m.id == 4081:
            raise RuntimeError("transient_vision_error")
        return 1196, True

    with (
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock()) as mock_enrich,
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=_fake_pub),
    ):
        # Attempt 1: 4081 fails once -> cursor holds at 4080 for retry
        res = await scan_donor_channel_with_client(client, donor, db=None, dup_checker=fake_dup, limit=5, dry_run=False)
        assert mock_enrich.await_count == 0
        assert seen_pub == [(4081, 1196), (4082, 1196)]
        assert res["errors"] == 1
        assert res["forwarded"] == 1
        assert donor.newest_message_id == 4080
        assert "transient_vision_error" in (donor.last_error or "")

        # Attempt 2: 4081 fails a 2nd time -> circuit breaks endless loop and cursor advances to 4082!
        await scan_donor_channel_with_client(client, donor, db=None, dup_checker=fake_dup, limit=5, dry_run=False)
        assert donor.newest_message_id == 4082


@pytest.mark.asyncio
async def test_scan_window_respects_max_forward_and_formats_dash_title_and_skip_summary():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=22,
        title="-",
        channel_ref="kinozoneuzru",
        media_type_hint="movie",
        min_year=None,
        newest_message_id=461,
        oldest_message_id=440,
        total_forwarded=3,
        forwards_allowed=True,
    )
    entity = SimpleNamespace(id=9922, title="-", noforwards=False)
    m_439_txt = SimpleNamespace(id=434, text="Reklama", file=None, media=None, video=None)
    m_438_big = SimpleNamespace(
        id=435,
        text="Big Film (2024)",
        file=SimpleNamespace(name="big.mp4", mime_type="video/mp4", size=2200 * 1024 * 1024, duration=5400),
        media=object(),
        video=object(),
    )
    m_437_a = SimpleNamespace(
        id=436,
        text="Alpha Film (2024)",
        file=SimpleNamespace(name="a.mp4", mime_type="video/mp4", size=700_000_000, duration=5400),
        media=object(),
        video=object(),
    )
    m_436_b = SimpleNamespace(
        id=437,
        text="Beta Film (2024)",
        file=SimpleNamespace(name="b.mp4", mime_type="video/mp4", size=700_000_000, duration=5400),
        media=object(),
        video=object(),
    )
    m_435_c = SimpleNamespace(
        id=438,
        text="Gamma Film (2024)",
        file=SimpleNamespace(name="c.mp4", mime_type="video/mp4", size=700_000_000, duration=5400),
        media=object(),
        video=object(),
    )

    async def _fake_iter(_ent, **kw):
        if "min_id" in kw:
            return
        for m in (m_439_txt, m_438_big, m_437_a, m_436_b, m_435_c):
            yield m

    client = MagicMock()
    client.get_entity = AsyncMock(return_value=entity)
    client.iter_messages = _fake_iter
    fake_dup = MagicMock()
    fake_dup.check = AsyncMock(
        return_value=SimpleNamespace(is_duplicate=False, match_type=None, matched_id=None)
    )
    pub_titles = []

    async def _fake_pub_movie(_c, m, parsed, meta, _src, **_kw):
        pub_titles.append(parsed["title"])
        return 1000 + m.id

    enrich_map = {
        "Alpha": {"tmdb_id": 101, "title": "Alpha", "release_year": 2024, "runtime": 90, "tmdb_content_type": "movie"},
        "Beta": {"tmdb_id": 102, "title": "Beta", "release_year": 2024, "runtime": 90, "tmdb_content_type": "movie"},
        "Gamma": {"tmdb_id": 103, "title": "Gamma", "release_year": 2024, "runtime": 90, "tmdb_content_type": "movie"},
    }

    with (
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock(side_effect=lambda t, *_a, **_k: enrich_map.get(t))),
        patch("scraper.telegram_channel_parser._publish_forwarded_movie", new=_fake_pub_movie),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()) as mock_rep,
    ):
        res = await scan_donor_channel_with_client(
            client, donor, db=None, dup_checker=fake_dup, limit=10, max_forward=2, dry_run=False
        )
        assert res["forwarded"] == 2
        assert res["skipped"] == 1
        assert len(pub_titles) == 2
        # Broke early in backfill -> oldest cursor must NOT skip unprocessed 437/436/435 gaps
        assert donor.oldest_message_id == 440
        idle_call = mock_rep.await_args_list[-1].kwargs
        assert "@kinozoneuzru" in (idle_call.get("last_summary") or "")
        assert "(-)" not in (idle_call.get("last_summary") or "")
        assert ">2GB: 1" in (idle_call.get("last_summary") or "")


@pytest.mark.asyncio
async def test_non_video_new_posts_fall_through_to_backfill_in_same_tick():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=1,
        title="KINO BAZA SERIALLAR",
        channel_ref="kinobazabor_seriallar",
        media_type_hint="series",
        min_year=None,
        newest_message_id=4106,
        oldest_message_id=4077,
        total_forwarded=11,
        forwards_allowed=True,
    )
    entity = SimpleNamespace(id=9911, title="KINO BAZA SERIALLAR", noforwards=False)
    m_fwd_text = SimpleNamespace(id=4118, text="Kanal yangiliklari", file=None, media=None, video=None)
    m_backfill_vid = SimpleNamespace(
        id=4075,
        text="🎬 Ko'rkam yigitlar\n📂 1-qism",
        file=SimpleNamespace(name="ep1.mp4", mime_type="video/mp4", size=250_000_000, duration=3600),
        media=object(),
        video=object(),
    )

    async def _fake_iter(_ent, **kw):
        if "min_id" in kw:
            yield m_fwd_text
            return
        if "max_id" in kw:
            yield m_backfill_vid

    client = MagicMock()
    client.get_entity = AsyncMock(return_value=entity)
    client.iter_messages = _fake_iter
    fake_dup = MagicMock()
    fake_dup.check = AsyncMock(return_value=SimpleNamespace(is_duplicate=False, match_type=None, matched_id=None))

    with (
        patch(
            "scraper.telegram_channel_parser.enrich_movie_smart",
            new=AsyncMock(return_value={"tmdb_id": 66496, "title": "Hwarang", "release_year": 2016, "tmdb_content_type": "series"}),
        ),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=AsyncMock(return_value=(1196, True))),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(client, donor, db=None, dup_checker=fake_dup, limit=10, max_forward=2)
        assert res["forwarded"] == 1
        assert donor.newest_message_id == 4118
        assert donor.oldest_message_id == 4075


@pytest.mark.asyncio
async def test_verify_vision_match_fails_closed_when_vision_unavailable(monkeypatch):
    from scraper.telegram_channel_parser import _verify_vision_match

    monkeypatch.setenv("APP_ENV", "production")
    with (
        patch("app.core.gemini_keys.resolve_gemini_keys", return_value=["fake-vision-key"]),
        patch("scraper.autopilot_vision_gate.verify_autopilot_media_vision", new=AsyncMock(return_value=(False, "vision_unavailable: quota"))),
        patch("scraper.video_verifier.VideoVerifier", return_value=MagicMock()),
    ):
        with pytest.raises(ValueError, match="vision_unavailable"):
            await _verify_vision_match(MagicMock(), SimpleNamespace(id=1), "Ayyor Koyot", kind="movie")


@pytest.mark.asyncio
async def test_build_unified_topic_reply_matches_auto_index_template():
    from scraper.telegram_channel_parser import _build_donor_indexed_reply

    mov_html = _build_donor_indexed_reply(
        title="Ayyor Koyot",
        year=2026,
        is_series=False,
        code_label="5124 (ZSXTV8)",
        primary_code="5124",
        language="O'zbekcha",
        duration_sec=6180,
        storage_msg_id=8503,
        media_id=1053,
        bot_username="MediaPlusOfficialBot",
        website_url="https://kinochi-project-alpha.vercel.app",
    )
    assert "✅ <b>Kino videosi saqlandi va indekslandi.</b>" in mov_html
    assert "🎬 <b>Ayyor Koyot</b> (2026)" in mov_html
    assert "🔑 <b>Kod:</b>" in mov_html and "5124" in mov_html and "ZSXTV8" in mov_html
    assert "⏱ <b>Davomiyligi:</b> 1s 43d" in mov_html
    assert "💾 <b>Til:</b> O&#x27;zbekcha" in mov_html
    assert "📦 <b>Storage:</b> #8503" in mov_html and "🆔 <b>ID:</b> #1053" in mov_html
    assert "https://t.me/MediaPlusOfficialBot?start=5124" in mov_html
    assert "https://kinochi-project-alpha.vercel.app/movie/5124" in mov_html

    ep_html = _build_donor_indexed_reply(
        title="Ko'rish",
        year=2024,
        is_series=True,
        season_number=1,
        episode_number=2,
        code_label="ep2code",
        primary_code="ep2code",
        series_id=1201,
        language="Ruscha",
        duration_sec=2700,
        storage_msg_id=8593,
        bot_username="MediaPlusOfficialBot",
        website_url="https://kinochi-project-alpha.vercel.app",
    )
    assert "✅ <b>2-qism</b> saqlandi va indekslandi." in ep_html
    assert "📺 <b>Ko&#x27;rish</b> (1-mavsum)" in ep_html
    assert "s_1201" in ep_html
    assert "💾 <b>Til:</b> Ruscha" in ep_html
    assert "📦 <b>Storage:</b> #8593" in ep_html
    assert "https://kinochi-project-alpha.vercel.app/series/1201" in ep_html


@pytest.mark.asyncio
async def test_backfill_peeks_deeper_to_start_series_from_episode_1():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=2,
        title="-",
        channel_ref="kinozoneuzru",
        media_type_hint="auto",
        min_year=None,
        newest_message_id=461,
        oldest_message_id=429,
        total_forwarded=3,
        forwards_allowed=True,
    )
    entity = SimpleNamespace(id=9922, title="-", noforwards=False)
    m_ep1 = SimpleNamespace(
        id=411,
        text="📺 Gravity Falls 1-mavsum 1-qism",
        file=SimpleNamespace(name="gf_1.mp4", mime_type="video/mp4", size=140_000_000, duration=1320),
        media=object(),
        video=object(),
    )
    m_ep2 = SimpleNamespace(
        id=412,
        text="📺 Gravity Falls 1-mavsum 2-qism",
        file=SimpleNamespace(name="gf_2.mp4", mime_type="video/mp4", size=140_000_000, duration=1320),
        media=object(),
        video=object(),
    )
    m_ep9 = SimpleNamespace(
        id=419,
        text="📺 Gravity Falls 1-mavsum 9-qism",
        file=SimpleNamespace(name="gf_9.mp4", mime_type="video/mp4", size=140_000_000, duration=1320),
        media=object(),
        video=object(),
    )
    m_ep10 = SimpleNamespace(
        id=420,
        text="📺 Gravity Falls 1-mavsum 10-qism",
        file=SimpleNamespace(name="gf_10.mp4", mime_type="video/mp4", size=140_000_000, duration=1320),
        media=object(),
        video=object(),
    )

    async def _fake_iter(_ent, **kw):
        if "min_id" in kw:
            return
        mid_max = kw.get("max_id")
        if mid_max == 429:
            for m in (m_ep10, m_ep9):
                yield m
        elif mid_max == 419:
            for m in (m_ep2, m_ep1):
                yield m

    client = MagicMock()
    client.get_entity = AsyncMock(return_value=entity)
    client.iter_messages = _fake_iter
    fake_dup = MagicMock()
    fake_dup.check = AsyncMock(return_value=SimpleNamespace(is_duplicate=False, match_type=None, matched_id=None))
    pub_eps = []

    async def _fake_pub_ep(_c, m, parsed, meta, _src, **_kw):
        pub_eps.append(parsed["episode_number"])
        return 1202, True

    with (
        patch(
            "scraper.telegram_channel_parser.enrich_movie_smart",
            new=AsyncMock(return_value={"tmdb_id": 40075, "title": "Gravity Falls", "release_year": 2012, "tmdb_content_type": "series"}),
        ),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=_fake_pub_ep),
        patch("scraper.telegram_channel_parser._get_existing_season_episodes", new=AsyncMock(return_value=set())),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(
            client, donor, db=None, dup_checker=fake_dup, limit=10, max_forward=2, dry_run=False
        )
        assert res["forwarded"] == 2
        assert pub_eps == [1, 2]
        assert donor.oldest_message_id == 429


@pytest.mark.asyncio
async def test_oddiy_channel_matches_cross_script_and_initial_tick_starts_at_ep1():
    from scraper.telegram_channel_parser import (
        _titles_match_cross_script,
        scan_donor_channel_with_client,
    )

    assert _titles_match_cross_script("Gravity Falls", "Гравити Фолз") is True
    assert _titles_match_cross_script("Gravity Falls", "Yigitlar gullardan ustun") is False

    # Case 1: Mixed oddiy channel where ep 1..8 use Cyrillic "Гравити Фолз" and ep 9 uses "Gravity Falls"
    donor_mix = SimpleNamespace(
        id=2,
        title="-",
        channel_ref="kinozoneuzru",
        media_type_hint="auto",
        min_year=None,
        newest_message_id=461,
        oldest_message_id=429,
        total_forwarded=9,
        forwards_allowed=True,
    )
    entity = SimpleNamespace(id=9922, title="-", noforwards=False, forum=False)
    m_ep3 = SimpleNamespace(
        id=413,
        text="📺 Гравити Фолз 1-mavsum 3-qism",
        file=SimpleNamespace(name="gf_3.mp4", mime_type="video/mp4", size=140_000_000, duration=1320),
        media=object(),
        video=object(),
    )
    m_ep9 = SimpleNamespace(
        id=419,
        text="📺 Gravity Falls 1-mavsum 9-qism",
        file=SimpleNamespace(name="gf_9.mp4", mime_type="video/mp4", size=140_000_000, duration=1320),
        media=object(),
        video=object(),
    )

    async def _fake_iter_mix(_ent, **kw):
        if "min_id" in kw:
            return
        if kw.get("max_id") == 429:
            yield m_ep9
        elif kw.get("max_id") == 419:
            yield m_ep3

    client_mix = MagicMock()
    client_mix.get_entity = AsyncMock(return_value=entity)
    client_mix.iter_messages = _fake_iter_mix
    fake_dup = MagicMock()
    fake_dup.check = AsyncMock(return_value=SimpleNamespace(is_duplicate=False, match_type=None, matched_id=None))
    pub_eps = []

    async def _fake_pub(_c, m, parsed, meta, _src, **_kw):
        pub_eps.append(parsed["episode_number"])
        return 1203, True

    with (
        patch(
            "scraper.telegram_channel_parser.enrich_movie_smart",
            new=AsyncMock(return_value={"tmdb_id": 40075, "title": "Gravity Falls (Graviti Folz)", "release_year": 2012, "tmdb_content_type": "series"}),
        ),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=_fake_pub),
        patch("scraper.telegram_channel_parser._get_existing_season_episodes", new=AsyncMock(return_value={1, 2})),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res_mix = await scan_donor_channel_with_client(client_mix, donor_mix, db=None, dup_checker=fake_dup, limit=10, max_forward=2)
        assert res_mix["forwarded"] == 1
        assert pub_eps == [3]

    # Case 2: Brand new channel (newest=0) whose top post is ep 17 -> must peek to ep 1 and preserve tail cursor
    donor_new = SimpleNamespace(
        id=10,
        title="New Ordered Chan",
        channel_ref="ordered_new",
        media_type_hint="series",
        min_year=None,
        newest_message_id=0,
        oldest_message_id=0,
        total_forwarded=0,
        forwards_allowed=True,
    )
    m_17 = SimpleNamespace(
        id=500,
        text="📺 Boys Over Flowers 1-mavsum 17-qism",
        file=SimpleNamespace(name="bof17.mp4", mime_type="video/mp4", size=200_000_000, duration=3600),
        media=object(),
        video=object(),
    )
    m_1 = SimpleNamespace(
        id=484,
        text="📺 Boys Over Flowers 1-mavsum 1-qism",
        file=SimpleNamespace(name="bof1.mp4", mime_type="video/mp4", size=200_000_000, duration=3600),
        media=object(),
        video=object(),
    )

    async def _fake_iter_new(_ent, **kw):
        if kw.get("max_id") == 500:
            yield m_1
        elif "max_id" not in kw and "min_id" not in kw:
            yield m_17

    client_new = MagicMock()
    client_new.get_entity = AsyncMock(return_value=entity)
    client_new.iter_messages = _fake_iter_new
    pub_new = []

    async def _fake_pub_new(_c, m, parsed, meta, _src, **_kw):
        pub_new.append(parsed["episode_number"])
        return 1210, True

    with (
        patch(
            "scraper.telegram_channel_parser.enrich_movie_smart",
            new=AsyncMock(return_value={"tmdb_id": 17438, "title": "Boys Over Flowers", "release_year": 2009, "tmdb_content_type": "series"}),
        ),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=_fake_pub_new),
        patch("scraper.telegram_channel_parser._get_existing_season_episodes", new=AsyncMock(return_value=set())),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res_new = await scan_donor_channel_with_client(client_new, donor_new, db=None, dup_checker=fake_dup, limit=10, max_forward=2)
        assert res_new["forwarded"] == 1
        assert pub_new == [1]
        assert donor_new.newest_message_id == 500
        assert donor_new.oldest_message_id == 501


@pytest.mark.asyncio
async def test_supergroup_forum_isolates_topics_and_inherits_topic_title():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=11,
        title="Super Forum Group",
        channel_ref="super_forum",
        media_type_hint="auto",
        min_year=None,
        newest_message_id=0,
        oldest_message_id=0,
        total_forwarded=0,
        forwards_allowed=True,
    )
    entity = SimpleNamespace(id=778899, title="Super Forum Group", noforwards=False, forum=True)
    m_t100 = SimpleNamespace(
        id=101,
        text="1-qism",
        reply_to=SimpleNamespace(reply_to_top_id=100, reply_to_msg_id=100),
        file=SimpleNamespace(name="ep1.mp4", mime_type="video/mp4", size=200_000_000, duration=3000),
        media=object(),
        video=object(),
    )
    m_t200 = SimpleNamespace(
        id=102,
        text="1-qism",
        reply_to=SimpleNamespace(reply_to_top_id=200, reply_to_msg_id=200),
        file=SimpleNamespace(name="ep1.mp4", mime_type="video/mp4", size=200_000_000, duration=3000),
        media=object(),
        video=object(),
    )

    async def _fake_iter(_ent, **kw):
        for m in (m_t200, m_t100):
            yield m

    client = MagicMock()
    client.get_entity = AsyncMock(return_value=entity)
    client.iter_messages = _fake_iter
    fake_dup = MagicMock()
    fake_dup.check = AsyncMock(return_value=SimpleNamespace(is_duplicate=False, match_type=None, matched_id=None))
    seen_titles = []

    async def _fake_enrich(title, *_a, **_kw):
        seen_titles.append(title)
        return {"tmdb_id": 1000 + len(seen_titles), "title": title, "release_year": 2020, "tmdb_content_type": "series"}

    with (
        patch("scraper.telegram_channel_parser._fetch_forum_topic_titles", new=AsyncMock(return_value={100: "📺 Ko'rkam yigitlar", 200: "📺 Qashqirlar makoni"})),
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock(side_effect=_fake_enrich)),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=AsyncMock(return_value=(2000, True))),
        patch("scraper.telegram_channel_parser._get_existing_season_episodes", new=AsyncMock(return_value=set())),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(client, donor, db=None, dup_checker=fake_dup, limit=10, dry_run=False)
        assert res["forwarded"] == 2
        assert seen_titles == ["Ko'rkam yigitlar", "Qashqirlar makoni"]


def test_normalize_series_episode_number_maps_cumulative_and_rejects_impossible():
    from scraper.telegram_channel_parser import normalize_series_episode_number

    tvd_seasons = {1: 22, 2: 22, 3: 22, 4: 22, 5: 22, 6: 22, 7: 22, 8: 16}
    assert normalize_series_episode_number(7, 134, tvd_seasons) == (7, 2, None)
    assert normalize_series_episode_number(7, 135, tvd_seasons) == (7, 3, None)
    # Without explicit season label (`season_explicit=False`), cumulative 135 maps across seasons -> S7E3!
    assert normalize_series_episode_number(1, 135, tvd_seasons, season_explicit=False) == (7, 3, None)
    assert normalize_series_episode_number(7, 22, tvd_seasons) == (7, 22, None)
    assert normalize_series_episode_number(7, 999, tvd_seasons) == (7, 999, "episode_count_exceeds_tmdb")
    assert normalize_series_episode_number(1, 229, {1: 1122}) == (1, 229, None)


@pytest.mark.asyncio
async def test_extract_video_duration_sec_handles_mkv_document_without_telegram_duration():
    from scraper.telegram_channel_parser import _extract_video_duration_sec

    doc_msg = SimpleNamespace(
        file=SimpleNamespace(duration=0, size=150_000_000, name="Gravity.Falls.S01E16.mkv"),
        video=None,
        document=SimpleNamespace(attributes=[]),
    )
    with patch("scraper.telegram_channel_parser._probe_duration_with_ffprobe", new=AsyncMock(return_value=1325)):
        dur = await _extract_video_duration_sec(None, doc_msg, None, parsed={"file_size_bytes": 150_000_000}, meta={"runtime": 22}, kind="episode")
        assert dur == 1325

    with patch("scraper.telegram_channel_parser._probe_duration_with_ffprobe", new=AsyncMock(return_value=None)):
        dur2 = await _extract_video_duration_sec(None, doc_msg, None, parsed={"file_size_bytes": 150_000_000}, meta={"runtime": 22}, kind="episode")
        assert dur2 == 22 * 60


@pytest.mark.asyncio
async def test_verify_vision_match_passes_original_title_year_and_aliases():
    from scraper.telegram_channel_parser import _verify_vision_match

    captured = {}

    async def _fake_gate(**kw):
        captured.update(kw)
        return True, None

    with (
        patch.dict("os.environ", {"APP_ENV": "production"}),
        patch("app.core.gemini_keys.resolve_gemini_keys", return_value=["fake-key"]),
        patch("scraper.autopilot_vision_gate.verify_autopilot_media_vision", new=AsyncMock(side_effect=_fake_gate)),
    ):
        await _verify_vision_match(
            None,
            SimpleNamespace(media=True),
            "Yigitlar",
            kind="episode",
            season_number=2,
            episode_number=4,
            original_title="The Boys",
            title_en="The Boys",
            release_year=2019,
        )

    assert "The Boys" in captured["title"]
    assert "2019" in captured["title"]
    assert "The Boys" in (captured.get("expected_aliases") or [])
    assert captured["chunk_size_mb"] >= 18


@pytest.mark.asyncio
async def test_scan_donor_ignores_pre_dup_when_series_year_differs():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=1,
        channel_ref="kinobazabor_seriallar",
        telegram_chat_id=-1001,
        title="KINO BAZA SERIALLAR",
        media_type_hint="series",
        min_year=None,
        newest_message_id=4600,
        oldest_message_id=4077,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
    )
    msg = SimpleNamespace(
        id=4601,
        text="Yigitlar (2005) 2-mavsum 4-qism",
        message="Yigitlar (2005) 2-mavsum 4-qism",
        video=True,
        media=True,
        file=SimpleNamespace(name="ep4.mp4", size=200_000_000, duration=2500, mime_type="video/mp4"),
    )

    class _FakeClient:
        async def get_entity(self, *_a, **_kw):
            return SimpleNamespace(id=1001, title="KINO BAZA SERIALLAR", noforwards=False, forum=False)

        async def iter_messages(self, *_a, **_kw):
            yield msg

    class _FakeDup:
        async def refresh_cache(self):
            return None

        async def check(self, title="", year=None, original_title=None, media_type="tv", tmdb_id=None):
            if media_type == "tv" and not tmdb_id:
                return SimpleNamespace(is_duplicate=True, matched_id=1000, match_type="exact_slug", matched_title="Yigitlar", matched_year=2019)
            return SimpleNamespace(is_duplicate=False, matched_id=None, match_type=None)

    enrich_mock = AsyncMock(return_value={"tmdb_id": 1622, "title": "G'ayritabiiy", "original_title": "Supernatural", "release_year": 2005, "tmdb_content_type": "series"})
    pub_mock = AsyncMock(return_value=(1235, True))

    with (
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=enrich_mock),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=_FakeDup(), limit=10, dry_run=False)
        assert enrich_mock.await_count == 1
        assert res["forwarded"] == 1
        assert pub_mock.await_args.args[3]["tmdb_id"] == 1622


@pytest.mark.asyncio
async def test_restore_series_from_topic_restores_missing_in_order_and_skips_donor_stamped():
    from scraper.telegram_channel_parser import restore_series_from_topic_with_client

    msgs = [
        SimpleNamespace(id=10, text="Yigitlar 2-mavsum 1-qism", message="Yigitlar 2-mavsum 1-qism", video=True, media=True, file=SimpleNamespace(name="2_1.mp4", size=200_000_000, duration=2500, mime_type="video/mp4")),
        SimpleNamespace(id=12, text="Yigitlar 3-mavsum 1-qism", message="Yigitlar 3-mavsum 1-qism", video=True, media=True, file=SimpleNamespace(name="3_1.mp4", size=200_000_000, duration=2500, mime_type="video/mp4")),
        SimpleNamespace(id=11, text="Yigitlar 2-mavsum 3-qism", message="Yigitlar 2-mavsum 3-qism", video=True, media=True, file=SimpleNamespace(name="2_3.mp4", size=200_000_000, duration=2500, mime_type="video/mp4")),
        SimpleNamespace(id=13, text="📺 Yigitlar (2-mavsum, 4-qism)\n✅ Bazaga avtomatik indekslandi", message="📺 Yigitlar (2-mavsum, 4-qism)\n✅ Bazaga avtomatik indekslandi", video=True, media=True, file=SimpleNamespace(name="fake.mp4", size=200_000_000, duration=2500, mime_type="video/mp4")),
        SimpleNamespace(id=14, text="Yigitlar 2-mavsum 4-qism", message="Yigitlar 2-mavsum 4-qism", video=True, media=True, file=SimpleNamespace(name="2_4.mp4", size=200_000_000, duration=2500, mime_type="video/mp4")),
    ]

    class _FakeClient:
        async def get_input_entity(self, chat_id):
            return chat_id

        async def iter_messages(self, *_a, **_kw):
            for m in msgs:
                yield m

    restored_order = []

    async def _fake_save(_client, _db, series_row, _msg, parsed, **_kw):
        restored_order.append((parsed["season_number"], parsed["episode_number"]))
        return True

    fake_series = SimpleNamespace(id=1000, title="Yigitlar", original_title="The Boys", title_en="The Boys", release_year=2019, source_id=1049)
    fake_source = SimpleNamespace(id=1049, chat_id=-1003847632555, topic_id=3041)

    with (
        patch("scraper.telegram_channel_parser._load_series_restore_context", new=AsyncMock(return_value=(fake_series, fake_source, {(2, 1)}))),
        patch("scraper.telegram_channel_parser._restore_one_topic_episode", new=AsyncMock(side_effect=_fake_save)),
    ):
        res1 = await restore_series_from_topic_with_client(_FakeClient(), None, series_id=1000, max_forward=2)
        assert restored_order == [(2, 3), (2, 4)]
        assert res1["restored"] == 2
        assert res1["remaining"] == 1



@pytest.mark.asyncio
async def test_scan_donor_normalizes_cumulative_episode_and_blocks_exceeding_season_bound():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=1,
        channel_ref="kinobazabor_seriallar",
        telegram_chat_id=-1001,
        title="KINO BAZA SERIALLAR",
        media_type_hint="series",
        min_year=None,
        newest_message_id=4100,
        oldest_message_id=4090,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
    )
    msg_ok = SimpleNamespace(
        id=4101,
        text="Vampirlar kundaligi 7-mavsum 134-qism",
        message="Vampirlar kundaligi 7-mavsum 134-qism",
        video=True,
        media=True,
        file=SimpleNamespace(name="vampir_134.mp4", size=900_000_000, duration=2600, mime_type="video/mp4"),
    )
    msg_bad = SimpleNamespace(
        id=4102,
        text="Vampirlar kundaligi 7-mavsum 999-qism",
        message="Vampirlar kundaligi 7-mavsum 999-qism",
        video=True,
        media=True,
        file=SimpleNamespace(name="vampir_999.mp4", size=900_000_000, duration=2600, mime_type="video/mp4"),
    )

    class _FakeClient:
        async def get_entity(self, *_a, **_kw):
            return SimpleNamespace(id=1001, title="KINO BAZA SERIALLAR", noforwards=False, forum=False)

        async def iter_messages(self, *_a, **_kw):
            for m in (msg_ok, msg_bad):
                yield m

    class _FakeDup:
        async def refresh_cache(self):
            return None

        async def check(self, title="", year=None, original_title=None, media_type="tv", tmdb_id=None):
            if media_type == "tv":
                return SimpleNamespace(is_duplicate=True, matched_id=1004, match_type="tmdb_id", matched_title="Vampir kundaligi", matched_year=2009)
            return SimpleNamespace(is_duplicate=False, matched_id=None, match_type=None)

    captured_eps = []

    async def _fake_pub(_client, _msg, parsed, _meta, _src, **_kw):
        captured_eps.append((parsed["season_number"], parsed["episode_number"]))
        return 1004, True

    season_counts = {1: 22, 2: 22, 3: 22, 4: 22, 5: 22, 6: 22, 7: 22, 8: 16}
    with (
        patch("scraper.telegram_channel_parser._resolve_existing_series_tmdb_and_seasons", new=AsyncMock(return_value=(18165, season_counts))),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=AsyncMock(side_effect=_fake_pub)),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=_FakeDup(), limit=10, dry_run=False)
        assert captured_eps == [(7, 2)]
        assert res["forwarded"] == 1
        assert res["skipped"] == 1
        assert any(it.get("status") == "episode_count_exceeds_tmdb" for it in res["items"])


@pytest.mark.asyncio
async def test_send_topic_indexed_via_bot_retries_thread_without_reply_to_on_400():
    from scraper.telegram_channel_parser import _send_topic_indexed_via_bot

    calls = []

    class _Resp:
        def __init__(self, status_code, data):
            self.status_code = status_code
            self._data = data
            self.text = str(data)

        def json(self):
            return self._data

    class _FakeHttp:
        def __init__(self, **_kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

        async def post(self, _url, json=None, **_kw):
            calls.append(dict(json or {}))
            if len(calls) == 1:
                return _Resp(400, {"ok": False, "description": "Bad Request: message to be replied not found"})
            return _Resp(200, {"ok": True, "result": {"message_id": 999}})

    with (
        patch("app.core.config.settings.BOT_TOKEN", "123:test"),
        patch("httpx.AsyncClient", _FakeHttp),
    ):
        ok = await _send_topic_indexed_via_bot(-1003847632555, 3493, 888, "<b>ok</b>")
        assert ok is True
        assert len(calls) == 2
        assert "reply_to_message_id" in calls[0]
        assert "reply_to_message_id" not in calls[1]
        assert calls[1]["message_thread_id"] == 3493


@pytest.mark.asyncio
async def test_vision_gate_rejects_low_confidence_concrete_mismatch():
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision

    verifier = SimpleNamespace(
        extract_frames_from_message=AsyncMock(return_value=["frame1"]),
        verify_content=AsyncMock(
            return_value={
                "is_match": False,
                "confidence": "LOW",
                "detected_title": "Supernatural",
                "detected_season": 2,
                "detected_episode": 6,
                "reason": "Two brothers driving a black Impala",
            }
        ),
    )
    ok, err = await verify_autopilot_media_vision(
        client=SimpleNamespace(),
        verifier=verifier,
        storage_msg=SimpleNamespace(media=True),
        title="Yigitlar (The Boys, 2019)",
        kind="series",
        season_number=2,
        episode_number=6,
    )
    assert ok is False
    assert "Supernatural" in (err or "")


@pytest.mark.asyncio
async def test_vision_gate_strict_identity_rejects_inconclusive_low_confidence():
    from scraper.autopilot_vision_gate import verify_autopilot_media_vision

    verifier = SimpleNamespace(
        extract_frames_from_message=AsyncMock(return_value=["frame1"]),
        verify_content=AsyncMock(
            return_value={
                "is_match": True,
                "confidence": "LOW",
                "detected_title": "",
                "detected_season": None,
                "detected_episode": None,
                "reason": "Dark corridor scene with nothing to disprove expected series",
            }
        ),
    )
    ok_loose, _ = await verify_autopilot_media_vision(
        client=SimpleNamespace(),
        verifier=verifier,
        storage_msg=SimpleNamespace(media=True),
        title="Gravity Falls (2012)",
        kind="series",
        season_number=2,
        episode_number=1,
    )
    assert ok_loose is True

    ok_strict, err_strict = await verify_autopilot_media_vision(
        client=SimpleNamespace(),
        verifier=verifier,
        storage_msg=SimpleNamespace(media=True),
        title="Yigitlar (The Boys, 2019)",
        kind="series",
        season_number=2,
        episode_number=6,
        strict_identity=True,
    )
    assert ok_strict is False
    assert err_strict is not None

    med_unconfirmed = SimpleNamespace(
        extract_frames_from_message=AsyncMock(return_value=["frame1"]),
        verify_content=AsyncMock(
            return_value={
                "is_match": True,
                "confidence": "MEDIUM",
                "detected_title": "",
                "detected_season": None,
                "detected_episode": None,
                "reason": "Generic night scene",
            }
        ),
    )
    ok_med, err_med = await verify_autopilot_media_vision(
        client=SimpleNamespace(),
        verifier=med_unconfirmed,
        storage_msg=SimpleNamespace(media=True),
        title="Yigitlar (The Boys, 2019)",
        kind="series",
        season_number=2,
        episode_number=3,
        expected_aliases=["Yigitlar", "The Boys"],
        strict_identity=True,
    )
    assert ok_med is False
    assert err_med is not None


@pytest.mark.asyncio
async def test_scan_donor_yearless_short_pre_dup_enables_strict_vision():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=1,
        channel_ref="kinobazabor_seriallar",
        telegram_chat_id=-1001,
        title="KINO BAZA SERIALLAR",
        media_type_hint="series",
        min_year=None,
        newest_message_id=4610,
        oldest_message_id=4077,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
    )
    msg = SimpleNamespace(
        id=4611,
        text="Yigitlar 2-mavsum 6-qism",
        message="Yigitlar 2-mavsum 6-qism",
        video=True,
        media=True,
        file=SimpleNamespace(name="ep6.mp4", size=200_000_000, duration=2500, mime_type="video/mp4"),
    )

    class _FakeClient:
        async def get_entity(self, *_a, **_kw):
            return SimpleNamespace(id=1001, title="KINO BAZA SERIALLAR", noforwards=False, forum=False)

        async def iter_messages(self, *_a, **_kw):
            yield msg

    class _FakeDup:
        async def refresh_cache(self):
            return None

        async def check(self, title="", year=None, original_title=None, media_type="tv", tmdb_id=None):
            if media_type == "tv" and not tmdb_id:
                return SimpleNamespace(is_duplicate=True, matched_id=1000, match_type="exact_slug", matched_title="Yigitlar", matched_year=2019)
            return SimpleNamespace(is_duplicate=False, matched_id=None, match_type=None)

    pub_mock = AsyncMock(return_value=(1000, True))
    with (
        patch("scraper.telegram_channel_parser._resolve_existing_series_tmdb_and_seasons", new=AsyncMock(return_value=(76479, {1: 8, 2: 8}))),
        patch("scraper.telegram_channel_parser._publish_forwarded_series_episode", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=_FakeDup(), limit=10, dry_run=False)
        assert res["forwarded"] == 1
        assert pub_mock.await_args.args[3].get("require_strict_vision") is True


@pytest.mark.asyncio
async def test_restore_series_from_topic_records_last_error_rolls_back_and_caps_errors():
    from scraper.telegram_channel_parser import restore_series_from_topic_with_client

    msgs = [
        SimpleNamespace(id=10 + i, text=f"Yigitlar 2-mavsum {i}-qism", message=f"Yigitlar 2-mavsum {i}-qism", video=True, media=True, file=SimpleNamespace(name=f"{i}.mp4", size=200_000_000, duration=3600, mime_type="video/mp4"))
        for i in range(3, 8)
    ]

    class _FakeClient:
        async def get_input_entity(self, chat_id):
            return chat_id

        async def iter_messages(self, *_a, **_kw):
            for m in msgs:
                yield m

    class _FakeDB:
        def __init__(self):
            self.rollbacks = 0

        async def rollback(self):
            self.rollbacks += 1

    fake_db = _FakeDB()
    fake_series = SimpleNamespace(id=1000, title="Yigitlar", original_title="The Boys", title_en="The Boys", release_year=2019, source_id=1049)
    fake_source = SimpleNamespace(id=1049, chat_id=-1003847632555, topic_id=3041)

    with (
        patch("scraper.telegram_channel_parser._load_series_restore_context", new=AsyncMock(return_value=(fake_series, fake_source, set()))),
        patch("scraper.telegram_channel_parser._resolve_existing_series_tmdb_and_seasons", new=AsyncMock(return_value=(76479, {2: 8}))),
        patch("scraper.telegram_channel_parser._restore_one_topic_episode", new=AsyncMock(side_effect=ValueError("vision_mismatch:Supernatural"))),
    ):
        res = await restore_series_from_topic_with_client(_FakeClient(), fake_db, series_id=1000, max_forward=2)
        assert res["errors"] == 2
        assert fake_db.rollbacks == 2
        assert "vision_mismatch:Supernatural" in (res.get("last_error") or "")


@pytest.mark.asyncio
async def test_restore_series_from_topic_survives_rollback_expiration_without_missing_greenlet():
    from scraper.telegram_channel_parser import restore_series_from_topic_with_client

    msgs = [
        SimpleNamespace(id=10 + i, text=f"Yigitlar 2-mavsum {i}-qism", message=f"Yigitlar 2-mavsum {i}-qism", video=True, media=True, file=SimpleNamespace(name=f"{i}.mp4", size=200_000_000, duration=3600, mime_type="video/mp4"))
        for i in range(3, 5)
    ]

    class _FakeClient:
        async def get_input_entity(self, chat_id):
            return chat_id

        async def iter_messages(self, *_a, **_kw):
            for m in msgs:
                yield m

    class _FakeDB:
        def __init__(self):
            self.expired = False

        async def rollback(self):
            self.expired = True

    fake_db = _FakeDB()

    class _ExpiringORM:
        def __init__(self):
            self._title = "Yigitlar"
            self.id = 1000
            self.original_title = "The Boys"
            self.title_en = "The Boys"
            self.release_year = 2019
            self.source_id = 1049

        @property
        def title(self):
            if fake_db.expired:
                raise RuntimeError("greenlet_spawn has not been called")
            return self._title

    fake_series = _ExpiringORM()
    fake_source = SimpleNamespace(id=1049, chat_id=-1003847632555, topic_id=3041)

    with (
        patch("scraper.telegram_channel_parser._load_series_restore_context", new=AsyncMock(return_value=(fake_series, fake_source, set()))),
        patch("scraper.telegram_channel_parser._resolve_existing_series_tmdb_and_seasons", new=AsyncMock(return_value=(76479, {2: 8}))),
        patch("scraper.telegram_channel_parser._restore_one_topic_episode", new=AsyncMock(side_effect=ValueError("duration_missing"))),
    ):
        res = await restore_series_from_topic_with_client(_FakeClient(), fake_db, series_id=1000, max_forward=2, progress_cb=AsyncMock())
        assert res["errors"] == 2
        assert "duration_missing" in (res.get("last_error") or "")


def test_score_tmdb_candidate_prefers_popular_canonical_over_obscure_high_avg_homonym():
    from scraper.smart_enricher import score_tmdb_candidate

    hancock_obscure_2025 = {
        "id": 1558343,
        "title": "Hancock",
        "original_title": "Hancock",
        "release_year": 2025,
        "poster_url": "https://image.tmdb.org/t/p/w500/a.jpg",
        "content_type": "movie",
        "vote_average": 9.5,
        "vote_count": 1,
        "popularity": 0.6,
        "genre_ids": [18],
    }
    hancock_2008 = {
        "id": 8960,
        "title": "Хэнкок",
        "original_title": "Hancock",
        "release_year": 2008,
        "poster_url": "https://image.tmdb.org/t/p/w500/b.jpg",
        "content_type": "movie",
        "vote_average": 6.4,
        "vote_count": 9500,
        "popularity": 45.0,
        "genre_ids": [28, 35],
    }
    s_obscure = score_tmdb_candidate(hancock_obscure_2025, query="Hancock", target_year=None, media_type="movie")
    s_real = score_tmdb_candidate(hancock_2008, query="Hancock", target_year=None, media_type="movie")
    assert s_real > s_obscure

    divergente_2023 = {
        "id": 1190479,
        "title": "Divergent",
        "original_title": "Divergente",
        "release_year": 2023,
        "poster_url": "https://image.tmdb.org/t/p/w500/c.jpg",
        "content_type": "movie",
        "vote_average": 9.0,
        "vote_count": 2,
        "popularity": 0.5,
        "genre_ids": [18],
    }
    divergent_2014 = {
        "id": 157350,
        "title": "Дивергент",
        "original_title": "Divergent",
        "release_year": 2014,
        "poster_url": "https://image.tmdb.org/t/p/w500/d.jpg",
        "content_type": "movie",
        "vote_average": 7.0,
        "vote_count": 12500,
        "popularity": 55.0,
        "genre_ids": [28, 12, 878],
    }
    assert score_tmdb_candidate(divergent_2014, query="Divergent", target_year=None, media_type="movie") > score_tmdb_candidate(divergente_2023, query="Divergent", target_year=None, media_type="movie")


@pytest.mark.asyncio
async def test_scan_donor_blocks_240p_and_cross_source_duplicate_file_size():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=4,
        channel_ref="kinolartime",
        telegram_chat_id=-1004,
        title="Kinolar Time",
        media_type_hint="movie",
        min_year=None,
        newest_message_id=100,
        oldest_message_id=50,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
    )
    msg_240p = SimpleNamespace(
        id=101,
        text="Vijdon amri bilan 2016 240p",
        message="Vijdon amri bilan 2016 240p",
        video=True,
        media=True,
        file=SimpleNamespace(name="vijdon_240p.mp4", size=650_000_000, duration=8300, mime_type="video/mp4"),
    )
    msg_dup_size = SimpleNamespace(
        id=102,
        text="Divergent 720p",
        message="Divergent 720p",
        video=True,
        media=True,
        file=SimpleNamespace(name="divergent.mp4", size=488_860_306, duration=8040, mime_type="video/mp4"),
    )

    class _FakeClient:
        async def get_entity(self, *_a, **_kw):
            return SimpleNamespace(id=1004, title="Kinolar Time", noforwards=False, forum=False)

        async def iter_messages(self, *_a, **_kw):
            yield msg_240p
            yield msg_dup_size

    class _FakeDup:
        async def refresh_cache(self):
            return None

        async def check(self, **_kw):
            return SimpleNamespace(is_duplicate=False, matched_id=None, match_type=None)

    enrich_mock = AsyncMock(return_value={"tmdb_id": 1190479, "title": "Divergent", "release_year": 2023, "runtime": 139, "tmdb_content_type": "movie", "tmdb_vote_count": 1})
    with (
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=enrich_mock),
        patch("scraper.telegram_channel_parser._find_duplicate_movie_by_size_and_duration", new=AsyncMock(return_value=1180)),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=_FakeDup(), limit=10, dry_run=True)
        assert res["forwarded"] == 0
        assert res["skipped"] == 2
        statuses = [it["status"] for it in res["items"]]
        assert "low_quality_240p" in statuses
        assert "already_exists" in statuses
        assert enrich_mock.await_count == 1


@pytest.mark.asyncio
async def test_scan_donor_yearless_low_vote_sets_strict_vision_and_resolves_cartoon_page_id():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=5,
        channel_ref="kinozone_multfilm",
        telegram_chat_id=-1005,
        title="KinoZone | Multfilm",
        media_type_hint="cartoon",
        min_year=None,
        newest_message_id=200,
        oldest_message_id=150,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
    )
    msg = SimpleNamespace(
        id=201,
        text="Super oila 720p",
        message="Super oila 720p",
        video=True,
        media=True,
        file=SimpleNamespace(name="incredibles.mp4", size=900_000_000, duration=6900, mime_type="video/mp4"),
    )

    class _FakeClient:
        async def get_entity(self, *_a, **_kw):
            return SimpleNamespace(id=1005, title="KinoZone | Multfilm", noforwards=False, forum=False)

        async def iter_messages(self, *_a, **_kw):
            yield msg

    class _FakeDup:
        async def refresh_cache(self):
            return None

        async def check(self, **_kw):
            return SimpleNamespace(is_duplicate=False, matched_id=None, match_type=None)

    pub_mock = AsyncMock(return_value=1200)
    enrich_res = {
        "tmdb_id": 9806,
        "title": "Super oila",
        "original_title": "The Incredibles",
        "release_year": 2004,
        "runtime": 115,
        "tmdb_content_type": "movie",
        "category_ids": [22, 18],
        "tmdb_genre_ids": [16, 10751],
        "genres": "Animatsiya, Oilaviy",
        "tmdb_vote_count": 3,
    }
    with (
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock(return_value=enrich_res)),
        patch("scraper.telegram_channel_parser._find_duplicate_movie_by_size_and_duration", new=AsyncMock(return_value=None)),
        patch("scraper.telegram_channel_parser._publish_forwarded_movie", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=_FakeDup(), limit=10, dry_run=False)
        assert res["forwarded"] == 1
        passed_meta = pub_mock.await_args.args[3]
        assert passed_meta.get("require_strict_vision") is True
        assert 8 in (passed_meta.get("page_ids") or [])


@pytest.mark.asyncio
async def test_scan_blocks_movie_when_tmdb_content_type_is_series():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=9,
        channel_ref="kdrama_doramalar",
        title="KDrama",
        media_type_hint="dorama",
        min_year=0,
        newest_message_id=0,
        oldest_message_id=0,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
    )
    msg = SimpleNamespace(
        id=301,
        text="To'rt qo'l, ikki sonata (2026) 720p",
        message="To'rt qo'l, ikki sonata (2026) 720p",
        video=True,
        media=True,
        file=SimpleNamespace(name="four_hands.mp4", size=480_414_056, duration=3600, mime_type="video/mp4"),
    )

    class _FakeClient:
        async def get_entity(self, *_a, **_kw):
            return SimpleNamespace(id=1009, title="KDrama", noforwards=False, forum=False)

        async def iter_messages(self, *_a, **_kw):
            yield msg

    class _FakeDup:
        async def refresh_cache(self):
            return None

        async def check(self, **_kw):
            return SimpleNamespace(is_duplicate=False, matched_id=None, match_type=None)

    pub_mock = AsyncMock(return_value=1194)
    enrich_res = {
        "tmdb_id": 305644,
        "title": "To'rt qo'l, ikki sonata",
        "release_year": 2026,
        "runtime": 60,
        "tmdb_content_type": "series",
    }
    with (
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock(return_value=enrich_res)),
        patch("scraper.telegram_channel_parser._find_duplicate_movie_by_size_and_duration", new=AsyncMock(return_value=None)),
        patch("scraper.telegram_channel_parser._publish_forwarded_movie", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=_FakeDup(), limit=10, dry_run=True)

    pub_mock.assert_not_awaited()
    assert res["forwarded"] == 0
    assert any(it.get("status") == "tmdb_type_mismatch" for it in res["items"])


@pytest.mark.asyncio
async def test_scan_blocks_movie_when_series_tmdb_id_already_in_db():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=10,
        channel_ref="kdrama_doramalar",
        title="KDrama",
        media_type_hint="movie",
        min_year=0,
        newest_message_id=0,
        oldest_message_id=0,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
    )
    msg = SimpleNamespace(
        id=302,
        text="To'rt qo'l, ikki sonata (2026) 720p",
        message="To'rt qo'l, ikki sonata (2026) 720p",
        video=True,
        media=True,
        file=SimpleNamespace(name="four_hands.mp4", size=480_414_056, duration=3600, mime_type="video/mp4"),
    )

    class _FakeClient:
        async def get_entity(self, *_a, **_kw):
            return SimpleNamespace(id=1010, title="KDrama", noforwards=False, forum=False)

        async def iter_messages(self, *_a, **_kw):
            yield msg

    class _FakeDup:
        async def refresh_cache(self):
            return None

        async def check(self, **_kw):
            return SimpleNamespace(is_duplicate=False, matched_id=None, match_type=None)

    fake_db = MagicMock()
    exec_res = MagicMock()
    exec_res.scalar_one_or_none.return_value = 1258
    fake_db.execute = AsyncMock(return_value=exec_res)
    fake_db.commit = AsyncMock()

    pub_mock = AsyncMock(return_value=1194)
    enrich_res = {
        "tmdb_id": 305644,
        "title": "To'rt qo'l, ikki sonata",
        "release_year": 2026,
        "runtime": 60,
        "tmdb_content_type": "movie",
    }
    with (
        patch("scraper.telegram_channel_parser.enrich_movie_smart", new=AsyncMock(return_value=enrich_res)),
        patch("scraper.telegram_channel_parser._find_duplicate_movie_by_size_and_duration", new=AsyncMock(return_value=None)),
        patch("scraper.telegram_channel_parser._publish_forwarded_movie", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=fake_db, dup_checker=_FakeDup(), limit=10, dry_run=True)

    pub_mock.assert_not_awaited()
    assert res["forwarded"] == 0
    assert any(it.get("status") == "tmdb_type_mismatch" for it in res["items"])


@pytest.mark.asyncio
async def test_donor_runtime_10_to_30_percent_uses_vision_fallback_strict_identity():
    from scraper.telegram_channel_parser import scan_donor_channel_with_client

    donor = SimpleNamespace(
        id=11,
        channel_ref="kinolartime",
        title="Kinolar Time",
        media_type_hint="movie",
        min_year=0,
        newest_message_id=0,
        oldest_message_id=0,
        total_forwarded=0,
        last_status="ready",
        last_error=None,
    )
    # 90 min dub of a 110 min film (18.2% diff -> 10%..30% Vision fallback)
    msg_cut = SimpleNamespace(
        id=401,
        text="Himoyachilar (2017) 720p",
        message="Himoyachilar (2017) 720p",
        video=True,
        media=True,
        file=SimpleNamespace(name="guardians.mp4", size=700_000_000, duration=5400, mime_type="video/mp4"),
    )
    # 105 min video vs 10 min wrong TMDb short film -> must still reject!
    msg_bad_tmdb = SimpleNamespace(
        id=402,
        text="Iflos pullar 720p",
        message="Iflos pullar 720p",
        video=True,
        media=True,
        file=SimpleNamespace(name="money.mp4", size=800_000_000, duration=6300, mime_type="video/mp4"),
    )

    class _FakeClient:
        async def get_entity(self, *_a, **_kw):
            return SimpleNamespace(id=1011, title="Kinolar Time", noforwards=False, forum=False)

        async def iter_messages(self, *_a, **_kw):
            for m in (msg_cut, msg_bad_tmdb):
                yield m

    class _FakeDup:
        async def refresh_cache(self):
            return None

        async def check(self, **_kw):
            return SimpleNamespace(is_duplicate=False, matched_id=None, match_type=None)

    async def _fake_enrich(title, *_a, **_kw):
        if "Himoyachilar" in title:
            return {"tmdb_id": 354556, "title": "Himoyachilar", "release_year": 2017, "runtime": 110, "tmdb_content_type": "movie"}
        return {"tmdb_id": 999111, "title": "Iflos pullar", "release_year": 2024, "runtime": 10, "tmdb_content_type": "movie"}

    pub_mock = AsyncMock(return_value=1205)
    with (
        patch("scraper.telegram_channel_parser.enrich_movie_smart", side_effect=_fake_enrich),
        patch("scraper.telegram_channel_parser._find_duplicate_movie_by_size_and_duration", new=AsyncMock(return_value=None)),
        patch("scraper.telegram_channel_parser._publish_forwarded_movie", new=pub_mock),
        patch("scraper.telegram_channel_parser.report_donor_live_activity", new=AsyncMock()),
    ):
        res = await scan_donor_channel_with_client(_FakeClient(), donor, db=None, dup_checker=_FakeDup(), limit=10, dry_run=False)

    assert res["forwarded"] == 1
    passed_meta = pub_mock.await_args.args[3]
    assert passed_meta.get("require_strict_vision") is True
    assert passed_meta.get("runtime_tolerance_percent") == 30
    assert any(it.get("status") == "runtime_mismatch" and it.get("msg_id") == 402 for it in res["items"])


@pytest.mark.asyncio
async def test_restore_movie_from_topic_with_client_restores_cut_dub_25_percent():
    from scraper.telegram_channel_parser import restore_movie_from_topic_with_client

    movie_row = SimpleNamespace(
        id=1173,
        title="Thor",
        original_title="Thor",
        release_year=2011,
        runtime=130,
        tmdb_id=10195,
        code="THOR11",
        short_code="5501",
        source_chat_id=-1003847632555,
        source_topic_id=15343,
        publish_status="pending",
    )
    vid_msg = SimpleNamespace(
        id=15344,
        text="Thor (2011)",
        message="Thor (2011)",
        video=True,
        media=SimpleNamespace(document=SimpleNamespace(mime_type="video/mp4", size=900_000_000, attributes=[SimpleNamespace(duration=6888)])),
        file=SimpleNamespace(name="thor.mp4", size=900_000_000, duration=6888, mime_type="video/mp4"),
    )
    sent_msg = SimpleNamespace(id=9988, media=vid_msg.media)

    class _FakeClient:
        async def get_input_entity(self, *_a, **_kw):
            return -1003847632555

        async def iter_messages(self, *_a, **_kw):
            yield vid_msg

        async def send_file(self, *_a, **_kw):
            return sent_msg

    fake_db = MagicMock()
    fake_db.get = AsyncMock(return_value=movie_row)
    res_no_tr = MagicMock()
    res_no_tr.scalar_one_or_none.return_value = None
    fake_db.execute = AsyncMock(return_value=res_no_tr)
    fake_db.commit = AsyncMock()
    fake_db.flush = AsyncMock()

    with (
        patch.dict("os.environ", {"STORAGE_CHANNEL_ID": "-1003762157591"}),
        patch("telethon.utils.pack_bot_file_id", return_value="fid_thor_1"),
        patch("app.infrastructure.db.repositories.movie_repo.MovieRepositoryImpl.add_translation", AsyncMock()),
        patch("app.core.admission_gate.promote_to_published", AsyncMock()) as prom_mock,
        patch("app.core.channel_announcer.maybe_enqueue_channel_announcement", AsyncMock()),
        patch("app.core.channel_digest.maybe_enqueue_channel_digest", AsyncMock()),
        patch("scraper.telegram_channel_parser._send_topic_indexed_via_bot", AsyncMock()),
        patch("app.core.cache.invalidate_media_cache", AsyncMock()),
        patch("scraper.telegram_channel_parser._notify_backend_cache_invalidate", AsyncMock()),
    ):
        res = await restore_movie_from_topic_with_client(_FakeClient(), fake_db, movie_id=1173)

    assert res["restored"] == 1
    prom_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_restore_one_topic_episode_vision_unavailable_fail_open_vs_mismatch():
    from scraper.telegram_channel_parser import _restore_one_topic_episode

    series_row = SimpleNamespace(
        id=1000, title="Yigitlar", original_title="The Boys", title_en="The Boys",
        release_year=2019, code="s_1000", short_code="s_1000",
    )
    msg = SimpleNamespace(
        id=3045,
        video=True,
        media=SimpleNamespace(document=SimpleNamespace(mime_type="video/mp4", size=200_000_000, attributes=[SimpleNamespace(duration=2520)])),
    )
    sent = SimpleNamespace(id=9470, media=msg.media)
    client = SimpleNamespace(
        get_input_entity=AsyncMock(return_value=-1003762157591),
        send_file=AsyncMock(return_value=sent),
    )
    parsed = {"season_number": 2, "episode_number": 6, "language": "O'zbekcha", "quality": "720p"}

    fake_db = MagicMock()
    res_season = MagicMock()
    res_season.scalar_one_or_none.return_value = SimpleNamespace(id=201)
    res_ep = MagicMock()
    res_ep.scalar_one_or_none.return_value = None
    fake_db.execute = AsyncMock(side_effect=[res_season, res_ep])
    fake_db.get = AsyncMock(return_value=series_row)
    fake_db.commit = AsyncMock()
    fake_db.flush = AsyncMock()

    with (
        patch.dict("os.environ", {"STORAGE_CHANNEL_ID": "-1003762157591"}),
        patch("telethon.utils.pack_bot_file_id", return_value="fid_boys_26"),
        patch("scraper.telegram_channel_parser._run_post_upload_gates", AsyncMock()),
        patch("scraper.telegram_channel_parser._verify_vision_match", AsyncMock(side_effect=ValueError("vision_unavailable: kadr yo'q"))),
        patch("app.application.series.series_service.SeriesService.create_episode", AsyncMock(return_value=SimpleNamespace(id=2060, short_code="5227"))),
        patch("app.infrastructure.db.repositories.series_repository.SeriesRepository.add_episode_translation", AsyncMock()),
        patch("app.core.admission_gate.promote_to_published", AsyncMock()) as prom_mock,
        patch("app.core.cache.invalidate_media_cache", AsyncMock()),
        patch("scraper.telegram_channel_parser._notify_backend_cache_invalidate", AsyncMock()),
        patch("scraper.telegram_channel_parser._send_topic_indexed_via_bot", AsyncMock()),
        patch("scraper.telegram_channel_parser._safe_delete_storage", AsyncMock()) as del_mock,
    ):
        ok = await _restore_one_topic_episode(client, fake_db, series_row, msg, parsed)
    assert ok is True
    prom_mock.assert_awaited_once()
    del_mock.assert_not_awaited()

    with (
        patch.dict("os.environ", {"STORAGE_CHANNEL_ID": "-1003762157591"}),
        patch("telethon.utils.pack_bot_file_id", return_value="fid_boys_bad"),
        patch("scraper.telegram_channel_parser._run_post_upload_gates", AsyncMock()),
        patch("scraper.telegram_channel_parser._verify_vision_match", AsyncMock(side_effect=ValueError("Vision Mismatch: boshqa serial"))),
        patch("scraper.telegram_channel_parser._safe_delete_storage", AsyncMock()) as del_bad_mock,
    ):
        with pytest.raises(ValueError, match="Vision Mismatch"):
            await _restore_one_topic_episode(client, fake_db, series_row, msg, parsed)
    del_bad_mock.assert_awaited_once()









