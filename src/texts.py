from __future__ import annotations

import html
from datetime import date

from .models import (
    HistoryPage,
    NewAccrual,
    Summary,
    Transaction,
)
from .money import format_money

MAX_DISPLAY_TITLE = 60


def _plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    if 11 <= n % 100 <= 14:
        return many
    if n % 10 == 1:
        return one
    if n % 10 in (2, 3, 4):
        return few
    return many


def days_word(n: int) -> str:
    return _plural(n, "день", "дня", "дней")


def expenses_word(n: int) -> str:
    return _plural(n, "трата", "траты", "трат")


def deposits_word(n: int) -> str:
    return _plural(n, "пополнение", "пополнения", "пополнений")


def accruals_word(n: int) -> str:
    return _plural(n, "начисление", "начисления", "начислений")


def operations_word(n: int) -> str:
    return _plural(n, "операция", "операции", "операций")


def format_date(iso_date: str) -> str:
    """``2026-12-25`` → ``25.12.2026``."""

    try:
        parsed = date.fromisoformat(iso_date)
    except ValueError:
        return iso_date
    return parsed.strftime("%d.%m.%Y")


def _display_title(title: str) -> str:
    text = title.strip()
    if len(text) > MAX_DISPLAY_TITLE:
        text = text[: MAX_DISPLAY_TITLE - 1].rstrip() + "…"
    return html.escape(text, quote=False)


def _streak_phrase(days: int) -> str:
    return f"{days} {days_word(days)}"


def render_main(summary: Summary, currency: str, notice: str | None = None) -> str:
    lines: list[str] = []
    if notice:
        lines.extend([notice, ""])
    lines.extend(
        [
            "💼 <b>Твой кошелёк</b>",
            "",
            f"💰 Баланс: <b>{format_money(summary.balance_cents, currency)}</b>",
            "",
            f"📥 Получено всего: <b>{format_money(summary.received_cents, currency)}</b>",
            f"📤 Потрачено всего: <b>{format_money(summary.spent_cents, currency)}</b>",
            f"🔥 Стрик без трат: <b>{_streak_phrase(summary.streak_days)}</b> подряд",
            f"🏆 Рекорд без трат: <b>{_streak_phrase(summary.best_streak_days)}</b>",
            "",
            "Выбери действие в меню 👇",
        ]
    )
    return "\n".join(lines)


def render_balance(summary: Summary, currency: str) -> str:
    return "\n".join(
        [
            "💳 <b>Баланс</b>",
            "",
            f"💰 Сейчас на балансе: <b>{format_money(summary.balance_cents, currency)}</b>",
            "",
            f"📥 Получено всего: <b>{format_money(summary.received_cents, currency)}</b>",
            (
                f"   • Ежедневные начисления: {format_money(summary.daily_cents, currency)} "
                f"({summary.daily_count} {accruals_word(summary.daily_count)})"
            ),
            (
                f"   • Пополнения: {format_money(summary.deposit_cents, currency)} "
                f"({summary.deposit_count} {deposits_word(summary.deposit_count)})"
            ),
            (
                f"📤 Потрачено всего: <b>{format_money(summary.spent_cents, currency)}</b> "
                f"({summary.expense_count} {expenses_word(summary.expense_count)})"
            ),
            f"🔥 Стрик без трат: <b>{_streak_phrase(summary.streak_days)}</b> подряд",
            f"🏆 Рекорд без трат: <b>{_streak_phrase(summary.best_streak_days)}</b>",
            "",
            (
                "<i>Стрик растёт каждый день без трат (включая сегодняшний) "
                "и сбрасывается в день, когда появляется трата. "
                "Рекорд — самая длинная серия дней без трат за всё время.</i>"
            ),
        ]
    )


def render_expense_prompt(currency: str) -> str:
    return (
        "➕ <b>Новая трата</b>\n\n"
        f"Сумма в {currency}. Напиши сумму и название одним сообщением. Например:\n"
        "<code>12.50 Кофе</code>\n"
        "или\n"
        "<code>5,50 Проезд</code>\n\n"
        "Можно указать только сумму — тогда название будет «Без названия».\n\n"
        "<i>Отменить ввод можно кнопкой ниже или командой /cancel.</i>"
    )


def render_deposit_prompt(currency: str) -> str:
    return (
        "💵 <b>Пополнение баланса</b>\n\n"
        f"Сумма в {currency}. Напиши сумму и, если хочешь, название. Например:\n"
        "<code>20 Подарок</code>\n"
        "или просто\n"
        "<code>20</code>\n\n"
        "Без названия операция сохранится как «Пополнение».\n\n"
        "<i>Отменить ввод можно кнопкой ниже или командой /cancel.</i>"
    )


def expense_saved_notice(title: str, amount_cents: int, currency: str) -> str:
    return (
        f"✅ Трата записана: {_display_title(title)} — "
        f"<b>{format_money(amount_cents, currency)}</b>"
    )


def deposit_saved_notice(title: str, amount_cents: int, currency: str) -> str:
    return (
        f"✅ Пополнение записано: {_display_title(title)} — "
        f"<b>+{format_money(amount_cents, currency)}</b>"
    )


def _format_history_line(tx: Transaction, currency: str, sign: str) -> str:
    return (
        f"{format_date(tx.local_date)} - {_display_title(tx.title)} - "
        f"{sign}{format_money(tx.amount_cents, currency)}"
    )


def render_history(screen: str, page: HistoryPage, currency: str) -> str:
    if screen == "expenses":
        heading = "📤 <b>Мои траты</b>"
        summary_line = (
            f"Всего: <b>{format_money(page.total_amount_cents, currency)}</b> · "
            f"{page.total_count} {expenses_word(page.total_count)}"
        )
        sign = ""
        empty_text = "Трат пока нет — стрик продолжается 🔥"
    elif screen == "incomes":
        heading = "📥 <b>Получения</b>"
        summary_line = (
            f"Всего: <b>{format_money(page.total_amount_cents, currency)}</b> · "
            f"{page.total_count} {operations_word(page.total_count)}"
        )
        sign = "+"
        empty_text = "Получений пока нет."
    elif screen == "deposits":
        heading = "📥 <b>Пополнения</b>"
        summary_line = (
            f"Всего: <b>{format_money(page.total_amount_cents, currency)}</b> · "
            f"{page.total_count} {deposits_word(page.total_count)}"
        )
        sign = "+"
        empty_text = (
            "Пополнений пока нет. Нажми «Показывать ежедневные», "
            "чтобы увидеть ежедневные начисления."
        )
    else:
        raise ValueError(f"Unknown history screen: {screen!r}")

    lines = [heading, summary_line]
    if page.items:
        lines.append("")
        lines.extend(_format_history_line(tx, currency, sign) for tx in page.items)
    else:
        lines.extend(["", empty_text])

    if page.total_pages > 1:
        lines.extend(["", f"Страница {page.page} из {page.total_pages}"])

    return "\n".join(lines)


def render_accrual_notification(
    accruals: list[NewAccrual],
    summary: Summary,
    currency: str,
    today: date,
) -> str:
    if not accruals:
        raise ValueError("accruals must not be empty")

    total_cents = sum(a.amount_cents for a in accruals)
    count = len(accruals)
    dates = sorted(a.accrual_date for a in accruals)
    today_iso = today.isoformat()

    if count == 1 and dates[0] == today_iso:
        return "\n".join(
            [
                "🎁 <b>Ежедневное начисление</b>",
                "",
                f"Сегодня на баланс зачислено <b>+{format_money(total_cents, currency)}</b>.",
                f"💰 Баланс: <b>{format_money(summary.balance_cents, currency)}</b>",
            ]
        )

    period = (
        format_date(dates[0])
        if dates[0] == dates[-1]
        else f"{format_date(dates[0])} – {format_date(dates[-1])}"
    )
    if count == 1:
        accrued_line = f"Начислено <b>+{format_money(total_cents, currency)}</b> за {period}."
    else:
        accrued_line = (
            f"Начислено <b>+{format_money(total_cents, currency)}</b> "
            f"за {count} {days_word(count)} ({period})."
        )

    return "\n".join(
        [
            "🎁 <b>Ежедневные начисления</b>",
            "",
            accrued_line,
            f"💰 Баланс: <b>{format_money(summary.balance_cents, currency)}</b>",
        ]
    )
