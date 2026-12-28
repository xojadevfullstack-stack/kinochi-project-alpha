"""Tests for Action Center, zero-result search tracking, bulk movie status, section featured endpoint, and request fulfillment."""

from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_db_session
from app.infrastructure.db.models.content_request import ContentRequestModel
from app.infrastructure.db.models.donor_channel import DonorChannelModel
from app.infrastructure.db.models.movie import MovieModel
from app.infrastructure.db.models.rejected_item import RejectedItemModel
from app.infrastructure.db.models.report import ReportModel
from app.infrastructure.db.models.search_miss import SearchMissLogModel
from app.infrastructure.db.models.series import SeriesModel
from app.main import app


@pytest.mark.asyncio
async def test_request_fulfillment_completes_and_notifies_user(db_session: AsyncSession):
    from app.core.request_fulfillment import fulfill_matching_requests

    req = ContentRequestModel(
        title="Interstellar Test",
        original_title="Interstellar",
        media_type="movie",
        tmdb_id=157336,
        status="pending",
        telegram_user_id=123456789,
    )
    other_req = ContentRequestModel(
        title="Different Film",
        media_type="movie",
        tmdb_id=999999,
        status="pending",
        telegram_user_id=555555,
    )
    db_session.add_all([req, other_req])
    await db_session.commit()

    with patch("app.core.request_fulfillment.telegram_client.send_message", new=AsyncMock(return_value=True)) as mock_send:
        count = await fulfill_matching_requests(
            db_session,
            media_type="movie",
            title="Interstellar Test",
            original_title="Interstellar",
            tmdb_id=157336,
            media_id=42,
            code="INT123",
        )
        await db_session.commit()

    assert count == 1
    await db_session.refresh(req)
    await db_session.refresh(other_req)
    assert req.status == "completed"
    assert "INT123" in (req.admin_notes or "")
    assert other_req.status == "pending"
    assert mock_send.await_count == 1
    assert mock_send.await_args.kwargs.get("chat_id") == 123456789 or mock_send.await_args.args[0] == 123456789


@pytest.mark.asyncio
async def test_action_center_search_misses_bulk_status_and_featured_section(db_session: AsyncSession):
    m1 = MovieModel(title="Action Draft One", code="AD0001", publish_status="draft", poster_url=None, trailer_url=None)
    m2 = MovieModel(title="Action Draft Two", code="AD0002", publish_status="pending", poster_url="https://ex.com/p2.jpg", trailer_url="https://yt.com/t2")
    s1 = SeriesModel(title="Draft Series One", publish_status="draft")
    rep = ReportModel(media_type="movie", issue_type="wrong_video", status="pending")
    rej = RejectedItemModel(media_type="movie", source="donor", source_key="dk-1", title="Bad Item", status="rejected")
    creq = ContentRequestModel(title="Missing Unicorn Movie", media_type="movie", status="pending")
    donor = DonorChannelModel(channel_ref="@broken_donor_test", is_active=True, last_status="flood_wait", last_error="FloodWait 300s")
    db_session.add_all([m1, m2, s1, rep, rej, creq, donor])
    await db_session.commit()

    async def _override_db():
        yield db_session

    async def _override_admin():
        return {"id": 1, "sub": "admin", "role": "admin"}

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_current_admin] = _override_admin
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. Zero-result search logs miss count
            sr = await client.get("/api/v1/search/live?q=ZzzNoSuchFilmXYZ")
            assert sr.status_code == 200
            assert sr.json()["total"] == 0

            sr2 = await client.get("/api/v1/search/live?q=zzznosuchfilmxyz")
            assert sr2.status_code == 200

            miss_row = (
                await db_session.execute(
                    select(SearchMissLogModel).where(SearchMissLogModel.query_norm == "zzznosuchfilmxyz")
                )
            ).scalar_one_or_none()
            assert miss_row is not None
            assert miss_row.miss_count >= 2

            # 2. Admin misses endpoint
            misses_resp = await client.get("/api/v1/search/misses?limit=10")
            assert misses_resp.status_code == 200
            assert any(item["query_norm"] == "zzznosuchfilmxyz" for item in misses_resp.json()["items"])

            # 3. Action center aggregates real counts
            ac_resp = await client.get("/api/v1/statistics/action-center")
            assert ac_resp.status_code == 200, ac_resp.text
            ac = ac_resp.json()
            assert ac["draft_movies_count"] >= 2
            assert ac["draft_series_count"] >= 1
            assert ac["open_reports_count"] >= 1
            assert ac["pending_requests_count"] >= 1
            assert ac["rejected_count"] >= 1
            assert ac["donor_issues_count"] >= 1
            assert ac["missing_poster_movies"] >= 1
            assert ac["missing_trailer_movies"] >= 1
            assert isinstance(ac["top_missed_searches"], list)

            # 4. Bulk status update publishes both movies at once
            bulk_resp = await client.post(
                "/api/v1/movies/bulk-status",
                json={"movie_ids": [m1.id, m2.id], "publish_status": "published"},
            )
            assert bulk_resp.status_code == 200, bulk_resp.text
            assert bulk_resp.json()["updated_count"] == 2
            await db_session.refresh(m1)
            await db_session.refresh(m2)
            assert m1.publish_status == "published"
            assert m2.publish_status == "published"

            # 5. Lightweight single section Hero endpoint
            sec_resp = await client.get("/api/v1/featured/hero/movie")
            assert sec_resp.status_code == 200, sec_resp.text
            assert sec_resp.json()["section"] == "hero"
            assert sec_resp.json()["category"] == "movie"
            assert isinstance(sec_resp.json()["items"], list)
    finally:
        app.dependency_overrides.clear()
