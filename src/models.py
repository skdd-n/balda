from __future__ import annotations

from dataclasses import dataclass

KIND_DAILY = "daily"
KIND_DEPOSIT = "deposit"
KIND_EXPENSE = "expense"

DAILY_TITLE = "Ежедневное начисление"
DEFAULT_EXPENSE_TITLE = "Без названия"
DEFAULT_DEPOSIT_TITLE = "Пополнение"


HISTORY_KINDS: dict[str, tuple[str, ...]] = {
    "expenses": (KIND_EXPENSE,),
    "incomes": (KIND_DAILY, KIND_DEPOSIT),
    "deposits": (KIND_DEPOSIT,),
}


@dataclass(frozen=True, slots=True)
class Summary:
    balance_cents: int
    received_cents: int
    spent_cents: int
    daily_cents: int
    daily_count: int
    deposit_cents: int
    deposit_count: int
    expense_count: int
    streak_days: int
    best_streak_days: int


@dataclass(frozen=True, slots=True)
class Transaction:
    id: int
    user_id: int
    kind: str
    amount_cents: int
    title: str
    local_date: str
    created_at: str


@dataclass(frozen=True, slots=True)
class NewAccrual:
    user_id: int
    accrual_date: str
    amount_cents: int
    title: str


@dataclass(frozen=True, slots=True)
class HistoryPage:
    items: list[Transaction]
    total_count: int
    total_amount_cents: int
    page: int
    total_pages: int
