"""Advance payments due under the contracts."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from .costs import contract_on
from .model import Contract
from .periods import add_months


def _on_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _add_months(d: date, months: int, day: int) -> date:
    index = d.year * 12 + d.month - 1 + months
    return _on_day(index // 12, index % 12 + 1, day)


def due_dates(contract: Contract, until: date) -> list[date]:
    """All due dates of a contract up to ``until`` (inclusive).

    The first payment is due on ``advance_first_due`` or, if unset, on the
    contract start. Later payments fall on ``advance_day`` every
    ``advance_period_months`` months.
    """
    has_advance = contract.advance_amount > 0 or any((c.advance_amount or 0) > 0 for c in contract.price_changes)
    if not has_advance or contract.start is None:
        return []
    first = contract.advance_first_due or contract.start
    period = max(1, round(contract.advance_period_months or 1))
    dates: list[date] = []
    current = first
    step = 0
    while current <= until:
        if current.month not in contract.advance_skip_months:
            dates.append(current)
        step += period
        current = _add_months(date(first.year, first.month, 1), step, contract.advance_day or 1)
    return dates


def payments_per_year(contract: Contract) -> float:
    """Average number of payments per year of the contract's schedule (skipped months left out).

    Monthly without skipped months: 12; every 2 months: 6; monthly with one skipped month: 11.
    """
    period = max(1, round(contract.advance_period_months or 1))
    first = contract.advance_first_due or contract.start or date(2000, 1, 1)
    # one full cycle: 12 payments every ``period`` months hit every reachable month equally often
    paid = sum(1 for k in range(12) if (first.month - 1 + k * period) % 12 + 1 not in contract.advance_skip_months)
    return paid / period


def advances_in_range(contracts: list[Contract], start: date, end: date) -> list[tuple[date, float]]:
    """(due date, amount) in the inclusive range.

    A payment counts only while its contract is the one in force on the due
    date, so a successor's schedule replaces the predecessor's. The newest
    contract keeps its schedule after its end date (it keeps running). The
    amount is the one in force on the due date (price changes can change it).
    """
    payments: list[tuple[date, float]] = []
    for c in contracts:
        for d in due_dates(c, end):
            if d >= start and contract_on(d, contracts) is c:
                amount = c.advance_amount_on(d)
                if amount > 0:
                    payments.append((d, amount))
    return sorted(payments)


def advances_covered(
    contracts: list[Contract], start: date, end: date, covered_from: date,
) -> list[tuple[date, date, float]]:
    """(counted on, due date, amount) of the payments in ``start``..``end`` that pay for days from ``covered_from`` on.

    Before ``covered_from`` (the first day with readings) there are no costs, so payments for that time are
    not set against costs: a payment due earlier counts only with the share of its interval (until the next
    payment) from ``covered_from`` on, and is counted on ``covered_from``. Payments from ``covered_from`` on
    count in full on their due date, so the result does not depend on how the range is split into buckets.
    """
    if end < start:
        return []
    payments = advances_in_range(contracts, date.min, end + timedelta(days=400))
    result: list[tuple[date, date, float]] = []
    for i, (due, amount) in enumerate(payments):
        if due > end:
            break
        if due >= covered_from:
            if due >= start:
                result.append((due, due, amount))
            continue
        if not start <= covered_from <= end:
            continue
        if i + 1 < len(payments):
            next_due = payments[i + 1][0]
        else:
            ref = contract_on(due, contracts)
            next_due = add_months(due, max(1, round(ref.advance_period_months or 1)) if ref else 1)
        if next_due > covered_from:
            share = (next_due - covered_from).days / max(1, (next_due - due).days)
            result.append((covered_from, due, amount * share))
    return result
