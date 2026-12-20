"""RED/GREEN tests for admin movie & episode video upload validation and part_number support."""
import inspect

from app.api.v1 import movies as movies_api
from app.api.v1 import series as series_api


def test_is_allowed_video_upload_supports_mkv_and_rejects_non_video():
    from app.utils.video_upload import is_allowed_video_upload

    assert is_allowed_video_upload("avatar_2.mkv", "application/octet-stream") is True
    assert is_allowed_video_upload("clip.MP4", "") is True
    assert is_allowed_video_upload("sample.mov", None) is True
    assert is_allowed_video_upload("video.webm", "video/webm") is True
    assert is_allowed_video_upload("stream.mp4", "video/mp4") is True
    assert is_allowed_video_upload("payload.exe", "application/octet-stream") is False
    assert is_allowed_video_upload("poster.jpg", "image/jpeg") is False
    assert is_allowed_video_upload("", "") is False


def test_upload_endpoints_use_shared_validator_and_movie_supports_part_number():
    sig = inspect.signature(movies_api.upload_movie_video)
    assert "part_number" in sig.parameters

    movies_src = inspect.getsource(movies_api.upload_movie_video)
    series_src = inspect.getsource(series_api.upload_episode_video)
    assert "is_allowed_video_upload" in movies_src
    assert "is_allowed_video_upload" in series_src
    import re

    assert not re.search(r"^\s{12}movie\s*=", movies_src, re.MULTILINE)
