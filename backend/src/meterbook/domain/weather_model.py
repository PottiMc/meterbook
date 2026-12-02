"""Temperature-dependent consumption: degree-day regression and forecast.

Daily consumption = base load + factor × heating degree days, where
HDD(t) = max(0, base temperature − daily mean temperature). The base
temperature (12–18 °C) is chosen by the best fit. Forecast temperatures come
from the weather forecast for the next days and from the long-term daily mean
("normal") of earlier years after that.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

from .consumption import DailySeries
from .forecast import DayForecast

MIN_DAYS = 60
MIN_R2 = 0.3
Z80 = 1.2816  # 80 % interval


@dataclass(frozen=True)
class Temperature:
    t_mean: float
    kind: str  # measured | forecast | normal
    t_std: float = 0.0  # spread of the daily mean across years (normals) or forecast uncertainty


def hdd(t: float, base: float) -> float:
    return max(0.0, base - t)


@dataclass(frozen=True)
class WeatherModel:
    base_temp: float
    intercept: float  # consumption per day without heating demand
    slope: float  # consumption per degree day
    sigma: float  # residual standard deviation per day
    r2: float
    days: int
    fitted_from: date
    fitted_to: date

    def expected(self, t: float) -> float:
        return max(0.0, self.intercept + self.slope * hdd(t, self.base_temp))


def _linreg(xs: list[float], ys: list[float]) -> tuple[float, float, float, float] | None:
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys)]
    ss_res = sum(r * r for r in residuals)
    ss_tot = sum((y - my) ** 2 for y in ys)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    sigma = math.sqrt(ss_res / max(1, n - 2))
    return intercept, slope, sigma, r2


def fit(
    series: DailySeries,
    temperatures: dict[date, Temperature],
    start: date,
    end: date,
    excluded: set[date] | None = None,
) -> WeatherModel | None:
    """Fit the model on days with consumption data and measured temperatures."""
    days = [
        d for d in series.values
        if start <= d <= end and d in temperatures and temperatures[d].kind == "measured" and d not in (excluded or set())
    ]
    if len(days) < MIN_DAYS:
        return None
    best: WeatherModel | None = None
    for base in (12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0):
        xs = [hdd(temperatures[d].t_mean, base) for d in days]
        ys = [series.values[d] for d in days]
        result = _linreg(xs, ys)
        if result is None:
            continue
        intercept, slope, sigma, r2 = result
        if slope <= 0:
            continue
        model = WeatherModel(base, max(0.0, intercept), slope, sigma, r2, len(days), min(days), max(days))
        if best is None or model.r2 > best.r2:
            best = model
    if best is None or best.r2 < MIN_R2:
        return None
    return best


class WeatherForecaster:
    """Same interface as forecast.Forecaster, driven by the weather model."""

    def __init__(self, model: WeatherModel, temperatures: dict[date, Temperature], last_day: date | None):
        self.model = model
        self.temperatures = temperatures
        self.last = last_day

    def _temp(self, d: date) -> Temperature | None:
        return self.temperatures.get(d)

    def _hdd_std(self, t: Temperature | None) -> float:
        if t is None:
            return 3.0
        # temperature spread only matters while it is cold enough to heat
        return t.t_std if t.t_mean < self.model.base_temp + 3 else 0.3 * t.t_std

    def day(self, d: date) -> DayForecast:
        t = self._temp(d)
        if t is None:
            return DayForecast(self.model.intercept, self.model.intercept, self.model.intercept)
        expected = self.model.expected(t.t_mean)
        spread = Z80 * math.sqrt(self.model.sigma**2 + (self.model.slope * self._hdd_std(t)) ** 2)
        return DayForecast(expected, max(0.0, expected - spread), expected + spread)

    def future_days(self, start: date, end: date) -> list[date]:
        if self.last is None:
            return []
        first_future = max(start, self.last + timedelta(days=1))
        return [first_future + timedelta(days=i) for i in range((end - first_future).days + 1)]

    def range(self, start: date, end: date) -> tuple[dict[date, float], float, float]:
        expected: dict[date, float] = {}
        variance = 0.0
        for d in self.future_days(start, end):
            expected[d] = self.day(d).expected
            variance += self.model.sigma**2 + (self.model.slope * self._hdd_std(self._temp(d))) ** 2
        total = sum(expected.values())
        # daily errors partly cancel out over a period; weather errors of normals are correlated,
        # so take the root of the summed variance times a small correlation allowance
        spread = Z80 * math.sqrt(variance) * 1.5
        return expected, max(0.0, total - spread), total + spread
