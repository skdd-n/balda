from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from balda.config import Settings
from balda.db import WalletDB
from balda.keyboards import back_to_menu_keyboard
from balda.scheduler import (
    daily_accrual_loop,
    run_accrual_cycle,
    seconds_until_next_midnight,
)


class FakeBot:
    def __init__(self, fail_for: set[int] | None = None) -> None:
        self.fail_for = set(fail_for or ())
        self.messages: list[dict] = []

    async def send_message(self, chat_id: int, text: str, reply_markup=None):
        if chat_id in self.fail_for:
            raise RuntimeError("Ошибка отправки")
        self.messages.append({"chat_id": chat_id, "text": text, "reply_markup": reply_markup})


@pytest.fixture
def synced_db(db: WalletDB, settings: Settings) -> WalletDB:
    db.sync_users(settings.allowed_user_ids, settings.today())
    return db


async def test_accrual_cycle_credits_and_notifies_once(
    synced_db: WalletDB, settings: Settings
) -> None:
    bot = FakeBot()
    created = await run_accrual_cycle(bot, synced_db, settings)  # type: ignore[arg-type]

    assert len(created) == 2
    assert {item.user_id for item in created} == {1001, 2002}
    assert len(bot.messages) == 2
    assert {msg["chat_id"] for msg in bot.messages} == {1001, 2002}

    for msg in bot.messages:
        assert "Ежедневное начисление" in msg["text"]
        assert "+5,00 BYN" in msg["text"]
        assert "Баланс: <b>5,00 BYN</b>" in msg["text"]
        assert msg["reply_markup"] == back_to_menu_keyboard()

    for user_id in (1001, 2002):
        summary = synced_db.get_summary(user_id, settings.today())
        assert summary.received_cents == 500
        assert summary.balance_cents == 500
        assert summary.streak_days == 1

    assert await run_accrual_cycle(bot, synced_db, settings) == []  # type: ignore[arg-type]
    assert len(bot.messages) == 2


async def test_accrual_cycle_aggregates_catch_up_notifications(
    db: WalletDB, settings: Settings
) -> None:
    start = settings.today() - timedelta(days=2)
    db.sync_users(settings.allowed_user_ids, start)
    bot = FakeBot()

    created = await run_accrual_cycle(bot, db, settings)  # type: ignore[arg-type]

    assert len(created) == 6
    assert len(bot.messages) == 2
    expected_period = f"{start.strftime('%d.%m.%Y')} – {settings.today().strftime('%d.%m.%Y')}"
    for msg in bot.messages:
        assert "Ежедневные начисления" in msg["text"]
        assert "Начислено <b>+15,00 BYN</b> за 3 дня" in msg["text"]
        assert expected_period in msg["text"]
        assert "Баланс: <b>15,00 BYN</b>" in msg["text"]

    for user_id in (1001, 2002):
        summary = db.get_summary(user_id, settings.today())
        assert summary.daily_count == 3
        assert summary.daily_cents == 1500
        assert summary.streak_days == 3

    assert await run_accrual_cycle(bot, db, settings) == []  # type: ignore[arg-type]
    assert len(bot.messages) == 2


async def test_notification_failure_does_not_block_other_user(
    synced_db: WalletDB, settings: Settings
) -> None:
    bot = FakeBot(fail_for={1001})

    created = await run_accrual_cycle(bot, synced_db, settings)  # type: ignore[arg-type]

    assert len(created) == 2
    assert [msg["chat_id"] for msg in bot.messages] == [2002]

    assert synced_db.get_summary(1001, settings.today()).received_cents == 500
    assert synced_db.get_summary(2002, settings.today()).received_cents == 500

    assert await run_accrual_cycle(bot, synced_db, settings) == []  # type: ignore[arg-type]
    assert [msg["chat_id"] for msg in bot.messages] == [2002]


async def test_daily_accrual_loop_runs_and_cancels_cleanly(
    synced_db: WalletDB, settings: Settings
) -> None:
    bot = FakeBot()
    task = asyncio.create_task(daily_accrual_loop(bot, synced_db, settings))  # type: ignore[arg-type]

    for _ in range(200):
        if len(bot.messages) == 2:
            break
        await asyncio.sleep(0.01)

    assert len(bot.messages) == 2

    assert (
        synced_db.accrue_daily(
            settings.allowed_user_ids,
            settings.today(),
            settings.daily_accrual_cents,
        )
        == []
    )

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def test_seconds_until_next_midnight() -> None:
    tz = ZoneInfo("Europe/Minsk")
    late = datetime(2026, 12, 25, 23, 59, 30, tzinfo=tz)
    assert seconds_until_next_midnight(late) == pytest.approx(30.0, abs=1e-6)

    exact_midnight = datetime(2026, 12, 25, 0, 0, 0, tzinfo=tz)
    assert seconds_until_next_midnight(exact_midnight) == pytest.approx(86400.0, abs=1e-6)

    almost = datetime(2026, 12, 25, 23, 59, 59, 500000, tzinfo=tz)
    assert seconds_until_next_midnight(almost) == 1.0

    morning = datetime(2026, 12, 25, 10, 0, 0, tzinfo=tz)
    assert seconds_until_next_midnight(morning) == pytest.approx(14 * 3600.0, abs=1e-6)
