"""Fixed reading days of a meter ("MM-DD"), e.g. the yearly reading on 12-31 or a reading for the bill.

Stored in one text column, comma separated and sorted ("03-31,12-31"). A fixed day is due from that
day on until a reading on or shortly before it exists (``LEAD_DAYS``); after ``DUE_DAYS`` it is no
longer reminded (the interval reminder still is).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

MAX_DATES = 12
LEAD_DAYS = 3  # a reading up to this many days before the fixed day counts for it
DUE_DAYS = 30  # how long a missed fixed day stays due

_FORMAT = re.compile(r"^(\d{1,2})-(\d{1,2})$")


def _parts(text: str) -> tuple[int, int]:
    match = _FORMAT.match(text.strip())
    if not match:
        raise ValueError(f"“{text}” is no day of the year (MM-DD, e.g. 12-31)")
    month, day = int(match[1]), int(match[2])
    try:
        date(2000, month, day)  # leap year: 02-29 is allowed (falls on 02-28 in other years)
    except ValueError as exc:
        raise ValueError(f"“{text}” is no day of the year (MM-DD, e.g. 12-31)") from exc
    return month, day


def normalize(values: list[str] | str | None) -> list[str]:
    """Checked, sorted, unique "MM-DD" values; raises ValueError for anything else."""
    if values is None:
        return []
    if isinstance(values, str):
        values = [v for v in values.split(",") if v.strip()]
    days = sorted({_parts(v) for v in values})
    if len(days) > MAX_DATES:
        raise ValueError(f"at most {MAX_DATES} reading days per meter")
    return [f"{m:02d}-{d:02d}" for m, d in days]


def to_db(values: list[str] | None) -> str | None:
    days = normalize(values)
    return ",".join(days) if days else None


def from_db(text: str | None) -> list[str]:
    try:
        return normalize(text)
    except ValueError:
        return []  # written by hand or an older version: no fixed days rather than an error page


def on_year(value: str, year: int) -> date:
    month, day = _parts(value)
    try:
        return date(year, month, day)
    except ValueError:  # 02-29 outside a leap year
        return date(year, month, day - 1)


def last_occurrence(value: str, today: date) -> date:
    """The fixed day this year, or last year if it is still ahead."""
    this_year = on_year(value, today.year)
    return this_year if this_year <= today else on_year(value, today.year - 1)


def next_occurrence(value: str, today: date) -> date:
    """The fixed day this year if it is today or later, else next year."""
    this_year = on_year(value, today.year)
    return this_year if this_year >= today else on_year(value, today.year + 1)


def covered(day: date, last_reading: datetime | None) -> bool:
    """A reading on or shortly before the fixed day exists."""
    return last_reading is not None and last_reading.date() >= day - timedelta(days=LEAD_DAYS)


def due_since(values: list[str], last_reading: datetime | None, today: date) -> date | None:
    """The fixed day that is due today (the earliest one), None if none is."""
    due = [
        day for v in values
        if (day := last_occurrence(v, today)) > today - timedelta(days=DUE_DAYS) and not covered(day, last_reading)
    ]
    return min(due) if due else None


def next_due(values: list[str], last_reading: datetime | None, today: date) -> date | None:
    """The next fixed day that is not covered yet (today or later)."""
    days = []
    for v in values:
        day = next_occurrence(v, today)
        if covered(day, last_reading):
            day = on_year(v, day.year + 1)
        days.append(day)
    return min(days) if days else None
