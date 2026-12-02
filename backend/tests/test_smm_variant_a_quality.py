from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import pytest

import scraper.smm_pipeline as pipeline_mod
import scraper.smm_scene_finder as sf_mod
import scraper.smm_worker as worker_mod
from scraper.smm_worker import process_generating_job


@pytest.mark.asyncio
async def test_find_viral_scene_target_uses_llm_plot_knowledge_when_srt_missing():
    known_pick = {
        "target_ratio": 0.72,
        "backup_ratio": 0.44,
        "visual_cue": "Docking spinning spacecraft in space",
        "reason_uz": "Kosmik kemaga tutashish kulminatsiyasi",
        "hook_uz": "U aylanayotgan kemaga ulanishi shart edi!",
        "yt_title_uz": "Aylanayotgan kemaga o'lim bilan tutashish!",
    }
    with patch.object(sf_mod, "fetch_imdb_id", new=AsyncMock(return_value="tt0816692")), \
         patch.object(sf_mod, "fetch_stremio_srt", new=AsyncMock(return_value=None)), \
         patch.object(sf_mod, "_ask_gemini_known_scene_target", new=AsyncMock(return_value=known_pick)) as mock_known:
        res = await sf_mod.find_viral_scene_target(
            tmdb_id=157336,
            title="Interstellar",
            content_type="movie",
        )

    mock_known.assert_awaited_once()
    assert res is not None
    assert res["target_ratio"] == pytest.approx(0.72, abs=0.01)
    assert res["backup_ratio"] == pytest.approx(0.44, abs=0.01)
    assert "ulanishi shart" in res["hook_uz"]


@pytest.mark.asyncio
async def test_create_smart_smm_clip_probes_multi_ratios_and_generates_dialog_hook(tmp_path):
    out_file = str(tmp_path / "out.mp4")
    ratios_probed = []

    async def fake_sparse(client, storage_msg, raw_path, target_ratio=0.35, chunk_mb=None):
        ratios_probed.append(round(float(target_ratio), 2))
        with open(raw_path, "wb") as f:
            f.write(b"fake_video")
        return raw_path, 3600.0

    async def fake_select(video_path, clip_duration=28.0, scan_start_sec=0.0, scan_end_sec=None, check_vision=True, **kwargs):
        # Make 0.78 win clearly over 0.32 and 0.58
        if not check_vision:
            score = 90.0 if scan_start_sec > 2400 else 35.0
            return {"start_sec": round(scan_start_sec + 4.0, 2), "score": score, "has_ad_banner": False, "blur_boxes": []}
        return {
            "start_sec": 2812.0,
            "score": 140.0,
            "has_ad_banner": False,
            "blur_boxes": [],
            "ig_recommendable": True,
            "reason": "Qahramon qurolni tashlab haqiqatni ochdi",
        }

    storage_msg = SimpleNamespace(id=500, file=SimpleNamespace(duration=3600.0))

    with patch.object(pipeline_mod, "find_viral_scene_target", new=AsyncMock(return_value=None)), \
         patch.object(pipeline_mod, "download_sparse_clip_source", side_effect=fake_sparse), \
         patch.object(pipeline_mod, "select_best_scene_start", side_effect=fake_select), \
         patch.object(pipeline_mod, "transcribe_clip_uz_subtitles", new=AsyncMock(return_value=[(0.5, 4.0, "Sen meni aldading!")])), \
         patch.object(pipeline_mod, "generate_scene_hook_uz", new=AsyncMock(return_value="Haqiqat ochilgan eng keskin lahza!")) as mock_hook, \
         patch.object(pipeline_mod, "build_scene_uz_ass", return_value=str(tmp_path / "sub.ass")), \
         patch.object(pipeline_mod, "render_vertical_clip", return_value=out_file):
        meta = await pipeline_mod.create_smart_smm_clip(
            client=AsyncMock(),
            storage_msg=storage_msg,
            output_path=out_file,
            movie_code="1010",
            duration_sec=28.0,
            tmdb_id=999,
            original_title="Test Movie",
            genres="Triller",
        )

    assert len(set(ratios_probed)) >= 3, f"Expected multi-ratio probing when SRT/LLM hint missing, got: {ratios_probed}"
    mock_hook.assert_awaited_once()
    assert meta["hook_text"] == "Haqiqat ochilgan eng keskin lahza!"
    assert meta["start_sec"] == pytest.approx(2812.0, abs=1.0)


@pytest.mark.asyncio
async def test_failed_rubric_falls_back_cleanly_while_buffer_cap_stops_flood():
    job = SimpleNamespace(
        id=501,
        media_type="movie",
        media_id=855,
        movie_code="1038",
        title="Monster",
        clip_mode="yangiliklar",
        status="generating",
        start_sec=0.0,
        duration_sec=28.0,
        hook_text=None,
        progress_pct=0,
        progress_stage="",
        clip_path=None,
        clip_storage_message_id=None,
        caption=None,
        yt_title=None,
        scheduled_at=None,
        platforms_status={},
    )
    cfg = SimpleNamespace(
        mode="FULL_AUTO",
        clip_duration_sec=28,
        copyright_shield=True,
        bot_username="@MediaPlusOfficialBot",
        admin_telegram_id=None,
    )
    db = AsyncMock()
    db.execute = AsyncMock(return_value=SimpleNamespace(scalar_one_or_none=lambda: None, scalar=lambda: 0))
    db.flush = AsyncMock()
    db.refresh = AsyncMock()

    fallback_meta = {
        "output_path": "clip.mp4",
        "start_sec": 1200.0,
        "duration_sec": 28.0,
        "hook_text": "Keskin burilish boshlandi!",
        "has_ad_banner": False,
        "ig_recommendable": True,
    }
    with patch.object(worker_mod, "_resolve_job_media", new=AsyncMock(return_value=(SimpleNamespace(id=77), 8.5, "1038", "Animatsiya"))), \
         patch.object(worker_mod, "_check_job_media_eligibility", new=AsyncMock(return_value=(True, None))), \
         patch.object(worker_mod, "_resolve_media_poster_url", new=AsyncMock(return_value=None)), \
         patch.object(worker_mod, "_resolve_scene_meta", new=AsyncMock(return_value={})), \
         patch.object(worker_mod, "download_sparse_clip_source", new=AsyncMock(return_value=("c.mp4", 1500.0))), \
         patch.object(worker_mod, "create_rubric_smm_clip", new=AsyncMock(side_effect=RuntimeError("TTS quota 429"))), \
         patch.object(worker_mod, "create_smart_smm_clip", new=AsyncMock(return_value=fallback_meta)) as mock_scene, \
         patch.object(worker_mod.os.path, "exists", return_value=False), \
         patch.object(worker_mod, "send_smm_topic_clip", new=AsyncMock()), \
         patch.object(worker_mod, "send_admin_smm_preview", new=AsyncMock()):
        out = await process_generating_job(db, job, cfg, AsyncMock(), -100111)

    assert out.status == "scheduled"
    assert out.clip_mode == "scene"
    assert out.hook_text == "Keskin burilish boshlandi!"
    mock_scene.assert_awaited_once()
