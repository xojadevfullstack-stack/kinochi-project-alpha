"""SMM Video Clipper & Cinematic Red 9:16 Vertical Renderer (Slice 1)."""
from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
import textwrap
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)


def resolve_ffmpeg_bin() -> str:
    """Resolve FFmpeg binary from FFMPEG_PATH, PATH, or imageio-ffmpeg."""
    env_bin = (os.environ.get("FFMPEG_PATH") or "").strip()
    if env_bin and os.path.exists(env_bin):
        return env_bin
    if which_bin := shutil.which("ffmpeg"):
        return which_bin
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError("FFmpeg binary topilmadi. PATH yoki imageio-ffmpeg o'rnating.") from exc


def resolve_font_file(font_path: Optional[str] = None) -> Optional[str]:
    """Return the first existing bold TTF font file path."""
    if font_path and os.path.exists(font_path):
        return font_path
    return next((p for p in DEFAULT_FONT_CANDIDATES if os.path.exists(p)), None)


def escape_drawtext(text: str) -> str:
    """Escape special characters safely for FFmpeg drawtext single-quoted strings."""
    return (text or "").replace("\\", "\\\\").replace("'", "’").replace(":", "\\:").replace("%", "%%")


def compute_clip_window(
    total_duration_sec: float,
    duration_sec: float = 45.0,
    start_sec: Optional[float] = None,
    ratio: float = 0.35,
) -> Tuple[float, float]:
    """Compute a safe (start_sec, duration_sec) avoiding intros and ending credits."""
    if total_duration_sec <= 0 or duration_sec <= 0:
        raise ValueError("total_duration_sec and duration_sec must be positive")
    if start_sec is None:
        safe_start = total_duration_sec * max(0.15, min(0.75, ratio))
        clipped_dur = min(duration_sec, max(5.0, total_duration_sec * 0.85 - safe_start))
        return round(safe_start, 2), round(clipped_dur, 2)
    if start_sec < 0 or start_sec >= total_duration_sec:
        raise ValueError("start_sec out of valid range")
    return round(start_sec, 2), round(min(duration_sec, max(1.0, total_duration_sec - start_sec)), 2)


def _build_fg_blur_chain(
    blur_watermark: bool,
    blur_bottom_ad: bool,
    blur_boxes: Optional[List[Dict[str, Any]]] = None,
    max_zones: int = 4,
) -> Tuple[str, str]:
    """Build parameterized split+crop+boxblur+overlay filter chain for AI-detected or fallback zones."""
    zones = []
    if blur_boxes is not None:
        for b in blur_boxes[:max_zones]:
            if not isinstance(b, dict):
                continue
            try:
                x = max(0.0, min(0.95, float(b.get("x", 0.0))))
                y = max(0.0, min(0.95, float(b.get("y", 0.0))))
                w_v = min(float(b.get("w", 0.0)), 0.85, 1.0 - x)
                h_v = min(float(b.get("h", 0.0)), 0.45, 1.0 - y)
            except (TypeError, ValueError):
                continue
            if w_v >= 0.04 and h_v >= 0.04:
                c_rad = max(1, min(5, int(min(h_v, w_v) * 45)))
                l_rad = min(14, c_rad * 2 + 2)
                zones.append((f"{w_v:.3f}", f"{h_v:.3f}", f"{x:.3f}", f"{y:.3f}", f"{l_rad}:4:{c_rad}:2"))
        if not zones and blur_bottom_ad:
            zones.append(("0.56", "0.22", "0.22", "0.76", "16:5:8:3"))
    else:
        if blur_watermark:
            zones.append(("0.22", "0.14", "0.77", "0.02", "10:4:5:2"))
            zones.append(("0.24", "0.22", "0.01", "0.02", "12:4:5:2"))
            zones.append(("0.35", "0.24", "0.64", "0.74", "12:4:5:2"))
        if blur_bottom_ad:
            zones.append(("0.56", "0.22", "0.22", "0.76", "16:5:8:3"))
    zones = zones[:max_zones]
    if not zones:
        return "", "fg0"
    chain, cur = [], "fg0"
    for idx, (w_r, h_r, x_r, y_r, blur) in enumerate(zones):
        nxt = "fg" if idx == len(zones) - 1 else f"fg{idx + 1}"
        chain.append(
            f"[{cur}]split[m{idx}][z{idx}];"
            f"[z{idx}]crop=iw*{w_r}:ih*{h_r}:iw*{x_r}:ih*{y_r},boxblur={blur}[zb{idx}];"
            f"[m{idx}][zb{idx}]overlay=W*{x_r}:H*{y_r}[{nxt}]"
        )
        cur = nxt
    return ";".join(chain) + ";", cur


def build_cinematic_filter_complex(
    title: Optional[str] = None,
    movie_code: str = "",
    imdb_rating: Optional[float] = None,
    year: Optional[int] = None,
    bot_name: str = "Mediaplusbot",
    bot_username: str = "@MediaPlusOfficialBot",
    font_path: Optional[str] = None,
    copyright_shield: bool = False,
    show_title: bool = False,
    blur_watermark: bool = True,
    blur_bottom_ad: bool = False,
    low_ram: bool = False,
    blur_boxes: Optional[List[Dict[str, Any]]] = None,
    hook_text: Optional[str] = None,
    cover_duration_sec: float = 0.35,
    duration_sec: float = 28.0,
    wide_framing: bool = False,
    hide_overlay_text: bool = False,
) -> Tuple[str, str]:
    """Build 9:16 Cinematic Red FFmpeg filter_complex (1080x1920 standard or 720x1280 low_ram)."""
    font_file = resolve_font_file(font_path)
    font_opt = f"fontfile='{font_file.replace(chr(92), '/').replace(':', chr(92) + ':')}':" if font_file else ""
    if show_title and title:
        header_raw = f"{title} ({year})" if year else title
        header_text = "\n".join(textwrap.wrap(header_raw.upper(), width=24)[:2])
    else:
        header_text = bot_name.upper()
    safe_header = escape_drawtext(header_text)
    safe_code = escape_drawtext(f"KINO KODI: #{movie_code}")
    safe_bot = escape_drawtext(f"Telegram bot: {bot_username}")

    w, h = (720, 1280) if low_ram else (1080, 1920)
    pts_expr = "0.98*(PTS-STARTPTS)" if copyright_shield else "PTS-STARTPTS"
    if low_ram:
        decode_and_bg = (
            f"[0:v]setpts={pts_expr},fps=24,scale=720:-2:flags=bilinear,split=2[fg0][bg_in];"
            "[bg_in]scale=270:480:flags=fast_bilinear:force_original_aspect_ratio=increase,"
            "crop=270:480,boxblur=6:2,eq=brightness=-0.28,scale=720:1280:flags=bilinear[bg];"
        )
    else:
        decode_and_bg = (
            f"[0:v]setpts={pts_expr},split=2[fg_src][bg_src];"
            "[bg_src]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,boxblur=20:5,eq=brightness=-0.28[bg];"
            "[fg_src]scale=1080:-2:force_original_aspect_ratio=decrease[fg0];"
        )
    h_fs, r_fs, c_fs, b_fs = (34, 24, 35, 23) if low_ram else (50, 36, 52, 34)
    y_h, y_r, box_spec, y_c, y_b = (
        (68, 114, "x=80:y=912:w=560:h=78", 934, 1010)
        if low_ram
        else (102, 172, "x=120:y=1370:w=840:h=116", 1402, 1515)
    )

    rating_filter = ""
    if imdb_rating is not None and imdb_rating > 0:
        safe_rating = escape_drawtext(f"IMDb: {imdb_rating:.1f} / 10")
        rating_filter = (
            f",drawtext={font_opt}text='{safe_rating}':fontsize={r_fs}:"
            f"fontcolor=#F5C518:x=(w-text_w)/2:y={y_r}:shadowcolor=black@0.8:shadowx=2:shadowy=2"
        )

    blur_chain, fg_label = _build_fg_blur_chain(
        blur_watermark, blur_bottom_ad, blur_boxes=blur_boxes, max_zones=1 if low_ram else 4
    )
    shield_crop = "crop=iw*0.94:ih*0.94:iw*0.03:ih*0.03," if copyright_shield else ""
    fg_scale = "720:-2:flags=bilinear" if low_ram else "1080:-2:flags=lanczos"
    y_shift = 20 if wide_framing else (46 if low_ram else 70)
    zoom_crop = (
        ""
        if (wide_framing and low_ram)
        else (
            f"scale={fg_scale},"
            if wide_framing
            else f"crop=min(iw\\,ih*1.22):ih:(iw-ow)/2:0,scale={fg_scale},"
        )
    )
    fg_eq = "eq=contrast=1.08:saturation=1.15:brightness=0.02" if copyright_shield else "eq=contrast=1.06:saturation=1.12"
    text_chain = (
        ""
        if hide_overlay_text
        else (
            f",drawtext={font_opt}text='{safe_header}':fontsize={h_fs}:"
            f"fontcolor=white:x=(w-text_w)/2:y={y_h}:line_spacing=12:shadowcolor=black@0.85:shadowx=3:shadowy=3"
            f"{rating_filter}"
            f",drawbox={box_spec}:color=#E50914@0.95:t=fill"
            f",drawtext={font_opt}text='{safe_code}':fontsize={c_fs}:"
            f"fontcolor=white:x=(w-text_w)/2:y={y_c}:shadowcolor=black@0.4:shadowx=2:shadowy=2"
            f",drawtext={font_opt}text='{safe_bot}':fontsize={b_fs}:"
            f"fontcolor=#E5E7EB:x=(w-text_w)/2:y={y_b}:shadowcolor=black@0.8:shadowx=2:shadowy=2"
        )
    )
    vf = (
        f"{decode_and_bg}"
        f"{blur_chain}"
        f"[{fg_label}]{shield_crop}{zoom_crop}{fg_eq}[fg_pop];"
        f"[bg][fg_pop]overlay=(W-w)/2:(H-h)/2-{y_shift}"
        f"{text_chain}"
        "[vout]"
    )
    fade_out_st = max(0.5, float(duration_sec or 28.0) - 0.4)
    af_parts = [
        "asetpts=PTS-STARTPTS",
        "highpass=f=80",
        "loudnorm=I=-15:TP=-1.5:LRA=9",
        "aresample=48000",
        "afade=t=in:st=0:d=0.20",
        f"afade=t=out:st={fade_out_st:.2f}:d=0.4",
    ]
    if copyright_shield:
        af_parts.append("atempo=1.02")
    return vf, ",".join(af_parts)


def build_clip_cover_image(
    poster_bytes: bytes,
    output_path: str,
    movie_code: str = "",
    imdb_rating: Optional[float] = None,
    bot_name: str = "MEDIAPLUSBOT",
    bot_username: str = "@MediaPlusOfficialBot",
    low_ram: bool = True,
) -> Optional[str]:
    """Render a branded 9:16 cinema poster cover PNG for frame-0 thumbnail & intro hook."""
    if not poster_bytes:
        return None
    try:
        from io import BytesIO
        from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

        W, H = (720, 1280) if low_ram else (1080, 1920)
        s = 2 / 3 if low_ram else 1.0
        src = Image.open(BytesIO(poster_bytes)).convert("RGBA")
        scale_bg = max(W / max(1, src.width), H / max(1, src.height))
        bg = src.resize((int(src.width * scale_bg), int(src.height * scale_bg)), Image.Resampling.LANCZOS)
        left, top = (bg.width - W) // 2, (bg.height - H) // 2
        bg = bg.crop((left, top, left + W, top + H)).filter(ImageFilter.GaussianBlur(max(12, int(40 * s))))
        canvas = ImageEnhance.Brightness(bg).enhance(0.32).convert("RGBA")

        pw, ph = int(660 * s), int(990 * s)
        px, py = (W - pw) // 2, int(415 * s)
        card = src.resize((pw, ph), Image.Resampling.LANCZOS)
        mask = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, pw - 1, ph - 1], radius=int(32 * s), fill=255)
        canvas.paste(card, (px, py), mask)

        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle([px, py, px + pw - 1, py + ph - 1], radius=int(32 * s), outline=(229, 9, 20, 200), width=max(2, int(3 * s)))
        font_file = next(
            (p for p in ("backend/app/assets/fonts/Montserrat-ExtraBold.ttf", "backend/app/assets/fonts/Montserrat-Bold.ttf") if os.path.exists(p)),
            resolve_font_file(),
        )
        _f = lambda sz: ImageFont.truetype(font_file, max(12, int(sz * s))) if font_file else ImageFont.load_default()  # noqa: E731

        def _text(txt: str, y_px: int, font: Any, fill: Tuple[int, int, int, int]) -> None:
            bx = draw.textbbox((0, 0), txt, font=font)
            tx = (W - (bx[2] - bx[0])) // 2
            draw.text((tx + 2, y_px + 2), txt, font=font, fill=(0, 0, 0, 210))
            draw.text((tx, y_px), txt, font=font, fill=fill)

        f_br = _f(34)
        m1w = draw.textbbox((0, 0), "MEDIA", font=f_br)[2]
        draw.text((int(80 * s), int(120 * s)), "MEDIA", font=f_br, fill=(255, 255, 255, 245))
        draw.text((int(80 * s) + m1w + 2, int(120 * s)), "PLUS", font=f_br, fill=(229, 9, 20, 255))
        if imdb_rating and imdb_rating > 0:
            import math
            rx0, ry0, rx1, ry1 = W - int(265 * s), int(112 * s), W - int(80 * s), int(172 * s)
            draw.rounded_rectangle([rx0, ry0, rx1, ry1], radius=int(18 * s), fill=(14, 17, 26, 220), outline=(245, 197, 24, 165), width=2)
            scx, scy, sr = rx0 + int(36 * s), (ry0 + ry1) // 2, int(13 * s)
            pts = [(scx + (sr if i % 2 == 0 else sr * 0.42) * math.cos(-math.pi / 2 + i * math.pi / 5),
                    scy + (sr if i % 2 == 0 else sr * 0.42) * math.sin(-math.pi / 2 + i * math.pi / 5)) for i in range(10)]
            draw.polygon(pts, fill=(245, 197, 24, 255))
            draw.text((rx0 + int(62 * s), ry0 + int(14 * s)), f"{imdb_rating:.1f}", font=f_br, fill=(245, 197, 24, 255))
        bx0, by0, bw, bh = int(150 * s), int(1480 * s), W - int(300 * s), int(118 * s)
        draw.rounded_rectangle([bx0, by0, bx0 + bw, by0 + bh], radius=int(24 * s), fill=(229, 9, 20, 245))
        _text(f"KINO KODI: #{movie_code}", by0 + int(28 * s), _f(52), (255, 255, 255, 255))
        _text(f"To'liq o'zbek tilida: {bot_username}", int(1630 * s), _f(32), (235, 238, 245, 255))

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        canvas.convert("RGB").save(output_path, format="PNG")
        return output_path
    except Exception:
        return None


def render_scene_hud_png(
    title: Optional[str],
    year: Optional[int],
    imdb_rating: Optional[float],
    movie_code: str,
    bot_username: str,
    out_path: str,
    hook_text: str = "",
    size: tuple[int, int] = (720, 1280),
) -> str:
    """Render Scene Image-2 HUD overlay directly at target size to minimize RGBA peak RAM."""
    import math
    from PIL import Image, ImageDraw, ImageFont

    w, h = size if (size and size[0] > 0 and size[1] > 0) else (720, 1280)
    s = w / 1080.0
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    top_h = max(1, int(435 * s))
    bot_y0 = int(1340 * s)
    bot_span = max(1.0, 270.0 * s)
    for y in range(top_h):
        draw.line([(0, y), (w, y)], fill=(6, 8, 14, int(198 * (1.0 - y / float(top_h)))))
    for y in range(bot_y0, h):
        draw.line([(0, y), (w, y)], fill=(6, 8, 14, int(228 * min(1.0, (y - bot_y0) / bot_span))))

    def _f(sz: int, style: str = "bold"):
        fname = {
            "extra": "Montserrat-ExtraBold.ttf",
            "semi": "Montserrat-SemiBold.ttf",
        }.get(style, "Montserrat-Bold.ttf")
        p = os.path.join("backend", "app", "assets", "fonts", fname)
        fp = p if os.path.exists(p) else resolve_font_file()
        return ImageFont.truetype(fp, max(10, int(sz * s))) if fp else ImageFont.load_default()

    f_br, f_rt, f_hk, f_code, f_bot = _f(33), _f(31), _f(43, "extra"), _f(46, "extra"), _f(31, "semi")
    m1 = draw.textbbox((0, 0), "MEDIA", font=f_br)[2]
    draw.text((int(81 * s), int(108 * s)), "MEDIA", font=f_br, fill=(255, 255, 255, 235))
    draw.text((int(81 * s) + m1 + max(2, int(3 * s)), int(108 * s)), "PLUS", font=f_br, fill=(229, 9, 20, 255))
    if imdb_rating and imdb_rating > 0:
        sx, sy, r = w - int(243 * s), int(126 * s), max(5, int(13 * s))
        pts = [
            (sx + (r if i % 2 == 0 else r * 0.42) * math.cos(-math.pi / 2 + i * math.pi / 5),
             sy + (r if i % 2 == 0 else r * 0.42) * math.sin(-math.pi / 2 + i * math.pi / 5))
            for i in range(10)
        ]
        draw.polygon(pts, fill=(245, 197, 24, 255))
        draw.text((w - int(216 * s), int(108 * s)), f"IMDb {imdb_rating:.1f}", font=f_rt, fill=(245, 197, 24, 255))

    hk_clean = re.sub(r"\s+", " ", (hook_text or "").strip()).upper()
    if hk_clean:
        hk_lines = textwrap.wrap(hk_clean, width=32)[:2]
        sh_off = max(1, int(3 * s))
        for idx_l, ln in enumerate(hk_lines):
            bx = draw.textbbox((0, 0), ln, font=f_hk)
            tx = (w - (bx[2] - bx[0])) // 2
            y_px = int((201 + idx_l * 60) * s)
            col = (255, 255, 255, 255) if idx_l == 0 or len(hk_lines) == 1 else (229, 9, 20, 255)
            draw.text((tx + sh_off, y_px + sh_off), ln, font=f_hk, fill=(0, 0, 0, 215))
            draw.text((tx, y_px), ln, font=f_hk, fill=col)

    pad_x = int(180 * s)
    draw.rounded_rectangle([pad_x, int(1506 * s), w - pad_x, int(1614 * s)], radius=max(8, int(26 * s)), fill=(229, 9, 20, 245))
    code_txt = f"KINO KODI: #{movie_code}"
    cw = draw.textbbox((0, 0), code_txt, font=f_code)[2]
    draw.text(((w - cw) // 2, int(1532 * s)), code_txt, font=f_code, fill=(255, 255, 255, 255))
    bot_txt = f"Telegram bot: {bot_username}"
    btw = draw.textbbox((0, 0), bot_txt, font=f_bot)[2]
    draw.text(((w - btw) // 2, int(1640 * s)), bot_txt, font=f_bot, fill=(229, 231, 235, 245))

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    return out_path


def _ass_ts_scene(sec: float) -> str:
    sec = max(0.0, float(sec))
    return f"{int(sec // 3600)}:{int((sec % 3600) // 60):02d}:{sec % 60:05.2f}"


_SUBTITLE_BAD_SCRIPT_RE = re.compile(r"[\u0590-\u06ff\u0750-\u077f\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")
_SUBTITLE_HALLUCINATION_RE = re.compile(
    r"(?:"
    r"tomosha\s+qilganingiz\s+uchun\s+rahmat|"
    r"e['ʻ’]?tiboringiz\s+uchun\s+rahmat|"
    r"thank\s+you\s+for\s+watching|"
    r"thanks\s+for\s+watching|"
    r"спасибо\s+за\s+просмотр|"
    r"subtitr|субтитр|dimatorzok|перевод|müzik|muzik|"
    r"^\s*(?:fu|yuck|music|applause|laughter|sigh)\s*[!.?…]*\s*$"
    r")",
    re.IGNORECASE,
)


def is_hallucinated_subtitle(text: str) -> bool:
    """Return True for non-Uzbek scripts (Arabic/Persian/CJK) and known Whisper hallucinations."""
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if not clean or _SUBTITLE_BAD_SCRIPT_RE.search(clean) or _SUBTITLE_HALLUCINATION_RE.search(clean):
        return True
    return len(re.findall(r"[A-Za-zА-Яа-яЎҒҚҲўғқҳЁё]", clean)) < 2


def build_scene_uz_ass(
    context_hook: str,
    dialog_phrases: List[Tuple[float, float, str]],
    clip_dur: float,
    out_ass: str,
    cover_offset: float = 0.12,
    pts_scale: float = 1.0,
) -> str:
    """Write ASS overlay with clean top story context (no red box) and Uzbek spoken dialogue captions."""
    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: ContextHook,Montserrat,42,&H00FFFFFF,&H00FFFFFF,&H00080A10,&H80000000,1,0,0,0,100,100,0.3,0,1,3.2,2.2,8,70,70,255,1\n"
        "Style: SceneSub,Montserrat,46,&H00FFFFFF,&H001409E5,&H00080A10,&H90000000,1,0,0,0,100,100,0.4,0,1,3.8,2.2,2,65,65,455,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    clean_ctx = re.sub(r"\s+", " ", (context_hook or "").strip())
    if clean_ctx:
        wrapped = r"\N".join(textwrap.wrap(clean_ctx, width=32)[:2])
        st_ctx = _ass_ts_scene(max(0.0, cover_offset))
        en_ctx = _ass_ts_scene(max(cover_offset + 0.5, clip_dur))
        lines.append(f"Dialogue: 1,{st_ctx},{en_ctx},ContextHook,,0,0,0,,{wrapped}\n")

    max_time = max(cover_offset + 0.4, float(clip_dur) * pts_scale)
    for sp_st, sp_en, raw_txt in dialog_phrases or []:
        txt = re.sub(r"\s+", " ", (raw_txt or "").strip()).strip("—–- ")
        if not txt or is_hallucinated_subtitle(txt):
            continue
        st = max(cover_offset, float(sp_st) * pts_scale - 0.05)
        en = min(max_time, max(st + 0.35, float(sp_en) * pts_scale))
        if st >= max_time:
            continue
        wrapped_lines = textwrap.wrap(txt.upper(), width=28) or [txt.upper()]
        chunks = [wrapped_lines[i : i + 2] for i in range(0, len(wrapped_lines), 2)]
        total_w = sum(max(1, len(" ".join(c))) for c in chunks)
        cur_t = st
        for idx, chunk in enumerate(chunks):
            share = max(0.35, (en - st) * (max(1, len(" ".join(chunk))) / total_w))
            c_en = en if idx == len(chunks) - 1 else min(en, cur_t + share)
            lines.append(f"Dialogue: 0,{_ass_ts_scene(cur_t)},{_ass_ts_scene(c_en)},SceneSub,,0,0,0,,{r'\N'.join(chunk)}\n")
            cur_t = c_en
            if cur_t >= en:
                break

    os.makedirs(os.path.dirname(os.path.abspath(out_ass)), exist_ok=True)
    with open(out_ass, "w", encoding="utf-8") as f:
        f.writelines(lines)
    return out_ass


def _trim_os_memory() -> None:
    """Reclaim freed Python/OpenCV heap back to Linux kernel on memory-constrained containers."""
    import gc

    gc.collect()
    if os.name == "posix":
        try:
            import ctypes

            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:
            pass


def _run_ffmpeg_render(cmd: List[str], render_timeout: float, check_audio_track: bool = True) -> None:
    """Execute FFmpeg render subprocess with low CPU priority and fail-closed audio track verification."""
    run_kwargs: Dict[str, Any] = {"capture_output": True, "text": True, "timeout": render_timeout}
    if os.name != "nt" and hasattr(os, "nice"):
        run_kwargs["preexec_fn"] = lambda: os.nice(15)
    try:
        proc = subprocess.run(cmd, **run_kwargs)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"FFmpeg render timed out after {render_timeout:.0f}s") from exc
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg render failed: {proc.stderr[-600:]}")
    if check_audio_track and "Output #0" in (proc.stderr or ""):
        _in_part, out_part = proc.stderr.split("Output #0", 1)
        if "Audio:" not in out_part:
            raise RuntimeError("FFmpeg render produced silent output (no audio track)")


def render_vertical_clip(
    input_path: str,
    output_path: str,
    title: Optional[str] = None,
    movie_code: str = "",
    start_sec: float = 0.0,
    duration_sec: float = 45.0,
    imdb_rating: Optional[float] = None,
    year: Optional[int] = None,
    bot_name: str = "Mediaplusbot",
    bot_username: str = "@MediaPlusOfficialBot",
    copyright_shield: bool = False,
    show_title: bool = False,
    blur_watermark: bool = True,
    blur_bottom_ad: bool = False,
    low_ram: bool = False,
    blur_boxes: Optional[List[Dict[str, Any]]] = None,
    cover_image_path: Optional[str] = None,
    cover_duration_sec: float = 0.12,
    hook_text: Optional[str] = None,
    ass_path: Optional[str] = None,
    hud_image_path: Optional[str] = None,
    wide_framing: bool = False,
) -> str:
    """Cut segment from input_path and render 9:16 vertical MP4 to output_path."""
    ffmpeg = resolve_ffmpeg_bin()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    use_hud = bool(hud_image_path and os.path.exists(hud_image_path))
    vf, af = build_cinematic_filter_complex(
        title=title, movie_code=movie_code, imdb_rating=imdb_rating,
        year=year, bot_name=bot_name, bot_username=bot_username,
        copyright_shield=copyright_shield, show_title=show_title,
        blur_watermark=blur_watermark, blur_bottom_ad=blur_bottom_ad,
        low_ram=low_ram, blur_boxes=blur_boxes,
        hook_text=hook_text, cover_duration_sec=cover_duration_sec, duration_sec=duration_sec,
        wide_framing=wide_framing, hide_overlay_text=use_hud,
    )
    has_ass = bool(ass_path and os.path.exists(ass_path))
    has_cover = bool(cover_image_path and os.path.exists(cover_image_path) and cover_duration_sec > 0)
    decode_opts = (
        ["-threads", "1", "-filter_threads", "1", "-filter_complex_threads", "1", "-probesize", "500000", "-analyzeduration", "500000"]
        if low_ram
        else []
    )
    encode_opts = (
        [
            "-threads", "1", "-preset", "ultrafast", "-crf", "26",
            "-x264-params", "rc-lookahead=4:sync-lookahead=0:ref=1:bframes=0",
            "-max_muxing_queue_size", "128",
        ]
        if low_ram
        else ["-preset", "veryfast", "-crf", "23"]
    )
    render_timeout = max(30.0, float(os.getenv("SMM_RENDER_TIMEOUT_SEC", "540")))
    if low_ram:
        _trim_os_memory()

    if low_ram and (use_hud or has_ass or has_cover) and vf.endswith("[vout]"):
        import uuid

        p1_opts = [
            "-threads", "1", "-preset", "ultrafast", "-crf", "22",
            "-x264-params", "rc-lookahead=4:sync-lookahead=0:ref=1:bframes=0",
            "-max_muxing_queue_size", "128",
        ]
        base_tmp = f"{output_path}.p1.{uuid.uuid4().hex[:8]}.mp4"
        try:
            cmd1 = [
                ffmpeg, "-y", *decode_opts, "-ss", str(start_sec), "-t", str(duration_sec), "-i", input_path,
                "-filter_complex", vf, "-map", "[vout]", "-map", "0:a?", "-af", af,
                "-c:v", "libx264", *p1_opts, "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", base_tmp,
            ]
            _run_ffmpeg_render(cmd1, render_timeout, check_audio_track=True)
            _trim_os_memory()

            extra_inputs: List[str] = []
            next_idx = 1
            cur_lbl = "0:v"
            p2_steps: List[str] = []
            if use_hud:
                p2_steps.append(f"[{next_idx}:v]scale=720:1280:flags=fast_bilinear[hud];[{cur_lbl}][hud]overlay=0:0[vhud]")
                cur_lbl = "vhud"
                extra_inputs.extend(["-i", hud_image_path])  # type: ignore[arg-type]
                next_idx += 1
            if has_ass:
                ass_esc = ass_path.replace("\\", "/").replace(":", "\\:")  # type: ignore[union-attr]
                fonts_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend", "app", "assets", "fonts")
                fonts_opt = f":fontsdir='{fonts_dir.replace(chr(92), '/').replace(':', chr(92) + ':')}'" if os.path.isdir(fonts_dir) else ""
                p2_steps.append(f"[{cur_lbl}]ass='{ass_esc}'{fonts_opt}[vsub]")
                cur_lbl = "vsub"
            if has_cover:
                p2_steps.append(
                    f"[{next_idx}:v]scale=720:1280:flags=fast_bilinear,format=yuv420p[cov];"
                    f"[{cur_lbl}][cov]overlay=0:0:enable='lt(t,{cover_duration_sec:.2f})':eof_action=pass[vout]"
                )
                cur_lbl = "vout"
                extra_inputs.extend(["-loop", "1", "-t", f"{cover_duration_sec:.2f}", "-i", cover_image_path])  # type: ignore[arg-type]
            else:
                p2_steps[-1] = p2_steps[-1][: p2_steps[-1].rfind("[")] + "[vout]"
            vf2 = ";".join(p2_steps)
            cmd2 = [
                ffmpeg, "-y", *decode_opts, "-i", base_tmp, *extra_inputs,
                "-filter_complex", vf2, "-map", "[vout]", "-map", "0:a?",
                "-c:v", "libx264", *encode_opts, "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-movflags", "+faststart", output_path,
            ]
            _run_ffmpeg_render(cmd2, render_timeout, check_audio_track=True)
        finally:
            if os.path.exists(base_tmp):
                try:
                    os.remove(base_tmp)
                except OSError:
                    pass
    else:
        extra_inputs = []
        next_idx = 1
        if use_hud and vf.endswith("[vout]"):
            w, h = (720, 1280) if low_ram else (1080, 1920)
            s_flags = ":flags=fast_bilinear" if low_ram else ""
            vf = vf[: -len("[vout]")] + f"[vpre_hud];[{next_idx}:v]scale={w}:{h}{s_flags}[hud];[vpre_hud][hud]overlay=0:0[vout]"
            extra_inputs.extend(["-i", hud_image_path])  # type: ignore[arg-type]
            next_idx += 1
        if has_ass and vf.endswith("[vout]"):
            ass_esc = ass_path.replace("\\", "/").replace(":", "\\:")  # type: ignore[union-attr]
            fonts_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend", "app", "assets", "fonts")
            fonts_opt = f":fontsdir='{fonts_dir.replace(chr(92), '/').replace(':', chr(92) + ':')}'" if os.path.isdir(fonts_dir) else ""
            vf = vf[: -len("[vout]")] + f"[vpre_sub];[vpre_sub]ass='{ass_esc}'{fonts_opt}[vout]"
        if has_cover and vf.endswith("[vout]"):
            w, h = (720, 1280) if low_ram else (1080, 1920)
            s_flags = ":flags=fast_bilinear" if low_ram else ""
            vf = (
                vf[: -len("[vout]")]
                + f"[vbase];[{next_idx}:v]scale={w}:{h}{s_flags},format=yuv420p[cov];[vbase][cov]overlay=0:0:enable='lt(t,{cover_duration_sec:.2f})':eof_action=pass[vout]"
            )
            extra_inputs.extend(["-loop", "1", "-t", f"{cover_duration_sec:.2f}", "-i", cover_image_path])  # type: ignore[arg-type]
        cmd = [
            ffmpeg, "-y", *decode_opts, "-ss", str(start_sec), "-t", str(duration_sec), "-i", input_path, *extra_inputs,
            "-filter_complex", vf, "-map", "[vout]", "-map", "0:a?", "-af", af,
            "-c:v", "libx264", *encode_opts, "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", output_path,
        ]
        _run_ffmpeg_render(cmd, render_timeout, check_audio_track=True)
    if os.path.exists(output_path):
        _verify_audible_audio_track(ffmpeg, output_path)
    return output_path


def _verify_audible_audio_track(ffmpeg: str, video_path: str, min_max_db: float = -65.0) -> None:
    """Fail closed when rendered clip lacks an audio stream or contains pure silence."""
    probe = subprocess.run(
        [ffmpeg, "-i", video_path, "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        timeout=25.0,
    )
    stderr = probe.stderr or ""
    m_max = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)
    if not m_max:
        raise RuntimeError("Rendered clip has no audible audio track")
    if float(m_max.group(1)) <= min_max_db:
        raise RuntimeError(f"Rendered clip audio is silent (max_volume={m_max.group(1)} dB)")


def parse_mp4_moov_end(buf: bytes) -> Optional[int]:
    """Return byte end offset (moov_start + moov_size) if an MP4 'moov' header exists in buf."""
    idx = buf.find(b"moov")
    if idx < 4:
        return None
    size = struct.unpack(">I", buf[idx - 4 : idx])[0]
    if size == 1 and len(buf) >= idx + 12:
        size = struct.unpack(">Q", buf[idx + 4 : idx + 12])[0]
    return (idx - 4) + size if size >= 8 else None


def _find_all_track_offsets(buf: bytes, ratio: float) -> List[int]:
    """Collect chunk byte offsets at ratio across all substantial stco/co64 tracks in moov."""
    clamped = max(0.0, min(1.0, ratio))
    entries: List[Tuple[int, int]] = []
    for atom, fmt, size in ((b"stco", "I", 4), (b"co64", "Q", 8)):
        search_pos = 0
        while True:
            idx = buf.find(atom, search_pos)
            if idx == -1 or len(buf) < idx + 12:
                break
            cnt = struct.unpack(">I", buf[idx + 8 : idx + 12])[0]
            if cnt > 0 and len(buf) >= idx + 12 + cnt * size:
                pos = min(cnt - 1, max(0, int(cnt * clamped)))
                off = struct.unpack(f">{fmt}", buf[idx + 12 + pos * size : idx + 12 + (pos + 1) * size])[0]
                entries.append((cnt, off))
            search_pos = idx + 4
    if not entries:
        return []
    max_cnt = max(c for c, _ in entries)
    min_cnt = max(1, max_cnt // 20) if max_cnt >= 20 else 1
    return [off for cnt, off in entries if cnt >= min_cnt]


def find_mp4_chunk_offset_for_ratio(buf: bytes, ratio: float) -> Optional[int]:
    """Read MP4 stco/co64 chunk table from moov buffer and return exact byte offset for ratio."""
    offs = _find_all_track_offsets(buf, ratio)
    return min(offs) if offs else None


def compute_sparse_chunk_mb(
    total_size: int,
    total_duration: float,
    clip_duration: float = 45.0,
    headroom_sec: float = 45.0,
    min_mb: int = 30,
    max_mb: int = 65,
) -> int:
    """Estimate safe sparse download window (MB) so VBR 1080p clips never hit sparse zero holes."""
    if total_size <= 0 or total_duration <= 0:
        return min_mb
    bytes_per_sec = float(total_size) / max(60.0, float(total_duration))
    needed_bytes = bytes_per_sec * (max(15.0, float(clip_duration)) + max(15.0, float(headroom_sec))) * 1.65
    est_mb = int((needed_bytes / (1024 * 1024)) + 4.0)
    return max(min_mb, min(max_mb, est_mb))


def compute_sparse_byte_range(
    moov_source: bytes,
    total_size: int,
    total_duration: float,
    target_ratio: float = 0.35,
    clip_duration: float = 45.0,
    headroom_sec: float = 45.0,
    chunk_mb: Optional[int] = None,
    head_len: int = 4 * 1024 * 1024,
    max_mb: int = 75,
) -> Tuple[int, int]:
    """Compute (mid_offset, mid_bytes) using MP4 stco/co64 start & scan+clip end offsets."""
    est_mb = chunk_mb if chunk_mb is not None else compute_sparse_chunk_mb(
        total_size=total_size,
        total_duration=total_duration,
        clip_duration=clip_duration,
        headroom_sec=headroom_sec,
        max_mb=max_mb,
    )
    est_bytes = est_mb * 1024 * 1024
    exact_start = find_mp4_chunk_offset_for_ratio(moov_source, target_ratio)
    base_offset = (exact_start - 2 * 1024 * 1024) if exact_start else int(total_size * target_ratio)

    need_bytes = est_bytes
    if chunk_mb is None:
        end_delta = (
            (max(15.0, float(clip_duration)) + max(15.0, float(headroom_sec))) / float(total_duration)
            if total_duration > 0
            else 0.04
        )
        end_ratio = min(0.99, max(target_ratio + 0.01, target_ratio + end_delta))
        end_offs = [c for c in _find_all_track_offsets(moov_source, end_ratio) if c > base_offset]
        exact_end = max([c for c in end_offs if (c - base_offset) <= max_mb * 1024 * 1024], default=(max(end_offs) if end_offs else None))
        if exact_end and exact_end > base_offset:
            need_bytes = max(est_bytes, (exact_end - base_offset) + 2 * 1024 * 1024)
        need_bytes = min(max_mb * 1024 * 1024, need_bytes)

    mid_bytes = min(total_size, need_bytes)
    mid_offset = max(head_len, min(max(0, total_size - mid_bytes), base_offset))
    return mid_offset, mid_bytes


async def download_sparse_clip_source(
    client: Any,
    storage_msg: Any,
    dest_path: str,
    target_ratio: float = 0.35,
    chunk_mb: Optional[int] = None,
    clip_duration: float = 45.0,
) -> Tuple[str, float]:
    """Download header + moov + exact stco-aligned mid chunk into a sparse file."""
    doc = getattr(getattr(storage_msg, "media", None), "document", None)
    if not doc:
        raise ValueError("Storage message has no document media")

    total_size = int(getattr(doc, "size", 0) or 0)
    total_duration = float(getattr(next((a for a in (doc.attributes or []) if hasattr(a, "duration")), None), "duration", 0.0) or 0.0)
    eff_chunk_mb = chunk_mb if chunk_mb is not None else compute_sparse_chunk_mb(
        total_size=total_size,
        total_duration=total_duration,
        clip_duration=clip_duration,
    )
    if total_size <= eff_chunk_mb * 1024 * 1024:
        await client.download_media(storage_msg, file=dest_path)
        return dest_path, total_duration

    async def _fetch(offset: int, limit: int) -> bytearray:
        buf = bytearray()
        async for chunk in client.iter_download(storage_msg.media, offset=offset, request_size=1024 * 1024):
            buf.extend(chunk)
            if len(buf) >= limit:
                break
        return buf

    head_buf = await _fetch(0, 4 * 1024 * 1024)
    if b"moov" in head_buf:
        moov_end = parse_mp4_moov_end(bytes(head_buf))
        target_head = min(total_size, 24 * 1024 * 1024, (moov_end + 4096) if moov_end else 0)
        if target_head > len(head_buf):
            head_buf.extend(await _fetch(len(head_buf), target_head - len(head_buf)))
    end_buf, end_offset = bytearray(), 0
    if b"moov" not in head_buf:
        end_offset = max(0, total_size - 10 * 1024 * 1024)
        end_buf = await _fetch(end_offset, 10 * 1024 * 1024)
        if b"moov" not in end_buf and total_size > 10 * 1024 * 1024:
            end_offset = max(0, total_size - 20 * 1024 * 1024)
            end_buf = await _fetch(end_offset, 20 * 1024 * 1024)

    moov_source = bytes(head_buf) if b"moov" in head_buf else bytes(end_buf)
    mid_offset, mid_bytes = compute_sparse_byte_range(
        moov_source=moov_source,
        total_size=total_size,
        total_duration=total_duration,
        target_ratio=target_ratio,
        clip_duration=clip_duration,
        chunk_mb=chunk_mb,
        head_len=len(head_buf),
    )

    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    with open(dest_path, "wb") as f:
        f.write(head_buf)
    if os.name == "nt":
        subprocess.run(["fsutil", "sparse", "setflag", dest_path], capture_output=True)
    with open(dest_path, "r+b") as f:
        f.seek(mid_offset)
        written = 0
        async for chunk in client.iter_download(storage_msg.media, offset=mid_offset, request_size=1024 * 1024):
            f.write(chunk)
            written += len(chunk)
            if written >= mid_bytes:
                break
        if end_buf:
            f.seek(end_offset)
            f.write(end_buf)
    return dest_path, total_duration
