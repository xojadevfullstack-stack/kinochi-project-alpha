import datetime

_bot_alive: bool = False
_bot_status: str = "stopped"  # "alive", "degraded", "stopped"
_auto_index_config: dict = {}
_auto_index_recent: list[dict] = []


def set_bot_alive(alive: bool) -> None:
    """Sets the current health/alive status of the Telegram bot."""
    global _bot_alive, _bot_status
    _bot_alive = bool(alive)
    if alive:
        _bot_status = "alive"
    elif _bot_status != "degraded":
        _bot_status = "stopped"


def set_bot_status(status_str: str) -> None:
    """Sets the explicit bot status string (e.g. 'alive', 'degraded', 'stopped')."""
    global _bot_status, _bot_alive
    _bot_status = str(status_str)
    if _bot_status == "alive":
        _bot_alive = True
    else:
        _bot_alive = False


def get_bot_status() -> str:
    """Returns the current bot status string."""
    return _bot_status


def is_bot_alive() -> bool:
    """Returns True if the bot is currently alive and polling."""
    return _bot_alive


def set_auto_index_config(
    *,
    auto_content_enabled: bool,
    auto_index_dry_run: bool,
    allowed_chat_ids: list[int],
    scraper_account_ids: list[int],
    storage_channel_set: bool,
    backend_api_url: str,
    bot_api_secret_set: bool,
) -> None:
    """Store non-secret runtime auto_index config flags for /health diagnostics."""
    global _auto_index_config
    _auto_index_config = {
        "auto_content_enabled": bool(auto_content_enabled),
        "auto_index_dry_run": bool(auto_index_dry_run),
        "allowed_chat_ids": list(allowed_chat_ids),
        "scraper_account_ids": list(scraper_account_ids),
        "storage_channel_set": bool(storage_channel_set),
        "backend_api_url": str(backend_api_url or ""),
        "bot_api_secret_set": bool(bot_api_secret_set),
    }


def record_auto_index_decision(
    chat_id: int | None,
    topic_id: int | None,
    from_id: int | None,
    decision: str,
    reason: str,
) -> None:
    """Append bounded non-secret auto_index decision entry for live troubleshooting."""
    _auto_index_recent.append({
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "chat_id": chat_id,
        "topic_id": topic_id,
        "from_id": from_id,
        "decision": str(decision),
        "reason": str(reason)[:160],
    })
    if len(_auto_index_recent) > 10:
        del _auto_index_recent[:-10]


_digest_loop_diag: dict = {"running": False, "last_tick_at": None, "last_sent": 0, "last_error": None}


def record_digest_loop_tick(*, sent: int = 0, error: str | None = None, running: bool = True) -> None:
    """Record non-secret runtime state of standalone channel_digest loop for /health diagnostics."""
    _digest_loop_diag.update({
        "running": bool(running),
        "last_tick_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "last_sent": int(sent or 0),
        "last_error": (str(error)[:200] if error else None),
    })


def get_digest_loop_diag() -> dict:
    """Return latest standalone channel_digest loop status for /health."""
    return dict(_digest_loop_diag)


def get_auto_index_diag() -> dict:
    """Return non-secret auto_index runtime configuration and last 10 decisions."""
    return {
        "config": dict(_auto_index_config),
        "recent": list(_auto_index_recent),
    }
