"""Calibrated household model and its forecast over weather scenarios.

Calibration: daily consumption y ≈ Σ factor_k × feature_k + rest, solved as ridge
regression with prior factor 1 (the user's details are right) and prior rest 0.
The prior weighs like ``PRIOR_DAYS`` days of data, so a new meter follows the
details and an old one its measurements.

Forecast: for days covered by the weather forecast that weather, afterwards the
weather of every past year on the same calendar day (scenarios). Mean of the
scenarios = expectation; the 10th–90th percentile of the scenario totals combined
with the model uncertainty (lasting deviations, uncertain factors) = range.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np

from . import model_defaults as D
from .consumers import Household, Wx, consumer_key, damp, day_features, pv_split_array, pv_surplus_keys, pv_yield
from .forecast import DayForecast

MIN_DAYS = 14
WINDOW_DAYS = 730
LONG_WINDOW_DAYS = 5 * 365 + 1  # with few readings (yearly bills) up to five years are used
MIN_PERIODS_IN_WINDOW = 6
Z80 = 1.2816
UNCALIBRATED_SPREAD = 0.25  # range of a forecast from the details alone (no fit yet)
NEARBY_DAYS = 7  # a scenario year missing a calendar day uses its nearest day within this distance
NOISE_WINDOW_DAYS = 30  # residuals are compared over windows of this length to see how long deviations last
LONG_NOISE_WINDOW_DAYS = 91  # and over quarters (deviations lasting longer than a month)
MIN_NOISE_WINDOWS = 4
# residual of one day while too few periods are known to estimate it (e.g. only the readings of the last
# yearly bill): 30 % of the mean day, deviations lasting about ten days (≈ 5 % on a yearly sum)
UNKNOWN_SIGMA_SHARE = 0.3
UNKNOWN_PERSISTENCE = 10.0


@dataclass
class Calibration:
    factors: dict[str, float]
    rest: float = 0.0
    sigma: float = 0.0  # residual standard deviation of one day
    r2: float | None = None
    mae: float | None = None
    days: int = 0
    mean_actual: float | None = None
    # persistence of deviations: variance of a 30-day sum relative to 30 independent days (≥ 1).
    # Holidays, guests or a new appliance shift consumption for weeks, not for single days.
    persistence: float = 1.0
    persistence_long: float | None = None  # the same for a 91-day sum (None: as for 30 days)
    # uncertainty of the factors (posterior covariance) in the order of ``cov_keys``
    cov: np.ndarray | None = None
    cov_keys: list[str] = field(default_factory=list)
    at_bound: list[str] = field(default_factory=list)  # factors stopped by their limit (details look wrong)
    observed: dict[str, float] = field(default_factory=dict)  # Σ of each feature over the fitted days

    @property
    def calibrated(self) -> bool:
        return self.days >= MIN_DAYS

    def predict(self, features: dict[str, float]) -> float:
        return max(0.0, sum(self.factors.get(k, 1.0) * v for k, v in features.items()) + self.rest)

    def noise_variance(self, n_days: int) -> float:
        """Variance of the sum of ``n_days`` residual days (persistent deviations add up linearly)."""
        return n_days * self.sigma**2 * _persistence_at(self.persistence, n_days, self.persistence_long)

    def factor_variance(self, sums: dict[str, float]) -> float:
        """Variance of Σ factor_k × sums_k from the uncertainty of the factors.

        Besides the statistical uncertainty (posterior covariance) a forecast that reaches far beyond
        what was measured keeps part of the doubt about the details: a heating factor learnt from
        September days says little about January. Per consumer the details' ±25 % remain in the
        proportion forecast / (forecast + 4 × observed).
        """
        if self.cov is None or not self.cov_keys:
            return 0.0
        f = np.array([sums.get(k, 0.0) for k in self.cov_keys])
        var = float(max(0.0, f @ self.cov @ f))
        for k in self.cov_keys:
            ahead = abs(sums.get(k, 0.0))
            if ahead <= 0:
                continue
            seen = abs(self.observed.get(k, 0.0))
            sd = D.FACTOR_PRIOR_SD / math.sqrt(D.PRIOR_STRENGTH.get(k.split(":")[0], 1.0))
            var += (ahead * sd * ahead / (ahead + D.EXTRAPOLATION_OBSERVED_WEIGHT * seen)) ** 2
        return var


MEASURED_SUBMETER = "submeter"  # feature key: measured consumption of a submeter (taken as is)


def _persistence_at(persistence: float, length: float, persistence_long: float | None = None) -> float:
    """Variance factor of a sum over ``length`` days: 1 for one day, ``persistence`` at 30 days and
    ``persistence_long`` from 91 days on (linear in between)."""
    if length <= 1:
        return 1.0
    if length <= NOISE_WINDOW_DAYS or persistence_long is None:
        return 1.0 + (persistence - 1.0) * min(1.0, (length - 1) / (NOISE_WINDOW_DAYS - 1))
    long = max(persistence, persistence_long)
    part = min(1.0, (length - NOISE_WINDOW_DAYS) / (LONG_NOISE_WINDOW_DAYS - NOISE_WINDOW_DAYS))
    return persistence + (long - persistence) * part


def _bounds(key: str) -> tuple[float, float]:
    if key == MEASURED_SUBMETER:
        return (0.98, 1.02)
    if key == "pv":
        return (0.3, 2.0)
    return (D.FACTOR_MIN, D.FACTOR_MAX_BY_GROUP.get(key.split(":")[0], D.FACTOR_MAX))


def _groups(days: list[date], blocks: list[tuple[date, date]] | None) -> list[list[date]]:
    """Periods between readings whose days are all usable; single days without readings.

    A few long periods are kept as they are: spreading the yearly bill evenly over the days would
    make every day look the same and teach the model that the heating runs in summer as in winter.
    """
    day_set = set(days)
    groups = []
    for a, b in blocks or []:
        members = [a + timedelta(days=i) for i in range((b - a).days + 1)]
        if members and all(m in day_set for m in members):
            groups.append(members)
    covered = sum(len(g) for g in groups)
    if not groups or covered < 0.5 * len(days):
        return [[d] for d in days]
    return groups


def _complete_blocks(days: list[date], blocks: list[tuple[date, date]]) -> int:
    """Number of reading periods whose days are all in ``days``."""
    day_set = set(days)
    return sum(1 for a, b in blocks if all(a + timedelta(days=i) in day_set for i in range((b - a).days + 1)))


def _noise(residuals: np.ndarray, lengths: np.ndarray, starts: list[date], n_params: int,
           mean_day: float) -> tuple[float, float, float | None, bool]:
    """(σ of one day, persistence over 30 days, over 91 days, known) from the residual sums of
    consecutive periods.

    σ² assumes independent days (var of a period sum = length × σ²). Consecutive periods are joined
    into windows of ~30 (and ~91) days; their residual sums show how much more a month (a quarter)
    deviates than as many independent days would (persistence ≥ 1).
    """
    m = len(residuals)
    dof = m - n_params - 1
    if dof < 3:
        sigma = UNKNOWN_SIGMA_SHARE * max(mean_day, 1e-6)
        return sigma, UNKNOWN_PERSISTENCE, None, False
    sigma2 = float(np.sum(residuals**2 / lengths)) / dof
    if sigma2 <= 0:
        return 0.0, 1.0, None, True
    order = np.argsort(np.array([d.toordinal() for d in starts]))

    def ratio(window_days: int) -> float | None:
        windows, acc_r, acc_l = [], 0.0, 0.0
        for i in order:
            acc_r += residuals[i]
            acc_l += lengths[i]
            if acc_l >= window_days:
                windows.append((acc_r, acc_l))
                acc_r, acc_l = 0.0, 0.0
        if len(windows) < MIN_NOISE_WINDOWS:
            return None
        # expected R² of a window = n σ² × persistence (fitted residuals shrink a little)
        value = float(np.mean([r**2 / (n * sigma2) for r, n in windows])) * m / max(1, m - n_params)
        return max(1.0, value)

    persistence = ratio(NOISE_WINDOW_DAYS) or 1.0
    return math.sqrt(sigma2), persistence, ratio(LONG_NOISE_WINDOW_DAYS), True


def _factor_cov(raw_X: np.ndarray, lengths: np.ndarray, keys: list[str], free: list[int], sigma: float,
                persistence: float, persistence_long: float | None) -> np.ndarray | None:
    """Posterior covariance of the free factors: data information + the details as prior (±25 %)."""
    if not free or sigma <= 0:
        return None
    # Factors follow the seasons, deviations last weeks: neighbouring periods are not independent
    # pieces of evidence. Each period counts with the persistence of long sums (design effect), else
    # two years of daily data claimed a base load known to ±0.3 % while years differ by 5 %.
    effect = max(1.0, persistence, persistence_long or 1.0)
    var_g = np.array([n * sigma**2 * effect for n in lengths])
    Xf = raw_X[:, free]
    info = (Xf / var_g[:, None]).T @ Xf
    prior_sd = np.array([D.FACTOR_PRIOR_SD / math.sqrt(D.PRIOR_STRENGTH.get(keys[i].split(":")[0], 1.0)) for i in free])
    try:
        return np.linalg.inv(info + np.diag(1.0 / prior_sd**2))
    except np.linalg.LinAlgError:
        return None


def without(features: dict[str, float], part: dict[str, float]) -> dict[str, float]:
    """``features`` minus ``part`` per consumer; consumers left with nothing are dropped.

    Used to take the heat pump share out of the main meter's consumers when a measured
    submeter covers it (a pool can keep its pump on the main meter and heat via the heat pump).
    """
    out = dict(features)
    for k, v in part.items():
        if k in out:
            left = out[k] - v
            if abs(left) > 1e-9:
                out[k] = left
            else:
                del out[k]
    return out


def reading_blocks(reading_days: list[date]) -> list[tuple[date, date]]:
    """Periods between consecutive readings as inclusive day ranges [d_i, d_i+1 − 1]."""
    days = sorted(set(reading_days))
    return [(a, b - timedelta(days=1)) for a, b in zip(days, days[1:]) if b > a]


def calibrate(
    actual: dict[date, float],
    features: dict[date, dict[str, float]],
    divisor: float = 1.0,
    excluded: set[date] | None = None,
    blocks: list[tuple[date, date]] | None = None,
    measured: set[str] | None = None,
) -> Calibration:
    """Fit factors on the periods between readings (or single days without ``blocks``).

    Readings are often days or weeks apart; the daily series spreads their
    difference evenly, so the model is compared with the measured sum of each
    period, weighted by 1/length (variance grows with the period length).

    ``measured``: consumers known from their own sensor; their factor stays 1.
    """
    excluded = excluded or set()
    # a broken value (NaN/inf from a faulty import or sensor) would turn every factor into NaN
    days = sorted(d for d in actual if d in features and d not in excluded and math.isfinite(actual[d])
                  and all(math.isfinite(v) for v in features[d].values()))
    if days:
        recent = [d for d in days if d >= days[-1] - timedelta(days=WINDOW_DAYS)]
        # sparse readings (the readings of yearly bills): two years are only two periods; reach further
        # back until there are enough of them, so every bill entered makes the forecast better
        if blocks and _complete_blocks(recent, blocks) < MIN_PERIODS_IN_WINDOW:
            recent = [d for d in days if d >= days[-1] - timedelta(days=LONG_WINDOW_DAYS)]
        days = recent
    keys = sorted({k for d in days for k, v in features[d].items() if abs(v) > 1e-9})
    if len(days) < MIN_DAYS or not keys:
        return Calibration(factors={k: 1.0 for k in keys}, days=len(days))
    groups = _groups(days, blocks)
    X = np.array([[sum(features[d].get(k, 0.0) for d in g) / divisor for k in keys] + [float(len(g))]
                  for g in groups])
    y = np.array([sum(actual[d] for d in g) for g in groups])
    lengths = np.array([float(len(g)) for g in groups])
    sw = 1.0 / np.sqrt(lengths)  # weighted least squares with weight 1/length
    X, y = X * sw[:, None], y * sw
    n_feat = len(keys)
    prior = np.array([1.0] * n_feat + [0.0])
    # the rest term is kept small on purpose: differences should land at the consumers
    # (a thriftier household lowers the household factor instead of a negative rest)
    per_day_sq = [float(np.sum(X[:, i] ** 2) / lengths.sum()) for i in range(n_feat)]
    strength = [D.PRIOR_STRENGTH.get(k.split(":")[0], 1.0) for k in keys]
    weights = np.array([D.PRIOR_DAYS * s * max(1e-9, v) for s, v in zip(strength, per_day_sq)]
                       + [10 * D.PRIOR_DAYS * max(1.0, float(np.sum(y**2) / lengths.sum()))])
    measured_idx = {i for i, k in enumerate(keys) if k in (measured or ())}

    def solve(prior_weights: np.ndarray) -> tuple[np.ndarray, dict[int, float]]:
        """Ridge solution; factors leaving their bounds are fixed at the bound and the rest refitted."""
        fixed: dict[int, float] = {i: 1.0 for i in measured_idx}
        beta = prior.copy()
        for _ in range(4):
            free = [i for i in range(n_feat + 1) if i not in fixed]
            Xf = X[:, free]
            y_adj = y - sum(X[:, i] * v for i, v in fixed.items()) if fixed else y
            A = Xf.T @ Xf + np.diag(prior_weights[free])
            b = Xf.T @ y_adj + prior_weights[free] * prior[free]
            sol = np.linalg.solve(A, b)
            for i, v in zip(free, sol):
                beta[i] = v
            newly = {}
            for i in range(n_feat):
                if i in fixed:
                    continue
                lo, hi = _bounds(keys[i])
                if beta[i] < lo or beta[i] > hi:
                    newly[i] = min(hi, max(lo, beta[i]))
            if not newly:
                break
            fixed.update(newly)
            for i, v in newly.items():
                beta[i] = v
        return beta, fixed

    # Robust prior (Huber): quadratic near the details, linear far from them. A consumer that clearly
    # needs a multiple of the details (e.g. a wrong building standard) gets there, instead of the
    # quadratic prior pushing the difference into another consumer (hot water at 4 with heating at 5).
    beta, fixed = solve(weights)
    for _ in range(D.ROBUST_PRIOR_ROUNDS):
        relax = np.ones(n_feat + 1)
        for i in range(n_feat):
            deviation = abs(beta[i] - 1.0)
            if deviation > D.ROBUST_PRIOR_FROM:
                relax[i] = D.ROBUST_PRIOR_FROM / deviation
        if np.allclose(relax, 1.0):
            break
        beta_new, fixed = solve(weights * relax)
        if np.allclose(beta_new, beta, atol=1e-3):
            beta = beta_new
            break
        beta = beta_new
    at_bound = [keys[i] for i in fixed if i not in measured_idx]
    # quality per day: compare per-day averages of each period
    raw_X, raw_y = X / sw[:, None], y / sw
    per_day_pred = np.maximum(0.0, raw_X @ beta) / lengths
    per_day_act = raw_y / lengths
    residual = per_day_act - per_day_pred
    weights_q = lengths / lengths.sum()
    mean_act = float(np.sum(weights_q * per_day_act))
    ss_res = float(np.sum(weights_q * residual**2))
    ss_tot = float(np.sum(weights_q * (per_day_act - mean_act) ** 2))
    sigma, persistence, persistence_long, _ = _noise(raw_y - raw_X @ beta, lengths, [g[0] for g in groups], n_feat,
                                                     mean_act)
    free_feat = [i for i in range(n_feat) if i not in measured_idx]
    cov = _factor_cov(raw_X, lengths, keys, free_feat, sigma, persistence, persistence_long)
    return Calibration(
        factors={k: float(beta[i]) for i, k in enumerate(keys)},
        rest=float(beta[-1]),
        sigma=sigma,
        r2=1 - ss_res / ss_tot if ss_tot > 0 and len(groups) > 2 else None,
        mae=float(np.sum(weights_q * np.abs(residual))),
        days=len(days),
        mean_actual=mean_act,
        persistence=persistence,
        persistence_long=persistence_long,
        cov=cov,
        cov_keys=[keys[i] for i in free_feat] if cov is not None else [],
        at_bound=at_bound,
        observed={k: float(np.sum(raw_X[:, i])) for i, k in enumerate(keys)},
    )


@dataclass
class PvFit:
    """Main meter with PV: grid draw = load - self-consumption(load, p * yield, battery) with
    load = s * modelled load + measured load.

    Measured load (a heat pump submeter, consumers with their own sensor) is known and taken as
    is; ``fixed_unscaled`` tells that the fit kept it out of the load scale ``s``.
    """

    load_scale: float = 1.0
    pv_factor: float = 1.0
    fixed_unscaled: bool = False


PV_GRID_S = np.round(np.arange(0.5, 2.0001, 0.05), 2)
PV_GRID_P = np.round(np.arange(0.4, 1.6001, 0.05), 2)


def fit_pv(
    load_base: dict[date, float],
    yields: dict[date, tuple[float, float]],
    actual: dict[date, float],
    blocks: list[tuple[date, date]] | None,
    excluded: set[date] | None = None,
    fixed: dict[date, float] | None = None,
    ev_daytime: dict[date, float] | None = None,
) -> tuple[PvFit, Calibration]:
    """Grid search of load scale and PV factor on days with an active PV system.

    ``fixed``: the measured part of ``load_base`` per day (heat pump submeter, consumers with a
    sensor). It is not scaled: a measurement needs no correction. ``ev_daytime``: load of e-cars
    charging on PV surplus (part of ``load_base``, all of it in daytime).
    """
    excluded = excluded or set()
    days = sorted(d for d in actual if d in load_base and d in yields and d not in excluded
                  and math.isfinite(actual[d]) and math.isfinite(load_base[d]))
    if len(days) < MIN_DAYS:
        return PvFit(fixed_unscaled=fixed is not None), Calibration(factors={}, days=len(days))
    index = {d: i for i, d in enumerate(days)}
    groups = [[index[m] for m in g] for g in _groups(days, blocks)]
    F = np.array([(fixed or {}).get(d, 0.0) for d in days])
    L = np.array([load_base[d] for d in days]) - F
    E = np.array([(ev_daytime or {}).get(d, 0.0) for d in days])
    Y = np.array([yields[d][0] for d in days])
    battery = max(yields[d][1] for d in days)
    y = np.array([actual[d] for d in days])
    lengths = np.array([float(len(g)) for g in groups])
    # sum per group in one pass (the grid below asks for it some 800 times)
    flat = np.array([i for g in groups for i in g], dtype=int)
    group_of = np.repeat(np.arange(len(groups)), [len(g) for g in groups])

    def group_sums(values: np.ndarray) -> np.ndarray:
        return np.bincount(group_of, weights=values[flat], minlength=len(groups))

    y_g = group_sums(y)
    prior = D.PRIOR_DAYS * float(np.mean(y**2)) if len(y) else 1.0
    best = None
    for s in PV_GRID_S:
        load = s * L + F
        for p in PV_GRID_P:
            pred = np.maximum(0.0, load - pv_split_array(load, p * Y, battery, s * E))
            pred_g = group_sums(pred)
            sse = float(np.sum((y_g - pred_g) ** 2 / lengths)) + prior * ((s - 1) ** 2 + (p - 1) ** 2) * 0.2
            if best is None or sse < best[0]:
                best = (sse, s, p, pred_g)
    _, s, p, pred_g = best
    per_day_act, per_day_pred = y_g / lengths, pred_g / lengths
    w = lengths / lengths.sum()
    mean_act = float(np.sum(w * per_day_act))
    ss_res = float(np.sum(w * (per_day_act - per_day_pred) ** 2))
    ss_tot = float(np.sum(w * (per_day_act - mean_act) ** 2))
    sigma, persistence, persistence_long, _ = _noise(y_g - pred_g, lengths, [days[g[0]] for g in groups], 2, mean_act)
    quality = Calibration(factors={}, sigma=sigma, r2=1 - ss_res / ss_tot if ss_tot > 0 and len(groups) > 2 else None,
                          mae=float(np.sum(w * np.abs(per_day_act - per_day_pred))), days=len(days),
                          mean_actual=mean_act, persistence=persistence, persistence_long=persistence_long)
    return PvFit(float(s), float(p), fixed is not None), quality


def _t80(dof: int) -> float:
    """90 % quantile of Student's t (two-sided 80 %), Cornish-Fisher expansion around Z80."""
    z = Z80
    return z + (z**3 + z) / (4 * dof) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * dof**2)


def _weather_spread(totals: list[float], expected: float) -> tuple[float, float]:
    """Distance of P10 below and P90 above the expectation from the weather scenarios.

    There are only as many scenarios as past years (about 8). Their own 10th/90th percentile
    underestimates how far a new year can go (back-test: 68 % instead of 80 % inside), so the range
    is at least the t-interval of a new year: t(n−1) × sd × √(1 + 1/n).
    """
    n = len(totals)
    if n < 2:
        return 0.0, 0.0
    values = np.array(totals)
    p10, p90 = float(np.percentile(values, 10)), float(np.percentile(values, 90))
    width = _t80(n - 1) * float(values.std(ddof=1)) * math.sqrt(1 + 1 / n)
    return max(expected - p10, width), max(p90 - expected, width)


def _calendar_distance(a: date, b: date) -> int:
    """Days between two calendar days regardless of the year (31 Dec and 1 Jan are 1 apart)."""
    diff = abs(a.timetuple().tm_yday - b.timetuple().tm_yday)
    return min(diff, 365 - diff)


def _same_day(days: dict[tuple[int, int], Wx], d: date) -> Wx | None:
    """Weather of d's calendar day in one year, else of the nearest day (29 Feb → 28 Feb)."""
    key = (d.month, 28) if (d.month, d.day) == (2, 29) else (d.month, d.day)
    if key in days:
        return days[key]
    for offset in range(1, NEARBY_DAYS + 1):
        for near in (d - timedelta(days=offset), d + timedelta(days=offset)):
            if (near.month, near.day) in days:
                return days[(near.month, near.day)]
    return None


@dataclass
class WeatherScenarios:
    measured: dict[date, Wx] = field(default_factory=dict)
    forecast: dict[date, Wx] = field(default_factory=dict)
    years: dict[int, dict[tuple[int, int], Wx]] = field(default_factory=dict)  # complete past years
    _partial: dict[int, dict[tuple[int, int], Wx]] | None = field(default=None, init=False, repr=False)

    def climate_years(self) -> list[list[float]]:
        """Daily mean temperatures of every complete past year (heating degree days per heating limit)."""
        return [[wx.t_mean for wx in days.values()] for days in self.years.values()]

    def with_damping(self) -> WeatherScenarios:
        """Sets the damped daily maximum on all days (measured, forecast after it, each past year)."""
        self.measured = damp(self.measured)
        self._partial = None
        last = max(self.measured) if self.measured else None
        self.forecast = damp(self.forecast, self.measured[last].t_max_damped if last else None, last)
        for y, days in self.years.items():
            dated = {}
            for (mo, da), wx in days.items():
                try:
                    dated[date(y, mo, da)] = wx
                except ValueError:  # 29 Feb mapped into a non-leap year
                    continue
            self.years[y] = {(d.month, d.day): wx for d, wx in damp(dated).items()}
        return self

    def for_day(self, d: date) -> list[Wx]:
        """Weather of day d: measured, forecast, else one scenario per past year.

        Every year yields exactly one value (a missing day takes its nearest neighbour), so
        position i is the same weather year on every day. Without complete past years the
        measured days of the same season in any year are used (instead of no weather at all).
        """
        if d in self.measured:
            return [self.measured[d]]
        if d in self.forecast:
            return [self.forecast[d]]
        if self.years:
            return [wx for days in self.years.values() if (wx := _same_day(days, d)) is not None]
        if self._partial is None:
            self._partial = {}
            for day, wx in self.measured.items():
                self._partial.setdefault(day.year, {})[(day.month, day.day)] = wx
        out = [wx for days in self._partial.values() if (wx := _same_day(days, d)) is not None]
        if out or not (self.measured or self.forecast):
            return out
        pool = {**self.measured, **self.forecast}
        return [pool[min(pool, key=lambda x: _calendar_distance(x, d))]]


class ModelForecaster:
    """Forecaster interface (day, future_days, range) on the calibrated household model."""

    def __init__(self, hh: Household, role: str, calibration: Calibration, weather: WeatherScenarios,
                 last_day: date | None, divisor: float = 1.0, addon: ModelForecaster | None = None,
                 drop_keys: set[str] | None = None, pv: PvFit | None = None):
        self.hh = hh
        self.role = role
        self.cal = calibration
        self.weather = weather
        self.last = last_day
        self.divisor = divisor
        self.addon = addon  # forecast of a measured submeter that is part of this meter
        self.drop_keys = set(drop_keys or set())  # consumers left out (pv: handled non-linearly)
        self.pv = pv  # PV handled non-linearly (self-consumption depends on load and battery)
        if pv is not None:
            self.drop_keys.add("pv")
        self._cache: dict[date, list[float]] = {}
        self._feat_cache: dict[date, dict[str, float]] = {}

    def features(self, d: date, wx: Wx) -> dict[str, float]:
        roles = day_features(self.hh, d, wx)
        own = roles[self.role]
        if self.addon is not None:
            own = without(own, roles[self.addon.role])  # the addon's share comes from its own model
        return {k: v / self.divisor for k, v in own.items() if k not in self.drop_keys}

    def consumer_factors(self) -> dict[str, float]:
        """Calibrated factor per consumer as used by this forecast.

        Consumers covered by a measured submeter carry the submeter's factor, so the main
        meter and the submeter tell the same story about them.
        """
        out = {k: v for k, v in self.cal.factors.items() if k != MEASURED_SUBMETER and consumer_key(k) == k}
        if self.addon is not None:
            for k, v in self.addon.consumer_factors().items():
                out.setdefault(k, v)
        return out

    def _scale(self, d: date) -> float:
        """Load scale of the PV fit: it was fitted on days with an active PV system only, days
        without one follow the first calibration stage."""
        if self.pv is None or not any(c.group == "pv" and c.active(d) for c in self.hh.consumers):
            return 1.0
        return self.pv.load_scale

    def _measured_part(self, features: dict[str, float]) -> float:
        """Load of the consumers with their own sensor (factor 1, see ``PvFit``)."""
        keys = self.hh.measured_keys()
        return sum(v for k, v in features.items() if k in keys) if keys else 0.0

    def _parts(self, d: date, wx: Wx, i: int) -> tuple[float, float]:
        """(load incl. addon, PV self-consumption) of one scenario."""
        features = self.features(d, wx)
        load = self.cal.predict(features)
        extra = 0.0
        if self.addon is not None:
            values = self.addon.scenario_values(d)
            extra = values[i if i < len(values) else -1]
        if self.pv is None:
            return load + extra, 0.0
        scale = self._scale(d)
        if self.pv.fixed_unscaled:
            measured = min(load, self._measured_part(features))
            load = scale * (load - measured) + measured + extra
        else:
            load = scale * (load + extra)
        surplus = pv_surplus_keys(self.hh)
        ev = scale * sum(self.cal.factors.get(k, 1.0) * v for k, v in features.items() if k in surplus)
        yield_kwh, battery = pv_yield(self.hh, d, wx)
        self_use = float(pv_split_array(np.array([load]), np.array([yield_kwh * self.pv.pv_factor]), battery,
                                        np.array([ev]))[0])
        return load, self_use

    def scenario_values(self, d: date) -> list[float]:
        if d not in self._cache:
            values = []
            for i, wx in enumerate(self.weather.for_day(d)):
                load, self_use = self._parts(d, wx, i)
                values.append(max(0.0, load - self_use))
            self._cache[d] = values or [max(0.0, self.cal.rest)]
        return self._cache[d]

    def _feature_means(self, d: date) -> dict[str, float]:
        """Mean feature value per consumer over the scenarios of day d (as the forecast uses it)."""
        if d not in self._feat_cache:
            scenarios = self.weather.for_day(d)
            scale = self._scale(d)
            fixed = self.hh.measured_keys() if self.pv is not None and self.pv.fixed_unscaled else set()
            out: dict[str, float] = {}
            for wx in scenarios:
                for k, v in self.features(d, wx).items():
                    out[k] = out.get(k, 0.0) + v * (1.0 if k in fixed else scale) / len(scenarios)
            self._feat_cache[d] = out
        return self._feat_cache[d]

    def model_variance(self, days: list[date], share: dict[date, float] | None = None) -> float:
        """Variance of the forecast sum over ``days`` beyond the weather: day-to-day deviations
        (lasting ones add up) and the uncertainty of the calibrated factors.

        Weather alone made the range of a household meter ±1 % on a year; real years differ by
        5–10 % (holidays, guests, appliances), and factors learnt in summer say little about winter.
        """
        weights = share or {}
        sums = self._factor_sums(days, weights)
        mean_share = sum(weights.get(d, 1.0) for d in days) / len(days) if days else 1.0
        var = self.cal.noise_variance(len(days)) * mean_share**2 + self.cal.factor_variance(sums)
        if self.addon is not None and self.addon.cal.calibrated:
            var += self.addon.cal.factor_variance(self.addon._factor_sums(days, weights))
        return var

    def _factor_sums(self, days: list[date], weights: dict[date, float]) -> dict[str, float]:
        sums: dict[str, float] = {}
        for d in days:
            for k, v in self._feature_means(d).items():
                sums[k] = sums.get(k, 0.0) + weights.get(d, 1.0) * v
        return sums

    def day(self, d: date) -> DayForecast:
        values = self.scenario_values(d)
        mean = sum(values) / len(values)
        return DayForecast(mean, min(values), max(values))

    def future_days(self, start: date, end: date) -> list[date]:
        first = max(start, (self.last + timedelta(days=1)) if self.last else start)
        return [first + timedelta(days=i) for i in range((end - first).days + 1)]

    def range(self, start: date, end: date) -> tuple[dict[date, float], float, float]:
        return self.range_days(self.future_days(start, end))

    def range_days(self, days: list[date], share: dict[date, float] | None = None
                   ) -> tuple[dict[date, float], float, float]:
        """Expected value per day, low (P10) and high (P90) of the sum over ``days``.

        ``share``: multiplier per day (one register of a two-rate meter takes its share of the house).
        The range combines the weather scenarios (each past year as one scenario) with the model
        uncertainty; without a fit the details alone count as ±25 % uncertain.
        """
        if not days:
            return {}, 0.0, 0.0
        weights = share or {}
        per_day = {d: [v * weights.get(d, 1.0) for v in self.scenario_values(d)] for d in days}
        expected = {d: sum(v) / len(v) for d, v in per_day.items()}
        n_scen = max(len(v) for v in per_day.values())
        totals = []
        for i in range(n_scen):
            totals.append(sum(v[i] if i < len(v) else sum(v) / len(v) for v in per_day.values()))
        total = sum(expected.values())
        below, above = _weather_spread(totals, total)
        if self.cal.calibrated:
            model_err = Z80 * math.sqrt(self.model_variance(days, share))
        else:
            model_err = UNCALIBRATED_SPREAD * total
        low = total - math.sqrt(below**2 + model_err**2)
        high = total + math.sqrt(above**2 + model_err**2)
        return expected, max(0.0, low), high

    def breakdown(self, start: date, end: date) -> dict[str, float]:
        """Expected consumption per consumer over the range (measured weather where known)."""
        out: dict[str, float] = {}
        unscaled = self.pv is not None and self.pv.fixed_unscaled
        fixed = self.hh.measured_keys() if unscaled else set()
        day = start
        while day <= end:
            scenarios = self.weather.for_day(day)
            scale = self._scale(day)
            if scenarios:
                for i, wx in enumerate(scenarios):
                    for k, v in self.features(day, wx).items():
                        k_scale = 1.0 if k in fixed else scale
                        c = consumer_key(k)  # auxiliary energy is shown with its consumer
                        out[c] = out.get(c, 0.0) + self.cal.factors.get(k, 1.0) * v * k_scale / len(scenarios)
                    if self.pv is not None:
                        _, self_use = self._parts(day, wx, i)
                        out["pv"] = out.get("pv", 0.0) - self_use / len(scenarios)
                out["rest"] = out.get("rest", 0.0) + self.cal.rest * scale
            if self.addon is not None:
                addon_scale = 1.0 if unscaled else scale
                for k, v in self.addon.breakdown(day, day).items():
                    out[k] = out.get(k, 0.0) + v * addon_scale
            day += timedelta(days=1)
        return out


class RegisterShareForecaster:
    """One register (HT or NT) of a two-rate meter: its monthly share of the house model fitted on HT + NT."""

    def __init__(self, base: ModelForecaster, shares: dict[int, float], overall: float, last_day: date | None):
        self.base = base
        self.shares = shares
        self.overall = overall
        self.last = last_day
        self.cal = base.cal
        self.hh = base.hh
        self.role = base.role
        self.divisor = base.divisor
        self.pv = base.pv

    def share(self, d: date) -> float:
        return self.shares.get(d.month, self.overall)

    def features(self, d: date, wx: Wx) -> dict[str, float]:
        return {k: v * self.share(d) for k, v in self.base.features(d, wx).items()}

    def consumer_factors(self) -> dict[str, float]:
        return self.base.consumer_factors()

    def scenario_values(self, d: date) -> list[float]:
        return [v * self.share(d) for v in self.base.scenario_values(d)]

    def day(self, d: date) -> DayForecast:
        f = self.base.day(d)
        s = self.share(d)
        return DayForecast(f.expected * s, f.low * s, f.high * s)

    def future_days(self, start: date, end: date) -> list[date]:
        first = max(start, (self.last + timedelta(days=1)) if self.last else start)
        return [first + timedelta(days=i) for i in range((end - first).days + 1)]

    def range(self, start: date, end: date) -> tuple[dict[date, float], float, float]:
        days = self.future_days(start, end)
        return self.base.range_days(days, {d: self.share(d) for d in days})

    def breakdown(self, start: date, end: date) -> dict[str, float]:
        out: dict[str, float] = {}
        day = start
        while day <= end:
            for k, v in self.base.breakdown(day, day).items():
                out[k] = out.get(k, 0.0) + v * self.share(day)
            day += timedelta(days=1)
        return out
