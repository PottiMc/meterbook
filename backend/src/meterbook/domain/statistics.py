"""Aggregations over meter chains: totals and costs for any date range."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from .consumption import DailySeries, daily_consumption
from .costs import DayCost, costs_for_range
from .model import Contract, Meter, Tariff


def chain(meters: list[Meter], key: str) -> list[Meter]:
    """The newest meter of the replacement chain containing ``key`` plus all its
    predecessors (several old meters may share one successor), newest last."""
    by_key = {m.key: m for m in meters}
    newest = key
    seen = {newest}
    while newest in by_key and by_key[newest].successor_key in by_key and by_key[newest].successor_key not in seen:
        newest = by_key[newest].successor_key  # type: ignore[assignment]
        seen.add(newest)
    if newest not in by_key:
        return []
    predecessors: dict[str, list[str]] = {}
    for m in meters:
        if m.successor_key:
            predecessors.setdefault(m.successor_key, []).append(m.key)
    ancestors: list[Meter] = []
    stack, visited = [newest], {newest}
    while stack:
        for pred in predecessors.get(stack.pop(), []):
            if pred not in visited and pred in by_key:
                visited.add(pred)
                ancestors.append(by_key[pred])
                stack.append(pred)
    ancestors.sort(key=lambda m: m.readings[0].at if m.readings else datetime.min)
    return ancestors + [by_key[newest]]


def chain_series(meters: list[Meter]) -> DailySeries:
    series = DailySeries()
    for m in meters:
        series = series.merge(daily_consumption(m.readings, m.direction, m.share, m.allow_negative))
    return series


def billing(meter: Meter, meters: list[Meter], contracts: list[Contract]) -> tuple[list[Contract], bool]:
    """Contracts that bill this meter and whether only the unit price applies.

    A submeter with tariff "parent" uses the contracts of its parent meter
    (respecting the parent's exclusions) and pays only the unit price.
    """
    if meter.tariff == Tariff.PARENT and meter.parent_key:
        parent = next((m for m in meters if m.key == meter.parent_key), None)
        if parent is not None:
            return contracts_for(parent, contracts), True
    return contracts_for(meter, contracts), False


def contracts_for(meter: Meter, contracts: list[Contract]) -> list[Contract]:
    return [c for c in contracts if c.kind == meter.kind and c.key not in meter.excluded_contracts]


@dataclass
class RangeResult:
    start: date
    end: date
    consumption: float
    costs: DayCost


def range_result(
    series: DailySeries,
    meter: Meter,
    contracts: list[Contract],
    start: date,
    end: date,
    meters: list[Meter] | None = None,
) -> RangeResult:
    billed_by, energy_only = billing(meter, meters or [meter], contracts)
    return RangeResult(
        start=start,
        end=end,
        consumption=series.total(start, end),
        costs=costs_for_range(series.values, billed_by, start, end, meter.energy_factor, energy_only,
                              meter.register, meter_unit=meter.unit),
    )
