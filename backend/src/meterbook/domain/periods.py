"""Period buckets for statistics: day, week, month, year, contract, custom."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from enum import StrEnum

from ..messages import Msg
from .model import Contract


class Period(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    YEAR = "year"
    CONTRACT = "contract"
    CUSTOM = "custom"


def _month_end(d: date) -> date:
    first_next = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return first_next - timedelta(days=1)


def add_months(d: date, months: int) -> date:
    """``d`` shifted by whole calendar months; the day is clamped to the month's length (31.01. + 1 → 28./29.02.)."""
    index = d.year * 12 + d.month - 1 + months
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def _term_months(start: date, end: date) -> int | None:
    """Length of the inclusive term ``start``..``end`` in whole calendar months, if it is one."""
    after = end + timedelta(days=1)
    months = (after.year - start.year) * 12 + after.month - start.month
    return months if months > 0 and add_months(start, months) == after else None


def _renewals(c_start: date, c_end: date, until: date) -> list[tuple[date, date]]:
    """Terms following ``c_start``..``c_end`` up to ``until``.

    A term of whole calendar months (e.g. one year) renews by calendar months, so a
    contract 01.01.–31.12. renews 01.01.–31.12. also across leap years. Other terms
    renew by the same number of days.
    """
    result: list[tuple[date, date]] = []
    months = _term_months(c_start, c_end)
    if months is not None:
        k = 1
        while (next_start := add_months(c_start, k * months)) <= until:
            result.append((next_start, add_months(c_start, (k + 1) * months) - timedelta(days=1)))
            k += 1
        return result
    term = c_end - c_start
    next_start = c_end + timedelta(days=1)
    while next_start <= until and term.days > 0:
        next_end = next_start + term
        result.append((next_start, next_end))
        next_start = next_end + timedelta(days=1)
    return result


def _contract_years(c_start: date, last: date, cut: bool) -> list[tuple[date, date]]:
    """Contract years ``c_start`` .. ``c_start`` + 1 year − 1 day … that begin on or before ``last``.

    ``cut``: the last year ends on ``last`` (a successor starts after it), else it runs to its full end.
    Years count by calendar months like renewals, so a start on 29.02. gives 28.02. – 27.02.
    """
    result: list[tuple[date, date]] = []
    k = 0
    while (y_start := add_months(c_start, 12 * k)) <= last:
        y_end = add_months(c_start, 12 * (k + 1)) - timedelta(days=1)
        result.append((y_start, min(y_end, last) if cut else y_end))
        k += 1
    return result


def buckets(
    period: Period,
    start: date,
    end: date,
    contracts: list[Contract] | None = None,
) -> list[tuple[date, date, str]]:
    """Inclusive (start, end, label) ranges covering ``start``..``end``. Labels are :class:`Msg` (``period.*``)."""
    result: list[tuple[date, date, str]] = []
    if period == Period.CUSTOM:
        return [(start, end, Msg("period.custom", f"{start:%Y-%m-%d} – {end:%Y-%m-%d}", start=start, end=end))]
    if period == Period.CONTRACT:
        ordered = sorted(contracts or [], key=lambda c: c.start or date.min)
        for i, c in enumerate(ordered):
            if c.start is None and c.end is None and len(ordered) == 1:
                # a contract without a term runs in calendar years (its advances start in January)
                year = start.year
                while date(year, 1, 1) <= end:
                    y_start, y_end = date(year, 1, 1), date(year, 12, 31)
                    result.append((y_start, y_end, Msg("period.contract", f"{c.name} ({y_start:%Y-%m-%d} – {y_end:%Y-%m-%d})",
                                                       name=c.name, start=y_start, end=y_end)))
                    year += 1
                return result
            c_start = c.start or start
            c_end = c.end or end
            # a successor starting on the end day takes over that day
            cut = i + 1 < len(ordered) and ordered[i + 1].start is not None and ordered[i + 1].start <= c_end
            if cut:
                c_end = ordered[i + 1].start - timedelta(days=1)
            # a contract with a start but no end is billed in contract years from its start; the newest one
            # runs to the end of its current contract year, an earlier one until its successor starts
            terms = _contract_years(c_start, c_end, cut) if c.start is not None and c.end is None else [(c_start, c_end)]
            for t_start, t_end in terms:
                if not (t_end < start or t_start > end or t_end < t_start):
                    result.append((t_start, t_end, Msg("period.contract",
                                                       f"{c.name} ({t_start:%Y-%m-%d} – {t_end:%Y-%m-%d})",
                                                       name=c.name, start=t_start, end=t_end)))
            if i + 1 == len(ordered) and c.end is not None:
                # newest contract renews for the same term until a successor is entered; without a
                # start the term is unknown (the range start is no term): it renews by years
                term_start = c_start if c.start is not None else add_months(c_end + timedelta(days=1), -12)
                for next_start, next_end in _renewals(term_start, c_end, end):
                    if next_end >= start:
                        result.append((next_start, next_end, Msg(
                        "period.contract_renewed", f"{c.name}, renewed ({next_start:%Y-%m-%d} – {next_end:%Y-%m-%d})",
                        name=c.name, start=next_start, end=next_end)))
        return result

    cursor = start
    if period == Period.YEAR:
        cursor = date(start.year, 1, 1)
        while cursor <= end:
            result.append((cursor, date(cursor.year, 12, 31), Msg("period.year", str(cursor.year), year=cursor.year)))
            cursor = date(cursor.year + 1, 1, 1)
    elif period == Period.MONTH:
        cursor = date(start.year, start.month, 1)
        while cursor <= end:
            last = _month_end(cursor)
            result.append((cursor, last, Msg("period.month", f"{cursor:%m/%Y}", year=cursor.year, month=cursor.month,
                                             start=cursor)))
            cursor = last + timedelta(days=1)
    elif period == Period.WEEK:
        cursor = start - timedelta(days=start.weekday())
        while cursor <= end:
            iso = cursor.isocalendar()
            result.append((cursor, cursor + timedelta(days=6), Msg("period.week", f"CW {iso.week:02d}/{iso.year}",
                                                                   week=iso.week, year=iso.year, start=cursor)))
            cursor += timedelta(days=7)
    elif period == Period.DAY:
        while cursor <= end:
            result.append((cursor, cursor, Msg("period.day", f"{cursor:%Y-%m-%d}", at=cursor)))
            cursor += timedelta(days=1)
    return result
