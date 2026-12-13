import os
import re
import time
import json
import base64
import tempfile
import asyncio
try:
    import cv2  # type: ignore
except Exception:  # pragma: no cover - optional on headless slim containers without libglib
    cv2 = None
import numpy as np
import httpx
from typing import List, Dict, Any, Optional

_DOWNLOAD_TIMEOUT_SEC = 45.0
_DECODE_TIMEOUT_SEC = 25.0
_BASE_CANDIDATE_SECONDS: tuple[int, ...] = (175, 145, 120, 95, 75, 65, 85, 55, 45, 35, 25, 20, 15, 10, 5)
_PROGRESSIVE_MAX_BYTES = 24 * 1024 * 1024


def _extract_doc_duration(doc: Any) -> int:
    """Extract duration in seconds from Telegram Document attributes if present."""
    for attr in (getattr(doc, "attributes", None) or ()):
        dur = getattr(attr, "duration", None)
        if isinstance(dur, (int, float)) and dur > 0:
            return int(dur)
    return 0


def _select_candidate_seconds(
    total_size: Optional[int],
    written_bytes: int,
    duration_sec: int = 0,
) -> List[int]:
    """Keep candidate seek seconds inside the downloaded prefix to avoid sparse-hole timeouts."""
    base = list(_BASE_CANDIDATE_SECONDS)
    if not total_size or total_size <= 0 or written_bytes >= total_size:
        return base
    if duration_sec > 0:
        est_sec = int(duration_sec * (written_bytes / max(total_size, 1)))
    else:
        est_sec = max(15, int(written_bytes / 180_000))
    max_safe_sec = max(15, int(est_sec * 0.85))
    filtered = [s for s in base if s <= max_safe_sec]
    return filtered if filtered else [15, 10, 5]

def is_frame_valid(frame: np.ndarray, min_brightness: float = 15.0, min_laplacian_var: float = 30.0) -> bool:
    """Checks if a frame is not solid black, solid color, or overly blurred."""
    if frame is None or frame.size == 0:
        return False
    if cv2 is None:
        mean_val = float(np.mean(frame))
        return min_brightness <= mean_val <= 250.0 and float(np.std(frame)) >= 5.0
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    mean_val = float(np.mean(gray))
    if mean_val < min_brightness or mean_val > 250.0:
        return False
    var_val = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return var_val >= min_laplacian_var

def parse_vision_response(raw_text: str) -> Dict[str, Any]:
    """Parses JSON response from Gemini Vision, with regex fallback if truncated."""
    cleaned = raw_text.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned)
    if match:
        cleaned = match.group(1).strip()
    else:
        brace_match = re.search(r"(\{[\s\S]*\})", cleaned)
        if brace_match:
            cleaned = brace_match.group(1).strip()
    try:
        data = json.loads(cleaned)
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object")
        return {
            "is_match": bool(data.get("is_match", False)),
            "confidence": str(data.get("confidence", "LOW")).upper(),
            "detected_title": str(data.get("detected_title", "")),
            "detected_season": data.get("detected_season"),
            "detected_episode": data.get("detected_episode"),
            "reason": str(data.get("reason", ""))
        }
    except Exception as e:
        m_match = re.search(r'"is_match"\s*:\s*(true|false)', raw_text, re.IGNORECASE)
        m_conf = re.search(r'"confidence"\s*:\s*"([^"]+)"', raw_text, re.IGNORECASE)
        m_title = re.search(r'"detected_title"\s*:\s*"([^"]+)"', raw_text)
        m_s = re.search(r'"detected_season"\s*:\s*(\d+|null)', raw_text)
        m_e = re.search(r'"detected_episode"\s*:\s*(\d+|null)', raw_text)
        m_r = re.search(r'"reason"\s*:\s*"([^"\n\r]*)', raw_text)
        if m_title:
            return {
                "is_match": bool(m_match and m_match.group(1).lower() == "true"),
                "confidence": (m_conf.group(1).upper() if m_conf else "MEDIUM"),
                "detected_title": m_title.group(1).strip(),
                "detected_season": int(m_s.group(1)) if (m_s and m_s.group(1).isdigit()) else None,
                "detected_episode": int(m_e.group(1)) if (m_e and m_e.group(1).isdigit()) else None,
                "reason": m_r.group(1).strip() if m_r else "Extracted via regex fallback"
            }
        return {
            "is_match": False,
            "confidence": "LOW",
            "detected_title": "",
            "detected_season": None,
            "detected_episode": None,
            "reason": f"JSON parse error: {e}. Raw: {raw_text[:200]}"
        }

def _extract_non_thought_text(res_json: Dict[str, Any]) -> str:
    """Return final non-thought text part from Gemini or Gemma 4 JSON response."""
    parts = res_json.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    texts = [str(p.get("text", "")) for p in parts if isinstance(p, dict) and p.get("text") and not p.get("thought")]
    if texts:
        return texts[-1]
    if parts and isinstance(parts[0], dict):
        return str(parts[0].get("text", ""))
    return ""


class VideoVerifier:
    def __init__(self, api_key: Optional[str] = None, model_name: str = "gemini-3.5-flash-lite"):
        if not api_key:
            from dotenv import load_dotenv
            load_dotenv("backend/.env")
            load_dotenv()
        self._explicit_api_key = (api_key or "").strip()
        from app.core.gemini_keys import resolve_gemini_keys

        keys = resolve_gemini_keys("vision", api_key=self._explicit_api_key)
        self.api_key = keys[0] if keys else ""
        self.model_name = model_name
        self.fallback_model = "gemini-3.1-flash-lite"
        self.extra_fallback_models = (
            "gemini-flash-lite-latest",
            "gemini-3-flash-preview",
            "gemma-4-26b-a4b-it",
            "gemma-4-31b-it",
        )

    def _get_endpoint_url(self, model: str, api_key: Optional[str] = None) -> str:
        key = (api_key or self.api_key or "").strip()
        return f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"

    async def extract_frames_from_message(
        self,
        client: Any,
        message: Any,
        num_frames: int = 3,
        chunk_size_mb: int = 20,
        return_metadata: bool = False
    ) -> Any:
        """Fast streaming download of partial video chunk from Telegram and keyframe extraction.
        Supports sparse moov atom stitching for MP4 files and native format detection for MKV.
        Extracts up to num_frames distinct non-black frames across different opening timestamps."""
        if not message or not message.media:
            return [] if not return_metadata else []
        
        frames_b64: List[str] = []
        frames_meta: List[Dict[str, Any]] = []
        doc = getattr(message.media, "document", None) if hasattr(message.media, "document") else None
        mime = getattr(doc, "mime_type", "") if doc else ""
        is_mkv = "matroska" in mime or "webm" in mime
        file_suffix = ".mkv" if is_mkv else ".mp4"
        duration_sec = _extract_doc_duration(doc)
        total_size_hint = getattr(doc, "size", None) if doc else None

        with tempfile.NamedTemporaryFile(suffix=file_suffix, delete=False) as tmp:
            tmp_path = tmp.name

        def _extract_frames_sync(current_written: int) -> tuple[List[str], List[Dict[str, Any]]]:
            out_b64: List[str] = []
            out_meta: List[Dict[str, Any]] = []
            relaxed_pool: List[tuple[int, str]] = []
            if cv2 is None:
                return out_b64, out_meta

            def _encode_frame(frame: np.ndarray) -> str:
                h, w = frame.shape[:2]
                if w > 720:
                    frame = cv2.resize(frame, (720, int(h * (720 / w))))
                _, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                return base64.b64encode(buffer).decode("utf-8")

            cap = cv2.VideoCapture(tmp_path)
            try:
                fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
                if fps <= 0 or fps > 120:
                    fps = 24.0
                candidate_seconds = _select_candidate_seconds(total_size_hint, current_written, duration_sec)
                seen_seconds: list[int] = []
                for sec in candidate_seconds:
                    if any(abs(sec - s) < 4 for s in seen_seconds):
                        continue
                    cap.set(cv2.CAP_PROP_POS_FRAMES, int(sec * fps))
                    ret, frame = cap.read()
                    if not ret or frame is None:
                        continue
                    if is_frame_valid(frame):
                        seen_seconds.append(sec)
                        b64_str = _encode_frame(frame)
                        out_b64.append(b64_str)
                        out_meta.append({"second": sec, "timecode": f"{sec//60:02d}:{sec%60:02d}", "b64": b64_str})
                        if len(out_b64) >= num_frames:
                            break
                    elif len(relaxed_pool) < num_frames and is_frame_valid(frame, min_brightness=8.0, min_laplacian_var=10.0):
                        seen_seconds.append(sec)
                        relaxed_pool.append((sec, _encode_frame(frame)))
                if len(out_b64) < num_frames:
                    step = max(int(fps * 3), 15)
                    curr = int(fps * 2)
                    for _ in range(20):
                        if len(out_b64) >= num_frames:
                            break
                        curr += step
                        cap.set(cv2.CAP_PROP_POS_FRAMES, curr)
                        ret, frame = cap.read()
                        if not ret or frame is None:
                            break
                        sec = int(curr / fps)
                        if any(abs(sec - s) < 2 for s in seen_seconds):
                            continue
                        if is_frame_valid(frame):
                            seen_seconds.append(sec)
                            b64_str = _encode_frame(frame)
                            out_b64.append(b64_str)
                            out_meta.append({"second": sec, "timecode": f"{sec//60:02d}:{sec%60:02d}", "b64": b64_str})
                        elif len(relaxed_pool) < num_frames and is_frame_valid(frame, min_brightness=8.0, min_laplacian_var=10.0):
                            seen_seconds.append(sec)
                            relaxed_pool.append((sec, _encode_frame(frame)))
                if not out_b64 and relaxed_pool:
                    for sec, b64_str in relaxed_pool[:num_frames]:
                        out_b64.append(b64_str)
                        out_meta.append({"second": sec, "timecode": f"{sec//60:02d}:{sec%60:02d}", "b64": b64_str})
            finally:
                cap.release()
            return out_b64, out_meta

        try:
            max_bytes = chunk_size_mb * 1024 * 1024
            written_bytes = 0
            has_moov = False

            async def _download_prefix(start_offset: int, target_total: int) -> tuple[int, bool]:
                w_bytes = start_offset
                found_moov = False
                tail = b""
                mode = "wb" if start_offset == 0 else "r+b"
                with open(tmp_path, mode) as f:
                    if start_offset > 0:
                        f.seek(start_offset)
                    async for chunk in client.iter_download(message.media, offset=start_offset, request_size=1024 * 1024):
                        chunk_bytes = bytes(chunk) if not isinstance(chunk, (bytes, bytearray)) else chunk
                        if not found_moov and (b"moov" in chunk_bytes or b"moov" in (tail + chunk_bytes[:4])):
                            found_moov = True
                        tail = bytes(chunk_bytes[-3:]) if len(chunk_bytes) >= 3 else bytes(chunk_bytes)
                        f.write(chunk_bytes)
                        w_bytes += len(chunk_bytes)
                        if w_bytes >= target_total:
                            break
                return w_bytes, found_moov

            try:
                written_bytes, has_moov = await asyncio.wait_for(
                    _download_prefix(0, max_bytes), timeout=_DOWNLOAD_TIMEOUT_SEC
                )
            except (asyncio.TimeoutError, Exception) as dl_err:
                print(f"[WARN] Vision frame download stalled/failed: {dl_err}", flush=True)
                return []

            total_size = total_size_hint if total_size_hint else written_bytes

            # Check if moov is present at start. For non-MKV MP4 files without FastStart, stitch moov from end
            if not is_mkv and not has_moov and total_size and total_size > written_bytes:
                end_fetch_bytes = min(total_size, 8 * 1024 * 1024)
                end_offset = (max(0, total_size - end_fetch_bytes) // 524288) * 524288

                async def _download_tail() -> bytearray:
                    buf = bytearray()
                    tail_target = max(end_fetch_bytes, total_size - end_offset)
                    async for chunk in client.iter_download(message.media, offset=end_offset, request_size=1024 * 1024):
                        buf.extend(chunk)
                        if len(buf) >= tail_target:
                            break
                    return buf

                try:
                    chunk_end = await asyncio.wait_for(_download_tail(), timeout=max(5.0, _DOWNLOAD_TIMEOUT_SEC / 2))
                    moov_idx = chunk_end.find(b"moov")
                    if moov_idx != -1 and moov_idx >= 4:
                        atom_start_in_end = moov_idx - 4
                        moov_data = chunk_end[atom_start_in_end:]
                        moov_file_offset = end_offset + atom_start_in_end
                        with open(tmp_path, "r+b") as f:
                            f.seek(moov_file_offset)
                            f.write(moov_data)
                except (asyncio.TimeoutError, Exception):
                    pass

            try:
                frames_b64, frames_meta = await asyncio.wait_for(
                    asyncio.to_thread(_extract_frames_sync, written_bytes), timeout=_DECODE_TIMEOUT_SEC
                )
            except (asyncio.TimeoutError, Exception) as dec_err:
                print(f"[WARN] Vision frame decode timed out/failed: {dec_err}", flush=True)
                frames_b64, frames_meta = [], []

            extend_cap = min(total_size or 0, _PROGRESSIVE_MAX_BYTES)
            if not frames_b64 and total_size and written_bytes < extend_cap:
                resume_offset = (written_bytes // 524288) * 524288
                try:
                    written_bytes, _ = await asyncio.wait_for(
                        _download_prefix(resume_offset, extend_cap), timeout=_DOWNLOAD_TIMEOUT_SEC
                    )
                    frames_b64, frames_meta = await asyncio.wait_for(
                        asyncio.to_thread(_extract_frames_sync, written_bytes), timeout=_DECODE_TIMEOUT_SEC
                    )
                except (asyncio.TimeoutError, Exception) as ext_err:
                    print(f"[WARN] Vision frame progressive extension failed: {ext_err}", flush=True)
                    return []
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

        if return_metadata:
            return frames_meta
        return frames_b64

    async def verify_content(
        self,
        frames_b64: List[str],
        expected_title: str,
        expected_type: str = "series",
        expected_season: Optional[int] = None,
        expected_episode: Optional[int] = None
    ) -> Dict[str, Any]:
        """Sends frames to Gemini Vision and asserts matching against expected title/season/episode with retry & fallback."""
        if not frames_b64:
            return {
                "is_match": False,
                "confidence": "NONE",
                "detected_title": "",
                "detected_season": None,
                "detected_episode": None,
                "reason": "No valid frames could be extracted from video"
            }

        prompt = f"""You are an elite video content verification system for a cinema streaming platform.
Our database expects this video to be:
- Title: {expected_title}
- Media Type: {expected_type}
- Season: {expected_season}
- Episode: {expected_episode}

Analyze the provided video frame(s) and determine if this video MATCHES the expected content.
IMPORTANT RULES:
1. Note that '{expected_title}' may be an Uzbek or Russian translated title of an international movie/series/anime. If the visual frames match the movie/series corresponding to '{expected_title}', set "is_match": true.
2. If the frames only show generic studio logos, distributor intros, website/app promotional interfaces or banners displaying multiple anime thumbnails (e.g. AniToob, Animeelar, Kinochilar, Asilmedia, Uzmovi), or generic opening credits where a DIFFERENT specific episode body cannot be 100% proven, set "is_match": true and "detected_title": "".
3. Set "is_match": false ONLY if you can positively identify a DIFFERENT specific movie, series, or anime in the frames, OR if Expected Season/Episode is given and the frames/cover thumbnail clearly show a DIFFERENT episode/story-arc (including explicit on-screen Uzbek/Russian/English episode text like '6 qism', '6-qism', 'Episode 6', '6 серия', 'Ep 06' — extract that exact integer into "detected_episode").
Return STRICT JSON in this exact structure:
{{
  "is_match": true/false,
  "confidence": "HIGH" / "MEDIUM" / "LOW",
  "detected_title": "Exact title of movie/series/anime you identified (or empty string if generic intro)",
  "detected_season": integer or null,
  "detected_episode": integer or null,
  "reason": "Brief reason in 1 sentence explaining matches or discrepancies"
}}
"""
        parts = [{"text": prompt}]
        for fb in frames_b64:
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": fb}})

        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 512}
        }
        from app.core.gemini_keys import is_key_model_cooled_down, mark_key_model_cooldown, resolve_gemini_keys

        models_to_try = list(dict.fromkeys([self.model_name, self.fallback_model, *self.extra_fallback_models]))
        keys = resolve_gemini_keys("vision", api_key=self._explicit_api_key or self.api_key)
        if not keys:
            return {
                "is_match": False,
                "confidence": "ERROR",
                "detected_title": "",
                "detected_season": None,
                "detected_episode": None,
                "reason": "No Gemini vision API key configured",
            }

        deadline = time.monotonic() + 35.0
        async with httpx.AsyncClient(timeout=20.0) as http_client:
            for model in models_to_try:
                for key in keys:
                    if time.monotonic() >= deadline:
                        break
                    if is_key_model_cooled_down(key, model):
                        continue
                    endpoint = self._get_endpoint_url(model, api_key=key)
                    max_attempts = 1 if len(keys) > 1 else 2
                    for attempt in range(max_attempts):
                        try:
                            resp = await http_client.post(endpoint, json=payload)
                            if resp.status_code == 200:
                                raw_text = _extract_non_thought_text(resp.json())
                                return parse_vision_response(raw_text)
                            elif resp.status_code == 429:
                                mark_key_model_cooldown(key, model, 429)
                                print(f"[ROTATE] Model {model} hit 429, rotating key/model...")
                                break
                            elif resp.status_code in (401, 403, 404):
                                mark_key_model_cooldown(key, model, resp.status_code)
                                break
                            elif resp.status_code in (500, 503, 504):
                                if attempt + 1 >= max_attempts:
                                    mark_key_model_cooldown(key, model, resp.status_code)
                                    break
                                wait_time = (attempt + 1) * 2
                                print(f"[RETRY] Model {model} server error {resp.status_code}, waiting {wait_time}s...")
                                await asyncio.sleep(wait_time)
                            else:
                                print(f"[WARN] Model {model} returned HTTP {resp.status_code}: {resp.text[:100]}")
                                break
                        except (httpx.TimeoutException, httpx.NetworkError) as e:
                            if attempt + 1 >= max_attempts:
                                mark_key_model_cooldown(key, model, 0)
                                break
                            print(f"[RETRY] Model {model} network error ({e}), retrying...")
                            await asyncio.sleep(2.0)

        return {
            "is_match": False,
            "confidence": "ERROR",
            "detected_title": "",
            "detected_season": None,
            "detected_episode": None,
            "reason": "All Gemini vision models exhausted or unavailable"
        }
