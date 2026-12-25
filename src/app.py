from __future__ import annotations

import asyncio
import contextlib
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent

from .config import Settings
from .db import WalletDB
from .handlers import build_router
from .middlewares import AccessMiddleware
from .scheduler import daily_accrual_loop, run_accrual_cycle

logger = logging.getLogger("balda")

BOT_COMMANDS = [
    BotCommand(command="start", description="Открыть меню"),
    BotCommand(command="menu", description="Главное меню"),
    BotCommand(command="cancel", description="Отменить ввод"),
]

ALLOWED_UPDATES = ["message", "callback_query"]


async def on_error(event: ErrorEvent) -> bool:
    exc = event.exception
    logger.error(
        "Необработанная ошибка update_id=%s",
        event.update.update_id,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    try:
        update = event.update
        if update.callback_query is not None:
            await update.callback_query.answer(
                "Что-то пошло не так. Попробуй ещё раз.",
                show_alert=True,
            )
        elif update.message is not None:
            await update.message.answer("Что-то пошло не так. Попробуй ещё раз или открой /menu.")
    except TelegramAPIError:
        pass
    return True


def create_dispatcher(db: WalletDB, settings: Settings) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp["db"] = db
    dp["settings"] = settings

    router = build_router()
    access = AccessMiddleware(settings.allowed_user_ids)
    router.message.outer_middleware(access)
    router.callback_query.outer_middleware(access)

    dp.include_router(router)
    dp.errors.register(on_error)
    return dp


async def run_bot(settings: Settings) -> None:
    db = WalletDB(settings.db_path)
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(
            parse_mode=ParseMode.HTML,
            link_preview_is_disabled=True,
        ),
    )
    accrual_task: asyncio.Task[None] | None = None

    try:
        db.sync_users(settings.allowed_user_ids, settings.today())
        dp = create_dispatcher(db, settings)

        me = await bot.get_me()
        logger.info(
            "Бот @%s запускается. Разрешённые ID: %s. Часовой пояс: %s.",
            me.username,
            ", ".join(str(uid) for uid in sorted(settings.allowed_user_ids)),
            settings.timezone,
        )

        try:
            await bot.set_my_commands(BOT_COMMANDS)
        except TelegramAPIError as exc:
            logger.warning("Не удалось установить список команд: %s", exc)

        await run_accrual_cycle(bot, db, settings)

        accrual_task = asyncio.create_task(
            daily_accrual_loop(bot, db, settings),
            name="daily-accrual",
        )
        await dp.start_polling(bot, allowed_updates=ALLOWED_UPDATES)
    finally:
        if accrual_task is not None:
            accrual_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await accrual_task
        db.close()
        await bot.session.close()
