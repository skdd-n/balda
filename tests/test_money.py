from __future__ import annotations

import pytest

from balda.money import EntryParseError, format_money, parse_entry

NBSP = "\u00a0"


@pytest.mark.parametrize(
    ("raw", "expected_cents", "expected_title"),
    [
        ("12.50 Кофе", 1250, "Кофе"),
        ("5,5 Проезд", 550, "Проезд"),
        ("20 Подарок на день рождения", 2000, "Подарок на день рождения"),
        ("12.50 - Кофе", 1250, "Кофе"),
        ("12.50 — Кофе", 1250, "Кофе"),
        ("7: Обед", 700, "Обед"),
        ("12.50   Кофе   с   собой", 1250, "Кофе с собой"),
        ("12.50\nКофе", 1250, "Кофе"),
        ("+5 бонус", 500, "бонус"),
        ("0.01 Копейка", 1, "Копейка"),
        ("1000000 Максимум", 100_000_000, "Максимум"),
    ],
)
def test_parse_entry_valid(raw: str, expected_cents: int, expected_title: str) -> None:
    parsed = parse_entry(raw, default_title="Без названия")
    assert parsed.amount_cents == expected_cents
    assert parsed.title == expected_title


@pytest.mark.parametrize(
    ("raw", "default_title", "expected_title"),
    [
        ("20", "Пополнение", "Пополнение"),
        ("20   ", "Пополнение", "Пополнение"),
        ("20 -", "Пополнение", "Пополнение"),
        ("20 кофе", "Без названия", "кофе"),
    ],
)
def test_parse_entry_default_title(raw: str, default_title: str, expected_title: str) -> None:
    parsed = parse_entry(raw, default_title=default_title)
    assert parsed.title == expected_title


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "Кофе 12.50",
        "12.50.5 Кофе",
        "12.50Кофе",
        "abc",
        "1e3 Кофе",
        ".5 Кофе",
        "12,50,0 Кофе",
        "-",
    ],
)
def test_parse_entry_bad_format(raw: str) -> None:
    with pytest.raises(EntryParseError, match="Не понял сумму"):
        parse_entry(raw, default_title="X")


@pytest.mark.parametrize("raw", ["0 Кофе", "0.00 Кофе", "-5 Кофе", "-0.01 Кофе"])
def test_parse_entry_non_positive(raw: str) -> None:
    with pytest.raises(EntryParseError, match="больше нуля"):
        parse_entry(raw, default_title="X")


@pytest.mark.parametrize("raw", ["5.123 Кофе", "0.001 Кофе"])
def test_parse_entry_too_many_decimals(raw: str) -> None:
    with pytest.raises(EntryParseError, match="знаков после запятой"):
        parse_entry(raw, default_title="X")


def test_parse_entry_too_large() -> None:
    with pytest.raises(EntryParseError, match="Слишком большая сумма"):
        parse_entry("1000000.01 Кофе", default_title="X")


def test_parse_entry_too_long_title() -> None:
    with pytest.raises(EntryParseError, match="Слишком длинное название"):
        parse_entry("5 " + "а" * 61, default_title="X")


def test_parse_entry_max_title_length_allowed() -> None:
    parsed = parse_entry("5 " + "а" * 60, default_title="X")
    assert len(parsed.title) == 60


def test_parse_entry_custom_limits() -> None:
    with pytest.raises(EntryParseError, match="максимум 10,00 BYN"):
        parse_entry("10.01 Кофе", default_title="X", max_amount_cents=1000)
    with pytest.raises(EntryParseError, match="максимум 3 символов"):
        parse_entry("5 Кофе", default_title="X", max_title_length=3)


@pytest.mark.parametrize(
    ("cents", "currency", "expected"),
    [
        (0, "BYN", "0,00 BYN"),
        (5, "BYN", "0,05 BYN"),
        (500, "BYN", "5,00 BYN"),
        (1250, "BYN", "12,50 BYN"),
        (100_000_000, "BYN", f"1{NBSP}000{NBSP}000,00 BYN"),
        (-500, "BYN", "-5,00 BYN"),
        (-123456789, "USD", f"-1{NBSP}234{NBSP}567,89 USD"),
    ],
)
def test_format_money(cents: int, currency: str, expected: str) -> None:
    assert format_money(cents, currency) == expected
