from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

MAX_AMOUNT_CENTS = 100_000_000  # 1 000 000,00 BYN
MAX_TITLE_LENGTH = 60

_AMOUNT_RE = re.compile(
    r"^([+-]?[0-9]+(?:[.,][0-9]+)?)(?:(?:\s+|:\s*)(.*))?$",
    re.DOTALL,
)
_LEADING_SEPARATOR_RE = re.compile(r"^[\-—–:]\s*")
_NBSP = "\u00a0"


class EntryParseError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ParsedEntry:
    amount_cents: int
    title: str


def format_money(cents: int, currency: str = "BYN") -> str:
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    grouped = f"{whole:,}".replace(",", _NBSP)
    return f"{sign}{grouped},{frac:02d} {currency}"


def parse_entry(
    text: str,
    *,
    default_title: str,
    currency: str = "BYN",
    max_title_length: int = MAX_TITLE_LENGTH,
    max_amount_cents: int = MAX_AMOUNT_CENTS,
) -> ParsedEntry:
    raw = (text or "").strip()
    match = _AMOUNT_RE.match(raw)
    if match is None:
        raise EntryParseError("Не понял сумму. Напиши так: 12.50 Кофе")

    amount_raw, rest = match.groups()
    try:
        amount = Decimal(amount_raw.replace(",", "."))
    except InvalidOperation as exc:
        raise EntryParseError("Не понял сумму. Напиши так: 12.50 Кофе") from exc

    if amount <= 0:
        raise EntryParseError("Сумма должна быть больше нуля.")
    if amount.as_tuple().exponent < -2:
        raise EntryParseError("Слишком много знаков после запятой — максимум 2.")

    amount_cents = int(amount * 100)
    if amount_cents > max_amount_cents:
        raise EntryParseError(
            f"Слишком большая сумма — максимум {format_money(max_amount_cents, currency)}."
        )

    title = " ".join((rest or "").split())
    if title:
        title = _LEADING_SEPARATOR_RE.sub("", title).strip()
    if not title:
        title = default_title
    if len(title) > max_title_length:
        raise EntryParseError(f"Слишком длинное название — максимум {max_title_length} символов.")

    return ParsedEntry(amount_cents=amount_cents, title=title)
