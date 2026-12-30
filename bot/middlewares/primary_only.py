"""Middleware that restricts topic/admin routers strictly to the primary bot token."""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject


class PrimaryBotOnlyMiddleware(BaseMiddleware):
    """Drop updates arriving on backup mirror bots so topic/admin handlers never collide."""

    def __init__(self, primary_token: str):
        self._primary_token = str(primary_token or "").strip()

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        bot = data.get("bot")
        bot_token = str(getattr(bot, "token", "") or "").strip()
        if not self._primary_token or bot_token != self._primary_token:
            return None
        return await handler(event, data)
