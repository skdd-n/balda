from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from .models import (
    DAILY_TITLE,
    KIND_DAILY,
    KIND_DEPOSIT,
    KIND_EXPENSE,
    HistoryPage,
    NewAccrual,
    Summary,
    Transaction,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id    INTEGER PRIMARY KEY,
    start_date TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    kind         TEXT NOT NULL CHECK (kind IN ('daily', 'deposit', 'expense')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    title        TEXT NOT NULL,
    local_date   TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    accrual_date TEXT,
    CHECK (
        (kind = 'daily' AND accrual_date IS NOT NULL)
        OR (kind <> 'daily' AND accrual_date IS NULL)
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_daily_accrual
    ON transactions(user_id, accrual_date)
    WHERE kind = 'daily';

CREATE INDEX IF NOT EXISTS idx_tx_user_kind_date
    ON transactions(user_id, kind, local_date DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_tx_user_date
    ON transactions(user_id, local_date);
"""


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class WalletDB:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

        self._conn = sqlite3.connect(
            self.path,
            check_same_thread=False,
            isolation_level=None,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = NORMAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    # ------------------------------------------------------------------ users

    def sync_users(self, user_ids: Iterable[int], today: date) -> None:
        now = _utc_now()
        start = today.isoformat()
        rows = [(int(user_id), start, now) for user_id in sorted(set(user_ids))]
        if not rows:
            return
        with self._transaction() as conn:
            conn.executemany(
                """
                INSERT INTO users (user_id, start_date, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO NOTHING
                """,
                rows,
            )

    # ------------------------------------------------------------- accruals

    def accrue_daily(
        self,
        user_ids: Iterable[int],
        today: date,
        amount_cents: int,
    ) -> list[NewAccrual]:
        if amount_cents <= 0:
            raise ValueError("amount_cents must be positive")

        created: list[NewAccrual] = []
        now = _utc_now()

        with self._transaction() as conn:
            for user_id in sorted({int(uid) for uid in user_ids}):
                user_row = conn.execute(
                    "SELECT start_date FROM users WHERE user_id = ?",
                    (user_id,),
                ).fetchone()
                if user_row is None:
                    continue

                start = date.fromisoformat(user_row["start_date"])
                latest_row = conn.execute(
                    """
                    SELECT MAX(accrual_date) AS latest
                    FROM transactions
                    WHERE user_id = ? AND kind = 'daily'
                    """,
                    (user_id,),
                ).fetchone()
                latest = latest_row["latest"]

                if latest is None:
                    cursor = start
                else:
                    cursor = max(start, date.fromisoformat(latest) + timedelta(days=1))

                while cursor <= today:
                    accrual_date = cursor.isoformat()
                    result = conn.execute(
                        """
                        INSERT OR IGNORE INTO transactions (
                            user_id, kind, amount_cents, title,
                            local_date, created_at, accrual_date
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            user_id,
                            KIND_DAILY,
                            amount_cents,
                            DAILY_TITLE,
                            accrual_date,
                            now,
                            accrual_date,
                        ),
                    )
                    if result.rowcount:
                        created.append(
                            NewAccrual(
                                user_id=user_id,
                                accrual_date=accrual_date,
                                amount_cents=amount_cents,
                                title=DAILY_TITLE,
                            )
                        )
                    cursor += timedelta(days=1)

        return created

    # ---------------------------------------------------------- transactions

    def _insert_transaction(
        self,
        *,
        user_id: int,
        kind: str,
        amount_cents: int,
        title: str,
        local_date: date | str,
        created_at: str | None = None,
    ) -> int:
        if kind not in (KIND_DEPOSIT, KIND_EXPENSE):
            raise ValueError("kind must be deposit or expense")
        if amount_cents <= 0:
            raise ValueError("amount_cents must be positive")
        clean_title = (title or "").strip()
        if not clean_title:
            raise ValueError("title must not be empty")

        local_date_iso = local_date.isoformat() if isinstance(local_date, date) else str(local_date)

        date.fromisoformat(local_date_iso)
        created = created_at or _utc_now()

        with self._transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO transactions
                    (user_id, kind, amount_cents, title, local_date, created_at, accrual_date)
                VALUES (?, ?, ?, ?, ?, ?, NULL)
                """,
                (user_id, kind, amount_cents, clean_title, local_date_iso, created),
            )
            return int(cursor.lastrowid)

    def add_expense(
        self,
        user_id: int,
        amount_cents: int,
        title: str,
        local_date: date | str,
        created_at: str | None = None,
    ) -> int:
        return self._insert_transaction(
            user_id=user_id,
            kind=KIND_EXPENSE,
            amount_cents=amount_cents,
            title=title,
            local_date=local_date,
            created_at=created_at,
        )

    def add_deposit(
        self,
        user_id: int,
        amount_cents: int,
        title: str,
        local_date: date | str,
        created_at: str | None = None,
    ) -> int:
        return self._insert_transaction(
            user_id=user_id,
            kind=KIND_DEPOSIT,
            amount_cents=amount_cents,
            title=title,
            local_date=local_date,
            created_at=created_at,
        )

    # --------------------------------------------------------------- queries

    def get_summary(self, user_id: int, today: date) -> Summary:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    COALESCE(SUM(
                        CASE WHEN kind IN ('daily', 'deposit') THEN amount_cents ELSE 0 END
                    ), 0) AS received_cents,
                    COALESCE(SUM(
                        CASE WHEN kind = 'expense' THEN amount_cents ELSE 0 END
                    ), 0) AS spent_cents,
                    COALESCE(SUM(
                        CASE WHEN kind = 'daily' THEN amount_cents ELSE 0 END
                    ), 0) AS daily_cents,
                    COALESCE(SUM(
                        CASE WHEN kind = 'daily' THEN 1 ELSE 0 END
                    ), 0) AS daily_count,
                    COALESCE(SUM(
                        CASE WHEN kind = 'deposit' THEN amount_cents ELSE 0 END
                    ), 0) AS deposit_cents,
                    COALESCE(SUM(
                        CASE WHEN kind = 'deposit' THEN 1 ELSE 0 END
                    ), 0) AS deposit_count,
                    COALESCE(SUM(
                        CASE WHEN kind = 'expense' THEN 1 ELSE 0 END
                    ), 0) AS expense_count
                FROM transactions
                WHERE user_id = ?
                """,
                (user_id,),
            ).fetchone()

            user_row = self._conn.execute(
                "SELECT start_date FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            start_date = (
                date.fromisoformat(user_row["start_date"]) if user_row is not None else None
            )
            expense_rows = self._conn.execute(
                """
                SELECT DISTINCT local_date
                FROM transactions
                WHERE user_id = ? AND kind = 'expense'
                """,
                (user_id,),
            ).fetchall()

        expense_dates = {date.fromisoformat(r["local_date"]) for r in expense_rows}

        streak = 0
        best_streak = 0
        if start_date is not None and start_date <= today:
            day = start_date
            while day <= today:
                if day in expense_dates:
                    streak = 0
                else:
                    streak += 1
                    if streak > best_streak:
                        best_streak = streak
                day += timedelta(days=1)

        received = int(row["received_cents"])
        spent = int(row["spent_cents"])
        return Summary(
            balance_cents=received - spent,
            received_cents=received,
            spent_cents=spent,
            daily_cents=int(row["daily_cents"]),
            daily_count=int(row["daily_count"]),
            deposit_cents=int(row["deposit_cents"]),
            deposit_count=int(row["deposit_count"]),
            expense_count=int(row["expense_count"]),
            streak_days=streak,
            best_streak_days=best_streak,
        )

    def list_transactions(
        self,
        user_id: int,
        kinds: Iterable[str],
        page: int = 1,
        page_size: int = 8,
    ) -> HistoryPage:
        kind_list = tuple(dict.fromkeys(kinds))
        if not kind_list:
            raise ValueError("kinds must not be empty")
        if page_size <= 0:
            raise ValueError("page_size must be positive")

        placeholders = ", ".join("?" for _ in kind_list)
        params = (user_id, *kind_list)

        with self._lock:
            totals = self._conn.execute(
                f"""
                SELECT COUNT(*) AS cnt, COALESCE(SUM(amount_cents), 0) AS total
                FROM transactions
                WHERE user_id = ? AND kind IN ({placeholders})
                """,
                params,
            ).fetchone()
            total_count = int(totals["cnt"])
            total_amount = int(totals["total"])
            total_pages = max(1, (total_count + page_size - 1) // page_size)
            current_page = min(max(1, page), total_pages)
            offset = (current_page - 1) * page_size
            rows = self._conn.execute(
                f"""
                SELECT id, user_id, kind, amount_cents, title, local_date, created_at
                FROM transactions
                WHERE user_id = ? AND kind IN ({placeholders})
                ORDER BY local_date DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (*params, page_size, offset),
            ).fetchall()

        items = [
            Transaction(
                id=int(r["id"]),
                user_id=int(r["user_id"]),
                kind=str(r["kind"]),
                amount_cents=int(r["amount_cents"]),
                title=str(r["title"]),
                local_date=str(r["local_date"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]
        return HistoryPage(
            items=items,
            total_count=total_count,
            total_amount_cents=total_amount,
            page=current_page,
            total_pages=total_pages,
        )
