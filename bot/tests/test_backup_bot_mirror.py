"""Tests for multi-bot active mirror support (primary + backup token) in bot."""
import pytest


def test_get_configured_bot_tokens_dedup_and_flags():
    from types import SimpleNamespace
    from main import get_configured_bot_tokens

    cfg = SimpleNamespace(BOT_TOKEN="111:primary", BACKUP_BOT_TOKEN="")
    assert get_configured_bot_tokens(cfg) == [("111:primary", True)]

    cfg2 = SimpleNamespace(BOT_TOKEN="111:primary", BACKUP_BOT_TOKEN="111:primary")
    assert get_configured_bot_tokens(cfg2) == [("111:primary", True)]

    cfg3 = SimpleNamespace(BOT_TOKEN="111:primary", BACKUP_BOT_TOKEN="222:backup")
    assert get_configured_bot_tokens(cfg3) == [("111:primary", True), ("222:backup", False)]

    cfg4 = SimpleNamespace(BOT_TOKEN="", BACKUP_BOT_TOKEN="222:backup")
    assert get_configured_bot_tokens(cfg4) == [("222:backup", False)]


@pytest.mark.asyncio
async def test_primary_only_middleware_blocks_backup_bot_events():
    from types import SimpleNamespace
    from middlewares.primary_only import PrimaryBotOnlyMiddleware

    mw = PrimaryBotOnlyMiddleware(primary_token="111:primary")
    called = []

    async def handler(event, data):
        called.append(data["bot"].token)
        return "ok"

    res_backup = await mw(handler, object(), {"bot": SimpleNamespace(token="222:backup")})
    assert res_backup is None
    assert called == []

    res_primary = await mw(handler, object(), {"bot": SimpleNamespace(token="111:primary")})
    assert res_primary == "ok"
    assert called == ["111:primary"]
