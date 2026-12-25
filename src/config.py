from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


class ConfigError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    allowed_user_ids: frozenset[int]
    timezone: str
    daily_accrual_cents: int
    currency: str
    db_path: Path
    history_page_size: int = 8

    @property
    def tzinfo(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def now(self) -> datetime:
        return datetime.now(self.tzinfo)

    def today(self) -> date:
        return self.now().date()

    @classmethod
    def from_env(cls, env_file: str | Path | None = None) -> Settings:
        env_path = Path(env_file) if env_file is not None else BASE_DIR / ".env"
        load_dotenv(env_path, override=False)

        token = (os.getenv("BOT_TOKEN") or "").strip()
        if not token:
            raise ConfigError("BOT_TOKEN не задан. Укажи токен бота в .env.")
        if ":" not in token:
            raise ConfigError("BOT_TOKEN выглядит некорректно. Проверь токен из @BotFather.")

        allowed = _parse_allowed_ids(os.getenv("ALLOWED_USER_IDS", ""))

        tz_name = (os.getenv("TIMEZONE") or "Europe/Minsk").strip()
        try:
            ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ConfigError(f"Неизвестный часовой пояс TIMEZONE={tz_name!r}.") from exc

        daily_accrual_cents = _parse_daily_accrual(os.getenv("DAILY_ACCRUAL_AMOUNT", "5"))

        currency = (os.getenv("CURRENCY") or "BYN").strip().upper()
        if not (currency.isascii() and currency.isalpha() and 1 <= len(currency) <= 8):
            raise ConfigError("CURRENCY должна быть коротким буквенным кодом валюты, например BYN.")

        raw_db_path = (os.getenv("DB_PATH") or "data/balda.sqlite3").strip()
        db_path = Path(raw_db_path).expanduser()
        if not db_path.is_absolute():
            db_path = BASE_DIR / db_path

        page_size = _parse_page_size(os.getenv("HISTORY_PAGE_SIZE", "8"))

        return cls(
            bot_token=token,
            allowed_user_ids=allowed,
            timezone=tz_name,
            daily_accrual_cents=daily_accrual_cents,
            currency=currency,
            db_path=db_path,
            history_page_size=page_size,
        )


def _parse_allowed_ids(raw: str) -> frozenset[int]:
    ids: set[int] = set()
    for chunk in raw.replace(";", ",").split(","):
        value = chunk.strip()
        if not value:
            continue
        try:
            user_id = int(value)
        except ValueError as exc:
            raise ConfigError(
                f"ALLOWED_USER_IDS: {value!r} не является числовым Telegram ID."
            ) from exc
        if user_id <= 0:
            raise ConfigError("ALLOWED_USER_IDS: Telegram ID должен быть положительным числом.")
        ids.add(user_id)

    if not ids:
        raise ConfigError("ALLOWED_USER_IDS пуст — укажи хотя бы один Telegram ID.")
    return frozenset(ids)


def _parse_daily_accrual(raw: str) -> int:
    value = raw.strip().replace(",", ".")
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise ConfigError(f"DAILY_ACCRUAL_AMOUNT={raw!r} не является числом.") from exc
    if not amount.is_finite():
        raise ConfigError(f"DAILY_ACCRUAL_AMOUNT={raw!r} не является числом.")
    if amount <= 0:
        raise ConfigError("DAILY_ACCRUAL_AMOUNT должно быть больше нуля.")
    if amount.as_tuple().exponent < -2:
        raise ConfigError("DAILY_ACCRUAL_AMOUNT: максимум 2 знака после запятой.")
    return int(amount * 100)


def _parse_page_size(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"HISTORY_PAGE_SIZE={raw!r} не является целым числом.") from exc

    if not 1 <= value <= 10:
        raise ConfigError("HISTORY_PAGE_SIZE должно быть от 1 до 10.")
    return value
