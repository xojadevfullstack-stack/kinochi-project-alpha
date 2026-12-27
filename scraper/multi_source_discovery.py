"""Unified Autopilot Slice 4: Tavily fallback search & Telegram public channel discovery."""
from __future__ import annotations

import logging
import os
import re
from typing import Any
from urllib.parse import urlparse

from app.core.quota_budget import check_and_consume_budget

logger = logging.getLogger(__name__)

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
_RESERVED_TME_PATHS = frozenset(
    {"s", "joinchat", "addstickers", "addemoji", "share", "c", "iv", "proxy", "socks", "bg", "login", "boost"}
)
_USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")


def extract_tme_channel(url: str | None) -> str | None:
    """Extract public '@username' from a t.me URL, ignoring invite/private/reserved paths."""
    if not url:
        return None
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return None
    if parsed.netloc.lower() not in {"t.me", "www.t.me", "telegram.me"}:
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if not parts:
        return None
    first = parts[0]
    if first.startswith("+"):
        return None
    if first.lower() == "s":
        if len(parts) < 2:
            return None
        cand = parts[1]
    elif first.lower() in _RESERVED_TME_PATHS:
        return None
    else:
        cand = first
    return f"@{cand}" if _USERNAME_RE.match(cand) else None


async def search_tavily_discovery(
    query: str,
    *,
    max_results: int = 5,
    include_domains: list[str] | None = None,
    api_key: str | None = None,
    timeout_sec: float = 15.0,
) -> list[dict[str, Any]]:
    """Query Tavily Search API (basic depth, Bearer auth) within free-tier daily budget."""
    clean_q = (query or "").strip()
    if len(clean_q) < 2:
        return []
    key = (api_key if api_key is not None else os.getenv("TAVILY_API_KEY", "")).strip()
    if not key:
        return []
    allowed, remaining = await check_and_consume_budget("tavily_search", 1)
    if not allowed:
        logger.warning("Tavily daily budget exhausted (remaining=%s); skipping query.", remaining)
        return []

    payload: dict[str, Any] = {
        "query": clean_q,
        "search_depth": "basic",
        "max_results": max(1, min(10, int(max_results))),
        "include_answer": False,
        "include_raw_content": False,
    }
    if include_domains:
        payload["include_domains"] = list(include_domains)

    import httpx

    try:
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.post(
                TAVILY_SEARCH_URL,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json() or {}
    except Exception as exc:
        logger.warning("Tavily discovery request failed: %s", type(exc).__name__)
        return []

    out: list[dict[str, Any]] = []
    for item in data.get("results") or []:
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        out.append(
            {
                "source": "tavily",
                "title": str(item.get("title") or "").strip(),
                "url": url,
                "content": str(item.get("content") or "").strip(),
                "score": float(item.get("score") or 0.0),
                "tg_channel": extract_tme_channel(url),
            }
        )
    return out


async def search_telegram_global_public(
    client: Any,
    query: str,
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Search public Telegram channels/groups, strictly excluding noforwards=True and private chats."""
    clean_q = (query or "").strip()
    if client is None or len(clean_q) < 2:
        return []
    try:
        from telethon.tl.functions.contacts import SearchRequest

        result = await client(SearchRequest(q=clean_q, limit=max(1, min(20, int(limit)))))
    except Exception as exc:
        logger.warning("Telegram global public search skipped: %s", exc)
        return []

    out: list[dict[str, Any]] = []
    for chat in getattr(result, "chats", None) or []:
        username = (getattr(chat, "username", None) or "").strip()
        if not username:
            continue
        if bool(getattr(chat, "noforwards", False)):
            continue
        if not (bool(getattr(chat, "broadcast", False)) or bool(getattr(chat, "megagroup", False))):
            continue
        out.append(
            {
                "source": "telegram_global",
                "title": str(getattr(chat, "title", "") or f"@{username}").strip(),
                "url": f"https://t.me/{username}",
                "tg_channel": f"@{username}",
                "forwards_allowed": True,
            }
        )
    return out


async def discover_candidate_sources(
    query: str,
    *,
    year: int | None = None,
    local_results: list[dict[str, Any]] | None = None,
    tg_client: Any = None,
    use_web_fallback: bool = True,
) -> list[dict[str, Any]]:
    """Cascade local matches -> Telegram global public search -> Tavily fallback (conserves credits)."""
    combined: list[dict[str, Any]] = list(local_results or [])
    if combined:
        return combined
    if tg_client is not None:
        tg_q = f"{query} {year}".strip() if year else query
        combined.extend(await search_telegram_global_public(tg_client, tg_q, limit=10))
    if combined or not use_web_fallback:
        return combined
    web_q = f"{query} {year} o'zbekcha t.me" if year else f"{query} o'zbekcha t.me"
    combined.extend(await search_tavily_discovery(web_q, max_results=5))
    return combined
