from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from balda.db import WalletDB
from balda.models import (
    DAILY_TITLE,
    HISTORY_KINDS,
    KIND_DAILY,
    KIND_DEPOSIT,
    KIND_EXPENSE,
)

START = date(2026, 12, 20)


def test_sync_users_is_idempotent_and_preserves_start_date(db: WalletDB) -> None:
    db.sync_users([1001, 2002, 1001], START)
    db.sync_users([2002, 3003], date(2026, 12, 25))

    created_until_25 = db.accrue_daily([1001, 2002, 3003], date(2026, 12, 25), 500)

    counts = {uid: 0 for uid in (1001, 2002, 3003)}
    for accrual in created_until_25:
        counts[accrual.user_id] += 1
    assert counts == {1001: 6, 2002: 6, 3003: 1}


def test_accrual_is_idempotent_and_catches_up(db: WalletDB) -> None:
    db.sync_users([1001, 2002], START)

    first = db.accrue_daily([1001, 2002], START, 500)
    assert len(first) == 2
    assert {item.accrual_date for item in first} == {"2026-12-20"}
    assert all(item.amount_cents == 500 and item.title == DAILY_TITLE for item in first)

    assert db.accrue_daily([1001, 2002], START, 500) == []

    catch_up = db.accrue_daily([1001, 2002], date(2026, 12, 23), 500)
    assert len(catch_up) == 6
    assert sorted(item.accrual_date for item in catch_up if item.user_id == 1001) == [
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
    ]
    assert db.accrue_daily([1001, 2002], date(2026, 12, 23), 500) == []

    summary = db.get_summary(1001, date(2026, 12, 23))
    assert summary.daily_cents == 2000
    assert summary.daily_count == 4
    assert summary.received_cents == 2000
    assert summary.balance_cents == 2000
    assert summary.streak_days == 4
    assert summary.best_streak_days == 4


def test_accrual_skips_unknown_users(db: WalletDB) -> None:
    assert db.accrue_daily([9999], date(2026, 12, 25), 500) == []


def test_summary_of_unknown_user_is_empty(db: WalletDB) -> None:
    summary = db.get_summary(9999, START)
    assert summary.balance_cents == 0
    assert summary.received_cents == 0
    assert summary.spent_cents == 0
    assert summary.streak_days == 0
    assert summary.best_streak_days == 0


def test_accrual_amount_must_be_positive(db: WalletDB) -> None:
    db.sync_users([1001], START)
    with pytest.raises(ValueError):
        db.accrue_daily([1001], START, 0)


def test_summary_totals_balance_and_isolation(db: WalletDB) -> None:
    db.sync_users([1001, 2002], START)
    db.accrue_daily([1001, 2002], date(2026, 12, 21), 500)
    db.add_deposit(1001, 1050, "Подарок", date(2026, 12, 21))
    db.add_expense(1001, 725, "Кофе", date(2026, 12, 21))

    summary = db.get_summary(1001, date(2026, 12, 21))
    assert summary.balance_cents == 1325
    assert summary.received_cents == 2050
    assert summary.spent_cents == 725
    assert summary.daily_cents == 1000
    assert summary.daily_count == 2
    assert summary.deposit_cents == 1050
    assert summary.deposit_count == 1
    assert summary.expense_count == 1
    assert summary.streak_days == 0
    assert summary.best_streak_days == 1

    db.add_expense(1001, 2000, "Книга", date(2026, 12, 21))
    summary = db.get_summary(1001, date(2026, 12, 21))
    assert summary.balance_cents == -675
    assert summary.received_cents == 2050
    assert summary.spent_cents == 2725
    assert summary.expense_count == 2
    assert summary.daily_cents == 1000
    assert summary.deposit_cents == 1050

    other = db.get_summary(2002, date(2026, 12, 21))
    assert other.balance_cents == 1000
    assert other.received_cents == 1000
    assert other.spent_cents == 0
    assert other.expense_count == 0
    assert other.deposit_count == 0
    assert other.streak_days == 2
    assert other.best_streak_days == 2


def test_streak_resets_on_expense_day_and_starts_next_day(db: WalletDB) -> None:
    db.sync_users([1001], START)
    db.add_expense(1001, 500, "Кофе", date(2026, 12, 22))

    s = db.get_summary(1001, date(2026, 12, 22))
    assert (s.streak_days, s.best_streak_days) == (0, 2)
    s = db.get_summary(1001, date(2026, 12, 23))
    assert (s.streak_days, s.best_streak_days) == (1, 2)
    s = db.get_summary(1001, date(2026, 12, 24))
    assert (s.streak_days, s.best_streak_days) == (2, 2)

    db.add_expense(1001, 200, "Снек", date(2026, 12, 24))
    s = db.get_summary(1001, date(2026, 12, 24))
    assert (s.streak_days, s.best_streak_days) == (0, 2)
    s = db.get_summary(1001, date(2026, 12, 25))
    assert (s.streak_days, s.best_streak_days) == (1, 2)


def test_streak_and_record_count_today_and_do_not_count_before_start(db: WalletDB) -> None:
    db.sync_users([1001, 2002], date(2026, 12, 25))

    s = db.get_summary(1001, date(2026, 12, 25))
    assert (s.streak_days, s.best_streak_days) == (1, 1)

    s = db.get_summary(1001, date(2026, 12, 28))
    assert (s.streak_days, s.best_streak_days) == (4, 4)

    db.add_expense(2002, 100, "Кофе", date(2026, 12, 25))
    s = db.get_summary(2002, date(2026, 12, 25))
    assert (s.streak_days, s.best_streak_days) == (0, 0)
    s = db.get_summary(2002, date(2026, 12, 26))
    assert (s.streak_days, s.best_streak_days) == (1, 1)


def test_streak_broken_yesterday_is_only_today(db: WalletDB) -> None:
    db.sync_users([1001], START)

    db.add_expense(1001, 100, "Вчера", date(2026, 12, 24))
    s = db.get_summary(1001, date(2026, 12, 25))
    assert (s.streak_days, s.best_streak_days) == (1, 4)
    s = db.get_summary(1001, date(2026, 12, 26))
    assert (s.streak_days, s.best_streak_days) == (2, 4)


def test_best_streak_record_tracks_longest_run(db: WalletDB) -> None:
    db.sync_users([1001], date(2026, 12, 1))
    db.add_expense(1001, 100, "Трата 1", date(2026, 12, 3))
    db.add_expense(1001, 100, "Трата 2", date(2026, 12, 8))

    s = db.get_summary(1001, date(2026, 12, 10))
    assert (s.streak_days, s.best_streak_days) == (2, 4)

    s = db.get_summary(1001, date(2026, 12, 12))
    assert (s.streak_days, s.best_streak_days) == (4, 4)

    s = db.get_summary(1001, date(2026, 12, 13))
    assert (s.streak_days, s.best_streak_days) == (5, 5)

    db.add_expense(1001, 100, "Трата 3", date(2026, 12, 14))
    s = db.get_summary(1001, date(2026, 12, 14))
    assert (s.streak_days, s.best_streak_days) == (0, 5)
    s = db.get_summary(1001, date(2026, 12, 15))
    assert (s.streak_days, s.best_streak_days) == (1, 5)

    db.add_expense(1001, 100, "Трата 4", date(2026, 12, 14))
    db.add_expense(1001, 100, "Трата 5", date(2026, 12, 14))
    s = db.get_summary(1001, date(2026, 12, 15))
    assert (s.streak_days, s.best_streak_days) == (1, 5)


def test_history_filters_order_and_pagination(db: WalletDB) -> None:
    db.sync_users([1001, 2002], START)
    db.accrue_daily([1001, 2002], date(2026, 12, 22), 500)

    db.add_deposit(1001, 2000, "Подарок", date(2026, 12, 22))
    db.add_deposit(1001, 5000, "Премия", date(2026, 12, 21))

    db.add_expense(1001, 100, "Кофе", date(2026, 12, 20))
    db.add_expense(1001, 200, "Обед", date(2026, 12, 22))
    db.add_expense(1001, 300, "Такси", date(2026, 12, 22))
    db.add_expense(1001, 400, "Книга", date(2026, 12, 21))

    page1 = db.list_transactions(1001, HISTORY_KINDS["expenses"], page=1, page_size=2)
    assert page1.total_count == 4
    assert page1.total_amount_cents == 1000
    assert page1.total_pages == 2
    assert page1.page == 1
    assert [tx.title for tx in page1.items] == ["Такси", "Обед"]
    assert all(tx.kind == KIND_EXPENSE for tx in page1.items)

    page2 = db.list_transactions(1001, HISTORY_KINDS["expenses"], page=2, page_size=2)
    assert [tx.title for tx in page2.items] == ["Книга", "Кофе"]
    assert page2.page == 2

    clamped = db.list_transactions(1001, HISTORY_KINDS["expenses"], page=99, page_size=2)
    assert clamped.page == 2
    assert [tx.title for tx in clamped.items] == ["Книга", "Кофе"]

    incomes = db.list_transactions(1001, HISTORY_KINDS["incomes"], page=1, page_size=2)
    assert incomes.total_count == 5
    assert incomes.total_amount_cents == 1500 + 2000 + 5000
    assert incomes.total_pages == 3
    assert [tx.title for tx in incomes.items] == ["Подарок", DAILY_TITLE]
    assert {tx.kind for tx in incomes.items} <= {KIND_DAILY, KIND_DEPOSIT}

    incomes_all = db.list_transactions(1001, HISTORY_KINDS["incomes"], page=1, page_size=20)
    assert {tx.kind for tx in incomes_all.items} == {KIND_DAILY, KIND_DEPOSIT}

    assert "daily" not in HISTORY_KINDS
    deposits = db.list_transactions(1001, HISTORY_KINDS["deposits"], page=1, page_size=20)
    assert deposits.total_count == 2
    assert deposits.total_amount_cents == 2000 + 5000
    assert [tx.title for tx in deposits.items] == ["Подарок", "Премия"]
    assert [tx.local_date for tx in deposits.items] == ["2026-12-22", "2026-12-21"]
    assert all(tx.kind == KIND_DEPOSIT for tx in deposits.items)

    empty = db.list_transactions(2002, HISTORY_KINDS["expenses"], page=5, page_size=2)
    assert empty.items == []
    assert empty.total_count == 0
    assert empty.total_amount_cents == 0
    assert empty.page == 1
    assert empty.total_pages == 1

    other_incomes = db.list_transactions(2002, HISTORY_KINDS["incomes"], page=1, page_size=20)
    assert other_incomes.total_count == 3
    assert other_incomes.total_amount_cents == 1500


def test_list_transactions_validates_arguments(db: WalletDB) -> None:
    with pytest.raises(ValueError):
        db.list_transactions(1001, [], page=1, page_size=2)
    with pytest.raises(ValueError):
        db.list_transactions(1001, [KIND_EXPENSE], page=1, page_size=0)


def test_add_transaction_validation_and_timestamps(db: WalletDB) -> None:
    db.sync_users([1001], START)

    with pytest.raises(ValueError):
        db.add_expense(1001, 0, "Ноль", START)
    with pytest.raises(ValueError):
        db.add_expense(1001, -100, "Минус", START)
    with pytest.raises(ValueError):
        db.add_expense(1001, 100, "   ", START)
    with pytest.raises(ValueError):
        db.add_expense(1001, 100, "Плохая дата", "2026-13-99")
    with pytest.raises(ValueError):
        db._insert_transaction(
            user_id=1001, kind=KIND_DAILY, amount_cents=100, title="x", local_date=START
        )

    tx_id = db.add_expense(1001, 100, "  Кофе  ", START, created_at="2026-12-20T10:00:00+00:00")
    assert isinstance(tx_id, int) and tx_id > 0
    page = db.list_transactions(1001, [KIND_EXPENSE], page=1, page_size=10)
    tx = page.items[0]
    assert tx.title == "Кофе"
    assert tx.created_at == "2026-12-20T10:00:00+00:00"
    assert tx.local_date == "2026-12-20"
    assert tx.kind == KIND_EXPENSE


def test_add_transaction_requires_known_user(db: WalletDB) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        db.add_deposit(9999, 100, "Тест", START)


def test_data_persists_after_reopen(tmp_path) -> None:
    path = tmp_path / "persist.sqlite3"
    first = WalletDB(path)
    first.sync_users([1001], START)
    first.accrue_daily([1001], date(2026, 12, 21), 500)
    first.add_deposit(1001, 1500, "Подарок", date(2026, 12, 21))
    first.add_expense(1001, 250, "Кофе", date(2026, 12, 21))
    first.close()

    second = WalletDB(path)
    try:
        assert second.accrue_daily([1001], date(2026, 12, 21), 500) == []
        summary = second.get_summary(1001, date(2026, 12, 21))
        assert summary.received_cents == 2500
        assert summary.spent_cents == 250
        assert summary.balance_cents == 2250
        assert summary.daily_count == 2
        assert summary.streak_days == 0
        assert summary.best_streak_days == 1
    finally:
        second.close()
