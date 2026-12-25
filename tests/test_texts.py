from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from balda.models import (
    DAILY_TITLE,
    KIND_DAILY,
    KIND_DEPOSIT,
    KIND_EXPENSE,
    HistoryPage,
    NewAccrual,
    Summary,
    Transaction,
)
from balda.texts import (
    accruals_word,
    days_word,
    deposit_saved_notice,
    deposits_word,
    expense_saved_notice,
    expenses_word,
    format_date,
    operations_word,
    render_accrual_notification,
    render_balance,
    render_deposit_prompt,
    render_expense_prompt,
    render_history,
    render_main,
)

BASE_SUMMARY = Summary(
    balance_cents=24_550,
    received_cents=30_000,
    spent_cents=5_450,
    daily_cents=20_000,
    daily_count=4,
    deposit_cents=10_000,
    deposit_count=1,
    expense_count=1,
    streak_days=3,
    best_streak_days=7,
)


def tx(
    tx_id: int,
    kind: str,
    amount_cents: int,
    title: str,
    local_date: str = "2026-12-25",
) -> Transaction:
    return Transaction(
        id=tx_id,
        user_id=1001,
        kind=kind,
        amount_cents=amount_cents,
        title=title,
        local_date=local_date,
        created_at="2026-12-25T10:00:00+00:00",
    )


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (0, "дней"),
        (1, "день"),
        (2, "дня"),
        (4, "дня"),
        (5, "дней"),
        (11, "дней"),
        (12, "дней"),
        (14, "дней"),
        (21, "день"),
        (22, "дня"),
        (25, "дней"),
        (101, "день"),
        (111, "дней"),
        (112, "дней"),
    ],
)
def test_days_word(n: int, expected: str) -> None:
    assert days_word(n) == expected


def test_other_plural_words() -> None:
    assert [expenses_word(n) for n in (0, 1, 2, 5, 21)] == [
        "трат",
        "трата",
        "траты",
        "трат",
        "трата",
    ]
    assert [deposits_word(n) for n in (0, 1, 2, 5)] == [
        "пополнений",
        "пополнение",
        "пополнения",
        "пополнений",
    ]
    assert [accruals_word(n) for n in (0, 1, 2, 5)] == [
        "начислений",
        "начисление",
        "начисления",
        "начислений",
    ]
    assert [operations_word(n) for n in (0, 1, 2, 5)] == [
        "операций",
        "операция",
        "операции",
        "операций",
    ]


def test_format_date() -> None:
    assert format_date("2026-12-25") == "25.12.2026"
    assert format_date("2026-01-02") == "02.01.2026"
    assert format_date("not-a-date") == "not-a-date"


def test_render_main_without_and_with_notice() -> None:
    text = render_main(BASE_SUMMARY, "BYN")
    assert "💼 <b>Твой кошелёк</b>" in text
    assert "💰 Баланс: <b>245,50 BYN</b>" in text
    assert "📥 Получено всего: <b>300,00 BYN</b>" in text
    assert "📤 Потрачено всего: <b>54,50 BYN</b>" in text
    assert "🔥 Стрик без трат: <b>3 дня</b> подряд" in text
    assert "🏆 Рекорд без трат: <b>7 дней</b>" in text
    assert text.startswith("💼")

    with_notice = render_main(
        BASE_SUMMARY, "BYN", notice="✅ Трата записана: Кофе — <b>12,50 BYN</b>"
    )
    assert with_notice.startswith("✅ Трата записана: Кофе — <b>12,50 BYN</b>\n\n💼")


def test_render_main_negative_balance_and_zero_streak() -> None:
    summary = replace(BASE_SUMMARY, balance_cents=-500, streak_days=0, best_streak_days=0)
    text = render_main(summary, "BYN")
    assert "💰 Баланс: <b>-5,00 BYN</b>" in text
    assert "🔥 Стрик без трат: <b>0 дней</b> подряд" in text
    assert "🏆 Рекорд без трат: <b>0 дней</b>" in text


def test_render_record_plural_forms() -> None:
    assert "🏆 Рекорд без трат: <b>1 день</b>" in render_main(
        replace(BASE_SUMMARY, best_streak_days=1), "BYN"
    )
    assert "🏆 Рекорд без трат: <b>2 дня</b>" in render_main(
        replace(BASE_SUMMARY, best_streak_days=2), "BYN"
    )
    assert "🏆 Рекорд без трат: <b>5 дней</b>" in render_main(
        replace(BASE_SUMMARY, best_streak_days=5), "BYN"
    )


def test_render_balance_breakdown() -> None:
    text = render_balance(BASE_SUMMARY, "BYN")
    assert "💳 <b>Баланс</b>" in text
    assert "💰 Сейчас на балансе: <b>245,50 BYN</b>" in text
    assert "📥 Получено всего: <b>300,00 BYN</b>" in text
    assert "• Ежедневные начисления: 200,00 BYN (4 начисления)" in text
    assert "• Пополнения: 100,00 BYN (1 пополнение)" in text
    assert "📤 Потрачено всего: <b>54,50 BYN</b> (1 трата)" in text
    assert "🔥 Стрик без трат: <b>3 дня</b> подряд" in text
    assert "🏆 Рекорд без трат: <b>7 дней</b>" in text
    assert "сбрасывается" in text
    assert "самая длинная серия" in text


def test_render_prompts() -> None:
    expense = render_expense_prompt("BYN")
    assert "Новая трата" in expense
    assert "<code>12.50 Кофе</code>" in expense
    assert "Без названия" in expense
    assert "/cancel" in expense

    deposit = render_deposit_prompt("BYN")
    assert "Пополнение баланса" in deposit
    assert "<code>20 Подарок</code>" in deposit
    assert "«Пополнение»" in deposit
    assert "/cancel" in deposit


def test_saved_notices_escape_html() -> None:
    expense = expense_saved_notice("<b>Суп & Ко</b>", 1250, "BYN")
    assert expense == "✅ Трата записана: &lt;b&gt;Суп &amp; Ко&lt;/b&gt; — <b>12,50 BYN</b>"

    deposit = deposit_saved_notice("Подарок", 2000, "BYN")
    assert deposit == "✅ Пополнение записано: Подарок — <b>+20,00 BYN</b>"


def test_history_expenses_format_and_escaping() -> None:
    page = HistoryPage(
        items=[
            tx(2, KIND_EXPENSE, 1250, "Кофе", "2026-12-25"),
            tx(1, KIND_EXPENSE, 1000, "<b>Суп & Ко</b>", "2026-12-24"),
        ],
        total_count=2,
        total_amount_cents=2250,
        page=1,
        total_pages=1,
    )
    text = render_history("expenses", page, "BYN")
    assert "📤 <b>Мои траты</b>" in text
    assert "Всего: <b>22,50 BYN</b> · 2 траты" in text
    assert "25.12.2026 - Кофе - 12,50 BYN" in text
    assert "24.12.2026 - &lt;b&gt;Суп &amp; Ко&lt;/b&gt; - 10,00 BYN" in text
    assert "<b>Суп & Ко</b>" not in text
    assert "Страница" not in text


def test_history_incomes_include_daily_and_deposits_with_plus() -> None:
    page = HistoryPage(
        items=[
            tx(3, KIND_DEPOSIT, 2000, "Подарок", "2026-12-25"),
            tx(2, KIND_DAILY, 500, DAILY_TITLE, "2026-12-25"),
            tx(1, KIND_DAILY, 500, DAILY_TITLE, "2026-12-24"),
        ],
        total_count=3,
        total_amount_cents=3000,
        page=1,
        total_pages=1,
    )
    text = render_history("incomes", page, "BYN")
    assert "📥 <b>Получения</b>" in text
    assert "Всего: <b>30,00 BYN</b> · 3 операции" in text
    assert "25.12.2026 - Подарок - +20,00 BYN" in text
    assert "25.12.2026 - Ежедневное начисление - +5,00 BYN" in text
    assert "24.12.2026 - Ежедневное начисление - +5,00 BYN" in text


def test_history_deposits_only_screen() -> None:
    page = HistoryPage(
        items=[
            tx(2, KIND_DEPOSIT, 2000, "Подарок", "2026-12-25"),
            tx(1, KIND_DEPOSIT, 500, "Премия", "2026-12-24"),
        ],
        total_count=2,
        total_amount_cents=2500,
        page=1,
        total_pages=1,
    )
    text = render_history("deposits", page, "BYN")
    assert "📥 <b>Пополнения</b>" in text
    assert "Всего: <b>25,00 BYN</b> · 2 пополнения" in text
    assert "25.12.2026 - Подарок - +20,00 BYN" in text
    assert "24.12.2026 - Премия - +5,00 BYN" in text
    assert "Ежедневное начисление" not in text


@pytest.mark.parametrize(
    ("screen", "empty_text"),
    [
        ("expenses", "Трат пока нет — стрик продолжается 🔥"),
        ("incomes", "Получений пока нет."),
        (
            "deposits",
            "Пополнений пока нет. Нажми «Показывать ежедневные», "
            "чтобы увидеть ежедневные начисления.",
        ),
    ],
)
def test_history_empty_screens(screen: str, empty_text: str) -> None:
    page = HistoryPage(
        items=[],
        total_count=0,
        total_amount_cents=0,
        page=1,
        total_pages=1,
    )
    text = render_history(screen, page, "BYN")
    assert "Всего: <b>0,00 BYN</b>" in text
    assert empty_text in text
    assert "Страница" not in text


def test_history_pagination_footer() -> None:
    page = HistoryPage(
        items=[tx(1, KIND_EXPENSE, 100, "Кофе", "2026-12-20")],
        total_count=9,
        total_amount_cents=900,
        page=2,
        total_pages=3,
    )
    text = render_history("expenses", page, "BYN")
    assert "Всего: <b>9,00 BYN</b> · 9 трат" in text
    assert "Страница 2 из 3" in text


@pytest.mark.parametrize("screen", ["unknown", "daily"])
def test_history_unknown_screen(screen: str) -> None:
    page = HistoryPage(items=[], total_count=0, total_amount_cents=0, page=1, total_pages=1)
    with pytest.raises(ValueError):
        render_history(screen, page, "BYN")


def test_history_respects_telegram_message_limit_for_worst_case_titles() -> None:
    items = [tx(i, KIND_EXPENSE, 100, "&" * 60, "2026-12-25") for i in range(1, 9)]
    page = HistoryPage(
        items=items,
        total_count=80,
        total_amount_cents=8000,
        page=10,
        total_pages=10,
    )
    text = render_history("expenses", page, "BYN")
    assert len(text) < 4096
    assert "&amp;" * 60 in text


def test_accrual_notification_single_today() -> None:
    accruals = [NewAccrual(1001, "2026-12-25", 500, DAILY_TITLE)]
    summary = replace(BASE_SUMMARY, balance_cents=500, received_cents=500, spent_cents=0)
    text = render_accrual_notification(accruals, summary, "BYN", date(2026, 12, 25))
    assert "🎁 <b>Ежедневное начисление</b>" in text
    assert "Сегодня на баланс зачислено <b>+5,00 BYN</b>." in text
    assert "💰 Баланс: <b>5,00 BYN</b>" in text


def test_accrual_notification_catch_up() -> None:
    accruals = [
        NewAccrual(1001, "2026-12-23", 500, DAILY_TITLE),
        NewAccrual(1001, "2026-12-24", 500, DAILY_TITLE),
        NewAccrual(1001, "2026-12-25", 500, DAILY_TITLE),
    ]
    text = render_accrual_notification(accruals, BASE_SUMMARY, "BYN", date(2026, 12, 25))
    assert "🎁 <b>Ежедневные начисления</b>" in text
    assert "Начислено <b>+15,00 BYN</b> за 3 дня (23.12.2026 – 25.12.2026)." in text
    assert "💰 Баланс: <b>245,50 BYN</b>" in text


def test_accrual_notification_single_past_date() -> None:
    accruals = [NewAccrual(1001, "2026-12-24", 500, DAILY_TITLE)]
    text = render_accrual_notification(accruals, BASE_SUMMARY, "BYN", date(2026, 12, 25))
    assert "Начислено <b>+5,00 BYN</b> за 24.12.2026." in text


def test_accrual_notification_requires_accruals() -> None:
    with pytest.raises(ValueError):
        render_accrual_notification([], BASE_SUMMARY, "BYN", date(2026, 12, 25))
