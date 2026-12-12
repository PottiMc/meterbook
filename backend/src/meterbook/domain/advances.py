"""Advance payments due under the contracts.

A contract has up to two advance streams: the main advance (``water``, the only one for every
kind but water) and, for water, a separate advance for the waste water. The waste water advance
shares the main schedule unless it has an own period.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import NamedTuple

from .costs import contract_on
from .model import ADVANCE_STREAMS, AdvanceStream, Contract
from .periods import add_months

# schedule anchor of a contract without start and first due date (any year before readings will do)
_NO_TERM_YEAR = 2000


def _on_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _add_months(d: date, months: int, day: int) -> date:
    index = d.year * 12 + d.month - 1 + months
    return _on_day(index // 12, index % 12 + 1, day)


def _has_advance(contract: Contract, stream: AdvanceStream) -> bool:
    if stream == "waste_water":
        return contract.waste_water_advance_amount > 0 or any(
            (c.waste_water_advance_amount or 0) > 0 for c in contract.price_changes)
    return contract.advance_amount > 0 or any((c.advance_amount or 0) > 0 for c in contract.price_changes)


def due_dates(contract: Contract, until: date, stream: AdvanceStream = "water") -> list[date]:
    """All due dates of a contract's advance stream up to ``until`` (inclusive).

    The first payment is due on the schedule's first due date or, if unset, on the
    contract start. Later payments fall on the schedule's day every period months.
    A contract without either (entered without a term) runs since ever: its payments
    fall on the schedule's day with January as the first month, like the contract form
    assumes; only those from the first reading on are set against costs.
    """
    if not _has_advance(contract, stream):
        return []
    schedule = contract.schedule(stream)
    first = schedule.first_due or contract.start or _on_day(_NO_TERM_YEAR, 1, schedule.day or 1)
    period = max(1, round(schedule.period_months or 1))
    dates: list[date] = []
    current = first
    step = 0
    while current <= until:
        if current.month not in schedule.skip_months:
            dates.append(current)
        step += period
        current = _add_months(date(first.year, first.month, 1), step, schedule.day or 1)
    return dates


def payments_per_year(contract: Contract, stream: AdvanceStream = "water") -> float:
    """Average number of payments per year of the schedule (skipped months left out).

    Monthly without skipped months: 12; every 2 months: 6; monthly with one skipped month: 11.
    """
    schedule = contract.schedule(stream)
    period = max(1, round(schedule.period_months or 1))
    first = schedule.first_due or contract.start or date(_NO_TERM_YEAR, 1, 1)
    # one full cycle: 12 payments every ``period`` months hit every reachable month equally often
    paid = sum(1 for k in range(12) if (first.month - 1 + k * period) % 12 + 1 not in schedule.skip_months)
    return paid / period


def advances_in_range(
    contracts: list[Contract], start: date, end: date, stream: AdvanceStream = "water",
) -> list[tuple[date, float]]:
    """(due date, amount) of one advance stream in the inclusive range.

    A payment counts only while its contract is the one in force on the due
    date, so a successor's schedule replaces the predecessor's. The newest
    contract keeps its schedule after its end date (it keeps running). The
    amount is the one in force on the due date (price changes can change it).
    """
    payments: list[tuple[date, float]] = []
    for c in contracts:
        for d in due_dates(c, end, stream):
            if d >= start and contract_on(d, contracts) is c:
                amount = c.advance_on(d, stream)
                if amount > 0:
                    payments.append((d, amount))
    return sorted(payments)


class AdvanceShare(NamedTuple):
    """One payment as far as it is set against the costs of a range."""

    stream: AdvanceStream
    due: date
    amount: float  # the whole payment
    counted: float  # the part set against the range's costs
    days: int | None  # days of its interval counted (None: counted in full on its due date)
    interval_days: int  # days until the next payment is due


def _intervals(contracts: list[Contract], end: date, stream: AdvanceStream) -> list[tuple[date, float, date]]:
    """(due date, amount, next due date) of the payments due up to ``end``."""
    payments = advances_in_range(contracts, date.min, end + timedelta(days=400), stream)
    out: list[tuple[date, float, date]] = []
    for i, (due, amount) in enumerate(payments):
        if due > end:
            break
        if i + 1 < len(payments):
            next_due = payments[i + 1][0]
        else:
            ref = contract_on(due, contracts)
            next_due = add_months(due, max(1, round(ref.schedule(stream).period_months or 1)) if ref else 1)
        out.append((due, amount, next_due))
    return out


def advance_shares(
    contracts: list[Contract], start: date, end: date, covered_from: date, prorated: bool,
    stream: AdvanceStream | None = None,
) -> list[AdvanceShare]:
    """The payments set against the costs of ``start``..``end`` (see advances_covered / advances_prorated)."""
    if stream is None:
        return sorted((p for s in ADVANCE_STREAMS for p in advance_shares(contracts, start, end, covered_from, prorated, s)),
                      key=lambda p: (p.due, p.stream))
    result: list[AdvanceShare] = []
    if prorated:
        first_day = max(start, covered_from)
        if end < first_day:
            return []
        for due, amount, next_due in _intervals(contracts, end, stream):
            interval = max(1, (next_due - due).days)
            overlap = (min(next_due - timedelta(days=1), end) - max(due, first_day)).days + 1
            if overlap > 0:
                result.append(AdvanceShare(stream, due, amount, amount * overlap / interval, overlap, interval))
        return result
    if end < start:
        return []
    for due, amount, next_due in _intervals(contracts, end, stream):
        interval = max(1, (next_due - due).days)
        if due >= covered_from:
            if due >= start:
                result.append(AdvanceShare(stream, due, amount, amount, None, interval))
            continue
        # costs begin inside the period: the payment before pays for its first days with its share.
        # From the period's start on, a payment due before it belongs to the period before (as on the bill)
        if start < covered_from <= end and next_due > covered_from:
            days = (next_due - covered_from).days
            result.append(AdvanceShare(stream, due, amount, amount * days / interval, days, interval))
    return result


def advances_covered(
    contracts: list[Contract], start: date, end: date, covered_from: date, stream: AdvanceStream | None = None,
) -> list[tuple[date, date, float]]:
    """(counted on, due date, amount) of the payments in ``start``..``end`` that pay for days from ``covered_from`` on.

    Before ``covered_from`` (the first day with readings) there are no costs, so payments for that time are
    not set against costs: a payment due earlier counts only with the share of its interval (until the next
    payment) from ``covered_from`` on, and is counted on ``covered_from``. Payments from ``covered_from`` on
    count in full on their due date, so the result does not depend on how the range is split into buckets.
    Without ``stream`` the payments of all streams are returned.
    """
    return sorted((p.due if p.days is None else covered_from, p.due, p.counted)
                  for p in advance_shares(contracts, start, end, covered_from, False, stream))


def advances_prorated(
    contracts: list[Contract], start: date, end: date, covered_from: date, stream: AdvanceStream | None = None,
) -> list[tuple[date, float]]:
    """(due date, share) of the payments that pay for days in ``max(start, covered_from)``..``end``.

    A payment pays for the days from its due date until the next payment is due; only the share of
    those days inside the range counts. Months and weeks thereby get exactly the advances for their own
    days, the same days the costs are counted for (a payment due on the 15th pays half into the next
    month). Summed over adjacent ranges the shares add up to the whole payments.
    Without ``stream`` the payments of all streams are returned.
    """
    return sorted((p.due, p.counted) for p in advance_shares(contracts, start, end, covered_from, True, stream))
