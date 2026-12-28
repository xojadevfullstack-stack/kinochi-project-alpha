import pytest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.request_fulfillment import reconcile_pending_requests_tick


@pytest.mark.asyncio
async def test_reconcile_pending_requests_marks_published_movie_completed_and_notifies():
    req_movie = SimpleNamespace(
        id=20,
        media_type="movie",
        tmdb_id=1011985,
        title="Kung Fu Panda 4",
        original_title="Kung Fu Panda 4",
        status="pending",
        admin_notes=None,
        telegram_user_id=123456,
    )
    req_unmatched = SimpleNamespace(
        id=14,
        media_type="movie",
        tmdb_id=872585,
        title="Oppenheimer",
        original_title="Oppenheimer",
        status="pending",
        admin_notes=None,
        telegram_user_id=654321,
    )
    pub_movie = SimpleNamespace(
        id=938,
        code="TU4SC7",
        tmdb_id=1011985,
        title="Kung Fu Panda 4",
        original_title="Kung Fu Panda 4",
        publish_status="published",
    )

    reqs_res = MagicMock()
    reqs_res.scalars.return_value.all.return_value = [req_movie, req_unmatched]
    movies_res = MagicMock()
    movies_res.scalars.return_value.all.return_value = [pub_movie]

    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[reqs_res, movies_res])
    session.commit = AsyncMock()

    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(return_value=session)
    cm.__aexit__ = AsyncMock(return_value=False)
    factory = MagicMock(return_value=cm)

    with patch("app.core.request_fulfillment.notify_request_completed", AsyncMock(return_value=True)) as mock_notify:
        updated = await reconcile_pending_requests_tick(factory)

    assert updated == 1
    assert req_movie.status == "completed"
    assert "TU4SC7" in (req_movie.admin_notes or "")
    assert req_unmatched.status == "pending"
    mock_notify.assert_awaited_once_with(
        telegram_user_id=123456,
        title="Kung Fu Panda 4",
        media_type="movie",
        code="TU4SC7",
        media_id=938,
    )
    session.commit.assert_awaited_once()
