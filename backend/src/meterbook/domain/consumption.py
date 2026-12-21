"""Turn irregular meter readings into a daily consumption series.

Consumption between two readings is spread linearly over the time between them
and split into calendar days. All statistics (day, week, month, year, contract
period, custom range) are sums over this daily series.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from itertools import groupby

from .model import Direction, Reading

# A drop below this share of the previous maximum is treated as a meter reset
# (replacement or overflow). Smaller drops are treated as reading corrections.
RESET_THRESHOLD = 0.5


@dataclass
class Anomaly:
    at: datetime
    kind: str  # "reset" | "decrease" | "swap"
    previous: float
    value: float


@dataclass
class DailySeries:
    values: dict[date, float] = field(default_factory=dict)
    first: datetime | None = None
    last: datetime | None = None
    anomalies: list[Anomaly] = field(default_factory=list)

    @property
    def first_day(self) -> date | None:
        return self.first.date() if self.first else None

    @property
    def last_day(self) -> date | None:
        """Last day with measured data. A reading exactly at midnight closes the previous day."""
        if self.last is None:
            return None
        return (self.last - timedelta(microseconds=1)).date() if self.last.time() == time.min else self.last.date()

    def total(self, start: date, end: date) -> float:
        """Sum of consumption for the inclusive date range."""
        return sum(v for d, v in self.values.items() if start <= d <= end)

    def merge(self, other: DailySeries) -> DailySeries:
        values: dict[date, float] = defaultdict(float, self.values)
        for d, v in other.values.items():
            values[d] += v
        firsts = [x for x in (self.first, other.first) if x]
        lasts = [x for x in (self.last, other.last) if x]
        return DailySeries(
            values=dict(values),
            first=min(firsts) if firsts else None,
            last=max(lasts) if lasts else None,
            anomalies=self.anomalies + other.anomalies,
        )


def _spread(values: dict[date, float], t0: datetime, t1: datetime, amount: float) -> None:
    if amount == 0:
        return
    if t1 <= t0:
        values[t1.date()] += amount
        return
    span = (t1 - t0).total_seconds()
    cursor = t0
    while cursor < t1:
        next_midnight = datetime.combine(cursor.date() + timedelta(days=1), time.min)
        chunk_end = min(next_midnight, t1)
        values[cursor.date()] += amount * (chunk_end - cursor).total_seconds() / span
        cursor = chunk_end


def _rising_steps(readings: list[Reading], anomalies: list[Anomaly], allow_negative: bool = False):
    """Yield (t0, t1, consumption) for a rising meter.

    Uses a high-water mark: a small drop (correction) produces no consumption
    until the old maximum is passed again. A large drop is a reset: the new
    value counts as consumed since the meter started at zero. Several readings
    with the same timestamp and a large drop are a meter swap (old end value,
    new start value) and produce no consumption.
    """
    high: float | None = None
    prev_at: datetime | None = None
    for at, group in groupby(readings, key=lambda r: r.at):
        vals = [r.value for r in group]
        if len(vals) > 1 and min(vals) < RESET_THRESHOLD * max(vals):
            old_end, new_start = max(vals), min(vals)
            if high is not None and prev_at is not None and old_end > high:
                yield prev_at, at, old_end - high
            anomalies.append(Anomaly(at, "swap", old_end, new_start))
            high, prev_at = new_start, at
            continue
        value = max(vals)
        if high is None:
            high, prev_at = value, at
            continue
        if value >= high:
            yield prev_at, at, value - high
            high = value
        elif 0 <= value < RESET_THRESHOLD * high:  # a reset restarts at zero, never below
            anomalies.append(Anomaly(at, "reset", high, value))
            yield prev_at, at, value
            high = value
        elif allow_negative:
            yield prev_at, at, value - high  # meter ran backwards: negative consumption
            high = value
        else:
            anomalies.append(Anomaly(at, "decrease", high, value))
        prev_at = at


def _falling_steps(readings: list[Reading], anomalies: list[Anomaly]):
    prev: Reading | None = None
    for r in readings:
        if prev is not None:
            if r.value <= prev.value:
                yield prev.at, r.at, prev.value - r.value
            else:
                anomalies.append(Anomaly(r.at, "refill", prev.value, r.value))
        prev = r


def daily_consumption(
    readings: list[Reading],
    direction: Direction = Direction.RISING,
    share: float = 1.0,
    allow_negative: bool = False,
) -> DailySeries:
    if direction == Direction.FALLING:
        # a refill entered at one time (level before and after): the lower value comes first
        ordered = sorted(readings, key=lambda r: (r.at, r.value))
    else:
        ordered = sorted(readings, key=lambda r: r.at)
    series = DailySeries()
    if not ordered:
        return series
    series.first, series.last = ordered[0].at, ordered[-1].at
    values: dict[date, float] = defaultdict(float)

    if direction == Direction.INDIVIDUAL:
        for r in ordered:
            values[r.at.date()] += r.value * share
    elif direction == Direction.RISING:
        for t0, t1, amount in _rising_steps(ordered, series.anomalies, allow_negative):
            _spread(values, t0, t1, amount * share)
    else:
        for t0, t1, amount in _falling_steps(ordered, series.anomalies):
            _spread(values, t0, t1, amount * share)

    series.values = dict(values)
    return series
