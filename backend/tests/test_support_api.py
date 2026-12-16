import pytest
from app.api.deps import get_current_admin
from app.main import app


@pytest.fixture
def admin_client(client):
    app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "username": "xojadevops", "role": "superadmin"}
    yield client
    app.dependency_overrides.pop(get_current_admin, None)


def test_support_public_get_defaults(client):
    resp = client.get("/api/v1/support")
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_enabled"] is True
    assert data["goal_amount"] > 0
    assert data["current_amount"] == 0
    assert data["progress_pct"] == 0.0
    assert data["card_number"] is None
    assert "telegram_stars_url" in data
    assert "payme_url" in data
    assert "click_url" in data
    assert data["taps_donate_url"] == "https://taps.so/mediaplusofficialbot"
    assert "taps_widget_url" in data


def test_support_admin_put_requires_auth(client):
    resp = client.put("/api/v1/support", json={"current_amount": 50000})
    assert resp.status_code in (401, 403)


def test_support_admin_put_updates_progress_and_links(admin_client):
    resp = admin_client.put(
        "/api/v1/support",
        json={
            "title": "MediaPlus VPS va Web Player uchun Yangi yil sovg'asi",
            "description": "Saytda HD/4K pleer va tezkor serverlar uchun hissa.",
            "goal_amount": 2000000,
            "current_amount": 500000,
            "donors_count": 12,
            "card_number": "8600 0000 0000 0000",
            "card_holder": "XOJA",
            "bank_name": "Uzcard",
            "telegram_stars_url": "https://t.me/MediaPlusOfficialBot?start=stars",
            "payme_url": "https://checkout.paycom.uz/demo",
            "click_url": "https://my.click.uz/services/pay",
            "taps_donate_url": "https://taps.so/mediaplusofficialbot",
            "taps_widget_url": "https://pro.taps.so/w/goals?token=sample-token&lang=uz",
        },
    )
    assert resp.status_code == 200
    updated = resp.json()
    assert updated["progress_pct"] == 25.0
    assert updated["donors_count"] == 12
    assert updated["card_holder"] == "XOJA"
    assert updated["telegram_stars_url"] == "https://t.me/MediaPlusOfficialBot?start=stars"
    assert updated["taps_donate_url"] == "https://taps.so/mediaplusofficialbot"
    assert updated["taps_widget_url"] == "https://pro.taps.so/w/goals?token=sample-token&lang=uz"

    public_resp = admin_client.get("/api/v1/support")
    assert public_resp.status_code == 200
    assert public_resp.json()["current_amount"] == 500000
    assert public_resp.json()["progress_pct"] == 25.0
    assert public_resp.json()["taps_donate_url"] == "https://taps.so/mediaplusofficialbot"


def test_support_admin_rejects_unsafe_url(admin_client):
    resp = admin_client.put(
        "/api/v1/support",
        json={"payme_url": "javascript:alert(1)"},
    )
    assert resp.status_code == 422
    resp2 = admin_client.put(
        "/api/v1/support",
        json={"taps_widget_url": "javascript:alert(1)"},
    )
    assert resp2.status_code == 422


def test_support_merges_live_taps_goal(client, monkeypatch):
    from app.api.v1 import support as support_api

    async def fake_fetch(_url: str):
        return (5000, 1500000)

    monkeypatch.setattr(support_api, "fetch_live_taps_goal", fake_fetch)
    sample = r'\"targetAmount\":1500000,\"currentBalance\":5000'
    assert support_api.parse_taps_goal_from_html(sample) == (5000, 1500000)

    resp = client.get("/api/v1/support")
    assert resp.status_code == 200
    data = resp.json()
    assert data["current_amount"] >= 5000
    assert data["progress_pct"] > 0
