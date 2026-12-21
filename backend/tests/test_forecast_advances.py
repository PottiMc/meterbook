from datetime import date, datetime, timedelta

import pytest

from meterbook.domain.advances import advances_in_range, due_dates
from meterbook.domain.consumption import DailySeries
from meterbook.domain.forecast import Forecaster
from meterbook.domain.model import Contract, Meter, MeterKind, PriceCap, Reading, Tariff
from meterbook.domain.periods import Period, buckets
from meterbook.domain.service import MeterStatistics

EL = MeterKind.ELECTRICITY


def series(start: date, days: int, per_day) -> DailySeries:
    values = {start + timedelta(days=i): per_day(start + timedelta(days=i)) for i in range(days)}
    last = start + timedelta(days=days - 1)
    return DailySeries(values=values, first=datetime.combine(start, datetime.min.time()),
                       last=datetime.combine(last, datetime.max.time()))


# --- forecast ----------------------------------------------------------------


def test_forecast_uses_previous_year_profile_scaled_by_trend():
    # winter 20/day, summer 5/day; this year everything is 50 % higher
    def usage(d: date) -> float:
        base = 20 if d.month in (1, 2, 11, 12) else 5
        return base * (1.5 if d.year == 2024 else 1.0)

    s = series(date(2023, 1, 1), 365 + 320, usage)  # until mid-November 2024
    f = Forecaster(s, profile_years=1)
    assert f._factors[1] == pytest.approx(1.5)
    assert f.day(date(2024, 12, 15)).expected == pytest.approx(30)


def test_forecast_fallback_without_a_year_of_history():
    s = series(date(2024, 1, 1), 30, lambda d: 10.0)
    f = Forecaster(s)
    day = f.day(date(2024, 3, 1))
    assert day.expected == pytest.approx(10) and day.low == pytest.approx(8) and day.high == pytest.approx(12)
    expected, low, high = f.range(date(2024, 1, 1), date(2024, 2, 9))
    assert len(expected) == 10  # only days after the last reading
    assert sum(expected.values()) == pytest.approx(100) and low == pytest.approx(80) and high == pytest.approx(120)


def test_forecast_range_stays_ordered_for_negative_consumption():
    # a net meter that runs backwards (more feed-in than draw): low below expected below high
    s = series(date(2024, 1, 1), 30, lambda d: -10.0)
    day = Forecaster(s).day(date(2024, 3, 1))
    assert day.low == pytest.approx(-12) and day.expected == pytest.approx(-10) and day.high == pytest.approx(-8)


# --- advances ----------------------------------------------------------------


def test_first_due_on_start_then_on_advance_day():
    c = Contract(EL, "A", start=date(2025, 11, 24), end=date(2026, 11, 24), advance_amount=112, advance_day=1)
    dates = due_dates(c, date(2026, 2, 28))
    assert dates == [date(2025, 11, 24), date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)]


def test_quarterly_and_day_clamped_to_month_end():
    c = Contract(EL, "A", start=date(2024, 1, 31), advance_amount=50, advance_day=31, advance_period_months=3)
    assert due_dates(c, date(2024, 12, 31)) == [date(2024, 1, 31), date(2024, 4, 30), date(2024, 7, 31), date(2024, 10, 31)]


def test_contract_without_term_pays_on_its_advance_day():
    # entered without start or first due date ("ohne Laufzeit"): monthly on the 15th, as ever
    c = Contract(MeterKind.HEAT_PUMP, "WP", advance_amount=170, advance_day=15)
    dates = due_dates(c, date(2026, 12, 31))
    assert dates[-3:] == [date(2026, 10, 15), date(2026, 11, 15), date(2026, 12, 15)]
    assert all(d.day == 15 for d in dates)


def test_contract_without_term_is_estimated_before_the_first_reading():
    # first reading on 10.12., a heat pump contract without a term (170 €/month on the 15th): it ran before
    meter = Meter("1", MeterKind.HEAT_PUMP, "Wärmepumpe", "kWh",
                  readings=[Reading(datetime(2026, 12, 10, 13, 38), 2592)])
    c = Contract(MeterKind.HEAT_PUMP, "WP", unit_price_ct=19.49, base_price=9.5, base_price_period_months=1,
                 advance_amount=170, advance_day=15)
    stats = MeterStatistics([meter], [c], "1", today=date(2026, 12, 11))
    year = stats.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year is not None and year.advance_amount == 170
    assert year.estimated_from == date(2026, 1, 1) and year.estimated_to == date(2026, 12, 9)
    # the payment of 15.12.2025 pays for 1.–14.1. (14 of 31 days), the one of 15.12.2026 for 15.–31.12.
    assert year.advances_total == pytest.approx(170 * 14 / 31 + 11 * 170 + 170 * 17 / 31)
    # the advance is all that is known: the estimate takes the consumption it pays for
    # the two measured days differ a little from the estimate
    assert year.balance == pytest.approx(0, abs=10)
    assert year.recommended_advance == pytest.approx(170, abs=1)
    december = stats.bucket(date(2026, 12, 1), date(2026, 12, 31), "12/2026", period=Period.MONTH)
    assert december.advances_total == pytest.approx(170 * 14 / 30 + 170 * 17 / 31)
    assert december.recommended_advance is None  # a month says nothing about a whole year's advance
    # the contract view counts the payments due in it, as the bill does
    contract = stats.bucket(date(2026, 1, 1), date(2026, 12, 31), "WP", period=Period.CONTRACT)
    assert contract.advances_total == pytest.approx(12 * 170)



def _heat_pump_from_december():
    meter = Meter("1", MeterKind.HEAT_PUMP, "Wärmepumpe", "kWh",
                  readings=[Reading(datetime(2026, 12, 10, 13, 38), 2592)])
    c = Contract(MeterKind.HEAT_PUMP, "WP", unit_price_ct=19.49, base_price=9.5, base_price_period_months=1,
                 advance_amount=170, advance_day=15)
    return MeterStatistics([meter], [c], "1", today=date(2026, 12, 11)), c


def test_contract_without_term_is_billed_in_calendar_years():
    _, c = _heat_pump_from_december()
    periods = buckets(Period.CONTRACT, date(2025, 3, 1), date(2026, 12, 31), [c])
    assert [(s, e) for s, e, _ in periods] == [(date(2025, 1, 1), date(2025, 12, 31)),
                                             (date(2026, 1, 1), date(2026, 12, 31))]


def test_estimate_stays_in_the_billing_period_of_the_first_reading():
    stats, _ = _heat_pump_from_december()
    # no made-up previous year: December 2025 is not estimated, so there is nothing to compare with
    year = stats.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year.previous_consumption is None and year.previous_consumption_full is None
    assert stats.bucket(date(2025, 1, 1), date(2025, 12, 31), "2025", period=Period.YEAR) is None
    assert stats.bucket(date(2025, 12, 1), date(2025, 12, 31), "12/2025", period=Period.MONTH) is None


def test_heat_pump_estimate_has_winter_and_summer_without_weather_data():
    stats, _ = _heat_pump_from_december()
    january = stats.bucket(date(2026, 1, 1), date(2026, 1, 31), "1/2026", period=Period.MONTH)
    july = stats.bucket(date(2026, 7, 1), date(2026, 7, 31), "7/2026", period=Period.MONTH)
    assert january.estimated_consumption > 3 * july.estimated_consumption

def test_bucket_says_whether_a_price_cap_applies_to_its_days():
    meter = Meter("1", EL, "Strom", "kWh", readings=[Reading(datetime(2023, 1, 1), 0), Reading(datetime(2024, 12, 31), 7000)])
    cap = PriceCap(reduced_price_ct=40, contingent=2000, start=date(2023, 1, 1), end=date(2023, 12, 31))
    c = Contract(EL, "S", unit_price_ct=45, price_cap=cap)
    stats = MeterStatistics([meter], [c], "1", today=date(2025, 1, 10))
    # the explanation of the energy costs names the price cap only where it is counted in
    assert stats.bucket(date(2023, 6, 1), date(2023, 6, 30), "6/2023", period=Period.MONTH).price_cap
    assert not stats.bucket(date(2024, 6, 1), date(2024, 6, 30), "6/2024", period=Period.MONTH).price_cap
    plain = MeterStatistics([meter], [Contract(EL, "S", unit_price_ct=45)], "1", today=date(2025, 1, 10))
    assert not plain.bucket(date(2023, 6, 1), date(2023, 6, 30), "6/2023", period=Period.MONTH).price_cap


def test_successor_schedule_replaces_predecessor_and_newest_keeps_running():
    a = Contract(EL, "A", start=date(2024, 1, 1), end=date(2024, 6, 30), advance_amount=100)
    b = Contract(EL, "B", start=date(2024, 7, 1), end=date(2024, 12, 31), advance_amount=80)
    payments = advances_in_range([a, b], date(2024, 1, 1), date(2025, 3, 31))
    assert sum(x for _, x in payments) == 6 * 100 + 6 * 80 + 3 * 80


# --- contract buckets -------------------------------------------------------


def test_contract_buckets_hand_over_boundary_day_and_renew():
    a = Contract(EL, "A", start=date(2024, 11, 24), end=date(2025, 11, 24))
    b = Contract(EL, "B", start=date(2025, 11, 24), end=date(2026, 11, 24))
    result = buckets(Period.CONTRACT, date(2024, 11, 24), date(2027, 3, 1), [a, b])
    assert result[0][:2] == (date(2024, 11, 24), date(2025, 11, 23))
    assert result[1][:2] == (date(2025, 11, 24), date(2026, 11, 24))
    assert result[2][0] == date(2026, 11, 25) and "renewed" in result[2][2]


# --- service: balance, recommended advance, submeter -------------------------


def _meters():
    main = Meter("main", EL, "Strom", "kWh", readings=[
        Reading(datetime(2024, 1, 1), 0), Reading(datetime(2024, 7, 1), 1820)])  # 10 kWh/day
    hp = Meter("hp", MeterKind.HEAT_PUMP, "WP", "kWh", readings=[
        Reading(datetime(2024, 1, 1), 0), Reading(datetime(2024, 7, 1), 910)],  # 5 kWh/day
        parent_key="main", tariff=Tariff.PARENT)
    return [main, hp]


def _contracts():
    return [Contract(EL, "Tarif", key="c1", start=date(2024, 1, 1), end=date(2024, 12, 31),
                     unit_price_ct=30, base_price=366, advance_amount=120, advance_day=1)]


def test_year_bucket_with_forecast_advances_and_balance():
    stats = MeterStatistics(_meters(), _contracts(), "main", today=date(2024, 7, 2))
    b = stats.bucket(date(2024, 1, 1), date(2024, 12, 31), "2024", period=Period.YEAR)
    assert b.consumption == pytest.approx(1820)
    assert b.forecast_consumption == pytest.approx(184 * 10)  # fallback: last 14 days average
    assert b.projected_costs == pytest.approx(3660 * 0.30 + 366)
    assert b.advances_total == pytest.approx(12 * 120) and b.advances_paid == pytest.approx(7 * 120)
    assert b.balance == pytest.approx(1440 - 1464)
    assert b.recommended_advance == pytest.approx(1464 / 12)


def test_submeter_pays_unit_price_of_parent_only():
    stats = MeterStatistics(_meters(), _contracts(), "hp", today=date(2024, 7, 2))
    assert stats.energy_only
    b = stats.bucket(date(2024, 1, 1), date(2024, 6, 30), "H1")
    assert b.costs.energy == pytest.approx(910 * 0.30)
    assert b.costs.base == 0 and b.advances_total == 0 and b.balance is None


def test_retired_meter_gets_no_forecast():
    meters = _meters()
    meters[0].retired = True
    stats = MeterStatistics(meters, _contracts(), "main", today=date(2024, 7, 2))
    b = stats.bucket(date(2024, 1, 1), date(2024, 12, 31), "2024")
    assert b.forecast_consumption == 0


def test_heatmap_states():
    stats = MeterStatistics(_meters(), _contracts(), "main", today=date(2024, 7, 2))
    rows = dict(stats.heatmap(include_next_year=True))
    assert [s for _, s in rows[2024]][:6] == ["actual"] * 6
    assert rows[2024][6][1] == "forecast"  # last reading at midnight on 1 July closes June
    assert rows[2025][0][1] == "forecast"


def test_excluded_days_do_not_distort_the_profile_forecast():
    # 10/day, but a holiday with 0 consumption in the last 14 days
    def usage(d: date) -> float:
        return 0.0 if date(2024, 3, 5) <= d <= date(2024, 3, 11) else 10.0

    s = series(date(2024, 1, 1), 80, usage)  # until 2024-03-20
    holiday = {date(2024, 3, 5) + timedelta(days=i) for i in range(7)}
    assert Forecaster(s).day(date(2024, 4, 1)).expected < 8  # fallback average pulled down by the holiday
    assert Forecaster(s, excluded=holiday).day(date(2024, 4, 1)).expected == pytest.approx(10)
