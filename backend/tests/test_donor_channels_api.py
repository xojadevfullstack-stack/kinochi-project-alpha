from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.api.deps import get_current_admin
from app.infrastructure.db.models.donor_channel import DonorChannelModel
import app.infrastructure.db.session as db_session_mod
from app.main import app


def test_normalize_channel_ref_handles_links_invites_and_ids():
    from app.api.v1.donor_channels import normalize_channel_ref

    assert normalize_channel_ref("https://t.me/kinozoneuzru/") == "kinozoneuzru"
    assert normalize_channel_ref("@Kinobazabor_Seriallar") == "Kinobazabor_Seriallar"
    assert normalize_channel_ref("https://t.me/+UE8hrVGlBx82ZWMy") == "https://t.me/+UE8hrVGlBx82ZWMy"
    assert normalize_channel_ref("-1001990123456") == "-1001990123456"


@pytest.mark.asyncio
async def test_donor_channels_crud_probe_and_scan():
    app.dependency_overrides[get_current_admin] = lambda: {"role": "admin", "id": 1}
    created_id = None
    try:
        async with db_session_mod.async_session_factory() as s:
            await s.execute(delete(DonorChannelModel).where(DonorChannelModel.channel_ref == "test_donor_ref"))
            await s.commit()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_create = await client.post(
                "/api/v1/donor-channels",
                json={
                    "title": "Test Kino Kanal",
                    "channel_ref": "https://t.me/test_donor_ref",
                    "media_type_hint": "movie",
                    "min_year": 2024,
                    "is_active": True,
                    "auto_poll": True,
                },
            )
            assert r_create.status_code == 201, r_create.text
            created = r_create.json()
            created_id = created["id"]
            assert created["channel_ref"] == "test_donor_ref"
            assert created["min_year"] == 2024

            r_dup = await client.post(
                "/api/v1/donor-channels",
                json={"channel_ref": "@test_donor_ref"},
            )
            assert r_dup.status_code == 409

            r_list = await client.get("/api/v1/donor-channels")
            assert r_list.status_code == 200
            assert any(item["id"] == created_id for item in r_list.json()["items"])

            with patch(
                "app.api.v1.donor_channels._probe_donor_channel_remote",
                new=AsyncMock(
                    return_value={
                        "telegram_chat_id": -1001234567890,
                        "title": "Resolved Test Kino",
                        "forwards_allowed": True,
                        "sample_videos": 12,
                        "last_status": "ready",
                    }
                ),
            ):
                r_probe = await client.post(f"/api/v1/donor-channels/{created_id}/probe")
            assert r_probe.status_code == 200, r_probe.text
            probed = r_probe.json()
            assert probed["telegram_chat_id"] == -1001234567890
            assert probed["forwards_allowed"] is True
            assert probed["last_status"] == "ready"
            assert probed["sample_videos"] == 12

            with patch(
                "app.api.v1.donor_channels._scan_donor_channel_remote",
                new=AsyncMock(
                    return_value={
                        "scanned": 5,
                        "forwarded": 2,
                        "skipped": 3,
                        "errors": 0,
                        "items": [{"title": "Demo Film", "status": "forwarded"}],
                    }
                ),
            ):
                r_scan = await client.post(f"/api/v1/donor-channels/{created_id}/scan?limit=10")
            assert r_scan.status_code == 200, r_scan.text
            assert r_scan.json()["forwarded"] == 2

            r_del = await client.delete(f"/api/v1/donor-channels/{created_id}")
            assert r_del.status_code == 204
            created_id = None
    finally:
        if created_id is not None:
            async with db_session_mod.async_session_factory() as s:
                await s.execute(delete(DonorChannelModel).where(DonorChannelModel.id == created_id))
                await s.commit()
        app.dependency_overrides.pop(get_current_admin, None)


@pytest.mark.asyncio
async def test_scan_returns_400_or_queues_gracefully_instead_of_500_when_session_missing(monkeypatch):
    app.dependency_overrides[get_current_admin] = lambda: {"role": "admin", "id": 1}
    monkeypatch.delenv("CATALOG_TELEGRAM_STRING_SESSION", raising=False)
    monkeypatch.delenv("TELEGRAM_STRING_SESSION", raising=False)
    created_id = None
    try:
        async with db_session_mod.async_session_factory() as s:
            await s.execute(delete(DonorChannelModel).where(DonorChannelModel.channel_ref == "no_sess_chan"))
            await s.commit()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_c = await client.post("/api/v1/donor-channels", json={"channel_ref": "@no_sess_chan"})
            assert r_c.status_code == 201
            created_id = r_c.json()["id"]

            r_scan = await client.post(f"/api/v1/donor-channels/{created_id}/scan?limit=10&dry_run=false")
            assert r_scan.status_code == 200
            body = r_scan.json()
            assert body["queued_for_worker"] is True
            assert body["status"] == "scan_requested"
    finally:
        if created_id is not None:
            async with db_session_mod.async_session_factory() as s:
                await s.execute(delete(DonorChannelModel).where(DonorChannelModel.id == created_id))
                await s.commit()
        app.dependency_overrides.pop(get_current_admin, None)
