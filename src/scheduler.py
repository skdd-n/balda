from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import datetime, time, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from .config import Settings
from .db import WalletDB
from .keyboards import back_to_menu_keyboard
from .models import NewAccrual
from .texts import render_accrual_notification

logger = logging.getLogger("balda.scheduler")

CHECK_INTERVAL_SECONDS = 60


def seconds_until_next_midnight(now: datetime) -> float:
    next_midnight = datetime.combine(
        now.date() + timedelta(days=1),
        time.min,
        tzinfo=now.tzinfo,
    )
    return max(1.0, (next_midnight - now).total_seconds())


async def run_accrual_cycle(
    bot: Bot,
    db: WalletDB,
    settings: Settings,
) -> list[NewAccrual]:
    today = settings.today()
    created = db.accrue_daily(
        settings.allowed_user_ids,
        today,
        settings.daily_accrual_cents,
    )
    if not created:
        return []

    by_user: dict[int, list[NewAccrual]] = defaultdict(list)
    for accrual in created:
        by_user[accrual.user_id].append(accrual)

    for user_id, accruals in by_user.items():
        accruals.sort(key=lambda item: item.accrual_date)
        summary = db.get_summary(user_id, today)
        text = render_accrual_notification(accruals, summary, settings.currency, today)
        try:
            await bot.send_message(
                chat_id=user_id,
                text=text,
                reply_markup=back_to_menu_keyboard(),
            )
        except TelegramAPIError as exc:
            logger.warning(
                "Не удалось отправить уведомление о начислении user_id=%s: %s",
                user_id,
                exc,
            )
        except Exception:
            logger.exception("Неожиданная ошибка при отправке уведомления user_id=%s", user_id)

    return created


async def daily_accrual_loop(
    bot: Bot,
    db: WalletDB,
    settings: Settings,
) -> None:
    while True:
        try:
            await run_accrual_cycle(bot, db, settings)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Ошибка в цикле ежедневных начислений")

        now = settings.now()
        delay = min(seconds_until_next_midnight(now) + 0.5, CHECK_INTERVAL_SECONDS)
        await asyncio.sleep(delay)
