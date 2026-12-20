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
