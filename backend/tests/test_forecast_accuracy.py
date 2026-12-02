"""Forecast accuracy: findings of the model review (December 2026), each with traceable numbers.

A 'true' household produces readings (true factors × consumer values + noise); the model only
knows the details and the readings. Weather is a synthetic Central European climate (January
≈ 1 °C, July ≈ 19 °C, ~1,000 kWh/m² irradiation) with eight complete past years.
"""

import math
import random
from datetime import date, datetime, time, timedelta

import numpy as np
import pytest

from meterbook.domain import model_defaults as D
from meterbook.domain.consumers import Wx, day_features, parse_setup, pv_split, pv_split_array
from meterbook.domain.household_model import Calibration, ModelForecaster, WeatherScenarios, calibrate
from meterbook.domain.model import Meter, MeterKind, Reading, Register
from meterbook.domain.service import MeterStatistics

TODAY = date(2026, 12, 2)
END = TODAY - timedelta(days=1)


def _climate(seed: int = 1, today: date = TODAY, first_measured: date = date(2024, 1, 1)) -> WeatherScenarios:
    rng = random.Random(seed)
    days = {}
    d = date(2018, 1, 1)
    while d < today + timedelta(days=10):
        doy = d.timetuple().tm_yday
        t = 10 - 9 * math.cos(2 * math.pi * (doy - 20) / 365.25) + rng.gauss(0, 3)
        solar = max(0.2, 2.75 + 2.25 * math.cos(2 * math.pi * (doy - 172) / 365.25) + rng.gauss(0, 0.8))
        days[d] = Wx(t, t - 4, t + 5, solar)
        d += timedelta(days=1)
    scen = WeatherScenarios()
    scen.measured = {d: w for d, w in days.items() if first_measured <= d < today}
    scen.forecast = {d: w for d, w in days.items() if d >= today}
    for y in range(2018, 2026):
        scen.years[y] = {(d.month, d.day): w for d, w in days.items() if d.year == y}
    return scen.with_damping()


SCEN = _climate()


def _household(setup: dict, persons: int = 2, area: float = 120, scen: WeatherScenarios = SCEN):
    hh = parse_setup({"version": 2, "household": {}} | setup, persons, area)
    hh.set_climate(scen.climate_years())
    return hh


def _year(hh, role: str, key: str, scen: WeatherScenarios = SCEN, year: int = 2025) -> float:
    return sum(day_features(hh, date(year, m, dd), w)[role].get(key, 0.0) for (m, dd), w in scen.years[year].items())


def _meter(key: str, kind: MeterKind, daily: dict[date, float], every: int = 1, **kw) -> Meter:
    days = sorted(daily)
    total, cum = 1000.0, {}
    for d in days:
        cum[d] = total
        total += daily[d]
    cum[days[-1] + timedelta(days=1)] = total
    picks = [days[0] + timedelta(days=i) for i in range(0, len(days) + 1, every)]
    if picks[-1] != days[-1] + timedelta(days=1):
        picks.append(days[-1] + timedelta(days=1))
    readings = [Reading(datetime.combine(d, time.min), round(cum[d], 3)) for d in picks]
    return Meter(key=key, kind=kind, name=key, unit=kw.pop("unit", "kWh"), readings=readings, **kw)


def _truth(hh, role: str, factors: dict[str, float], start: date, noise: float = 1.0, ar: float = 0.0, seed: int = 7,
           scen: WeatherScenarios = SCEN, today: date = TODAY) -> dict[date, float]:
    rng = np.random.default_rng(seed)
    out, e, d = {}, 0.0, start
    while d < today:
        f = day_features(hh, d, scen.measured[d])[role]
        e = ar * e + rng.normal(0, noise)
        out[d] = max(0.0, sum(factors.get(k, 1.0) * v for k, v in f.items()) + e)
        d += timedelta(days=1)
    return out


def _true_future(hh, role: str, factors: dict[str, float], end: date = date(2027, 12, 31)) -> float:
    expected, _, _ = ModelForecaster(hh, role, Calibration(factors=dict(factors)), SCEN, END).range(TODAY, end)
    return sum(expected.values())


# --- heating degree days -------------------------------------------------------------------------


@pytest.mark.parametrize("limit", [12, 15, 18])
def test_heating_limit_keeps_the_yearly_heat_demand(limit):
    """120 m² renovated (100 kWh/m²·a) = 12,000 kWh heat a year, whatever the heating limit.
    Normalised with base-15 degree days, a 12 °C limit gave 8,250 kWh (−31 %), 18 °C 16,724 (+39 %)."""
    hh = _household({"heating": [{"type": "gas_condensing", "heating_limit": limit}]})
    heat = sum(_year(hh, "gas", "heating:0", year=y) for y in range(2018, 2026)) / 8 * D.BOILER_EFFICIENCY["gas_condensing"]
    assert heat == pytest.approx(12000, rel=0.02)


def test_without_weather_years_the_reference_climate_is_used():
    """No complete weather year yet: 2,400 degree days (DWD 1991–2020), not 3,000 (−26 % heat)."""
    hh = parse_setup({"version": 2, "household": {}, "heating": [{"type": "gas_condensing"}]}, 2, 120)
    assert hh.degree_days(15) == pytest.approx(2399, abs=5)
    assert hh.degree_days(12) == pytest.approx(1653, abs=5)
    assert hh.degree_days(18) == pytest.approx(3286, abs=5)


# --- several heating systems -------------------------------------------------------------------


def test_simultaneous_heatings_share_the_heat_demand():
    """Hybrid (or a forgotten end date): heat pump + gas boiler used to count the demand twice."""
    gas_only = _household({"heating": [{"type": "gas_condensing"}]})
    hybrid = _household({"heating": [{"type": "hp_air", "metering": "main"}, {"type": "gas_condensing"}]})
    split = _household({"heating": [{"type": "hp_air", "metering": "main", "share": 0.7}, {"type": "gas_condensing"}]})
    full = _year(gas_only, "gas", "heating:0")
    assert _year(hybrid, "gas", "heating:1") == pytest.approx(full * 0.5, rel=1e-6)
    assert _year(split, "gas", "heating:1") == pytest.approx(full * 0.3, rel=1e-6)
    # one after the other (end date set): each covers the whole demand while it runs
    replaced = _household({"heating": [{"type": "gas_condensing", "until": "2025-06-30"},
                                       {"type": "hp_air", "since": "2025-07-01"}]})
    assert _year(replaced, "gas", "heating:0", year=2024) == pytest.approx(_year(gas_only, "gas", "heating:0", year=2024))


# --- hot water tank ------------------------------------------------------------------------------


def test_hot_water_tank_size_and_no_tank():
    """Tank loss 0.3 + 0.004 × litres per day; 300 l if not given, none for a combi boiler (0)."""
    d, wx = date(2026, 3, 18), Wx(0.0)
    values = {}
    for tank in (None, 0, 120):
        hh = _household({"hot_water": [{"type": "gas", "tank_litres": tank}]})
        values[tank] = day_features(hh, d, wx)["gas"]["hot_water:0"] * D.GAS_HOT_WATER_EFFICIENCY
    assert values[None] - values[0] == pytest.approx(0.3 + 0.004 * 300)
    assert values[120] - values[0] == pytest.approx(0.3 + 0.004 * 120)


# --- PV ------------------------------------------------------------------------------------------


def test_pv_surplus_charging_counts_the_car_once_and_the_same_everywhere():
    """House 10 kWh + car 10 kWh on surplus, 30 kWh yield, no battery: daytime load 4 + 10 = 14.
    The first estimate counted the car 1.4 × (18), the calibrated forecast ignored it (8)."""
    self_use, feed_in = pv_split(20, 30, 0, ev_daytime_kwh=10)
    assert self_use == pytest.approx(14)
    assert feed_in == pytest.approx(16)
    assert float(pv_split_array(np.array([20.0]), np.array([30.0]), 0, np.array([10.0]))[0]) == pytest.approx(14)


def test_pv_older_than_the_readings_still_learns_the_consumers():
    """Heat pump via the main meter, PV (8 kWp, 8 kWh battery) for the whole history. Stage 1 used
    days without PV only: no factor was learnt, the year came out 7 % too low (July 0.0 instead of
    1.1 kWh/day). Now both stages alternate on all days."""
    setup = {"heating": [{"type": "hp_air", "metering": "main"}], "hot_water": [{"type": "heating"}],
             "pv": {"kwp": 8, "battery_kwh": 8}}
    hh = _household(setup, 3, 140)
    truth = {"household": 1.2, "heating:0": 0.6}
    rng = np.random.default_rng(3)
    daily, d = {}, date(2024, 1, 1)
    while d < TODAY:
        f = day_features(hh, d, SCEN.measured[d])
        load = sum(truth.get(k, 1.0) * v for k, v in f["main"].items() if k != "pv")
        yld = f["feed_in"].get("pv", 0) - f["main"].get("pv", 0)
        daily[d] = max(0.0, load - pv_split(load, yld, 8)[0] + rng.normal(0, 1))
        d += timedelta(days=1)
    st = MeterStatistics([_meter("m", MeterKind.ELECTRICITY, daily)], [], "m", TODAY, household=hh, scenarios=SCEN)
    factors = st.forecaster.consumer_factors()
    assert factors["heating:0"] < 0.8 and factors["household"] > 1.0
    expected, low, high = st.forecaster.range(TODAY, date(2027, 12, 31))
    want = 0.0
    day = TODAY
    while day <= date(2027, 12, 31):
        vals = []
        for wx in SCEN.for_day(day):
            f = day_features(hh, day, wx)
            load = sum(truth.get(k, 1.0) * v for k, v in f["main"].items() if k != "pv")
            yld = f["feed_in"].get("pv", 0) - f["main"].get("pv", 0)
            vals.append(load - pv_split(load, yld, 8)[0])
        want += sum(vals) / len(vals)
        day += timedelta(days=1)
    assert sum(expected.values()) == pytest.approx(want, rel=0.03)
    assert low <= want <= high


# --- two-rate meters -----------------------------------------------------------------------------


def test_two_rate_registers_share_one_calibration():
    """Storage heating with HT and NT meters (NT share 25 % in summer up to 85 % in frost). Fitted
    separately, NT learnt "household 0.20, heating 0.83" and HT "0.60 / 0.28"."""
    hh = _household({"heating": [{"type": "night_storage"}]}, 2, 100)
    full = _truth(hh, "main", {}, date(2024, 1, 1))

    def share(d):
        return 0.25 + 0.6 * min(1.0, max(0.0, (15 - SCEN.measured[d].t_mean) / 15))

    ht = _meter("ht", MeterKind.ELECTRICITY, {d: v * (1 - share(d)) for d, v in full.items()}, every=30,
                register=Register.HT)
    nt = _meter("nt", MeterKind.ELECTRICITY, {d: v * share(d) for d, v in full.items()}, every=30, register=Register.NT)
    total = _true_future(hh, "main", {})
    forecasts = []
    for key in ("ht", "nt"):
        st = MeterStatistics([ht, nt], [], key, TODAY, household=hh, scenarios=SCEN)
        assert all(0.85 < f < 1.15 for f in st.forecaster.consumer_factors().values())
        forecasts.append(sum(st.forecaster.range(TODAY, date(2027, 12, 31))[0].values()))
    assert sum(forecasts) == pytest.approx(total, rel=0.03)
    assert forecasts[1] > forecasts[0]  # storage heating loads at night


# --- calibration -----------------------------------------------------------------------------------


def test_far_off_details_do_not_spill_into_another_consumer():
    """Heating really needs 5 × the details (e.g. KfW 40 chosen for an unrenovated house). Capped
    at 4, hot water went to 4 as well and the forecast was 11.6 % too low."""
    hh = _household({"heating": [{"type": "gas_condensing"}], "hot_water": [{"type": "heating"}]})
    truth = {"heating:0": 5.0}
    daily = _truth(hh, "gas", truth, date(2024, 1, 1), noise=3.0)
    st = MeterStatistics([_meter("g", MeterKind.GAS, daily)], [], "g", TODAY, household=hh, scenarios=SCEN)
    assert st.calibration.factors["heating:0"] > 4.5
    assert st.calibration.factors["hot_water:0"] < 2.0
    assert sum(st.forecaster.range(TODAY, date(2027, 12, 31))[0].values()) == pytest.approx(
        _true_future(hh, "gas", truth), rel=0.03)


def test_readings_of_one_yearly_bill_keep_the_seasons():
    """Only the two readings of the last bill (one year apart). Spread evenly over the days, the
    model learnt a flat line (heating in summer like in winter); the period is used as it is."""
    hh = _household({"heating": [{"type": "gas_condensing"}], "hot_water": [{"type": "heating"}]})
    daily = _truth(hh, "gas", {"heating:0": 0.8}, date(2025, 12, 1), noise=0.0)
    m = _meter("g", MeterKind.GAS, daily, every=400)
    assert len(m.readings) == 2
    st = MeterStatistics([m], [], "g", TODAY, household=hh, scenarios=SCEN)
    assert st.forecast_method == "model"
    jan = st.forecaster.day(date(2027, 1, 15)).expected
    jul = st.forecaster.day(date(2027, 7, 15)).expected
    assert jan > 5 * jul
    total = sum(st.forecaster.range(TODAY, date(2027, 11, 30))[0].values())
    assert total == pytest.approx(_true_future(hh, "gas", {"heating:0": 0.8}, date(2027, 11, 30)), rel=0.08)


# --- forecast range --------------------------------------------------------------------------------


def test_range_of_a_household_meter_reflects_lasting_deviations():
    """Base load only, deviations lasting weeks (holidays, guests). The range assumed independent
    days: ±1 % on a year, and the real year was outside it 80 % of the time."""
    hh = _household({})
    daily = _truth(hh, "main", {"household": 0.9}, date(2024, 12, 1), noise=0.65, ar=0.9)
    st = MeterStatistics([_meter("m", MeterKind.ELECTRICITY, daily)], [], "m", TODAY, household=hh, scenarios=SCEN)
    expected, low, high = st.forecaster.range(TODAY, date(2027, 11, 30))
    total = sum(expected.values())
    assert st.calibration.persistence > 3
    assert (high - low) / 2 / total > 0.03


def test_factors_learnt_in_summer_leave_the_winter_uncertain():
    """Data from May to September only: the heating factor is hardly observed, the range for the
    coming winter must show it (factor uncertainty), unlike a meter with a whole year."""
    setup = {"heating": [{"type": "hp_air", "metering": "separate"}], "hot_water": [{"type": "heating"}]}
    today = date(2026, 10, 1)
    scen = _climate(today=today, first_measured=date(2025, 10, 1))
    hh = _household(setup, 3, 140, scen)
    widths = {}
    for label, start in (("summer", date(2026, 5, 1)), ("year", date(2025, 10, 1))):
        daily = _truth(hh, "heat_pump", {"heating:0": 1.2}, start, noise=0.4, scen=scen, today=today)
        st = MeterStatistics([_meter("w", MeterKind.HEAT_PUMP, daily)], [], "w", today, household=hh, scenarios=scen)
        expected, low, high = st.forecaster.range(today, date(2027, 3, 31))
        widths[label] = (high - low) / sum(expected.values())
    assert widths["summer"] > 1.3 * widths["year"]


def test_few_weather_years_widen_the_range_to_a_t_interval():
    """Eight scenario years: their own P10/P90 held a new year only 68 % of the time."""
    from meterbook.domain.household_model import _weather_spread

    totals = [100.0, 104.0, 96.0, 101.0, 99.0, 103.0, 97.0, 100.0]
    below, above = _weather_spread(totals, 100.0)
    sd = float(np.std(totals, ddof=1))
    assert below >= 1.39 * sd * math.sqrt(1 + 1 / 8) - 1e-9  # t(7) 90 % quantile ≈ 1.415
    assert above >= below - 1e-9


def _meter_at(key: str, kind: MeterKind, daily: dict[date, float], reading_days: list[date]) -> Meter:
    """Meter with readings (at midnight) on the given days only."""
    total, cum = 1000.0, {}
    for d in sorted(daily):
        cum[d] = total
        total += daily[d]
    cum[max(daily) + timedelta(days=1)] = total
    return Meter(key=key, kind=kind, name=key, unit="kWh",
                 readings=[Reading(datetime.combine(d, time.min), round(cum[d], 3)) for d in reading_days])


def test_every_yearly_bill_entered_improves_the_forecast():
    """Readings of yearly bills (1 Dec each year) plus today's. Two years were the limit: older bills
    were ignored. With few periods the calibration now looks back up to five years."""
    scen = _climate(first_measured=date(2021, 1, 1))
    hh = _household({"heating": [{"type": "gas_condensing"}], "hot_water": [{"type": "heating"}]}, scen=scen)
    truth = {"heating:0": 0.75, "hot_water:0": 1.2}
    daily = _truth(hh, "gas", truth, date(2021, 12, 1), noise=3.0, ar=0.8, scen=scen)
    want = sum(ModelForecaster(hh, "gas", Calibration(factors=dict(truth)), scen, END).range(TODAY, date(2027, 11, 30))[0].values())
    errors, widths = {}, {}
    for bills in (1, 2, 4):
        days = [date(2025 - i, 12, 1) for i in range(bills)][::-1] + [TODAY]
        st = MeterStatistics([_meter_at("g", MeterKind.GAS, daily, days)], [], "g", TODAY, household=hh, scenarios=scen)
        expected, low, high = st.forecaster.range(TODAY, date(2027, 11, 30))
        total = sum(expected.values())
        errors[bills] = abs(total / want - 1)
        widths[bills] = (high - low) / total
        assert low <= want <= high
    assert errors[4] < 0.03
    assert widths[4] < widths[1]
