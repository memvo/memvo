"""Amount parsing.

Exports disagree on separators: "1,234.56", "1.234,56", "1 234,56", "(12.50)",
"-12.50", "12.50-", "EUR 1.500,00". Amounts are kept as Decimal and counted in
units of 1/SCALE so that sums are exact. Units are an int for bank amounts; an
amount with more than four decimals, such as 18 for most on-chain coins, stays
a Decimal in the same units. Nothing is rounded.
"""

from __future__ import annotations

import re
from decimal import Context, Decimal, Inexact, InvalidOperation

SCALE = 10_000
_SHIFT = 4
# Wide enough for any 256-bit integer at any token scale. A result that would
# need rounding raises instead.
EXACT = Context(prec=400, traps=[Inexact, InvalidOperation])

_CURRENCY = re.compile(r"[A-Za-z$€£¥₹₩₫₱฿]+")


class AmountError(ValueError):
    pass


def parse_amount(text: str) -> Decimal:
    raw = text
    s = text.strip().replace(" ", " ").replace("−", "-")
    if not s:
        raise AmountError("empty amount")

    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1].strip()
    if s.endswith("-"):
        negative, s = True, s[:-1].strip()
    if s.startswith("-"):
        negative, s = not negative, s[1:].strip()
    elif s.startswith("+"):
        s = s[1:].strip()

    s = _CURRENCY.sub("", s).strip()
    if s.startswith("-"):
        negative, s = not negative, s[1:].strip()
    s = s.replace(" ", "").replace("'", "")
    if not s or not re.fullmatch(r"[0-9.,]+", s):
        raise AmountError(f"not an amount: {raw!r}")

    s = _normalise_separators(s)
    try:
        value = Decimal(s)
    except InvalidOperation as exc:
        raise AmountError(f"not an amount: {raw!r}") from exc
    return -value if negative else value


def _normalise_separators(s: str) -> str:
    if s in (".", ",") or re.search(r"[.,]{2}", s):
        raise AmountError(f"malformed number {s!r}")
    dot, comma = s.rfind("."), s.rfind(",")
    if dot >= 0 and comma >= 0:
        decimal_mark = "." if dot > comma else ","
    elif dot >= 0 or comma >= 0:
        mark = "." if dot >= 0 else ","
        parts = s.split(mark)
        # One mark followed by exactly three digits is a thousands group
        # ("1.500" in a European export), unless the integer part is 0 ("0.500").
        if len(parts) > 2 or (len(parts[-1]) == 3 and parts[0] not in ("", "0")):
            return s.replace(mark, "")
        decimal_mark = mark
    else:
        return s
    thousands = "," if decimal_mark == "." else "."
    s = s.replace(thousands, "")
    if s.count(decimal_mark) > 1:
        raise AmountError(f"ambiguous separators in {s!r}")
    return s.replace(decimal_mark, ".")


def to_scaled(value: Decimal) -> int:
    scaled = value * SCALE
    if scaled != scaled.to_integral_value():
        raise AmountError(f"{value} has more than 4 decimal places")
    return int(scaled)


def units(value: Decimal) -> int | Decimal:
    """Value to units, exact at any number of decimals."""
    return _tidy(EXACT.scaleb(value, _SHIFT))


def total(*parts: int | Decimal) -> int | Decimal:
    acc = Decimal(0)
    for part in parts:
        acc = EXACT.add(acc, Decimal(part))
    return _tidy(acc)


def _tidy(value: Decimal) -> int | Decimal:
    whole = value.to_integral_value()
    return int(whole) if value == whole else value


def from_units(amount: int | Decimal) -> Decimal:
    return EXACT.scaleb(Decimal(amount), -_SHIFT)


def plain(value: Decimal) -> str:
    """Every digit, no exponent, no trailing zeros."""
    return f"{EXACT.normalize(value):f}"


def fmt(amount: int | Decimal) -> str:
    value = from_units(amount)
    cents = EXACT.scaleb(value, 2)
    if cents == cents.to_integral_value():
        return f"{value:,.2f}"
    return f"{EXACT.normalize(value):,f}"
