from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, TelegramObject

logger = logging.getLogger("balda.access")

DENIED_TEXT = "⛔ Этот бот приватный. Доступ только у его владельцев."
PRIVATE_ONLY_TEXT = "⛔ Бот работает только в личных сообщениях."


class AccessMiddleware(BaseMiddleware):
    def __init__(self, allowed_user_ids: frozenset[int]) -> None:
        self.allowed_user_ids = allowed_user_ids

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user") or getattr(event, "from_user", None)
        user_id = getattr(user, "id", None)

        if isinstance(event, CallbackQuery):
            return await self._handle_callback(handler, event, data, user_id)
        return await self._handle_message(handler, event, data, user_id)

    async def _handle_message(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
        user_id: int | None,
    ) -> Any:
        chat = data.get("event_chat") or getattr(event, "chat", None)
        chat_type = getattr(chat, "type", None)

        if chat_type != "private":
            if user_id is not None and user_id not in self.allowed_user_ids:
                logger.warning("Ignored non-private update from user_id=%s", user_id)
            return None

        if user_id not in self.allowed_user_ids:
            logger.warning("Denied private message from user_id=%s", user_id)
            try:
                await event.answer(DENIED_TEXT)  # type: ignore[attr-defined]
            except TelegramAPIError:
                pass
            return None

        return await handler(event, data)

    async def _handle_callback(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: CallbackQuery,
        data: dict[str, Any],
        user_id: int | None,
    ) -> Any:
        if user_id not in self.allowed_user_ids:
            logger.warning("Denied callback from user_id=%s", user_id)
            await self._safe_answer(event, DENIED_TEXT, alert=True)
            return None

        message = event.message
        chat = getattr(message, "chat", None)
        if chat is None or getattr(chat, "type", None) != "private":
            await self._safe_answer(event, PRIVATE_ONLY_TEXT, alert=True)
            return None

        return await handler(event, data)

    @staticmethod
    async def _safe_answer(callback: CallbackQuery, text: str, *, alert: bool) -> None:
        try:
            await callback.answer(text, show_alert=alert)
        except TelegramAPIError:
            pass
