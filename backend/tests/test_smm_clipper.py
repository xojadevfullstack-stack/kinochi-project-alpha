import os
import subprocess
import pytest

from scraper.smm_clipper import (
    compute_clip_window,
    escape_drawtext,
    build_cinematic_filter_complex,
    find_mp4_chunk_offset_for_ratio,
    resolve_ffmpeg_bin,
    render_vertical_clip,
)


def test_compute_clip_window_avoids_intro_and_outro():
    start, dur = compute_clip_window(total_duration_sec=5400.0, duration_sec=45.0, ratio=0.35)
    assert start >= 5400.0 * 0.15
    assert start + dur <= 5400.0 * 0.85
    assert dur == 45.0


def test_compute_clip_window_explicit_start_and_short_video_clamp():
    start, dur = compute_clip_window(total_duration_sec=30.0, duration_sec=45.0, start_sec=10.0)
    assert start == 10.0
    assert dur == 20.0


def test_compute_clip_window_invalid_raises():
    with pytest.raises(ValueError):
        compute_clip_window(total_duration_sec=0.0, duration_sec=45.0)
    with pytest.raises(ValueError):
        compute_clip_window(total_duration_sec=120.0, duration_sec=0.0)
    with pytest.raises(ValueError):
        compute_clip_window(total_duration_sec=120.0, duration_sec=30.0, start_sec=-5.0)


def test_escape_drawtext_handles_colons_quotes_and_percent():
    escaped = escape_drawtext("Otamga: Qasida '2014' 100%")
    assert "\\:" in escaped
    assert "%%" in escaped
    assert "'" not in escaped or "\\'" in escaped


def test_build_cinematic_filter_complex_hides_movie_title_and_uses_mediaplusbot():
    vf, af = build_cinematic_filter_complex(
        title="Otamga qasida",
        movie_code="889",
        imdb_rating=8.4,
        year=2014,
        copyright_shield=True,
    )
    assert "scale=1080:1920" in vf
    assert "boxblur=" in vf
    assert "#E50914" in vf
    assert "889" in vf
    assert "8.4" in vf
    assert "OTAMGA" not in vf
    assert "Otamga" not in vf
    assert "2014" not in vf
    assert "Mediaplusbot" in vf or "MEDIAPLUSBOT" in vf
    assert "@MediaPlusOfficialBot" in vf
    assert "atempo=1.02" in af
    # Bottom CTA must stay above 9:16 Reels/Shorts/TikTok bottom danger zone
    import re
    box_m = re.search(r"drawbox=x=\d+:y=(\d+):", vf)
    bot_m = re.search(r"Telegram bot.*?y=(\d+):", vf)
    assert box_m and int(box_m.group(1)) <= 1400
    assert bot_m and int(bot_m.group(1)) <= 1540


def test_render_vertical_clip_creates_1080x1920_mp4(tmp_path):
    ffmpeg = resolve_ffmpeg_bin()
    src = tmp_path / "sample_16x9.mp4"
    out = tmp_path / "clip_9x16.mp4"

    # Generate 3-second synthetic 1280x720 video with sine audio
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc=duration=3:size=1280x720:rate=24",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    result_path = render_vertical_clip(
        input_path=str(src),
        output_path=str(out),
        title="Otamga qasida",
        movie_code="889",
        start_sec=0.0,
        duration_sec=2.0,
        imdb_rating=8.4,
        year=2014,
    )
    assert os.path.exists(result_path)
    assert os.path.getsize(result_path) > 10_000

    import cv2
    cap = cv2.VideoCapture(result_path)
    assert cap.isOpened()
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    assert (width, height) == (1080, 1920)


def test_find_mp4_chunk_offset_for_ratio_parses_stco():
    import struct

    offsets = [1000, 2000, 5000, 9000, 15000]
    stco_box = b"\x00\x00\x00\x24stco\x00\x00\x00\x00" + struct.pack(">I", len(offsets)) + struct.pack(f">{len(offsets)}I", *offsets)
    fake_moov = b"\x00\x00\x00\x30moov" + stco_box
    assert find_mp4_chunk_offset_for_ratio(fake_moov, 0.0) == 1000
    assert find_mp4_chunk_offset_for_ratio(fake_moov, 0.4) == 5000
    assert find_mp4_chunk_offset_for_ratio(fake_moov, 0.8) == 15000
    assert find_mp4_chunk_offset_for_ratio(b"no moov here", 0.35) is None


def test_build_cinematic_filter_complex_adds_watermark_and_ad_blur():
    vf, _ = build_cinematic_filter_complex(
        movie_code="5064",
        blur_watermark=True,
        blur_bottom_ad=True,
    )
    assert "crop=iw*0.22:ih*0.14" in vf
    assert "crop=iw*0.56:ih*0.22" in vf
    assert vf.count("boxblur=") >= 3


def test_render_vertical_clip_with_watermark_and_ad_blur(tmp_path):
    ffmpeg = resolve_ffmpeg_bin()
    src = tmp_path / "sample_ad.mp4"
    out = tmp_path / "out_blurred.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=duration=2:size=1280x720:rate=24",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    res = render_vertical_clip(
        str(src), str(out), movie_code="5064",
        start_sec=0.0, duration_sec=1.5,
        blur_watermark=True, blur_bottom_ad=True,
    )
    assert os.path.exists(res) and os.path.getsize(res) > 10_000


def test_low_ram_720p_profile_builds_270x480_blur_and_renders_720x1280(tmp_path):
    vf, _ = build_cinematic_filter_complex(movie_code="5064", imdb_rating=7.5, low_ram=True)
    assert "scale=270:480" in vf
    assert "scale=720:1280" in vf
    assert "drawbox=x=80:y=912:w=560:h=78" in vf

    ffmpeg = resolve_ffmpeg_bin()
    src = tmp_path / "sample_lowram.mp4"
    out = tmp_path / "out_720p.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc=duration=2:size=1280x720:rate=24",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    res = render_vertical_clip(
        str(src), str(out), movie_code="5064",
        start_sec=0.0, duration_sec=1.5, low_ram=True,
    )
    import cv2
    cap = cv2.VideoCapture(res)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    assert (w, h) == (720, 1280)


def test_dynamic_ai_blur_boxes_render_arbitrary_top_left_logo_safely(tmp_path):
    boxes = [{"x": 0.01, "y": 0.02, "w": 0.22, "h": 0.06, "kind": "watermark"}]
    vf, _ = build_cinematic_filter_complex(
        movie_code="3955",
        imdb_rating=8.1,
        low_ram=True,
        blur_watermark=True,
        blur_boxes=boxes,
    )
    assert "crop=iw*0.220:ih*0.060:iw*0.010:ih*0.020" in vf
    assert "crop=iw*0.22:ih*0.14:iw*0.77:ih*0.02" not in vf

    ffmpeg = resolve_ffmpeg_bin()
    src = tmp_path / "sample_topleft.mp4"
    out = tmp_path / "out_topleft_720p.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=duration=2:size=1280x720:rate=24",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    res = render_vertical_clip(
        str(src), str(out), movie_code="3955",
        start_sec=0.0, duration_sec=1.5, low_ram=True, blur_boxes=boxes,
    )
    assert os.path.exists(res) and os.path.getsize(res) > 10_000


def test_compute_sparse_chunk_mb_scales_for_large_1080p_movies():
    from scraper.smm_clipper import compute_sparse_chunk_mb

    # 1.75 GB 1080p ~94 min movie needs > 25 MB to cover 45s clip + 30s scan headroom
    scaled = compute_sparse_chunk_mb(
        total_size=1_754_000_000,
        total_duration=5636.0,
        clip_duration=45.0,
    )
    assert 45 <= scaled <= 65

    # Small / short 480p file respects safe minimum
    small = compute_sparse_chunk_mb(
        total_size=300_000_000,
        total_duration=5400.0,
        clip_duration=45.0,
    )
    assert small == 30


def test_compute_sparse_byte_range_covers_scan_plus_clip_tail_via_stco():
    import struct
    from scraper.smm_clipper import compute_sparse_byte_range

    # Synthetic moov stco with 100 entries spanning 0 .. 1.75 GB where dense tail jumps 55 MB across scan+clip
    offsets = [int(i * (1_754_000_000 / 100)) for i in range(100)]
    # Make index 36 (close to target+scan+clip) jump extra 20 MB to simulate VBR dense action scene
    for idx in range(36, 100):
        offsets[idx] += 20_000_000
    stco = b"stco\x00\x00\x00\x00" + struct.pack(">I", len(offsets)) + b"".join(struct.pack(">I", x) for x in offsets)

    mid_offset, mid_bytes = compute_sparse_byte_range(
        moov_source=stco,
        total_size=1_754_000_000,
        total_duration=5665.0,
        target_ratio=0.35,
    )
    assert mid_offset <= offsets[35]
    # Must cover past index 36 (+45s..90s VBR spike) with buffer
    assert mid_offset + mid_bytes >= offsets[36] + 1_000_000


def test_low_ram_decodes_input_once_caps_blur_zones_and_passes_timeout(monkeypatch, tmp_path):
    many_boxes = [
        {"x": 0.01, "y": 0.02, "w": 0.2, "h": 0.08, "kind": "watermark"},
        {"x": 0.77, "y": 0.02, "w": 0.2, "h": 0.08, "kind": "watermark"},
        {"x": 0.1, "y": 0.75, "w": 0.6, "h": 0.15, "kind": "ad"},
        {"x": 0.2, "y": 0.85, "w": 0.5, "h": 0.1, "kind": "ad"},
    ]
    vf, _ = build_cinematic_filter_complex(
        movie_code="3957",
        imdb_rating=4.3,
        low_ram=True,
        blur_watermark=True,
        blur_boxes=many_boxes,
    )
    assert vf.count("[0:v]") == 1
    assert "setpts=PTS-STARTPTS" in vf
    assert "fps=24" in vf
    assert "split=2[fg0][bg_in]" in vf
    assert vf.count("boxblur=") <= 3

    captured = {}

    def _fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    render_vertical_clip(
        str(tmp_path / "in.mp4"),
        str(tmp_path / "out.mp4"),
        movie_code="3957",
        start_sec=0.0,
        duration_sec=10.0,
        low_ram=True,
    )
    assert "-preset" in captured["cmd"]
    assert captured["cmd"][captured["cmd"].index("-preset") + 1] == "ultrafast"
    assert captured["kwargs"].get("timeout", 0) >= 60
    # Decoder -threads 1 MUST appear BEFORE -i input_path to prevent multi-thread 1080p OOM on 512MB Render
    in_idx = captured["cmd"].index("-i")
    assert "-threads" in captured["cmd"][:in_idx]
    assert captured["cmd"][captured["cmd"].index("-threads") + 1] == "1"


def test_render_vertical_clip_raises_clear_error_on_timeout(monkeypatch, tmp_path):
    def _timeout_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=kwargs.get("timeout", 240))

    monkeypatch.setattr(subprocess, "run", _timeout_run)
    with pytest.raises(RuntimeError, match="timed out"):
        render_vertical_clip(
            str(tmp_path / "in.mp4"),
            str(tmp_path / "out.mp4"),
            movie_code="3957",
            low_ram=True,
        )


def test_render_vertical_clip_raises_when_input_audio_dropped_from_output(monkeypatch, tmp_path):
    fake_stderr = (
        "Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'in.mp4':\n"
        "  Stream #0:0: Video: h264\n"
        "  Stream #0:1: Audio: aac, 48000 Hz, stereo\n"
        "Output #0, mp4, to 'out.mp4':\n"
        "  Stream #0:0: Video: h264\n"
    )

    def _silent_out(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr=fake_stderr)

    monkeypatch.setattr(subprocess, "run", _silent_out)
    with pytest.raises(RuntimeError, match="audio"):
        render_vertical_clip(str(tmp_path / "in.mp4"), str(tmp_path / "out.mp4"), movie_code="1088", low_ram=True)


def test_render_vertical_clip_raises_on_muted_or_missing_audio_stream(tmp_path):
    ffmpeg = resolve_ffmpeg_bin()
    # Case 1: Video-only input (no audio stream at all — `-map 0:a?` silently produced a video-only MP4!)
    silent_vid = tmp_path / "no_audio_src.mp4"
    out_vid = tmp_path / "no_audio_out.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=duration=3:size=640x360:rate=24",
            "-c:v", "libx264", "-preset", "ultrafast",
            str(silent_vid),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with pytest.raises(RuntimeError, match="silent|audible|audio"):
        render_vertical_clip(
            str(silent_vid),
            str(out_vid),
            movie_code="1213",
            start_sec=0.0,
            duration_sec=2.5,
            low_ram=True,
            blur_watermark=False,
        )

    # Case 2: Pure digital silence audio track (max_volume <= -65 dB) rejected by _verify_audible_audio_track
    from scraper.smm_clipper import _verify_audible_audio_track

    muted_src = tmp_path / "muted_src.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=duration=2:size=320x240:rate=24",
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-t", "2", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            str(muted_src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with pytest.raises(RuntimeError, match="silent|audible|audio"):
        _verify_audible_audio_track(ffmpeg, str(muted_src))


def test_compute_sparse_byte_range_covers_video_and_audio_stco_tracks():
    import struct
    from scraper.smm_clipper import compute_sparse_byte_range

    v_offsets = [5_800_000 + i * 1_500_000 for i in range(100)]
    a_offsets = [5_800_000 + i * 1_500_000 - 3_500_000 if i > 5 else 5_800_000 for i in range(100)]
    v_offsets[36] += 4_000_000
    a_stco = b"stco\x00\x00\x00\x00" + struct.pack(">I", 100) + b"".join(struct.pack(">I", x) for x in a_offsets)
    v_stco = b"stco\x00\x00\x00\x00" + struct.pack(">I", 100) + b"".join(struct.pack(">I", x) for x in v_offsets)
    moov = b"\x00\x00\x00\x00moov" + v_stco + a_stco

    mid_offset, mid_bytes = compute_sparse_byte_range(
        moov_source=moov,
        total_size=800_000_000,
        total_duration=8297.0,
        target_ratio=0.35,
    )
    assert mid_offset <= a_offsets[35]
    assert mid_offset + mid_bytes >= v_offsets[36] + 1_000_000


@pytest.mark.asyncio
async def test_download_sparse_clip_source_fetches_full_moov_past_4mb(tmp_path):
    import struct
    from types import SimpleNamespace
    from scraper.smm_clipper import download_sparse_clip_source

    moov_size = 5_600_000
    blob = bytearray(80 * 1024 * 1024)
    blob[0:32] = b"\x00\x00\x00 ftypisom" + b"\x00" * 20
    blob[32:40] = struct.pack(">I", moov_size) + b"moov"
    # Place second track stco past 4 MB (at 5.0 MB) inside moov
    stco_pos = 5_000_000
    offs = [6_000_000 + i * 500_000 for i in range(100)]
    blob[stco_pos : stco_pos + 12 + 400] = (
        b"stco\x00\x00\x00\x00" + struct.pack(">I", 100) + b"".join(struct.pack(">I", x) for x in offs)
    )
    marker = b"AUDIO_MOOV_TAIL_OK"
    blob[32 + moov_size - len(marker) : 32 + moov_size] = marker

    class _FakeClient:
        async def iter_download(self, media, offset=0, request_size=1024 * 1024):
            pos = int(offset)
            while pos < len(blob):
                yield bytes(blob[pos : pos + request_size])
                pos += request_size

    doc = SimpleNamespace(size=len(blob), attributes=[SimpleNamespace(duration=5000.0)])
    msg = SimpleNamespace(media=SimpleNamespace(document=doc))
    dest = tmp_path / "sparse.mp4"

    await download_sparse_clip_source(_FakeClient(), msg, str(dest), target_ratio=0.35, clip_duration=45.0)

    with open(dest, "rb") as f:
        f.seek(stco_pos)
        got_stco = f.read(4)
        f.seek(32 + moov_size - len(marker))
        got_tail = f.read(len(marker))
    assert got_stco == b"stco"
    assert got_tail == marker


def test_build_clip_cover_image_and_render_with_frame0_cover(tmp_path):
    from io import BytesIO
    from PIL import Image
    from scraper.smm_clipper import build_clip_cover_image

    ffmpeg = resolve_ffmpeg_bin()
    poster_img = Image.new("RGB", (300, 450), color=(210, 30, 30))
    buf = BytesIO()
    poster_img.save(buf, format="JPEG")
    cover_path = tmp_path / "cover.png"
    out_cover = build_clip_cover_image(
        poster_bytes=buf.getvalue(),
        output_path=str(cover_path),
        movie_code="1014",
        imdb_rating=8.2,
        low_ram=True,
    )
    assert out_cover and os.path.exists(out_cover)
    with Image.open(out_cover) as im:
        assert im.size == (720, 1280)

    src = tmp_path / "green_src.mp4"
    out = tmp_path / "covered_clip.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "color=c=0x00FF00:s=640x360:d=2:r=24",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    res_path = render_vertical_clip(
        input_path=str(src),
        output_path=str(out),
        movie_code="1014",
        start_sec=0.0,
        duration_sec=2.0,
        imdb_rating=8.2,
        low_ram=True,
        blur_watermark=False,
        cover_image_path=out_cover,
        cover_duration_sec=0.35,
    )
    assert os.path.exists(res_path)

    import cv2
    cap = cv2.VideoCapture(res_path)
    cap.set(cv2.CAP_PROP_POS_FRAMES, 1)
    ok0, frame0 = cap.read()
    cap.set(cv2.CAP_PROP_POS_FRAMES, 30)
    ok1, frame1 = cap.read()
    cap.release()
    assert ok0 and ok1
    # At frame 1 (~0.04s), center pixel shows red poster cover (R > G); at frame 30 (1.25s), center is green video (G > R)
    c0 = frame0[640, 360]  # BGR
    c1 = frame1[640, 360]
    assert int(c0[2]) > int(c0[1]) + 40
    assert int(c1[1]) > int(c1[2]) + 40


def test_build_cinematic_filter_complex_keeps_clean_header_with_color_and_audio_polish(tmp_path):
    vf, af = build_cinematic_filter_complex(
        movie_code="1014",
        imdb_rating=8.4,
        hook_text="Bu eshik ortida nima bor?!",
        duration_sec=28.0,
        low_ram=True,
    )
    assert "BU ESHIK ORTIDA" not in vf
    assert "MEDIAPLUSBOT" in vf
    assert "between(t,0.35," not in vf
    assert "contrast=" in vf
    assert "loudnorm=" in af
    assert "afade=" in af

    ffmpeg = resolve_ffmpeg_bin()
    src = tmp_path / "hook_src.mp4"
    out = tmp_path / "hook_out.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=duration=2:size=640x360:rate=24",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    res_path = render_vertical_clip(
        input_path=str(src),
        output_path=str(out),
        movie_code="1014",
        start_sec=0.0,
        duration_sec=2.0,
        imdb_rating=8.4,
        hook_text="Bu eshik ortida nima bor?!",
        low_ram=True,
        blur_watermark=False,
    )
    assert os.path.exists(res_path) and os.path.getsize(res_path) > 5000


def test_build_cinematic_filter_complex_zooms_foreground_and_renders_uzbek_ass(tmp_path):
    from scraper.smm_clipper import build_scene_uz_ass

    vf, _ = build_cinematic_filter_complex(movie_code="1213", imdb_rating=9.5, low_ram=False)
    assert "crop=min(iw\\,ih*1.22):ih" in vf

    ass_file = str(tmp_path / "scene_subs.ass")
    build_scene_uz_ass(
        context_hook="Kimyo o'qituvchisi cho'lda qo'lga tushdi!",
        dialog_phrases=[(0.2, 1.8, "Meni tirik qoldiring, hammasini o'rgataman.")],
        clip_dur=2.0,
        out_ass=ass_file,
    )
    raw_ass = open(ass_file, encoding="utf-8").read()
    assert "ContextHook" in raw_ass
    assert "CHO'LDA" in raw_ass.upper() or "Kimyo o'qituvchisi" in raw_ass
    assert "MENI TIRIK QOLDIRING" in raw_ass.upper()

    ffmpeg = resolve_ffmpeg_bin()
    src = tmp_path / "ass_src.mp4"
    out = tmp_path / "ass_out.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=duration=2:size=1280x720:rate=24",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            str(src),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    res_path = render_vertical_clip(
        input_path=str(src), output_path=str(out), movie_code="1213",
        start_sec=0.0, duration_sec=1.8, low_ram=True, blur_watermark=False,
        ass_path=ass_file,
    )
    assert os.path.exists(res_path) and os.path.getsize(res_path) > 5000


def test_render_scene_hud_png_draws_directly_at_target_size_in_low_ram(monkeypatch, tmp_path):
    from PIL import Image
    from scraper.smm_clipper import render_scene_hud_png

    created_sizes = []
    orig_new = Image.new

    def _spy_new(mode, size, *args, **kwargs):
        created_sizes.append(size)
        return orig_new(mode, size, *args, **kwargs)

    monkeypatch.setattr(Image, "new", _spy_new)
    out = tmp_path / "hud_low_ram.png"
    res = render_scene_hud_png(
        title="Monster",
        year=2023,
        imdb_rating=8.6,
        movie_code="1038",
        bot_username="@MediaPlusOfficialBot",
        out_path=str(out),
        hook_text="BU SAHNA BARCHANI HAYRATDA QOLDIRDI",
        size=(720, 1280),
    )
    assert res == str(out) and out.exists()
    assert created_sizes == [(720, 1280)]
    with Image.open(out) as im:
        assert im.size == (720, 1280)


def test_low_ram_vertical_clip_avoids_lanczos_duplicate_scale_and_bounds_x264_buffers(monkeypatch, tmp_path):
    import scraper.smm_clipper as sc

    vf, af = build_cinematic_filter_complex(
        movie_code="1038",
        imdb_rating=8.6,
        low_ram=True,
        wide_framing=True,
        blur_watermark=True,
        blur_bottom_ad=True,
    )
    assert "flags=lanczos" not in vf
    assert "scale=270:480" in vf and "boxblur=6:2" in vf
    assert vf.count("boxblur=") <= 2  # bg blur + at most 1 foreground blur zone
    assert "loudnorm=" in af

    captured_cmds = []

    class _Proc:
        returncode = 0
        stderr = "Output #0\n  Stream #0:0: Video: h264\n  Stream #0:1: Audio: aac\n"

    def _fake_run(cmd, **kwargs):
        captured_cmds.append(list(cmd))
        return _Proc()

    monkeypatch.setattr(sc.subprocess, "run", _fake_run)
    src = tmp_path / "in.mp4"
    src.write_bytes(b"0" * 64)
    out = tmp_path / "out.mp4"

    sc.render_vertical_clip(
        input_path=str(src),
        output_path=str(out),
        movie_code="1038",
        start_sec=0.0,
        duration_sec=28.0,
        low_ram=True,
        wide_framing=True,
    )
    cmd = captured_cmds[0]
    first_i = cmd.index("-i")
    pre_input = cmd[:first_i]
    assert "-probesize" in pre_input and pre_input[pre_input.index("-probesize") + 1] == "500000"
    assert "-analyzeduration" in pre_input and pre_input[pre_input.index("-analyzeduration") + 1] == "500000"
    assert "-filter_threads" in pre_input and pre_input[pre_input.index("-filter_threads") + 1] == "1"
    assert "-filter_complex_threads" in pre_input and pre_input[pre_input.index("-filter_complex_threads") + 1] == "1"
    assert "-x264-params" in cmd
    x264_val = cmd[cmd.index("-x264-params") + 1]
    assert "rc-lookahead=4" in x264_val and "bframes=0" in x264_val and "ref=1" in x264_val
    assert "-max_muxing_queue_size" in cmd and cmd[cmd.index("-max_muxing_queue_size") + 1] == "128"


def test_render_rubric_reels_mp4_enforces_low_ram_thread_and_x264_caps(monkeypatch, tmp_path):
    from PIL import Image
    import scraper.smm_rubric_engine as re_mod

    hud_p = tmp_path / "hud.png"
    outro_p = tmp_path / "outro.png"
    cov_p = tmp_path / "cov.jpg"
    Image.new("RGBA", (720, 1280), (0, 0, 0, 0)).save(hud_p)
    Image.new("RGBA", (720, 1280), (0, 0, 0, 0)).save(outro_p)
    Image.new("RGB", (720, 1280), (20, 20, 20)).save(cov_p)
    voice_p = tmp_path / "voice.wav"
    voice_p.write_bytes(b"RIFF")
    vid_p = tmp_path / "src.mp4"
    vid_p.write_bytes(b"MP4")
    out_p = tmp_path / "rubric_out.mp4"

    cmds = []

    class _Proc:
        returncode = 0
        stderr = ""

    def _fake_run(cmd, **kwargs):
        cmds.append(list(cmd))
        return _Proc()

    monkeypatch.setattr(re_mod.subprocess, "run", _fake_run)
    re_mod.render_rubric_reels_mp4(
        video_path=str(vid_p),
        windows=[(10.0, 3.0)],
        clauses=[(0.1, 2.5, 2.7, "Sirli fakt")],
        hud_png=str(hud_p),
        outro_png=str(outro_p),
        cover_jpg=str(cov_p),
        voice_wav=str(voice_p),
        narration_end=2.6,
        output_path=str(out_p),
        low_ram=True,
    )
    seg_cmds = [c for c in cmds if any(str(a).endswith(".mp4") and "seg_" in str(a) for a in c)]
    final_cmds = [c for c in cmds if str(out_p) in c]
    assert seg_cmds and final_cmds
    for c in (seg_cmds[0], final_cmds[0]):
        fi = c.index("-i")
        assert "-threads" in c[:fi] and "-probesize" in c[:fi]
        assert "-x264-params" in c and "rc-lookahead=4" in c[c.index("-x264-params") + 1]
        assert "-max_muxing_queue_size" in c


def test_render_vertical_clip_uses_two_sequential_passes_when_low_ram_and_overlays(monkeypatch, tmp_path):
    import scraper.smm_clipper as sc

    cmds = []

    class _Proc:
        returncode = 0
        stderr = "Output #0\n  Stream #0:0: Video: h264\n  Stream #0:1: Audio: aac\n"

    def _fake_run(cmd, **kwargs):
        cmds.append(list(cmd))
        out_arg = str(cmd[-1])
        if out_arg.endswith(".mp4"):
            with open(out_arg, "wb") as f:
                f.write(b"fake-mp4")
        return _Proc()

    monkeypatch.setattr(sc.subprocess, "run", _fake_run)
    monkeypatch.setattr(sc, "_verify_audible_audio_track", lambda *a, **kw: None)

    src = tmp_path / "src1080.mp4"
    hud = tmp_path / "hud.png"
    cov = tmp_path / "cov.png"
    ass = tmp_path / "sub.ass"
    out = tmp_path / "out.mp4"
    src.write_bytes(b"src")
    hud.write_bytes(b"hud")
    cov.write_bytes(b"cov")
    ass.write_text("[Script Info]\n", encoding="utf-8")

    sc.render_vertical_clip(
        input_path=str(src),
        output_path=str(out),
        movie_code="1022",
        start_sec=0.0,
        duration_sec=28.0,
        low_ram=True,
        wide_framing=True,
        hud_image_path=str(hud),
        cover_image_path=str(cov),
        cover_duration_sec=0.12,
        ass_path=str(ass),
    )
    assert len(cmds) == 2
    p1_str = " ".join(str(x) for x in cmds[0])
    p2_str = " ".join(str(x) for x in cmds[1])
    assert str(src) in p1_str and str(hud) not in p1_str and "ass='" not in p1_str and str(cov) not in p1_str
    assert str(src) not in p2_str and str(hud) in p2_str and "ass='" in p2_str and str(cov) in p2_str
    assert "-c:a copy" in p2_str




