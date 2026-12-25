from __future__ import annotations

import pytest

from balda.handlers import _parse_history_callback


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("hist:expenses:1", ("expenses", 1)),
        ("hist:incomes:2", ("incomes", 2)),
        ("hist:deposits:1", ("deposits", 1)),
        ("hist:deposits:0", ("deposits", 1)),
        ("hist:incomes:-5", ("incomes", 1)),
    ],
)
def test_parse_history_callback_valid(raw: str, expected: tuple[str, int]) -> None:
    assert _parse_history_callback(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "hist",
        "hist:daily:1",
        "hist:unknown:1",
        "hist:incomes",
        "hist:incomes:1:extra",
        "hist:incomes:abc",
        "menu:main",
    ],
)
def test_parse_history_callback_invalid(raw: str) -> None:
    assert _parse_history_callback(raw) is None
