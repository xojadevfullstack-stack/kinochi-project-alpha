"""Regression tests for SMM gambling-banner fail-closed protection & subtitle synchronization."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def test_parse_scene_vision_response_never_allows_clean_when_ad_banner_true():
    from scraper.smm_scene_scorer import parse_scene_vision_response

    # Even if the model contradicts itself with is_clean=true alongside a corner blur box
    raw = json.dumps(
        {
            "is_clean": True,
            "has_ad_banner": True,
            "is_nsfw_or_gore": False,
            "is_credits": False,
            "blur_boxes": [{"x": 0.02, "y": 0.02, "w": 0.2, "h": 0.08, "kind": "watermark"}],
            "reason": "Top-left logo and bottom Mostbet gambling banner",
        }
    )
    res = parse_scene_vision_response(raw)
    assert res["has_ad_banner"] is True
    assert res["is_clean"] is False


@pytest.mark.asyncio
async def test_check_frames_for_ads_fails_closed_on_vision_timeout_with_keys():
    from scraper.smm_scene_scorer import _MODEL_COOLDOWN_UNTIL, check_frames_for_ads_or_nsfw

    _MODEL_COOLDOWN_UNTIL.clear()
    fake_client = MagicMock()
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=False)
    fake_client.post = AsyncMock(side_effect=TimeoutError("ReadTimeout"))

    frames = ["f0", "f1", "f2", "f3", "f4"]
    with (
        patch("scraper.smm_scene_finder.iter_gemini_api_keys", return_value=["AIzaFakeTestKey"]),
        patch("httpx.AsyncClient", return_value=fake_client),
    ):
        res = await check_frames_for_ads_or_nsfw(frames, api_key="AIzaFakeTestKey")

    assert res["vision_used"] is False
    assert res["vision_failed"] is True
    assert res["is_clean"] is False
    assert res["has_ad_banner"] is True
    sent_parts = fake_client.post.call_args_list[0].kwargs["json"]["contents"][0]["parts"]
    assert len([p for p in sent_parts if "inline_data" in p]) == 5


@pytest.mark.asyncio
async def test_select_best_scene_start_rejects_has_ad_banner_even_with_corner_blur_box(tmp_path):
    from scraper.smm_scene_scorer import select_best_scene_start

    src = tmp_path / "ad_clip.mp4"
    src.write_bytes(b"fake")

    with (
        patch("scraper.smm_scene_scorer.cv2", None),
        patch("scraper.smm_scene_scorer.asyncio.wait_for", side_effect=lambda aw, **kw: aw),
        patch("scraper.smm_scene_scorer._sample_window_visuals", return_value=(70.0, ["b64a", "b64b", "b64c", "b64d"])),
        patch("scraper.smm_scene_scorer._measure_audio_profile", return_value={"mean_db": -18.0, "max_db": -3.0}),
        patch(
            "scraper.smm_scene_scorer.check_frames_for_ads_or_nsfw",
            new=AsyncMock(
                return_value={
                    "is_clean": False,
                    "has_ad_banner": True,
                    "is_nsfw_or_gore": False,
                    "is_credits": False,
                    "blur_boxes": [{"x": 0.01, "y": 0.02, "w": 0.2, "h": 0.08, "kind": "watermark"}],
                    "vision_used": True,
                    "reason": "MOSTBET gambling banner",
                }
            ),
        ),
    ):
        res = await select_best_scene_start(str(src), clip_duration=28.0, scan_start_sec=0.0, scan_end_sec=40.0, check_vision=True)

    assert res["scene_rejected"] is True
    assert res["has_ad_banner"] is True


def test_sample_window_visuals_captures_at_least_four_frames_across_window(tmp_path):
    from scraper.smm_scene_scorer import _sample_window_visuals

    fake_frame = MagicMock()
    fake_frame.shape = (360, 640, 3)

    class FakeCap:
        def __init__(self, _p):
            self.idx = 0

        def set(self, *_a):
            return True

        def get(self, *_a):
            return 24.0

        def read(self):
            return True, fake_frame

        def release(self):
            return None

    fake_cv2 = SimpleNamespace(
        CAP_PROP_BUFFERSIZE=38,
        CAP_PROP_FPS=5,
        CAP_PROP_POS_FRAMES=1,
        COLOR_BGR2GRAY=6,
        HISTCMP_CORREL=0,
        IMWRITE_JPEG_QUALITY=1,
        VideoCapture=FakeCap,
        cvtColor=lambda f, _c: f,
        resize=lambda f, _s: f,
        calcHist=lambda *_a: [1.0],
        normalize=lambda h, _o: h,
        absdiff=lambda _a, _b: 10.0,
        compareHist=lambda *_a: 0.9,
        imencode=lambda *_a: (True, b"jpgbytes"),
    )
    with (
        patch("scraper.smm_scene_scorer.cv2", fake_cv2),
        patch("scraper.smm_scene_scorer.is_frame_valid", return_value=True),
        patch("scraper.smm_scene_scorer.np.mean", return_value=10.0),
    ):
        _, frames = _sample_window_visuals(str(tmp_path / "v.mp4"), 0.0, 28.0)

    assert len(frames) >= 4


def test_build_scene_uz_ass_scales_timestamps_for_copyright_shield_speedup(tmp_path):
    from scraper.smm_clipper import build_cinematic_filter_complex, build_scene_uz_ass

    ass_out = tmp_path / "sync.ass"
    build_scene_uz_ass(
        context_hook="",
        dialog_phrases=[(10.0, 20.0, "Xayr, Eren.")],
        clip_dur=28.0,
        out_ass=str(ass_out),
        cover_offset=0.12,
        pts_scale=0.98,
    )
    txt = ass_out.read_text(encoding="utf-8")
    # 10.0 * 0.98 - 0.05 = 9.75s, 20.0 * 0.98 = 19.60s
    assert "0:00:09.75" in txt
    assert "0:00:19.60" in txt

    many_boxes = [
        {"x": 0.01, "y": 0.02, "w": 0.2, "h": 0.08, "kind": "watermark"},
        {"x": 0.77, "y": 0.02, "w": 0.2, "h": 0.08, "kind": "watermark"},
        {"x": 0.1, "y": 0.80, "w": 0.6, "h": 0.12, "kind": "ad"},
    ]
    vf, _ = build_cinematic_filter_complex(movie_code="1018", low_ram=True, blur_boxes=many_boxes)
    # 1 background blur + at most 1 foreground box in low_ram OOM guard
    assert vf.count("boxblur=") == 2


@pytest.mark.asyncio
async def test_create_smart_smm_clip_prefers_uzbek_audio_whisper_before_opensubtitles_srt(tmp_path):
    from scraper.smm_pipeline import create_smart_smm_clip

    out_path = str(tmp_path / "audio_first.mp4")
    raw_src = tmp_path / "raw_src.mp4"
    raw_src.write_bytes(b"mp4")

    async def fake_download(client, msg, dest_path, target_ratio=0.35, chunk_mb=None):
        with open(dest_path, "wb") as f:
            f.write(b"raw")
        return dest_path, 5990.0

    mock_whisper = AsyncMock(return_value=[(5.0, 8.0, "Haqiqiy dublyaj ovozidan olingan")])
    mock_srt_trans = AsyncMock(return_value=[(1.0, 3.0, "XATO KECHIKKAN SRT")])
    seen_ass_kwargs = {}

    def fake_ass(**kwargs):
        seen_ass_kwargs.update(kwargs)
        p = tmp_path / "fake.ass"
        p.write_text("[Events]\n", encoding="utf-8")
        return str(p)

    hint = {
        "target_ratio": 0.50,
        "peak_sec": 3000.0,
        "srt_end_sec": 5600.0,
        "srt_blocks": [(2990.0, 2995.0, "Goodbye Eren")],
        "hook_uz": "DAHSHATLI JANG!",
        "visual_cue": "Titan roar",
    }
    with (
        patch("scraper.smm_pipeline.find_viral_scene_target", new=AsyncMock(return_value=hint)),
        patch("scraper.smm_pipeline.download_sparse_clip_source", side_effect=fake_download),
        patch(
            "scraper.smm_pipeline.select_best_scene_start",
            new=AsyncMock(return_value={"start_sec": 3000.0, "has_ad_banner": False, "blur_boxes": [], "vision_used": True}),
        ),
        patch("scraper.smm_pipeline.transcribe_clip_uz_subtitles", new=mock_whisper),
        patch("scraper.smm_pipeline.translate_srt_window_to_uz", new=mock_srt_trans),
        patch("scraper.smm_pipeline.build_scene_uz_ass", side_effect=fake_ass),
        patch("scraper.smm_pipeline.render_vertical_clip", return_value=out_path),
    ):
        await create_smart_smm_clip(
            client=MagicMock(),
            storage_msg=MagicMock(),
            output_path=out_path,
            movie_code="1018",
            tmdb_id=1234,
            copyright_shield=True,
            check_vision=False,
        )

    mock_whisper.assert_awaited_once()
    mock_srt_trans.assert_not_awaited()
    assert seen_ass_kwargs["dialog_phrases"] == [(5.0, 8.0, "Haqiqiy dublyaj ovozidan olingan")]
    assert seen_ass_kwargs["pts_scale"] == pytest.approx(0.98)


def test_parse_scene_vision_response_flags_promo_code_or_gambling_in_reason():
    from scraper.smm_scene_scorer import parse_scene_vision_response

    raw_contradiction = json.dumps(
        {
            "is_clean": True,
            "has_ad_banner": False,
            "is_nsfw_or_gore": False,
            "is_credits": False,
            "blur_boxes": [{"x": 0.05, "y": 0.05, "w": 0.2, "h": 0.09, "kind": "watermark"}],
            "reason": "Contains overlay text/watermarks and promo code.",
        }
    )
    bad = parse_scene_vision_response(raw_contradiction)
    assert bad["has_ad_banner"] is True
    assert bad["is_clean"] is False

    raw_negated = json.dumps(
        {
            "is_clean": True,
            "has_ad_banner": False,
            "is_nsfw_or_gore": False,
            "is_credits": False,
            "blur_boxes": [],
            "reason": "Clean action frame with no promo code or betting banner.",
        }
    )
    ok = parse_scene_vision_response(raw_negated)
    assert ok["has_ad_banner"] is False
    assert ok["is_clean"] is True

    raw_list = json.dumps(
        [
            {"is_clean": True, "has_ad_banner": False, "is_nsfw_or_gore": False, "is_credits": False, "blur_boxes": [], "reason": "Frame 0 clean movie scene"},
            {"is_clean": False, "has_ad_banner": True, "is_nsfw_or_gore": False, "is_credits": False, "blur_boxes": [], "reason": "Frame 1 Mostbet slot ad"},
        ]
    )
    list_res = parse_scene_vision_response(raw_list)
    assert list_res["has_ad_banner"] is True
    assert list_res["is_clean"] is False


@pytest.mark.asyncio
async def test_create_smart_smm_clip_fails_closed_when_self_critic_catches_mostbet_and_retry_fails(tmp_path):
    from scraper.smm_pipeline import create_smart_smm_clip

    out_path = str(tmp_path / "mostbet_clip.mp4")

    async def fake_download(client, msg, dest_path, target_ratio=0.35, chunk_mb=None):
        with open(dest_path, "wb") as f:
            f.write(b"raw")
        return dest_path, 5100.0

    def fake_render(**kwargs):
        with open(kwargs["output_path"], "wb") as f:
            f.write(b"rendered-mostbet")
        return kwargs["output_path"]

    vision_calls = 0

    async def fake_select(*args, check_vision=True, **kwargs):
        nonlocal vision_calls
        if not check_vision:
            return {"start_sec": 1796.5, "score": 80.0, "has_ad_banner": False, "blur_boxes": []}
        vision_calls += 1
        if vision_calls == 1:
            return {"start_sec": 1796.5, "score": 90.0, "has_ad_banner": False, "blur_boxes": [], "vision_used": True}
        return {"start_sec": 2550.0, "score": 10.0, "has_ad_banner": True, "scene_rejected": True, "blur_boxes": [], "vision_used": True, "reason": "Mostbet"}

    with (
        patch("scraper.smm_pipeline.find_viral_scene_target", new=AsyncMock(return_value={"target_ratio": 0.35, "srt_end_sec": 5100.0, "peak_sec": 1796.5})),
        patch("scraper.smm_pipeline.download_sparse_clip_source", side_effect=fake_download),
        patch("scraper.smm_pipeline.select_best_scene_start", side_effect=fake_select),
        patch("scraper.smm_pipeline.transcribe_clip_uz_subtitles", new=AsyncMock(return_value=[])),
        patch("scraper.smm_pipeline.generate_scene_hook_uz", new=AsyncMock(return_value="Xavfli to'qnashuv!")),
        patch("scraper.smm_pipeline.render_vertical_clip", side_effect=fake_render),
        patch(
            "scraper.smm_pipeline.evaluate_rendered_clip_quality",
            new=AsyncMock(return_value={"passed": False, "unsafe": True, "excitement_score": 1, "reason": "Mostbet gambling ad"}),
        ),
    ):
        with pytest.raises(RuntimeError, match="SMM Policy Gate"):
            await create_smart_smm_clip(
                client=MagicMock(),
                storage_msg=MagicMock(),
                output_path=out_path,
                movie_code="MMFUXD",
                tmdb_id=1035259,
                check_vision=True,
            )

    import os

    assert not os.path.exists(out_path)
