"""Tests for backup bot failover and permanent redirect links in channel announcer & digest."""
import pytest

from app.core import bot_failover
from app.core.channel_announcer import build_channel_announcement_post
from app.core.channel_digest import DigestItemView, build_digest_batches
from app.core.config import settings


@pytest.fixture(autouse=True)
def _reset_failover():
    bot_failover.reset_failover_cache()
    yield
    bot_failover.reset_failover_cache()


def test_announcer_post_uses_redirect_url_when_backup_bot_configured(monkeypatch):
    monkeypatch.setattr(settings, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app")
    monkeypatch.setattr(settings, "BOT_TOKEN", "111:primary")
    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "222:backup")
    monkeypatch.setattr(settings, "CHANNEL_USE_REDIRECT_LINKS", False)

    _, markup = build_channel_announcement_post(
        kind="movie",
        title="Test Film",
        release_year=2026,
        rating=8.1,
        genres="Jangari",
        code="1001",
        bot_username="MediaPlusOfficialBot",
        start_payload="m_1001",
    )
    assert markup["inline_keyboard"][0][0]["url"] == "https://kinochi-project-alpha.vercel.app/b/m_1001"


def test_digest_batches_use_redirect_url_when_backup_bot_configured(monkeypatch):
    monkeypatch.setattr(settings, "WEBSITE_URL", "https://kinochi-project-alpha.vercel.app")
    monkeypatch.setattr(settings, "BOT_TOKEN", "111:primary")
    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "222:backup")
    monkeypatch.setattr(settings, "CHANNEL_USE_REDIRECT_LINKS", False)

    item = DigestItemView(
        media_type="movie",
        media_id=10,
        title="Dune 3",
        release_year=2026,
        code="1010",
        start_payload="m_1010",
        content_kind="movie",
        source_type="uzmovi",
    )
    batches = build_digest_batches([item], bot_username="MediaPlusOfficialBot")
    assert batches[0][1]["inline_keyboard"][0][0]["url"] == "https://kinochi-project-alpha.vercel.app/b/m_1010"


@pytest.mark.asyncio
async def test_channel_announcer_falls_back_to_backup_token_on_401(monkeypatch):
    from app.core import channel_announcer

    monkeypatch.setattr(settings, "BOT_TOKEN", "111:dead")
    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "222:backup")

    calls = []

    async def fake_send(*, bot_token, chat_id, caption, reply_markup, poster_url=None):
        calls.append(bot_token)
        if bot_token == "111:dead":
            return False, None, "HTTP 401: Unauthorized"
        return True, 999, None

    monkeypatch.setattr(channel_announcer, "_send_telegram_announcement", fake_send)

    ok, msg_id, err = await channel_announcer.send_announcement_with_failover(
        primary_token="111:dead",
        chat_id="@MediaPlusOfficial",
        caption="Test",
        reply_markup={"inline_keyboard": []},
    )
    assert (ok, msg_id, err) == (True, 999, None)
    assert calls == ["111:dead", "222:backup"]


@pytest.mark.asyncio
async def test_channel_announcer_does_not_retry_backup_on_429(monkeypatch):
    from app.core import channel_announcer

    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "222:backup")
    calls = []

    async def fake_send(*, bot_token, chat_id, caption, reply_markup, poster_url=None):
        calls.append(bot_token)
        return False, None, "429:30"

    monkeypatch.setattr(channel_announcer, "_send_telegram_announcement", fake_send)

    ok, msg_id, err = await channel_announcer.send_announcement_with_failover(
        primary_token="111:alive",
        chat_id="@MediaPlusOfficial",
        caption="Test",
        reply_markup={"inline_keyboard": []},
    )
    assert (ok, msg_id, err) == (False, None, "429:30")
    assert calls == ["111:alive"]


@pytest.mark.asyncio
async def test_channel_digest_falls_back_to_backup_token_on_403(monkeypatch):
    from app.core import channel_digest

    monkeypatch.setattr(settings, "BOT_TOKEN", "111:dead")
    monkeypatch.setattr(settings, "BACKUP_BOT_TOKEN", "222:backup")
    calls = []

    async def fake_send(*, bot_token, chat_id, text, reply_markup, photo_bytes=None, poster_url=None):
        calls.append(bot_token)
        if bot_token == "111:dead":
            return False, None, "HTTP 403: Forbidden"
        return True, 777, None

    monkeypatch.setattr(channel_digest, "_send_digest_telegram_message", fake_send)

    ok, msg_id, err = await channel_digest.send_digest_with_failover(
        primary_token="111:dead",
        chat_id="@MediaPlusOfficial",
        text="Digest",
        reply_markup={"inline_keyboard": []},
    )
    assert (ok, msg_id, err) == (True, 777, None)
    assert calls == ["111:dead", "222:backup"]
