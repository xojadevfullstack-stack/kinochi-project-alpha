"""Shared video upload validation helpers for admin endpoints."""
import os

ALLOWED_VIDEO_EXTENSIONS = {
    ".mp4",
    ".mkv",
    ".mov",
    ".avi",
    ".webm",
    ".m4v",
    ".ts",
    ".flv",
    ".3gp",
}


def is_allowed_video_upload(filename: str | None, content_type: str | None) -> bool:
    """Return True for video/* MIME types or recognized video extensions with generic/empty MIME."""
    mime = (content_type or "").strip().lower()
    if mime.startswith("video/"):
        return True
    if mime in ("", "application/octet-stream", "binary/octet-stream"):
        ext = os.path.splitext((filename or "").strip().lower())[1]
        return ext in ALLOWED_VIDEO_EXTENSIONS
    return False


def probe_video_duration_sec(file_path: str | None) -> int | None:
    """Return rounded duration in seconds using ffprobe when available, else None."""
    if not file_path or not os.path.exists(file_path):
        return None
    import shutil
    import subprocess

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        out = subprocess.check_output(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                file_path,
            ],
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        val = float((out or b"").decode("utf-8", errors="ignore").strip() or "0")
        return int(round(val)) if val > 0 else None
    except Exception:
        return None
