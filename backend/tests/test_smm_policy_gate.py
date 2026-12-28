"""Tests for Variant A SMM Compliance & Policy Gate (Slice 1)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.smm import SmmClipJobModel, SmmSettingsModel
from app.infrastructure.db.models.translation import MovieTranslationModel
from scraper.smm_policy_gate import (
    check_publish_gate,
    is_media_smm_eligible,
    sanitize_caption_for_platform,
)
from scraper.smm_publishers.base import PublishResult
from scraper.smm_publishers.dispatcher import MultiPlatformDispatcher
from scraper.smm_worker import auto_pick_catalog_movie, process_publish_job


def test_is_media_smm_eligible_blocks_18_plus_and_adult_keywords():
    ok, reason = is_media_smm_eligible(is_18_plus=True, genres="Drama", title="Oddiy film")
    assert ok is False
    assert reason and "18+" in reason

    ok2, reason2 = is_media_smm_eligible(is_18_plus=False, genres="Drama, Erotika", title="Test")
    assert ok2 is False
    assert reason2 is not None

    ok3, reason3 = is_media_smm_eligible(is_18_plus=False, genres="Triller, Ekshn", title="Qasoskorlar")
    assert ok3 is True
    assert reason3 is None


def test_sanitize_caption_for_platform_strips_html_urls_and_banned_terms():
    raw = (
        "🎬 <b>Sirli film</b>\n"
        "1xBet bonus va bepul yuklab olish: https://bit.ly/pirat-kino\n"
        "👉 https://t.me/MediaPlusOfficialBot?start=1042\n"
        "🔑 Kino kodi: <b>#1042</b>"
    )
    tg = sanitize_caption_for_platform("telegram", raw)
    assert "<b>Sirli film</b>" in tg
    assert "1xBet" not in tg
    assert "bit.ly" not in tg

    tt = sanitize_caption_for_platform("tiktok", raw)
    assert "<b>" not in tt
    assert "https://" not in tt
    assert "1xBet" not in tt
    assert "#1042" in tt

    ig = sanitize_caption_for_platform("instagram", raw)
    assert "https://" not in ig
    assert "bepul yuklab olish" not in ig.lower()


def test_check_publish_gate_enforces_youtube_60s_rule_and_file_limits(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"0" * 1024)

    ok_yt_short, _ = check_publish_gate("youtube", str(clip), "Kod #1042", duration_sec=28.0)
    assert ok_yt_short is True

    bad_yt_long, reason_yt = check_publish_gate("youtube", str(clip), "Kod #1042", duration_sec=65.0)
    assert bad_yt_long is False
    assert reason_yt and "60" in reason_yt

    ok_tt_long, _ = check_publish_gate("tiktok", str(clip), "Kod #1042", duration_sec=65.0)
    assert ok_tt_long is True

    bad_adult, reason_adult = check_publish_gate("telegram", str(clip), "Kod #1042", duration_sec=28.0, is_18_plus=True)
    assert bad_adult is False
    assert reason_adult is not None


@pytest.mark.asyncio
async def test_dispatcher_blocks_over_60s_youtube_short_but_publishes_tiktok(tmp_path):
    clip = tmp_path / "rubric.mp4"
    clip.write_bytes(b"mp4-bytes")

    yt_pub = MagicMock()
    yt_pub.publish = AsyncMock(return_value=PublishResult("youtube", True, post_id="yt1"))
    tt_pub = MagicMock()
    tt_pub.publish = AsyncMock(return_value=PublishResult("tiktok", True, post_id="tt1"))

    disp = MultiPlatformDispatcher(publishers={"youtube": yt_pub, "tiktok": tt_pub})
    results = await disp.publish_all(
        str(clip),
        caption="Kod: <b>#1042</b> https://t.me/MediaPlusOfficialBot?start=1042",
        movie_code="1042",
        platforms=["youtube", "tiktok"],
        duration_sec=68.0,
    )

    assert results["youtube"].success is False
    assert "60" in (results["youtube"].error or "")
    yt_pub.publish.assert_not_awaited()
    assert results["tiktok"].success is True
    assert "https://" not in tt_pub.publish.await_args.args[1]


@pytest.mark.asyncio
async def test_auto_pick_and_publish_gate_block_18_plus_movies(db_session, tmp_path):
    m18 = MovieModel(
        title="Adult Movie 18+",
        code="ADL18",
        short_code="9918",
        imdb_rating=8.9,
        release_year=2025,
        genres="Drama",
        publish_status="published",
        is_18_plus=True,
    )
    m_ok = MovieModel(
        title="Clean Movie",
        code="CLN1",
        short_code="9919",
        imdb_rating=7.5,
        release_year=2025,
        genres="Triller",
        publish_status="published",
        is_18_plus=False,
    )
    db_session.add_all([m18, m_ok])
    await db_session.flush()
    db_session.add_all([
        MovieTranslationModel(movie_id=m18.id, language="O'zbekcha", storage_channel_message_id=1001),
        MovieTranslationModel(movie_id=m_ok.id, language="O'zbekcha", storage_channel_message_id=1002),
    ])
    cfg = await db_session.merge(SmmSettingsModel(id=1, mode="FULL_AUTO", enabled_platforms=["telegram"]))
    await db_session.commit()

    from sqlalchemy import delete

    try:
        picked = await auto_pick_catalog_movie(db_session)
        assert picked is not None
        assert picked.movie_code == "9919"

        # Even if an 18+ job was manually created earlier, process_publish_job refuses to publish it
        clip = tmp_path / "adult.mp4"
        clip.write_bytes(b"mp4")
        job18 = SmmClipJobModel(
            media_type="movie",
            media_id=m18.id,
            movie_code="9918",
            title="Adult Movie 18+",
            clip_path=str(clip),
            duration_sec=28.0,
            status="scheduled",
            platforms_status={"telegram": {"enabled": True, "status": "pending"}},
        )
        db_session.add(job18)
        await db_session.commit()

        mock_disp = MagicMock()
        mock_disp.publish_all = AsyncMock()
        res = await process_publish_job(db_session, job18, cfg, dispatcher=mock_disp)
        assert res.status == "failed"
        assert res.progress_stage and "qoida" in res.progress_stage.lower()
        mock_disp.publish_all.assert_not_awaited()
    finally:
        await db_session.execute(delete(SmmClipJobModel).where(SmmClipJobModel.movie_code.in_(("9918", "9919"))))
        await db_session.execute(delete(MovieTranslationModel).where(MovieTranslationModel.movie_id.in_((m18.id, m_ok.id))))
        await db_session.execute(delete(MovieModel).where(MovieModel.id.in_((m18.id, m_ok.id))))
        await db_session.commit()


@pytest.mark.asyncio
async def test_select_best_scene_start_marks_scene_rejected_on_all_nsfw_windows(tmp_path):
    import subprocess
    from unittest.mock import patch
    from scraper.smm_clipper import resolve_ffmpeg_bin
    from scraper.smm_scene_scorer import select_best_scene_start

    ffmpeg = resolve_ffmpeg_bin()
    src = tmp_path / "nsfw_src.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:d=5",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    gore_res = {
        "is_clean": False,
        "has_ad_banner": False,
        "is_nsfw_or_gore": True,
        "is_credits": False,
        "excitement_score": 8,
        "cue_match": 7,
        "blur_boxes": [],
        "vision_used": True,
        "reason": "Explicit gore scene",
    }
    with patch("scraper.smm_scene_scorer.check_frames_for_ads_or_nsfw", new=AsyncMock(return_value=gore_res)):
        res = await select_best_scene_start(str(src), clip_duration=2.0, check_vision=True)

    assert res.get("is_nsfw_or_gore") is True
    assert res.get("scene_rejected") is True


@pytest.mark.asyncio
async def test_create_smart_smm_clip_retries_midpoint_and_blocks_if_still_rejected(tmp_path):
    from unittest.mock import patch
    from scraper.smm_pipeline import create_smart_smm_clip

    out_path = str(tmp_path / "blocked.mp4")

    async def fake_dl(client, msg, dest_path, target_ratio=0.35, chunk_mb=None):
        with open(dest_path, "wb") as f:
            f.write(b"raw")
        return dest_path, 1200.0

    rejected_meta = {
        "start_sec": 300.0,
        "score": 80.0,
        "mean_volume_db": -16.0,
        "has_ad_banner": False,
        "is_nsfw_or_gore": True,
        "scene_rejected": True,
        "blur_boxes": [],
        "reason": "NSFW scene",
    }

    with (
        patch("scraper.smm_pipeline.download_sparse_clip_source", side_effect=fake_dl) as mock_dl,
        patch("scraper.smm_pipeline.select_best_scene_start", new=AsyncMock(return_value=rejected_meta)),
        patch("scraper.smm_pipeline.render_vertical_clip") as mock_render,
    ):
        with pytest.raises(RuntimeError, match="SMM Policy Gate"):
            await create_smart_smm_clip(
                client=MagicMock(),
                storage_msg=MagicMock(),
                output_path=out_path,
                movie_code="1012",
                check_vision=True,
            )

    assert mock_dl.call_count == 2
    mock_render.assert_not_called()


@pytest.mark.asyncio
async def test_create_rubric_smm_clip_rejects_nsfw_backdrop_frame(tmp_path):
    from io import BytesIO
    from unittest.mock import patch
    from PIL import Image
    from scraper.smm_rubric_engine import create_rubric_smm_clip

    src = tmp_path / "movie.mp4"
    src.write_bytes(b"fake")
    out = tmp_path / "rubric_blocked.mp4"
    buf = BytesIO()
    Image.new("RGB", (320, 180), (40, 20, 20)).save(buf, format="JPEG")

    with patch(
        "scraper.smm_scene_scorer.check_frames_for_ads_or_nsfw",
        new=AsyncMock(return_value={"is_clean": False, "is_nsfw_or_gore": True, "vision_used": True, "reason": "NSFW"}),
    ):
        with pytest.raises(RuntimeError, match="SMM Policy Gate"):
            await create_rubric_smm_clip(
                video_path=str(src),
                output_path=str(out),
                rubric="tavsiya",
                title="Test",
                year=2025,
                imdb_rating=7.5,
                movie_code="1012",
                backdrop_bytes=buf.getvalue(),
                low_ram=True,
            )


@pytest.mark.asyncio
async def test_select_best_scene_start_runs_opencv_watermark_even_when_vision_used(tmp_path):
    import subprocess
    from unittest.mock import patch
    from scraper.smm_clipper import resolve_ffmpeg_bin
    from scraper.smm_scene_scorer import select_best_scene_start

    ffmpeg = resolve_ffmpeg_bin()
    src = tmp_path / "wm_src.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:d=5",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    clean_vision = {
        "is_clean": True, "has_ad_banner": False, "is_nsfw_or_gore": False,
        "is_credits": False, "excitement_score": 8, "cue_match": 7,
        "blur_boxes": [], "vision_used": True, "reason": "Clean action",
    }
    cv_box = [{"x": 0.62, "y": 0.72, "w": 0.37, "h": 0.26, "kind": "watermark"}]
    with (
        patch("scraper.smm_scene_scorer.check_frames_for_ads_or_nsfw", new=AsyncMock(return_value=clean_vision)),
        patch("scraper.smm_scene_scorer.detect_static_corner_watermarks", return_value=cv_box) as mock_cv,
    ):
        res = await select_best_scene_start(str(src), clip_duration=2.0, check_vision=True)

    mock_cv.assert_called()
    assert len(res["blur_boxes"]) == 1
    assert res["blur_boxes"][0]["x"] >= 0.62


@pytest.mark.asyncio
async def test_check_frames_prompt_flags_anime_blood_and_gore():
    from unittest.mock import patch
    from scraper.smm_scene_scorer import check_frames_for_ads_or_nsfw

    captured = {}

    async def fake_post(url, json=None, **kwargs):
        captured["prompt"] = json["contents"][0]["parts"][0]["text"]
        r = MagicMock(status_code=200)
        r.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"is_clean": false, "is_nsfw_or_gore": true, "has_ad_banner": false, "is_credits": false, "blur_boxes": [], "reason": "Anime gore"}'}]}}]}
        return r

    client = AsyncMock()
    client.__aenter__.return_value = client
    client.post = AsyncMock(side_effect=fake_post)

    with patch("scraper.smm_scene_scorer.httpx.AsyncClient", return_value=client):
        res = await check_frames_for_ads_or_nsfw(["ZmFrZQ=="], api_key="test-key")

    assert res["is_nsfw_or_gore"] is True
    assert "anime" in captured["prompt"].lower() and "blood" in captured["prompt"].lower()


def test_build_cinematic_filter_complex_copyright_shield_transforms_without_jump_cuts():
    from scraper.smm_clipper import build_cinematic_filter_complex

    vf, af = build_cinematic_filter_complex(movie_code="1012", copyright_shield=True, low_ram=True)
    assert "0.98*(PTS-STARTPTS)" in vf
    assert "crop=iw*0.94:ih*0.94" in vf
    assert "atempo=1.02" in af
    assert "concat=" not in vf


def test_sanitize_caption_removes_engagement_bait_for_instagram_and_facebook():
    raw = (
        "🎬 <b>Sirli film</b>\n"
        "🔑 Kino kodi: <b>#1042</b>\n"
        "🔥 Bu sahna sizga ham yoqdimi? '+' qoldiring, davomini chiqaramiz!\n"
        "🔥 2-qismi chiqsinmi? Izohga '+' qoldiring!"
    )
    tg = sanitize_caption_for_platform("telegram", raw)
    assert "'+' qoldiring" in tg

    ig = sanitize_caption_for_platform("instagram", raw)
    assert "'+' qoldiring" not in ig
    assert "#1042" in ig

    fb = sanitize_caption_for_platform("facebook", raw)
    assert "'+' qoldiring" not in fb


def test_check_publish_gate_allows_clean_scene_on_instagram_and_blocks_scene_on_youtube(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"mp4-data")

    ok_ig_rubric, _ = check_publish_gate("instagram", str(clip), "Kod #1042", duration_sec=45.0, clip_mode="tavsiya", ig_recommendable=True)
    assert ok_ig_rubric is True

    ok_ig_scene, err_scene = check_publish_gate("instagram", str(clip), "Kod #1042", duration_sec=28.0, clip_mode="scene", ig_recommendable=True)
    assert ok_ig_scene is True and err_scene is None

    bad_ig_rec, err_rec = check_publish_gate("instagram", str(clip), "Kod #1042", duration_sec=45.0, clip_mode="tavsiya", ig_recommendable=False)
    assert bad_ig_rec is False
    assert err_rec and "Instagram tavsiya qoidasi" in err_rec

    bad_yt_scene, err_yt = check_publish_gate("youtube", str(clip), "Kod #1042", duration_sec=28.0, clip_mode="scene", ig_recommendable=True)
    assert bad_yt_scene is False
    assert err_yt and "YouTube Shorts qoidasi" in err_yt

    ok_yt_rubric, _ = check_publish_gate("youtube", str(clip), "Kod #1042", duration_sec=45.0, clip_mode="tavsiya", ig_recommendable=True)
    assert ok_yt_rubric is True

    ok_tg_scene, _ = check_publish_gate("telegram", str(clip), "Kod #1042", duration_sec=28.0, clip_mode="scene", ig_recommendable=False)
    assert ok_tg_scene is True


@pytest.mark.asyncio
async def test_vision_prompt_and_parser_extract_ig_recommendable_flag():
    from unittest.mock import patch
    from scraper.smm_scene_scorer import check_frames_for_ads_or_nsfw, parse_scene_vision_response

    parsed = parse_scene_vision_response(
        '{"is_clean": true, "has_ad_banner": false, "is_nsfw_or_gore": false, "is_credits": false, "ig_recommendable": false, "reason": "Fistfight and smoking"}'
    )
    assert parsed["is_clean"] is True
    assert parsed["ig_recommendable"] is False

    captured = {}

    async def fake_post(url, json=None, **kwargs):
        captured["prompt"] = json["contents"][0]["parts"][0]["text"]
        r = MagicMock(status_code=200)
        r.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"is_clean": true, "ig_recommendable": false, "reason": "Alcohol/tobacco"}'}]}}]}
        return r

    client = AsyncMock()
    client.__aenter__.return_value = client
    client.post = AsyncMock(side_effect=fake_post)

    with patch("scraper.smm_scene_scorer.httpx.AsyncClient", return_value=client):
        res = await check_frames_for_ads_or_nsfw(["ZmFrZQ=="], api_key="test-key")

    assert res["ig_recommendable"] is False
    low = captured["prompt"].lower()
    assert "suicide" in low and "shootings" in low and "alcohol" in low and "ig_recommendable" in low


@pytest.mark.asyncio
async def test_dispatcher_allows_scene_on_instagram_and_blocks_scene_on_youtube(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"mp4-bytes")

    ig_pub = MagicMock()
    ig_pub.publish = AsyncMock(return_value=PublishResult("instagram", True, post_id="ig1"))
    yt_pub = MagicMock()
    yt_pub.publish = AsyncMock(return_value=PublishResult("youtube", True, post_id="yt1"))
    tg_pub = MagicMock()
    tg_pub.publish = AsyncMock(return_value=PublishResult("telegram", True, post_id="tg1"))

    disp = MultiPlatformDispatcher(publishers={"instagram": ig_pub, "youtube": yt_pub, "telegram": tg_pub})
    res_scene = await disp.publish_all(str(clip), caption="Kod: #1042", movie_code="1042", platforms=["instagram", "youtube", "telegram"], clip_mode="scene")
    assert res_scene["instagram"].success is True
    ig_pub.publish.assert_awaited_once()
    assert res_scene["youtube"].success is False
    assert "YouTube Shorts qoidasi" in (res_scene["youtube"].error or "")
    yt_pub.publish.assert_not_awaited()
    assert res_scene["telegram"].success is True

    res_rubric = await disp.publish_all(str(clip), caption="Kod: #1042", movie_code="1042", platforms=["youtube"], clip_mode="bilasizmi")
    assert res_rubric["youtube"].success is True
    yt_pub.publish.assert_awaited_once()


def test_best_practices_meta_90s_tiktok_5s_watermark_and_hashtag_cap(tmp_path):
    import re
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"mp4")

    # Meta Reels Best Practices: > 90s loses Recommendations eligibility on both IG and FB
    ok_ig, err_ig = check_publish_gate("instagram", str(clip), "Kod #1042", duration_sec=95.0, clip_mode="tavsiya")
    assert ok_ig is False and err_ig and "90" in err_ig
    ok_fb, err_fb = check_publish_gate("facebook", str(clip), "Kod #1042", duration_sec=95.0, clip_mode="tavsiya")
    assert ok_fb is False and err_fb and "90" in err_fb

    # Meta Facebook parity on non-recommendable violent/alcohol frames
    ok_fb_nsfw, err_fb_nsfw = check_publish_gate("facebook", str(clip), "Kod #1042", duration_sec=30.0, clip_mode="tavsiya", ig_recommendable=False)
    assert ok_fb_nsfw is False and err_fb_nsfw and "Facebook tavsiya qoidasi" in err_fb_nsfw

    # TikTok For You min 5s, watermark ban, and YouTube copyright_shield check on raw scene
    ok_tt_short, _ = check_publish_gate("tiktok", str(clip), "Kod #1042", duration_sec=3.5)
    assert ok_tt_short is False
    ok_tt_wm, err_wm = check_publish_gate("tiktok", str(clip), "Kod #1042", duration_sec=28.0, has_watermark=True)
    assert ok_tt_wm is False and err_wm and "watermark" in err_wm.lower()
    ok_tt_raw, err_cs = check_publish_gate("tiktok", str(clip), "Kod #1042", duration_sec=28.0, clip_mode="scene", copyright_shield_applied=False)
    assert ok_tt_raw is False and err_cs and "copyright" in err_cs.lower()

    # Caption Best Practices: strip follow/like bait & cap hashtags to <= 5 on IG/TikTok/YT
    noisy = "Zo'r film! #1042\nLike bosing va obuna bo'ling!\n#kino #triller #ekshn #fantastika #uzbek #top #rek"
    ig_clean = sanitize_caption_for_platform("instagram", noisy)
    assert "like bosing" not in ig_clean.lower()
    assert "#1042" in ig_clean
    assert len(re.findall(r"#\w+", ig_clean)) <= 5


@pytest.mark.asyncio
async def test_youtube_shorts_best_practices_title_length_and_hashtag_limit(tmp_path):
    import re
    from unittest.mock import patch
    from scraper.smm_publishers.youtube_tiktok_pub import YouTubeShortsPublisher

    clip = tmp_path / "yt.mp4"
    clip.write_bytes(b"mp4-video")
    posted = {}

    async def fake_post(self, url, data=None, json=None, **kwargs):
        if "oauth2.googleapis.com" in url:
            r = MagicMock(status_code=200)
            r.json.return_value = {"access_token": "tok"}
            return r
        posted["snippet"] = json["snippet"]
        r = MagicMock(status_code=200, headers={"location": "https://upload.yt/1"})
        return r

    async def fake_put(self, url, **kwargs):
        r = MagicMock(status_code=200)
        r.json.return_value = {"id": "yt123"}
        return r

    pub = YouTubeShortsPublisher(client_id="cid", client_secret="csec", refresh_token="rtok")
    with (
        patch("httpx.AsyncClient.post", new=fake_post),
        patch("httpx.AsyncClient.put", new=fake_put),
    ):
        res = await pub.publish(str(clip), "Ajoyib sahna #1042", "1042", hook_text="Bu sahnada hamma narsa bir soniyada o'zgarib ketadi va haqiqat ochiladi")

    assert res.success is True
    assert len(posted["snippet"]["title"]) <= 75 and "#Shorts" in posted["snippet"]["title"]
    assert posted["snippet"]["defaultLanguage"] == "uz"
    assert len(re.findall(r"#\w+", posted["snippet"]["description"])) <= 5

