"""TDD tests: multi-part movie link-video skips full-movie runtime mismatch check."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.api.v1.movies import LinkVideoRequest, link_movie_video
from app.infrastructure.db.models.movie import MovieModel


@pytest.mark.asyncio
async def test_link_movie_video_skips_runtime_mismatch_for_part_number():
    fake_movie = MovieModel(
        id=77,
        title="Split Epic",
        code="SEP77",
        short_code="7777",
        tmdb_id=99999,
        runtime=180,
        publish_status="pending",
    )
    fake_movie.translations = []

    db = AsyncMock()
    db.get = AsyncMock(return_value=fake_movie)
    db.commit = AsyncMock()

    svc = AsyncMock()
    svc.movie_repo = AsyncMock()
    svc.movie_repo.get_by_id = AsyncMock(return_value=SimpleNamespace(id=77, title="Split Epic"))

    # 90-minute part (5400s) for a 180-minute movie would fail 25% runtime tolerance if runtime is enforced.
    req = LinkVideoRequest(
        message_id=1234,
        language="O'zbekcha",
        telegram_file_id="fid_part1",
        duration=5400,
        part_number=1,
    )

    with patch("app.api.v1.movies.final_check", return_value=(True, [])) as fc_mock:
        res = await link_movie_video(
            movie_id=77,
            request=req,
            replace=False,
            reason=None,
            check_only=True,
            service=svc,
            db=db,
            admin={"role": "bot"},
        )

    assert res.id == 77
    gate_payload = fc_mock.call_args.args[1]
    assert gate_payload["part_number"] == 1
    assert "runtime" not in gate_payload
