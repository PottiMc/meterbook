"""Forecast of future daily consumption.

Method: the daily profile of up to three previous years, each scaled by a trend
factor (consumption of the last ``trend_days`` days compared to the same days in
that year). The mean is the expectation, the lowest and highest scaled year give
the range. Structural changes (new PV system, heat pump, more people) are caught
by the trend factor; seasonality comes from the profile. Without a full year of
history the daily average of the last ``FALLBACK_DAYS`` days is used with a ±20 %
range (short window, so a seasonal trend like rising heating demand shows up).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .consumption import DailySeries

TREND_DAYS = 30
FALLBACK_DAYS = 14
PROFILE_YEARS = 3
FACTOR_LIMITS = (1 / 3, 3.0)
FALLBACK_SPREAD = 0.2


@dataclass(frozen=True)
class DayForecast:
    expected: float
    low: float
    high: float


def _shift_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:  # 29 February
        return d.replace(year=d.year - years, day=28)


class Forecaster:
    """Profile forecast. Days in ``excluded`` (holiday, burst pipe, …) are ignored as
    reference: averages use only the remaining days, profiles skip them."""

    def __init__(self, series: DailySeries, trend_days: int = TREND_DAYS, profile_years: int = PROFILE_YEARS,
                 excluded: set[date] | None = None):
        self.series = series
        self.excluded = excluded or set()
        self.first = series.first_day
        self.last = series.last_day
        self.trend_days = trend_days
        self._factors: dict[int, float] = {}
        self._fallback: float | None = None
        if self.first is None or self.last is None:
            return
        window_start = max(self.first, self.last - timedelta(days=trend_days - 1))
        recent = self._mean(window_start, self.last)
        for k in range(1, profile_years + 1):
            s, e = _shift_years(window_start, k), _shift_years(self.last, k)
            if s < self.first:
                break
            base = self._mean(s, e)
            if recent is not None and base:
                self._factors[k] = min(max(recent / base, FACTOR_LIMITS[0]), FACTOR_LIMITS[1])
        fb_start = max(self.first, self.last - timedelta(days=FALLBACK_DAYS - 1))
        self._fallback = self._mean(fb_start, self.last) or 0.0

    def _mean(self, start: date, end: date) -> float | None:
        """Average per day over the range, without excluded days."""
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        usable = [d for d in days if d not in self.excluded]
        if not usable:
            return None
        return sum(self.series.values.get(d, 0.0) for d in usable) / len(usable)

    @property
    def available(self) -> bool:
        return self.last is not None

    def day(self, d: date) -> DayForecast:
        values: list[float] = []
        for k, factor in self._factors.items():
            shifted = _shift_years(d, k)
            if self.first and self.last and self.first <= shifted <= self.last and shifted not in self.excluded:
                values.append(self.series.values.get(shifted, 0.0) * factor)
        if values:
            return DayForecast(sum(values) / len(values), min(values), max(values))
        base = self._fallback or 0.0
        spread = abs(base) * FALLBACK_SPREAD  # a meter running backwards has a negative base
        return DayForecast(base, base - spread, base + spread)

    def future_days(self, start: date, end: date) -> list[date]:
        """Days in the inclusive range that lie after the last reading."""
        if self.last is None:
            return []
        first_future = max(start, self.last + timedelta(days=1))
        return [first_future + timedelta(days=i) for i in range((end - first_future).days + 1)]

    def range(self, start: date, end: date) -> tuple[dict[date, float], float, float]:
        """Expected daily values for future days in the range, plus low/high totals."""
        expected: dict[date, float] = {}
        low = high = 0.0
        for d in self.future_days(start, end):
            f = self.day(d)
            expected[d] = f.expected
            low += f.low
            high += f.high
        return expected, low, high
