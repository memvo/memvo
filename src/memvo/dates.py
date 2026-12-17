"""Date parsing for statement exports.

Slash dates are ambiguous (03/04/2026). The importer looks at every date in a
file before choosing day-first or month-first, so one file is never parsed
two different ways.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

# English, Dutch, French, German, Indonesian, Italian, Portuguese and Spanish,
# full and abbreviated. Accented names are listed both ways.
_MONTH_NAMES = (
    "jan january januari januar janeiro janv janvier gen gennaio ene enero",
    "feb february februari februar fev fevereiro fevrier fév février févr fevr febbraio febrero",
    "mar march maret maart mrt märz maerz marz mrz mär mars marzo março marco",
    "apr april avr avril aprile abr abril",
    "may mei mai maio mag maggio mayo",
    "jun june juni juin junho giu giugno junio",
    "jul july juli juil juillet julho lug luglio julio",
    "aug august agu agustus augustus août aout ago agosto",
    "sep sept september septembre set setembro settembre septiembre setiembre",
    "oct october okt oktober octobre out outubro ott ottobre octubre",
    "nov november nop nopember novembre novembro noviembre",
    "dec december des desember dez dezember décembre decembre déc dezembro dic dicembre diciembre",
)
_MONTHS = {name: i for i, names in enumerate(_MONTH_NAMES, start=1) for name in names.split()}

_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ].*)?$")
_SLASH = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})(?:\s.*)?$")
_YMD_SLASH = re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})(?:\s.*)?$")
_NAMED = re.compile(r"^(\d{1,2})\.?[\s\-]+(?:de\s+)?([^\W\d_]+)\.?[\s\-,]+(?:de\s+)?(\d{2,4})$")
_NAMED_US = re.compile(r"^([^\W\d_]+)\.?\s+(\d{1,2}),?\s+(\d{4})$")


class DateError(ValueError):
    pass


def _year(y: str) -> int:
    n = int(y)
    return n + 2000 if len(y) == 2 else n


def slash_order(samples: list[str]) -> str:
    """Return "dmy" or "mdy" for a column of slash dates."""
    for s in samples:
        m = _SLASH.match(s.strip())
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 >= b:
            return "dmy"
        if b > 12 >= a:
            return "mdy"
    return "dmy"


def parse_date(text: str, order: str = "dmy") -> date:
    s = text.strip()
    try:
        if m := _ISO.match(s):
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if m := _YMD_SLASH.match(s):
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if m := _SLASH.match(s):
            a, b, y = int(m.group(1)), int(m.group(2)), _year(m.group(3))
            return date(y, b, a) if order == "dmy" else date(y, a, b)
        if m := _NAMED.match(s):
            month = _MONTHS.get(m.group(2).lower())
            if month:
                return date(_year(m.group(3)), month, int(m.group(1)))
        if m := _NAMED_US.match(s):
            month = _MONTHS.get(m.group(1).lower())
            if month:
                return date(int(m.group(3)), month, int(m.group(2)))
        if s.isdigit() and len(s) in (10, 13):
            ts = int(s) / (1000 if len(s) == 13 else 1)
            return datetime.fromtimestamp(ts, timezone.utc).date()
    except ValueError as exc:
        raise DateError(f"not a date: {text!r}") from exc
    raise DateError(f"not a date: {text!r}")
