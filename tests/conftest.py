from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import pytest

from balda.config import Settings
from balda.db import WalletDB

START_DATE = date(2026, 12, 20)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        bot_token="123456:TEST_TOKEN",
        allowed_user_ids=frozenset({1001, 2002}),
        timezone="Europe/Minsk",
        daily_accrual_cents=500,
        currency="BYN",
        db_path=tmp_path / "wallet.sqlite3",
        history_page_size=8,
    )


@pytest.fixture
def db(settings: Settings) -> Iterator[WalletDB]:
    database = WalletDB(settings.db_path)
    try:
        yield database
    finally:
        database.close()
