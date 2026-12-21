"""Statistics for one meter (incl. its replacement chain): buckets with actual
values, forecast, advance payments and balance; monthly heatmap."""

from __future__ import annotations

import math

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

import numpy as np

from ..messages import Msg
from .advances import AdvanceShare, advance_shares, payments_per_year
from .costs import DayCost, any_contract, contract_on, costs_for_range
from .consumption import DailySeries
from .forecast import Forecaster
from .formula import Formula, FormulaError
from .formula import parse as parse_formula
from .model import Contract, Meter
from .periods import Period, buckets
from .setup import (REASON_VIRTUAL_METER, Setup, annual_estimate, energy_per_unit, expected_annual, kwh_per_meter_unit,
                    temperature_dependent)
from .statistics import billing, chain, chain_series
from .units import convert
from .consumers import Household, day_features, pv_split_array, pv_surplus_keys, pv_yield
from .household_model import (MEASURED_SUBMETER, MIN_DAYS, Calibration, ModelForecaster, PvFit,
                              RegisterShareForecaster, WeatherScenarios, calibrate, fit_pv, reading_blocks, without)
from .model import TIME_OF_USE, Direction, MeterKind
from .weather_model import Temperature, WeatherForecaster, WeatherModel, fit, hdd


OIL_KWH_PER_LITRE = 10.0


def model_role(meter: Meter, hh: Household) -> tuple[str, float] | None:
    """Which part of the household model a meter measures, and the divisor from kWh to its unit."""
    if meter.formula or meter.waste_water_exempt:
        return None
    kind = meter.kind
    # the model works in kWh: a meter in MWh, GJ … divides by its kWh per unit
    if kind == MeterKind.ELECTRICITY and not meter.parent_key:
        return "main", kwh_per_meter_unit(meter)
    if kind == MeterKind.HEAT_PUMP:
        return "heat_pump", kwh_per_meter_unit(meter)
    if kind == MeterKind.GAS:
        return "gas", energy_per_unit(meter)
    if kind == MeterKind.OIL:
        # heating oil holds about 10 kWh per litre; a meter in kWh needs no conversion
        litres = convert(1.0, meter.unit, "l")
        return "oil", OIL_KWH_PER_LITRE * litres if litres is not None else 1.0
    if kind == MeterKind.HEAT:
        return "heat", kwh_per_meter_unit(meter)
    if kind == MeterKind.WATER_COLD:
        return "water", 1.0
    if kind == MeterKind.ELECTRICITY_FEED_IN:
        return "feed_in", kwh_per_meter_unit(meter)
    return None

DAYS_PER_MONTH = 365.25 / 12


def _minus_year(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return d.replace(year=d.year - 1, day=28)


def _minus_year_end(d: date) -> date:
    """End of a range one year earlier: a month's last day maps to that month's last day (28.02.2025 → 29.02.2024)."""
    if (d + timedelta(days=1)).day == 1:
        return date(d.year - 1, d.month, calendar.monthrange(d.year - 1, d.month)[1])
    return _minus_year(d)


def shift_back(period: Period, start: date, end: date) -> tuple[date, date] | None:
    """The same span one period earlier (for change in %)."""
    if period in (Period.YEAR, Period.MONTH):
        # months are compared with the same month of the previous year (seasonal meters)
        return _minus_year(start), _minus_year_end(end)
    if period in (Period.WEEK, Period.DAY):
        span = timedelta(days=7 if period == Period.WEEK else 1)
        return start - span, end - span
    return None


@dataclass
class Bucket:
    label: str
    name: str | None
    start: date
    end: date
    data_start: date | None
    data_end: date | None
    consumption: float = 0.0
    costs: DayCost = field(default_factory=DayCost)
    previous_consumption: float | None = None
    change_pct: float | None = None
    # the whole previous period (previous_consumption covers only the span measured in this bucket)
    previous_consumption_full: float | None = None
    previous_costs_full: float | None = None
    # first day with costs (measured, estimated or forecast); later than ``start`` if the costs begin inside
    # the bucket (no contract before, or more than a year before the first reading). Advances and balance
    # then only cover covered_from..end.
    covered_from: date | None = None
    # days before the first reading under a contract: their consumption is estimated (part of the forecast
    # fields), because the contract and its advances ran before the meter was first read
    estimated_from: date | None = None
    estimated_to: date | None = None
    estimated_consumption: float = 0.0
    estimated_costs: float = 0.0
    estimate_basis: str | None = None  # readings | supplier | advance | household
    forecast_consumption: float = 0.0
    forecast_low: float = 0.0
    forecast_high: float = 0.0
    forecast_costs: DayCost = field(default_factory=DayCost)
    advances_total: float = 0.0
    advances_paid: float = 0.0
    advance_amount: float | None = None
    advance_period_months: float | None = None
    advance_payments_per_year: float | None = None
    # advances counted by the share of their days inside the bucket (calendar periods) instead of on
    # their due date (contract periods, where the bill counts the payments due in it)
    advances_prorated: bool = False
    # feed-in: the advances are payouts to the owner and the costs are the remuneration earned
    feed_in: bool = False
    # a contract (tariff) is in force on some day of the bucket; False: no tariff, the costs are 0 for that
    has_contract: bool = True
    advance_shares: list[AdvanceShare] = field(default_factory=list)
    today: date | None = None  # the day the shares are paid up to (due on or before it)
    price_cap: bool = False  # a contract's price cap applies to some of the bucket's costed days
    # water with a separate waste water advance: its share of advances_total / advances_paid and its schedule
    waste_water_advances_total: float = 0.0
    waste_water_advances_paid: float = 0.0
    waste_water_advance_amount: float | None = None
    waste_water_advance_period_months: float | None = None
    waste_water_advance_payments_per_year: float | None = None
    t_mean: float | None = None  # mean outdoor temperature of the measured days
    t_normal: float | None = None  # long-term mean temperature of the same days
    hdd: float | None = None  # heating degree days of the measured days
    hdd_normal: float | None = None  # degree days of the same days in an average year
    weather_adjusted: float | None = None  # consumption as if the weather had been average
    weather_adjusted_change_pct: float | None = None
    previous_weather_adjusted: float | None = None

    @property
    def complete(self) -> bool:
        return self.data_start == self.start and self.data_end == self.end

    @property
    def projected_consumption(self) -> float:
        return self.consumption + self.forecast_consumption

    @property
    def projected_costs(self) -> float:
        return self.costs.total + self.forecast_costs.total

    @property
    def balance(self) -> float | None:
        """What the settlement brings: positive = money to the owner, negative = money from the owner.

        Consumption: advances minus projected costs (positive = refund, negative = back payment).
        Feed-in: the remuneration earned minus the payouts received (positive = still owed to the
        owner, negative = paid out too much, to be paid back).
        """
        if self.advances_total <= 0:
            return None
        if self.feed_in:
            return self.projected_costs - self.advances_total
        return self.advances_total - self.projected_costs

    @property
    def projected_waste_water_costs(self) -> float:
        return self.costs.waste_water + self.forecast_costs.waste_water

    @property
    def covered_days(self) -> int:
        return (self.end - (self.covered_from or self.start)).days + 1

    @property
    def _recommends(self) -> bool:
        # a week or a month (or a short rest of a year) says nothing about a whole year's advance:
        # one winter month would ask for far too much, one summer month for far too little.
        # Feed-in follows the sun even more: only a whole year says what a year's payouts should be
        return (not self.advances_prorated and not self.feed_in) or self.covered_days >= 360

    def _per_payment(self, costs: float, per_year: float | None, period_months: float | None) -> float:
        # the exact months of the covered days: 22 days are 0.72 months, not a whole one; whole
        # calendar months (28–31 days) and years stay whole
        months = self.covered_days / DAYS_PER_MONTH
        if abs(months - round(months)) < 0.1:
            months = round(months)
        months = max(months, 1 / DAYS_PER_MONTH)
        per_year = per_year or 12 / (period_months or 1)
        # months without a payment (e.g. 11 instalments) raise the amount per payment; a bonus larger
        # than the costs never makes a negative advance
        return max(0.0, costs / months * 12 / per_year)

    @property
    def recommended_advance(self) -> float | None:
        """Advance per payment covering the projected costs (without the waste water if it has its own advance)."""
        if not self.advance_amount or self.advances_total <= 0 or not self._recommends:
            return None
        costs = self.projected_costs
        if self.waste_water_advance_amount:
            costs -= self.projected_waste_water_costs
        return self._per_payment(costs, self.advance_payments_per_year, self.advance_period_months)

    @property
    def recommended_waste_water_advance(self) -> float | None:
        """Separate waste water advance per payment covering the projected waste water costs."""
        if not self.waste_water_advance_amount or self.waste_water_advances_total <= 0 or not self._recommends:
            return None
        return self._per_payment(self.projected_waste_water_costs, self.waste_water_advance_payments_per_year,
                                 self.waste_water_advance_period_months)


YEAR_ESTIMATE_DAYS = 365


@dataclass
class YearEstimate:
    """Forecast for the 365 days after the last reading: what a whole year will roughly cost.

    Only for meters with less than a year of readings. Their calendar-year projection covers only
    the time since the first reading (from 10.12. it is just the rest of December), which is no
    answer to "how much does this meter use in a year?".
    """

    start: date
    end: date
    consumption: float
    low: float
    high: float
    costs: DayCost


BACKCAST_DAYS = 366  # the days before the first reading are estimated at most this far back
BACKCAST_SCALE_DAYS = 30  # measured days needed to set the level of the yearly figure


class NextYearBackcaster:
    """Days before the first reading from the same days one or two years later (profile meters with a year of history)."""

    def __init__(self, series: DailySeries, fallback):
        self.series = series
        self.fallback = fallback

    def day(self, d: date):
        from .forecast import DayForecast

        values = []
        for k in (1, 2):
            try:
                later = d.replace(year=d.year + k)
            except ValueError:  # 29 February
                later = d.replace(year=d.year + k, day=28)
            if later in self.series.values:
                values.append(self.series.values[later])
        if not values:
            return self.fallback.day(d)
        mean = sum(values) / len(values)
        spread = max(abs(v - mean) for v in values) if len(values) > 1 else 0.25 * mean
        return DayForecast(mean, max(0.0, mean - spread), mean + spread)


def typical_temp(d: date) -> float:
    """Daily mean temperature of a typical Central European year: about 0.5 °C mid-January, 18.5 °C mid-July."""
    return 9.5 - 9.0 * math.cos(2 * math.pi * (d.timetuple().tm_yday - 15) / 365.25)


class EstimateForecaster:
    """First estimate from the household setup while there is (almost) no history."""

    SPREAD = 0.35

    def __init__(self, annual: float, last_day: date | None, temperatures: dict[date, Temperature] | None,
                 sensitive: bool):
        self.annual = annual
        self.last = last_day
        self.temperatures = temperatures or {}
        self.sensitive = sensitive
        if self.sensitive:
            # without weather data (no location) a typical year gives the winter/summer shape
            temps = [t.t_mean for t in self.temperatures.values()] or [
                typical_temp(date(2001, 1, 1) + timedelta(days=i)) for i in range(365)]
            year_hdd = sum(hdd(t, 15) for t in temps) / len(temps) * 365
            self.per_hdd = 0.7 * annual / year_hdd if year_hdd else 0.0
            self.base = 0.3 * annual / 365
        else:
            self.per_hdd, self.base = 0.0, annual / 365

    def day(self, d: date):
        from .forecast import DayForecast

        if self.sensitive:
            t = self.temperatures.get(d)
            # a gap in the weather data counts as an average day, without data at all the typical year
            mean = t.t_mean if t is not None else (None if self.temperatures else typical_temp(d))
            value = self.base + self.per_hdd * hdd(mean, 15) if mean is not None else self.annual / 365
        else:
            value = self.annual / 365
        return DayForecast(value, value * (1 - self.SPREAD), value * (1 + self.SPREAD))

    def future_days(self, start: date, end: date) -> list[date]:
        first = max(start, (self.last + timedelta(days=1)) if self.last else start)
        return [first + timedelta(days=i) for i in range((end - first).days + 1)]

    def range(self, start: date, end: date):
        expected = {d: self.day(d).expected for d in self.future_days(start, end)}
        total = sum(expected.values())
        return expected, total * (1 - self.SPREAD), total * (1 + self.SPREAD)


def _combine(parts: list[tuple[float, DailySeries]]) -> DailySeries:
    """Linear combination of daily series over their common date range."""
    values: dict[date, float] = {}
    firsts = [s.first for _, s in parts if s.first]
    lasts = [s.last for _, s in parts if s.last]
    if len(firsts) < len(parts) or len(lasts) < len(parts):
        return DailySeries()
    first, last = max(firsts), min(lasts)
    for factor, s in parts:
        for d, v in s.values.items():
            if first.date() <= d <= last.date():
                values[d] = values.get(d, 0.0) + factor * v
    return DailySeries(values=values, first=first, last=last)


PV_ROUNDS = 3


def _fit_with_pv(hh: Household, scenarios: WeatherScenarios, excluded: set[date],
                 features: dict[date, dict[str, float]], series: dict[date, float], pv_days: set[date],
                 blocks: list[tuple[date, date]], divisor: float) -> tuple[Calibration, PvFit]:
    """Main meter with PV: the grid draw is the load minus the self-consumed PV energy.

    Stage 1 learns the consumers on all days; on PV days the load is the grid draw plus the
    self-consumption estimated from the current PV fit. Stage 2 fits load level and PV factor on
    the PV days. Both stages alternate, because self-consumption depends on the load. (Stage 1
    used to take days without PV only: with PV older than the readings, no consumer was learnt.)
    """
    yields = {d: pv_yield(hh, d, scenarios.measured[d]) for d in pv_days}
    for f in features.values():
        f.pop("pv", None)
    measured_keys = hh.measured_keys()
    surplus = pv_surplus_keys(hh)
    days = sorted(pv_days)
    fixed = {d: (features[d].get(MEASURED_SUBMETER, 0.0)
                 + sum(v for k, v in features[d].items() if k in measured_keys)) / divisor
             for d in days}
    battery = max((yields[d][1] for d in days), default=0.0)

    def loads(cal: Calibration) -> tuple[dict[date, float], dict[date, float]]:
        base = {d: cal.predict({k: v / divisor for k, v in features[d].items()}) for d in days}
        ev = {d: sum(cal.factors.get(k, 1.0) * v for k, v in features[d].items() if k in surplus) / divisor
              for d in days}
        return base, ev

    pv_fit = PvFit(fixed_unscaled=True)
    calibration = Calibration(factors={})
    quality = Calibration(factors={})
    for _ in range(PV_ROUNDS):
        base, ev = loads(calibration)
        load = np.array([pv_fit.load_scale * (base[d] - fixed[d]) + fixed[d] for d in days])
        self_use = pv_split_array(load, np.array([yields[d][0] * pv_fit.pv_factor for d in days]), battery,
                                  np.array([pv_fit.load_scale * ev[d] for d in days]))
        gross = dict(series)
        for d, used in zip(days, self_use):
            if d in gross:
                gross[d] += float(used)  # in the meter unit like base and series
        calibration = calibrate(gross, features, divisor, excluded, blocks, measured_keys)
        base, ev = loads(calibration)
        pv_fit, quality = fit_pv(base, yields, series, blocks, excluded, fixed=fixed, ev_daytime=ev)
    if quality.days >= MIN_DAYS:
        # the quality of the grid draw (stage 2), not of the estimated load
        calibration.r2, calibration.mae, calibration.sigma = quality.r2, quality.mae, quality.sigma
        calibration.mean_actual = quality.mean_actual
        calibration.persistence, calibration.persistence_long = quality.persistence, quality.persistence_long
    calibration.days = max(calibration.days, quality.days)
    return calibration, pv_fit


class MeterStatistics:
    def __init__(
        self,
        meters: list[Meter],
        contracts: list[Contract],
        meter_key: str,
        today: date | None = None,
        _depth: int = 0,
        temperatures: dict[date, Temperature] | None = None,
        normals: dict[date, Temperature] | None = None,
        setup: Setup | None = None,
        excluded_days: set[date] | None = None,
        household: Household | None = None,
        scenarios: WeatherScenarios | None = None,
    ):
        self.today = today or date.today()
        self.temperatures = temperatures or {}
        self.normals = normals or {}
        self.setup = setup or Setup()
        self.meters = meters
        self.all_contracts = contracts
        self.chain = chain(meters, meter_key)
        self.current = self.chain[-1]
        self.formula: Formula | None = None
        self.ratio_parts: dict[str, MeterStatistics] = {}
        if self.current.formula:
            if _depth > 3:
                raise FormulaError(Msg("formula.too_deep", "Virtual meters are nested too deeply."))
            self.formula = parse_formula(self.current.formula)
            missing = sorted(ref for ref in self.formula.references if not any(m.key == ref for m in meters))
            if missing:
                # a deleted meter would silently count as 0 ("[2] - [5]" would show all of [2])
                raise FormulaError(Msg("formula.missing_meter", f"Formula: meter [{missing[0]}] does not exist (any more).",
                                        ref=missing[0]))
            parts = {ref: MeterStatistics(meters, contracts, ref, self.today, _depth + 1, temperatures, normals,
                                          setup, excluded_days, household, scenarios)
                     for ref in self.formula.references}
            if self.formula.linear:
                coefficients = self.formula.coefficients()
                self.series = _combine([(coefficients[ref], st.series) for ref, st in parts.items()])
            else:
                self.ratio_parts = parts
                firsts = [st.first for st in parts.values()]
                lasts = [st.last for st in parts.values()]
                self.series = DailySeries()
                if firsts and None not in firsts and None not in lasts:
                    self.series.first = datetime.combine(max(firsts), time.min)  # type: ignore[type-var]
                    self.series.last = datetime.combine(min(lasts), time.max)  # type: ignore[type-var]
        else:
            self.series = chain_series(self.chain)
        self.contracts, self.energy_only = billing(self.current, meters, contracts)
        if self.formula is not None:
            self.energy_only = True  # base price and advances belong to the real meters
        if not self.current.costs_enabled or self.ratio_parts:
            self.contracts = []
        self.first = self.series.first_day
        self.last = self.series.last_day
        self.sensitive, self.sensitive_reason = temperature_dependent(
            self.current, self.setup, getattr(self.current, "temperature_dependent", "auto"))
        if self.current.formula and getattr(self.current, "temperature_dependent", "auto") == "auto":
            self.sensitive, self.sensitive_reason = False, REASON_VIRTUAL_METER
        self.weather_model: WeatherModel | None = None
        self.forecaster = Forecaster(self.series, excluded=excluded_days)
        self.forecast_method = "profile"
        data_days = len(self.series.values)
        if self.sensitive and self.temperatures and self.last is not None and not self.is_ratio:
            newest_start = self.chain[-1].readings[0].at.date() if self.chain[-1].readings else None
            fit_start = newest_start if newest_start and (self.last - newest_start).days >= 90 else self.last - timedelta(days=730)
            self.weather_model = fit(self.series, self.temperatures, fit_start, self.last, excluded_days)
            if self.weather_model is not None:
                self.forecaster = WeatherForecaster(self.weather_model, self.temperatures, self.last)
                self.forecast_method = "weather"
        self.calibration: Calibration | None = None
        self.pv_fit: PvFit | None = None
        self.model_role: str | None = None
        self.household = household
        if household is not None and scenarios is not None and not self.is_ratio and not self.current.retired:
            self._use_household_model(household, scenarios, excluded_days or set())
        if self.forecast_method == "profile" and data_days < 14 and not self.is_ratio:
            annual = expected_annual(self.current, self.setup)
            if annual:
                self.forecaster = EstimateForecaster(annual, self.last, self.temperatures, self.sensitive)
                self.forecast_method = "estimate"
        # garden meters: deducted from this meter's waste water volume. A replaced garden meter counts
        # once (its whole chain), also if it still points to a replaced predecessor of this meter.
        chain_keys = {m.key for m in self.chain}
        garden_chains: dict[str, list[Meter]] = {}
        for m in meters:
            if m.waste_water_exempt and m.parent_key in chain_keys and not m.formula:
                g_chain = chain(meters, m.key)
                if g_chain:
                    garden_chains[g_chain[-1].key] = g_chain
        self.garden = [chain_series(g) for g in garden_chains.values()]
        # after a garden meter's last reading its own profile forecast is deducted (not for retired ones)
        self.garden_forecasts = [None if g[-1].retired else Forecaster(s)
                                 for g, s in zip(garden_chains.values(), self.garden)]
        # share of the last day covered by the last reading (11:37 → 0.48); 1 for a reading at midnight
        self.last_day_share = 1.0
        last_at = self.series.last
        if (last_at is not None and last_at.time() != time.min and not self.is_ratio
                and all(m.direction != Direction.INDIVIDUAL for m in self.chain)):
            self.last_day_share = (last_at - datetime.combine(last_at.date(), time.min)).total_seconds() / 86400
        # yearly figure for a meter with (almost) no history: supplier, advance, household setup
        self.annual, self.annual_source = self._annual()
        if self.annual and not self.is_ratio and self.forecast_method in ("profile", "estimate") and data_days < 14:
            self.forecaster = EstimateForecaster(self.annual, self.last, self.temperatures, self.sensitive)
            self.forecast_method = "estimate"
        self.backcast_basis: str | None = None
        self.backcaster = self._backcaster()
        self.backcast_start = self._backcast_start() if self.backcaster is not None else None

    def _annual(self) -> tuple[float | None, str | None]:
        """Yearly consumption in the meter unit and where it comes from (supplier | advance | household).

        The supplier's figure from the advance plan is best. Without it the advance tells the same: the
        supplier worked it out from the consumption it expects. The household setup is the last resort.
        """
        if self.formula is not None or self.is_ratio:
            return None, None
        if self.current.expected_annual:
            return expected_annual(self.current, self.setup), "supplier"
        derived = self._annual_from_advance()
        if derived:
            return derived, "advance"
        estimate = annual_estimate(self.current, self.setup)
        return (estimate, "household") if estimate else (None, None)

    def _annual_from_advance(self) -> float | None:
        """The yearly consumption the advance pays for: (advances per year − fixed costs) ÷ price per unit."""
        if self.energy_only or not self.contracts or self.first is None:
            return None
        day = self.first
        c = contract_on(day, self.contracts)
        if c is None:
            return None
        yearly = c.advance_amount_on(day) * (payments_per_year(c, "water") or 0)
        yearly += c.waste_water_advance_amount_on(day) * (payments_per_year(c, "waste_water") or 0)
        if yearly <= 0:
            return None
        end = day + timedelta(days=364)
        days = [day + timedelta(days=i) for i in range(365)]
        fixed = self._costs(dict.fromkeys(days, 0.0), day, end).total
        per_unit = (self._costs(dict.fromkeys(days, 1.0), day, end).total - fixed) / 365
        if per_unit <= 0 or yearly <= fixed:
            return None
        return (yearly - fixed) / per_unit

    def _backcaster(self):
        """Estimate for the days before the first reading (see Bucket.estimated_from), or None.

        A new user's first reading is rarely the start of the contract: it ran (and was paid) before.
        The weather or household model reaches back as well as forward; a year of history repeats the
        same days of the following year; otherwise the yearly figure (supplier or household setup) is
        spread over the days by the weather, at the level of the measured days once there are enough.
        """
        if self.formula is not None or self.is_ratio or not self.contracts or self.first is None or self.last is None:
            return None
        measured = self.series.values
        if self.forecast_method in ("weather", "model"):
            self.backcast_basis = "readings"
            return self.forecaster
        if (self.last - self.first).days >= 364:
            self.backcast_basis = "readings"
            return NextYearBackcaster(self.series, self.forecaster)
        annual = self.annual
        if not annual:
            self.backcast_basis = "readings" if measured else None
            return self.forecaster if measured else None
        self.backcast_basis = self.annual_source
        if len(measured) >= BACKCAST_SCALE_DAYS:
            # the yearly figure's spread over the days (weather), at the level of the measured days
            shape = EstimateForecaster(annual, self.last, self.temperatures, self.sensitive)
            expected = sum(shape.day(d).expected for d in measured)
            actual = sum(measured.values())
            if expected > 0 and actual > 0:
                annual *= min(max(actual / expected, 0.5), 2.0)
                self.backcast_basis = "readings"
        return EstimateForecaster(annual, self.last, self.temperatures, self.sensitive)

    def _backcast_start(self) -> date | None:
        """Start of the billing period of the first reading: only there advances and costs are set against
        each other on the bill. Earlier periods are not estimated (no made-up previous year to compare with)."""
        assert self.first is not None
        periods = buckets(Period.CONTRACT, self.first, self.first, self.contracts)
        starts = [s for s, e, _ in periods if s <= self.first <= e]
        if not starts:
            return None
        return max(max(starts), self.first - timedelta(days=BACKCAST_DAYS))

    def _backcast_days(self, start: date, end: date) -> list[date]:
        """Days of start..end before the first reading, in its billing period, on which a contract is in force."""
        if self.backcaster is None or self.first is None or self.backcast_start is None:
            return []
        lo = max(start, self.backcast_start)
        hi = min(end, self.first - timedelta(days=1))
        days = [lo + timedelta(days=i) for i in range((hi - lo).days + 1)]
        return [d for d in days if contract_on(d, self.contracts) is not None]

    def _use_household_model(self, hh: Household, scenarios: WeatherScenarios, excluded: set[date]) -> None:
        role = model_role(self.current, hh)
        if role is None:
            return
        name, divisor = role
        partners = self._register_partners()
        if partners:
            self._fit_registers(hh, scenarios, excluded, name, divisor, partners)
        else:
            self._fit_household_model(hh, scenarios, excluded, name, divisor)
        self.household = hh

    def _register_partners(self) -> list[Meter]:
        """The other time-of-use registers of the meter (HT and NT, or rates 1–6), if all are kept as meters."""
        cur = self.current
        if cur.register not in TIME_OF_USE:
            return []
        others = [m for m in self.meters if m.key != cur.key and m.kind == cur.kind and m.parent_key == cur.parent_key
                  and m.register in TIME_OF_USE and m.register != cur.register
                  and not m.retired and not m.formula and m.readings]
        registers = [m.register for m in others]
        # one meter per rate; two meters with the same rate are ambiguous (old and new without a link)
        return others if len(registers) == len(set(registers)) else []

    def _fit_registers(self, hh: Household, scenarios: WeatherScenarios, excluded: set[date], name: str,
                       divisor: float, partners: list[Meter]) -> None:
        """All time-of-use registers see the whole house, split by the time of day. Fitting each of them
        on the whole house gave factors like "household 0.2, heating 0.83" on the NT register.

        The model is fitted once on the sum of the registers; each register takes its measured share
        per calendar month (storage heaters and heat pump tariffs load at night in winter).
        """
        chains = [chain(self.meters, p.key) for p in partners]
        others = [chain_series(c) for c in chains]
        common_set = set(self.series.values)
        for o in others:
            common_set &= set(o.values)
        common = sorted(common_set)
        if len(common) < MIN_DAYS or self.last is None or any(o.last_day is None for o in others):
            self._fit_household_model(hh, scenarios, excluded, name, divisor)
            return
        total = {d: self.series.values[d] + sum(o.values[d] for o in others) for d in common}
        own_days = {r.at.date() for m in self.chain for r in m.readings}
        all_days = [own_days] + [{r.at.date() for m in c for r in m.readings} for c in chains]
        both = sorted(set.intersection(*all_days))
        reading_days = both if len(both) >= 2 else sorted(set.union(*all_days))
        last = min([self.last, *(o.last_day for o in others)])  # type: ignore[type-var]
        self._fit_household_model(hh, scenarios, excluded, name, divisor, values=total, reading_days=reading_days,
                                  last=last, partner_keys={p.key for p in partners})
        if self.forecast_method != "model":
            return
        own_sum = sum(self.series.values[d] for d in common)
        all_sum = sum(total.values())
        overall = own_sum / all_sum if all_sum > 0 else 0.5
        shares = {}
        for month in range(1, 13):
            days = [d for d in common if d.month == month and d not in excluded]
            month_total = sum(total[d] for d in days)
            if len(days) >= 20 and month_total > 0:
                shares[month] = sum(self.series.values[d] for d in days) / month_total
        self.forecaster = RegisterShareForecaster(self.forecaster, shares, overall, self.last)

    def _fit_household_model(self, hh: Household, scenarios: WeatherScenarios, excluded: set[date], name: str,
                             divisor: float, values: dict[date, float] | None = None,
                             reading_days: list[date] | None = None, last: date | None = None,
                             partner_keys: set[str] | None = None) -> None:
        """Calibrate the household model on this meter (or on ``values``, e.g. HT + NT of a two-rate meter)."""
        self.calibration = None
        series = self.series.values if values is None else values
        sample = self.today
        has_consumers = any(
            day_features(hh, sample.replace(month=m, day=15), wx)[name]
            for m in (1, 7)
            for wx in scenarios.for_day(sample.replace(month=m, day=15))[:1]
        )
        if not has_consumers:
            return
        features = {d: day_features(hh, d, wx)[name] for d, wx in scenarios.measured.items() if d in series}
        addon = None
        if name == "main":
            sub_stats = self._measured_heat_pump_submeter(hh, scenarios, excluded, partner_keys)
            if sub_stats is not None and sub_stats.calibration is not None:
                # The submeter covers the heat pump. Its share of the main meter is its reading where
                # there is one, and its own calibrated model before its readings start. The heat pump
                # is thus calibrated in one place only, and the main meter cannot learn a second,
                # contradicting factor for heating from the years before the submeter.
                measured = sub_stats.series.values
                sub_model = sub_stats.forecaster
                for d in features:
                    wx = scenarios.measured[d]
                    features[d] = without(features[d], day_features(hh, d, wx)["heat_pump"])
                    if d in measured and sub_stats.first and sub_stats.last and sub_stats.first <= d <= sub_stats.last:
                        hp_kwh = measured[d]
                    else:
                        hp_kwh = sub_stats.calibration.predict(sub_model.features(d, wx)) * sub_model.divisor
                    features[d][MEASURED_SUBMETER] = hp_kwh * divisor
                addon = sub_model
        if reading_days is None:
            reading_days = [r.at.date() for m in self.chain for r in m.readings]
        blocks = reading_blocks(reading_days)
        pv_fit = None
        pv_days = {d for d in features if any(c.group == "pv" and c.active(d) for c in hh.consumers)}
        if name == "main" and pv_days:
            self.calibration, pv_fit = _fit_with_pv(hh, scenarios, excluded, features, series, pv_days, blocks,
                                                    divisor)
            self.pv_fit = pv_fit
        else:
            self.calibration = calibrate(series, features, divisor, excluded, blocks, hh.measured_keys())
        self.model_role = name
        self.forecaster = ModelForecaster(hh, name, self.calibration, scenarios, last or self.last, divisor, addon,
                                          pv=pv_fit)
        self.forecast_method = "model"

    def _measured_heat_pump_submeter(self, hh: Household, scenarios: WeatherScenarios, excluded: set[date],
                                     partner_keys: set[str] | None = None):
        """Statistics of a heat pump meter that is a submeter of this meter and has readings."""
        if hh.hp_metering != "submeter":
            return None
        parents = {self.current.key} | (partner_keys or set())
        sub = next((m for m in self.meters if m.kind == MeterKind.HEAT_PUMP and m.parent_key in parents
                    and m.readings and not m.retired), None)
        if sub is None:
            return None
        stats = MeterStatistics(self.meters, self.all_contracts, sub.key, self.today, temperatures=self.temperatures,
                                normals=self.normals, setup=self.setup, excluded_days=excluded, household=hh,
                                scenarios=scenarios)
        return stats if stats.forecast_method == "model" else None

    @property
    def forecast_enabled(self) -> bool:
        return self.last is not None and not self.current.retired

    @property
    def is_ratio(self) -> bool:
        return bool(self.ratio_parts)

    def _waste_water(self, daily: dict[date, float]) -> dict[date, float] | None:
        if not self.garden:
            return None
        return {d: max(0.0, v - sum(self._garden_day(i, d) for i in range(len(self.garden)))) for d, v in daily.items()}

    def _garden_day(self, i: int, d: date) -> float:
        """Garden volume of a day: measured, or forecast after the garden meter's last reading."""
        series, forecaster = self.garden[i], self.garden_forecasts[i]
        if forecaster is not None and series.last_day is not None and d > series.last_day:
            return forecaster.day(d).expected
        return series.values.get(d, 0.0)

    def _costs(self, daily: dict[date, float], start: date, end: date) -> DayCost:
        return costs_for_range(
            daily, self.contracts, start, end, self.current.energy_factor, self.energy_only,
            self.current.register, self._waste_water(daily), self.current.unit,
        )

    def daily_costs(self) -> dict[date, float]:
        """Costs of every measured day (empty for a ratio or a meter without contracts)."""
        if self.is_ratio or not self.contracts or self.first is None or self.last is None:
            return {}
        daily = self.series.values
        waste_water = self._waste_water(daily)  # once: it runs over the whole history
        out: dict[date, float] = {}
        day = self.first
        while day <= self.last:
            out[day] = costs_for_range(
                daily, self.contracts, day, day, self.current.energy_factor, self.energy_only,
                self.current.register, waste_water, self.current.unit,
            ).total
            day += timedelta(days=1)
        return out

    def _ratio_bucket(self, start: date, end: date, label: str, name: str | None, period: Period | None) -> Bucket | None:
        assert self.formula is not None
        parts = {ref: st.bucket(start, end, label, name, period) for ref, st in self.ratio_parts.items()}
        if not parts or any(b is None for b in parts.values()):
            return None
        first = next(iter(parts.values()))
        b = Bucket(label=label, name=name, start=start, end=end, data_start=first.data_start, data_end=first.data_end,
                   covered_from=max(start, self.first) if self.first else None,
                   has_contract=any_contract(start, end, self.contracts))
        b.consumption = self.formula.evaluate({k: v.consumption for k, v in parts.items()}) or 0.0
        projected = self.formula.evaluate({k: v.projected_consumption for k, v in parts.items()})
        if projected is not None:
            b.forecast_consumption = projected - b.consumption
            b.forecast_low = b.forecast_high = b.forecast_consumption
        if all(v.previous_consumption for v in parts.values()):
            b.previous_consumption = self.formula.evaluate({k: v.previous_consumption or 0.0 for k, v in parts.items()})
            if b.previous_consumption:
                b.change_pct = (b.consumption / b.previous_consumption - 1) * 100
        if all(v.previous_consumption_full for v in parts.values()):
            b.previous_consumption_full = self.formula.evaluate(
                {k: v.previous_consumption_full or 0.0 for k, v in parts.items()})
        return b

    def bucket(self, start: date, end: date, label: str, name: str | None = None,
               period: Period | None = None) -> Bucket | None:
        if self.is_ratio:
            return self._ratio_bucket(start, end, label, name, period)
        if self.first is None or self.last is None:
            return None
        data_start, data_end = max(start, self.first), min(end, self.last)
        has_data = data_start <= data_end
        future = self.forecaster.future_days(start, end) if self.forecast_enabled else []
        before = self._backcast_days(start, end)
        if not has_data and not future and not before:
            return None
        b = Bucket(label=label, name=name, start=start, end=end,
                   data_start=data_start if has_data else None, data_end=data_end if has_data else None,
                   covered_from=before[0] if before else max(start, self.first),
                   feed_in=self.current.kind == MeterKind.ELECTRICITY_FEED_IN,
                   has_contract=any_contract(start, end, self.contracts))
        if has_data:
            b.consumption = self.series.total(data_start, data_end)
            b.costs = self._costs(self.series.values, data_start, data_end)
            shifted = shift_back(period, data_start, data_end) if period else None
            if shifted and shifted[0] >= self.first:
                previous = self.series.total(*shifted)
                if data_end == self.last and self.last_day_share < 1:
                    # the last day is measured only up to the last reading: compare with the same share
                    previous -= (1 - self.last_day_share) * self.series.values.get(shifted[1], 0.0)
                b.previous_consumption = previous
                if b.previous_consumption:
                    b.change_pct = (b.consumption / b.previous_consumption - 1) * 100
        whole = shift_back(period, start, end) if period else None
        if whole and whole[0] >= self.first and whole[1] <= self.last and not (
                whole[1] == self.last and self.last_day_share < 1):
            # the whole previous period, to compare with projected_consumption of a running period
            b.previous_consumption_full = self.series.total(*whole)
            b.previous_costs_full = self._costs(self.series.values, *whole).total
        if has_data and self.temperatures:
            self._weather_fields(b, data_start, data_end, period)
        if future:
            expected, low, high = self.forecaster.range(future[0], future[-1])
            b.forecast_consumption = sum(expected.values())
            b.forecast_low, b.forecast_high = low, high
            b.forecast_costs = self._costs(expected, future[0], future[-1])
        if has_data and data_end == self.last and self.forecast_enabled and self.last_day_share < 1:
            self._add_rest_of_last_day(b)
        if before:
            self._add_estimate_before(b, before)
        lo = b.covered_from or start
        # a price cap subsidises consumption: feed-in ignores it (see day_cost)
        b.price_cap = not b.feed_in and any(
            c.price_cap is not None and c.price_cap.start <= end and c.price_cap.end >= lo
            and (c.start is None or c.start <= end) and (c.end is None or c.end >= lo)
            for c in self.contracts)
        if not self.energy_only and self.contracts:
            # a retired meter has no costs after its last reading, so its advances end there as well
            advance_end = end if self.forecast_enabled else min(end, self.last)
            # no costs before the first reading: advances for that time are not set against costs
            # contract periods: the payments due in them, as the bill counts them; calendar periods
            # (week, month, year): only the share of each payment that pays for the bucket's own days.
            # Feed-in is settled by calendar year with the payouts due in it, so its years count whole payments
            b.advances_prorated = period != Period.CONTRACT and not (b.feed_in and period == Period.YEAR)
            b.today = self.today
            b.advance_shares = advance_shares(self.contracts, start, advance_end, b.covered_from or start,
                                              b.advances_prorated)
            water = [(p.due, p.counted) for p in b.advance_shares if p.stream == "water"]
            waste = [(p.due, p.counted) for p in b.advance_shares if p.stream == "waste_water"]
            b.waste_water_advances_total = sum(a for _, a in waste)
            b.waste_water_advances_paid = sum(a for due, a in waste if due <= self.today)
            b.advances_total = sum(a for _, a in water) + b.waste_water_advances_total
            b.advances_paid = sum(a for due, a in water if due <= self.today) + b.waste_water_advances_paid
            # contract in force today (or at the bucket's end for past buckets)
            ref_day = min(end, max(self.today, start))
            ref = contract_on(ref_day, self.contracts) if water or waste else None
            if ref is not None and water and ref.advance_amount_on(ref_day) > 0:
                b.advance_amount = ref.advance_amount_on(ref_day)
                b.advance_period_months = ref.schedule("water").period_months
                b.advance_payments_per_year = payments_per_year(ref, "water")
            if ref is not None and waste and ref.waste_water_advance_amount_on(ref_day) > 0:
                b.waste_water_advance_amount = ref.waste_water_advance_amount_on(ref_day)
                b.waste_water_advance_period_months = ref.schedule("waste_water").period_months
                b.waste_water_advance_payments_per_year = payments_per_year(ref, "waste_water")
        return b

    def _add_estimate_before(self, b: Bucket, days: list[date]) -> None:
        """Estimated consumption and costs of the contract days before the first reading."""
        assert self.backcaster is not None
        forecasts = {d: self.backcaster.day(d) for d in days}
        expected = {d: f.expected for d, f in forecasts.items()}
        b.estimated_from, b.estimated_to = days[0], days[-1]
        b.estimate_basis = self.backcast_basis
        b.estimated_consumption = sum(expected.values())
        b.forecast_consumption += b.estimated_consumption
        b.forecast_low += sum(f.low for f in forecasts.values())
        b.forecast_high += sum(f.high for f in forecasts.values())
        costs = self._costs(expected, days[0], days[-1])
        b.estimated_costs = costs.total
        b.forecast_costs.add(costs)

    def _add_rest_of_last_day(self, b: Bucket) -> None:
        """Forecast for the part of the last day after the last reading (the day itself is measured)."""
        assert self.last is not None
        day = self.last
        rest_share = 1 - self.last_day_share
        f = self.forecaster.day(day)
        rest = f.expected * rest_share
        b.forecast_consumption += rest
        b.forecast_low += f.low * rest_share
        b.forecast_high += f.high * rest_share
        measured = self.series.values.get(day, 0.0)
        with_rest = self._costs({day: measured + rest}, day, day)
        without_rest = self._costs({day: measured}, day, day)
        b.forecast_costs.add(DayCost(
            energy=with_rest.energy - without_rest.energy,
            waste_water=with_rest.waste_water - without_rest.waste_water,
            base=with_rest.base - without_rest.base,
            meter=with_rest.meter - without_rest.meter,
            bonus=with_rest.bonus - without_rest.bonus,
        ))

    @staticmethod
    def _days(start: date, end: date) -> list[date]:
        return [start + timedelta(days=i) for i in range((end - start).days + 1)]

    def _weather_sums(self, start: date, end: date) -> tuple[float | None, float | None, float | None]:
        base = self.weather_model.base_temp if self.weather_model else 15.0
        temps, actual, normal = [], 0.0, 0.0
        day, complete = start, True
        while day <= end:
            t = self.temperatures.get(day)
            n = self.normals.get(day)
            if t is None or t.kind != "measured" or n is None:
                complete = False
            else:
                temps.append(t.t_mean)
                actual += hdd(t.t_mean, base)
                normal += hdd(n.t_mean, base)
            day += timedelta(days=1)
        if not temps:
            return None, None, None
        return sum(temps) / len(temps), (actual if complete else None), (normal if complete else None)

    def _weather_fields(self, b: Bucket, start: date, end: date, period: Period | None) -> None:
        b.t_mean, b.hdd, b.hdd_normal = self._weather_sums(start, end)
        normals = [self.normals[d].t_mean for d in self._days(start, end) if d in self.normals]
        b.t_normal = sum(normals) / len(normals) if normals else None
        if self.weather_model is None or b.hdd is None or b.hdd_normal is None:
            return
        b.weather_adjusted = max(0.0, b.consumption - self.weather_model.slope * (b.hdd - b.hdd_normal))
        shifted = shift_back(period, start, end) if period else None
        if shifted and self.first and shifted[0] >= self.first and b.previous_consumption:
            _, prev_hdd, prev_normal = self._weather_sums(*shifted)
            if prev_hdd is not None and prev_normal is not None:
                prev_adj = max(0.0, b.previous_consumption - self.weather_model.slope * (prev_hdd - prev_normal))
                b.previous_weather_adjusted = prev_adj
                if prev_adj:
                    b.weather_adjusted_change_pct = (b.weather_adjusted / prev_adj - 1) * 100

    def year_estimate(self) -> YearEstimate | None:
        """Forecast for the next 365 days, while the readings span less than a year (else None).

        Kept like the buckets, since the statistics object is cached across requests.
        """
        memo = self.__dict__.setdefault("_year_estimate_memo", {})
        if "value" not in memo:
            memo["value"] = self._year_estimate()
        return memo["value"]

    def _year_estimate(self) -> YearEstimate | None:
        if self.is_ratio or not self.forecast_enabled or self.first is None or self.last is None:
            return None
        if self.first <= self.today - timedelta(days=YEAR_ESTIMATE_DAYS):
            return None
        start = self.last + timedelta(days=1)
        end = self.last + timedelta(days=YEAR_ESTIMATE_DAYS)
        expected, low, high = self.forecaster.range(start, end)
        if not expected:
            return None
        return YearEstimate(start=start, end=end, consumption=sum(expected.values()), low=low, high=high,
                            costs=self._costs(expected, start, end))

    def buckets(self, period: Period, start: date | None = None, end: date | None = None) -> list[Bucket]:
        """Buckets of the period; kept, since the statistics object is cached across requests
        (the returned buckets must not be changed)."""
        memo = self.__dict__.setdefault("_buckets_memo", {})
        key = (period, start, end)
        if key not in memo:
            memo[key] = self._buckets(period, start, end)
        return memo[key]

    def _buckets(self, period: Period, start: date | None = None, end: date | None = None) -> list[Bucket]:
        if self.first is None or self.last is None:
            return []
        range_start = start or self.first
        default_end = date(self.today.year, 12, 31) if self.forecast_enabled else self.last
        range_end = end or max(default_end, self.last)
        if period == Period.DAY and start is None:
            range_start = max(self.first, min(self.last, self.today) - timedelta(days=60))
            range_end = end or max(self.last, self.today)
        if period == Period.CONTRACT and end is None and self.forecast_enabled:
            # a contract entered in advance (e.g. from 01.01. next year) is shown with its forecast
            range_end = max([range_end] + [c.start for c in self.contracts if c.start])
        result: list[Bucket] = []
        ranges = buckets(period, range_start, range_end, self.contracts)
        if period == Period.CONTRACT:
            starts = [c.start for c in self.contracts if c.start]
            first_contract = min(starts) if starts else None
            if first_contract and range_start < first_contract:
                pre_end = first_contract - timedelta(days=1)
                ranges.insert(0, (range_start, pre_end, Msg(
                    "period.no_contract", f"No contract ({range_start:%Y-%m-%d} – {pre_end:%Y-%m-%d})",
                    start=range_start, end=pre_end)))
        for b_start, b_end, label in ranges:
            name = label.rsplit(" (", 1)[0] if period == Period.CONTRACT else None
            bucket = self.bucket(b_start, b_end, label, name, period)
            if bucket is not None:
                result.append(bucket)
        return result

    def heatmap(self, include_next_year: bool = True) -> list[tuple[int, list[tuple[float | None, str]]]]:
        """Per year 12 months of (value, state) with state actual|partial|forecast|none."""
        memo = self.__dict__.setdefault("_heatmap_memo", {})
        if include_next_year not in memo:
            memo[include_next_year] = self._heatmap(include_next_year)
        return memo[include_next_year]

    def _heatmap(self, include_next_year: bool) -> list[tuple[int, list[tuple[float | None, str]]]]:
        if self.first is None or self.last is None:
            return []
        last_year = self.today.year + (1 if include_next_year and self.forecast_enabled else 0)
        rows = []
        for year in range(self.first.year, last_year + 1):
            months = []
            for month in range(1, 13):
                start = date(year, month, 1)
                end = (date(year + month // 12, month % 12 + 1, 1)) - timedelta(days=1)
                b = self.bucket(start, end, f"{month:02d}/{year}")
                if b is None:
                    months.append((None, "none"))
                    continue
                state = "actual"
                if b.data_start is None:
                    state = "forecast"  # also when the forecast is 0 (feed-in in winter)
                elif b.forecast_consumption or not b.complete:
                    state = "partial"
                months.append((b.projected_consumption, state))
            rows.append((year, months))
        return rows
