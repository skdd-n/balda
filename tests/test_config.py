from __future__ import annotations

from pathlib import Path

import pytest

from balda.config import BASE_DIR, ConfigError, Settings

ENV_KEYS = (
    "BOT_TOKEN",
    "ALLOWED_USER_IDS",
    "TIMEZONE",
    "DAILY_ACCRUAL_AMOUNT",
    "CURRENCY",
    "DB_PATH",
    "HISTORY_PAGE_SIZE",
)


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def write_env(tmp_path: Path, **values: str) -> Path:
    path = tmp_path / "test.env"
    path.write_text(
        "\n".join(f"{key}={value}" for key, value in values.items()) + "\n",
        encoding="utf-8",
    )
    return path


def test_from_env_loads_all_settings(clean_env, tmp_path: Path) -> None:
    db_file = tmp_path / "custom.sqlite3"
    env_file = write_env(
        tmp_path,
        BOT_TOKEN="123456:ABC-DEF",
        ALLOWED_USER_IDS="111000111, 222000222,111000111",
        TIMEZONE="Europe/Minsk",
        DAILY_ACCRUAL_AMOUNT="5",
        CURRENCY="byn",
        DB_PATH=str(db_file),
        HISTORY_PAGE_SIZE="10",
    )

    settings = Settings.from_env(env_file)

    assert settings.bot_token == "123456:ABC-DEF"
    assert settings.allowed_user_ids == frozenset({111000111, 222000222})
    assert settings.timezone == "Europe/Minsk"
    assert settings.tzinfo.key == "Europe/Minsk"
    assert settings.daily_accrual_cents == 500
    assert settings.currency == "BYN"
    assert settings.db_path == db_file
    assert settings.history_page_size == 10
    assert settings.now().tzinfo is not None


def test_relative_db_path_is_relative_to_project_root(clean_env, tmp_path: Path) -> None:
    env_file = write_env(
        tmp_path,
        BOT_TOKEN="123:token",
        ALLOWED_USER_IDS="1,2",
        DB_PATH="data/relative.sqlite3",
    )
    settings = Settings.from_env(env_file)
    assert settings.db_path == BASE_DIR / "data/relative.sqlite3"


def test_defaults(clean_env, tmp_path: Path) -> None:
    env_file = write_env(tmp_path, BOT_TOKEN="123:token", ALLOWED_USER_IDS="1")
    settings = Settings.from_env(env_file)
    assert settings.timezone == "Europe/Minsk"
    assert settings.daily_accrual_cents == 500
    assert settings.currency == "BYN"
    assert settings.history_page_size == 8


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"ALLOWED_USER_IDS": "1"}, "BOT_TOKEN"),
        ({"BOT_TOKEN": "123:token"}, "ALLOWED_USER_IDS пуст"),
        ({"BOT_TOKEN": "123:token", "ALLOWED_USER_IDS": "abc"}, "не является числовым"),
        ({"BOT_TOKEN": "123:token", "ALLOWED_USER_IDS": "-5"}, "положительным"),
        ({"BOT_TOKEN": "no-colon", "ALLOWED_USER_IDS": "1"}, "выглядит некорректно"),
        (
            {"BOT_TOKEN": "123:t", "ALLOWED_USER_IDS": "1", "TIMEZONE": "Mars/Olympus"},
            "часовой пояс",
        ),
        (
            {"BOT_TOKEN": "123:t", "ALLOWED_USER_IDS": "1", "DAILY_ACCRUAL_AMOUNT": "0"},
            "больше нуля",
        ),
        (
            {"BOT_TOKEN": "123:t", "ALLOWED_USER_IDS": "1", "DAILY_ACCRUAL_AMOUNT": "abc"},
            "не является числом",
        ),
        (
            {"BOT_TOKEN": "123:t", "ALLOWED_USER_IDS": "1", "DAILY_ACCRUAL_AMOUNT": "NaN"},
            "не является числом",
        ),
        (
            {"BOT_TOKEN": "123:t", "ALLOWED_USER_IDS": "1", "DAILY_ACCRUAL_AMOUNT": "5.001"},
            "2 знака",
        ),
        (
            {"BOT_TOKEN": "123:t", "ALLOWED_USER_IDS": "1", "HISTORY_PAGE_SIZE": "0"},
            "от 1 до 10",
        ),
        (
            {"BOT_TOKEN": "123:t", "ALLOWED_USER_IDS": "1", "HISTORY_PAGE_SIZE": "11"},
            "от 1 до 10",
        ),
        (
            {"BOT_TOKEN": "123:t", "ALLOWED_USER_IDS": "1", "HISTORY_PAGE_SIZE": "many"},
            "целым числом",
        ),
        (
            {"BOT_TOKEN": "123:t", "ALLOWED_USER_IDS": "1", "CURRENCY": "B1"},
            "кодом валюты",
        ),
        (
            {"BOT_TOKEN": "123:t", "ALLOWED_USER_IDS": "1", "CURRENCY": "TOOLONGCODE"},
            "кодом валюты",
        ),
    ],
)
def test_invalid_settings(clean_env, tmp_path: Path, values: dict[str, str], message: str) -> None:
    env_file = write_env(tmp_path, **values)
    with pytest.raises(ConfigError, match=message):
        Settings.from_env(env_file)
