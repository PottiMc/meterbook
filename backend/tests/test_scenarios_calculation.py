"""Scenarios for the calculation core: periods, comparisons, costs, advances, garden and virtual meters."""

from datetime import date, datetime

import pytest

from meterbook.domain.advances import advances_in_range, payments_per_year
from meterbook.domain.formula import FormulaError
from meterbook.domain.model import Contract, Meter, MeterKind, Reading, Tariff
from meterbook.domain.periods import Period, buckets
from meterbook.domain.service import MeterStatistics, shift_back

EL = MeterKind.ELECTRICITY
W = MeterKind.WATER_COLD


def _linear_meter(key: str, kind: MeterKind, start: datetime, end: datetime, per_day: float, **kw) -> Meter:
    days = (end - start).total_seconds() / 86400
    return Meter(key, kind, key, "kWh", readings=[Reading(start, 0), Reading(end, per_day * days)], **kw)


# --- periods -------------------------------------------------------------------


def test_yearly_contract_renews_by_calendar_year_across_leap_year():
    c = Contract(EL, "A", start=date(2024, 1, 1), end=date(2024, 12, 31))
    ranges = [(s, e) for s, e, _ in buckets(Period.CONTRACT, date(2024, 1, 1), date(2027, 6, 30), [c])]
    assert ranges == [
        (date(2024, 1, 1), date(2024, 12, 31)),
        (date(2025, 1, 1), date(2025, 12, 31)),  # was 01.01.2025 – 01.01.2026
        (date(2026, 1, 1), date(2026, 12, 31)),
        (date(2027, 1, 1), date(2027, 12, 31)),
    ]


def test_monthly_contract_from_31st_renews_by_calendar_month():
    c = Contract(EL, "A", start=date(2025, 1, 31), end=date(2025, 2, 27))
    ranges = [(s, e) for s, e, _ in buckets(Period.CONTRACT, date(2025, 1, 1), date(2025, 4, 30), [c])]
    assert ranges[1:] == [(date(2025, 2, 28), date(2025, 3, 30)), (date(2025, 3, 31), date(2025, 4, 29)),
                          (date(2025, 4, 30), date(2025, 5, 30))]


def test_contract_with_odd_term_still_renews_by_days():
    c = Contract(EL, "A", start=date(2025, 11, 24), end=date(2026, 11, 24))  # end = next start day
    ranges = [(s, e) for s, e, _ in buckets(Period.CONTRACT, date(2025, 1, 1), date(2027, 12, 31), [c])]
    assert ranges[1] == (date(2026, 11, 25), date(2027, 11, 25))


def test_iso_week_label_over_new_year():
    labels = [(s, label.params["week"], label.params["year"])
              for s, _, label in buckets(Period.WEEK, date(2020, 12, 25), date(2021, 1, 5))]
    assert labels == [(date(2020, 12, 21), 52, 2020), (date(2020, 12, 28), 53, 2020), (date(2021, 1, 4), 1, 2021)]


# --- comparison with the previous period -------------------------------------------


def test_february_is_compared_with_the_whole_leap_february():
    assert shift_back(Period.MONTH, date(2025, 2, 1), date(2025, 2, 28)) == (date(2024, 2, 1), date(2024, 2, 29))
    assert shift_back(Period.MONTH, date(2024, 2, 1), date(2024, 2, 29)) == (date(2023, 2, 1), date(2023, 2, 28))
    assert shift_back(Period.MONTH, date(2025, 3, 1), date(2025, 3, 15)) == (date(2024, 3, 1), date(2024, 3, 15))
    m = _linear_meter("1", EL, datetime(2023, 1, 1), datetime(2025, 6, 1), 10)
    st = MeterStatistics([m], [], "1", today=date(2025, 6, 1))
    feb = st.bucket(date(2025, 2, 1), date(2025, 2, 28), "02/2025", period=Period.MONTH)
    assert feb.consumption == pytest.approx(280)
    assert feb.previous_consumption == pytest.approx(290)


def test_partial_last_day_is_compared_with_the_same_share_of_the_day():
    # 24 kWh per day; the last reading is at noon
    m = Meter("1", EL, "S", "kWh", readings=[Reading(datetime(2024, 1, 1), 0), Reading(datetime(2025, 1, 1), 366 * 24),
                                            Reading(datetime(2025, 1, 2, 12), 366 * 24 + 36)])
    st = MeterStatistics([m], [], "1", today=date(2025, 1, 2))
    day = st.bucket(date(2025, 1, 2), date(2025, 1, 2), "d", period=Period.DAY)
    assert day.consumption == pytest.approx(12)
    assert day.previous_consumption == pytest.approx(12)  # was 24 (whole previous day): -50 %
    month = st.bucket(date(2025, 1, 1), date(2025, 1, 31), "m", period=Period.MONTH)
    assert month.consumption == pytest.approx(36)
    assert month.previous_consumption == pytest.approx(36)
    assert month.change_pct == pytest.approx(0)


def test_rest_of_the_last_day_is_forecast():
    m = Meter("1", EL, "S", "kWh", readings=[Reading(datetime(2024, 1, 1), 0), Reading(datetime(2025, 1, 1), 366 * 24),
                                            Reading(datetime(2025, 1, 2, 12), 366 * 24 + 36)])
    c = [Contract(EL, "A", key="a", start=date(2024, 1, 1), unit_price_ct=30, base_price=365)]
    st = MeterStatistics([m], c, "1", today=date(2025, 1, 2))
    day = st.bucket(date(2025, 1, 2), date(2025, 1, 2), "d", period=Period.DAY)
    rest = st.forecaster.day(date(2025, 1, 2)).expected / 2  # ≈ 12 (profile: 24 per day)
    assert rest == pytest.approx(12, rel=0.05)
    assert day.consumption == pytest.approx(12)
    assert day.forecast_consumption == pytest.approx(rest)  # was 0: the afternoon was missing
    assert day.forecast_costs.energy == pytest.approx(rest * 0.30)
    assert day.forecast_costs.base == pytest.approx(0)  # the day's base price is in the measured costs
    assert day.projected_costs == pytest.approx((12 + rest) * 0.30 + 1)
    # months add up to the year also with the rest of the last day
    year = st.bucket(date(2025, 1, 1), date(2025, 12, 31), "y", period=Period.YEAR)
    months = [st.bucket(s, e, "m", period=Period.MONTH) for s, e, _ in buckets(Period.MONTH, date(2025, 1, 1), date(2025, 12, 31))]
    assert sum(b.forecast_consumption for b in months) == pytest.approx(year.forecast_consumption)
    assert sum(b.forecast_costs.total for b in months) == pytest.approx(year.forecast_costs.total)


def test_last_reading_at_midnight_needs_no_rest_forecast():
    m = _linear_meter("1", EL, datetime(2024, 1, 1), datetime(2025, 1, 2), 24)
    st = MeterStatistics([m], [], "1", today=date(2025, 1, 2))
    assert st.last == date(2025, 1, 1)
    b = st.bucket(date(2025, 1, 1), date(2025, 1, 1), "d", period=Period.DAY)
    assert b.forecast_consumption == 0
    assert b.previous_consumption == pytest.approx(24)


# --- advances --------------------------------------------------------------------


def test_payments_per_year():
    assert payments_per_year(Contract(EL, "A", start=date(2024, 1, 1))) == 12
    assert payments_per_year(Contract(EL, "A", start=date(2024, 1, 1), advance_period_months=2)) == 6
    assert payments_per_year(Contract(EL, "A", start=date(2024, 1, 1), advance_skip_months=(12,))) == 11
    assert payments_per_year(Contract(EL, "A", start=date(2024, 1, 1), advance_period_months=5)) == pytest.approx(2.4)


def test_recommended_advance_covers_costs_with_eleven_instalments():
    m = _linear_meter("1", EL, datetime(2024, 1, 1), datetime(2025, 1, 1), 10)
    c = [Contract(EL, "A", key="a", start=date(2024, 1, 1), unit_price_ct=30, advance_amount=100,
                  advance_skip_months=(12,))]
    b = MeterStatistics([m], c, "1", today=date(2025, 1, 1)).bucket(date(2024, 1, 1), date(2024, 12, 31), "2024",
                                                                     period=Period.YEAR)
    assert b.advances_total == 1100
    assert b.projected_costs == pytest.approx(366 * 10 * 0.30)
    assert b.recommended_advance * 11 == pytest.approx(b.projected_costs)  # was costs / 12


def test_recommended_advance_every_two_months_unchanged():
    m = _linear_meter("1", EL, datetime(2024, 1, 1), datetime(2025, 1, 1), 10)
    c = [Contract(EL, "A", key="a", start=date(2024, 1, 1), unit_price_ct=30, advance_amount=200,
                  advance_period_months=2)]
    b = MeterStatistics([m], c, "1", today=date(2025, 1, 1)).bucket(date(2024, 1, 1), date(2024, 12, 31), "2024")
    assert b.recommended_advance * 6 == pytest.approx(b.projected_costs)


def test_recommended_advance_is_never_negative():
    m = _linear_meter("1", EL, datetime(2024, 1, 1), datetime(2024, 2, 1), 1)
    c = [Contract(EL, "A", key="a", start=date(2024, 1, 1), unit_price_ct=30, advance_amount=10, bonus_once=200)]
    b = MeterStatistics([m], c, "1", today=date(2024, 2, 1)).bucket(date(2024, 1, 1), date(2024, 1, 31), "A",
                                                                    period=Period.CONTRACT)
    assert b.projected_costs < 0
    assert b.recommended_advance == 0


def test_retired_meter_has_no_advances_after_its_last_reading():
    gas = _linear_meter("1", MeterKind.GAS, datetime(2025, 1, 1), datetime(2026, 4, 27), 10, retired=True)
    c = [Contract(MeterKind.GAS, "G", key="g", start=date(2025, 1, 1), end=date(2025, 12, 31), unit_price_ct=10,
                  advance_amount=50)]
    st = MeterStatistics([gas], c, "1", today=date(2026, 12, 1))
    year = st.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year.forecast_consumption == 0
    # Jan–Mar and 1.–26.4. (last reading at midnight of 27.4.), not twelve months for a meter that is gone
    assert year.advances_total == pytest.approx(3 * 50 + 50 * 26 / 30)
    months = st.buckets(Period.MONTH, date(2026, 1, 1), date(2026, 12, 31))
    assert sum(b.advances_total for b in months) == year.advances_total
    # an active meter keeps the schedule of the newest contract
    active = _linear_meter("1", MeterKind.GAS, datetime(2025, 1, 1), datetime(2026, 4, 27), 10)
    b = MeterStatistics([active], c, "1", today=date(2026, 12, 1)).bucket(date(2026, 1, 1), date(2026, 12, 31), "2026")
    assert b.advances_total == 12 * 50


def test_advance_due_on_31st_in_february_and_skipped_month():
    c = Contract(EL, "A", start=date(2024, 1, 31), advance_amount=10, advance_day=31, advance_skip_months=(4,))
    days = [d for d, _ in advances_in_range([c], date(2024, 1, 1), date(2024, 6, 30))]
    assert days == [date(2024, 1, 31), date(2024, 2, 29), date(2024, 3, 31), date(2024, 5, 31), date(2024, 6, 30)]


# --- garden water ----------------------------------------------------------------


def _water(main_per_day: float, garden_per_day: float, garden_kw: dict | None = None):
    main = _linear_meter("1", W, datetime(2023, 1, 1), datetime(2024, 1, 1), main_per_day)
    garden = _linear_meter("2", W, datetime(2023, 1, 1), datetime(2024, 1, 1), garden_per_day,
                           **({"parent_key": "1", "tariff": Tariff.PARENT, "waste_water_exempt": True} | (garden_kw or {})))
    return main, garden


WATER = [Contract(W, "W", key="w", start=date(2023, 1, 1), unit_price_ct=200, waste_water_price_ct=300)]


def test_garden_forecast_is_deducted_from_forecast_waste_water():
    main, garden = _water(1, 100 / 365)
    st = MeterStatistics([main, garden], WATER, "1", today=date(2024, 1, 1))
    b = st.bucket(date(2024, 1, 1), date(2024, 12, 31), "2024")
    assert b.forecast_consumption == pytest.approx(366)
    assert b.forecast_costs.waste_water == pytest.approx((366 - 366 * 100 / 365) * 3)  # was 366 × 3


def test_garden_deduction_larger_than_main_is_capped():
    main, garden = _water(1, 2)
    b = MeterStatistics([main, garden], WATER, "1", today=date(2024, 1, 1)).bucket(date(2023, 1, 1), date(2023, 12, 31), "x")
    assert b.costs.waste_water == 0
    assert b.costs.energy == pytest.approx(365 * 2)


def test_replaced_garden_meter_is_deducted_once():
    main, _ = _water(1, 0)
    old = Meter("2", W, "Garten alt", "m³", readings=[Reading(datetime(2023, 1, 1), 0), Reading(datetime(2023, 7, 1), 50)],
                parent_key="1", tariff=Tariff.PARENT, waste_water_exempt=True, successor_key="3", retired=True)
    new = Meter("3", W, "Garten neu", "m³", readings=[Reading(datetime(2023, 7, 1), 0), Reading(datetime(2024, 1, 1), 50)],
                parent_key="1", tariff=Tariff.PARENT, waste_water_exempt=True)
    b = MeterStatistics([main, old, new], WATER, "1", today=date(2024, 1, 1)).bucket(date(2023, 1, 1), date(2023, 12, 31), "x")
    assert b.costs.waste_water == pytest.approx((365 - 100) * 3)  # was (365 - 200) × 3


def test_garden_meter_still_linked_to_replaced_main_meter():
    old_main = Meter("0", W, "Wasser alt", "m³", readings=[Reading(datetime(2022, 1, 1), 0), Reading(datetime(2023, 1, 1), 365)],
                     successor_key="1", retired=True)
    main, garden = _water(1, 100 / 365, {"parent_key": "0"})
    b = MeterStatistics([old_main, main, garden], WATER, "1", today=date(2024, 1, 1)).bucket(
        date(2023, 1, 1), date(2023, 12, 31), "x")
    assert b.costs.waste_water == pytest.approx((365 - 100) * 3)


# --- virtual meters ----------------------------------------------------------------


def test_formula_with_deleted_meter_is_an_error_not_a_silent_zero():
    m1 = _linear_meter("1", EL, datetime(2024, 1, 1), datetime(2024, 1, 11), 10)
    for formula in ("[1] - [77]", "[1] / [77]"):
        v = Meter("9", EL, "V", "kWh", formula=formula)
        with pytest.raises(FormulaError):
            MeterStatistics([m1, v], [], "9", today=date(2024, 1, 11))


def test_self_reference_is_an_error():
    m1 = _linear_meter("1", EL, datetime(2024, 1, 1), datetime(2024, 1, 11), 10)
    with pytest.raises(FormulaError):
        MeterStatistics([m1, Meter("9", EL, "V", "kWh", formula="[9] + [1]")], [], "9", today=date(2024, 1, 11))


def test_ratio_with_zero_divisor_gives_no_crash():
    a = _linear_meter("1", EL, datetime(2024, 1, 1), datetime(2024, 1, 11), 10)
    b = Meter("2", EL, "B", "kWh", readings=[Reading(datetime(2024, 1, 1), 5), Reading(datetime(2024, 1, 11), 5)])
    v = Meter("9", MeterKind.OTHER, "V", "", formula="[1] / [2]")
    bucket = MeterStatistics([a, b, v], [], "9", today=date(2024, 1, 11)).bucket(date(2024, 1, 1), date(2024, 1, 10), "x")
    assert bucket.consumption == 0


# --- heatmap --------------------------------------------------------------------------


def test_month_after_last_reading_with_zero_forecast_is_forecast():
    feed_in = Meter("1", MeterKind.ELECTRICITY_FEED_IN, "PV", "kWh",
                    readings=[Reading(datetime(2024, 1, 1), 0), Reading(datetime(2024, 3, 1), 0)])
    rows = dict(MeterStatistics([feed_in], [], "1", today=date(2024, 3, 1)).heatmap(include_next_year=False))
    assert rows[2024][0] == (0.0, "actual")
    assert rows[2024][5] == (0.0, "forecast")  # was "partial"


# --- consistency ------------------------------------------------------------------------


def test_days_weeks_months_years_and_cost_parts_add_up():
    readings = [
        Reading(datetime(2023, 12, 30, 13, 0), 0),
        Reading(datetime(2024, 2, 29, 23, 59), 500),
        Reading(datetime(2024, 3, 31, 2, 30), 700),  # DST night
        Reading(datetime(2024, 3, 31, 2, 30), 690),  # same time, small correction
        Reading(datetime(2024, 6, 1, 0, 0), 900),
        Reading(datetime(2024, 6, 1, 0, 0), 5),  # swap: old end and new start at the same time
        Reading(datetime(2024, 12, 31, 23, 0), 1500),
    ]
    m = Meter("1", EL, "S", "kWh", readings=readings)
    con = [
        Contract(EL, "A", key="a", start=date(2023, 1, 1), end=date(2024, 6, 30), unit_price_ct=30, base_price=120,
                 bonus_first_year=100, advance_amount=50, bonus_percent=5),
        Contract(EL, "B", key="b", start=date(2024, 7, 1), unit_price_ct=40, unit_price_gross=False, base_price=150,
                 advance_amount=60, advance_skip_months=(12,), meter_costs_yearly=20),
    ]
    st = MeterStatistics([m], con, "1", today=date(2025, 1, 1))
    totals = {}
    for p in (Period.DAY, Period.MONTH, Period.YEAR):
        bs = st.buckets(p, date(2024, 1, 1), date(2024, 12, 31))
        totals[p] = (sum(b.consumption for b in bs), sum(b.projected_costs for b in bs), sum(b.advances_total for b in bs))
        for b in bs:
            c = b.costs
            assert c.energy + c.waste_water + c.base + c.meter + c.bonus == pytest.approx(c.total)
            assert b.forecast_low <= b.forecast_consumption + 1e-9 <= b.forecast_high + 2e-9
    assert totals[Period.DAY] == pytest.approx(totals[Period.MONTH])
    assert totals[Period.MONTH] == pytest.approx(totals[Period.YEAR])
    # 500 + 200 + (correction: nothing) + 200 + (swap: nothing) + 1495, minus the 35 hours of 2023
    span_h = (datetime(2024, 2, 29, 23, 59) - datetime(2023, 12, 30, 13)).total_seconds() / 3600
    year = st.buckets(Period.YEAR, date(2024, 1, 1), date(2024, 12, 31))[0]
    assert year.consumption == pytest.approx(2395 - 500 * 35 / span_h)
    assert year.forecast_consumption > 0  # the last hour of 31.12. after the reading at 23:00


def test_contract_entered_in_advance_is_listed_with_forecast():
    m = _linear_meter("1", EL, datetime(2026, 1, 1), datetime(2026, 12, 1), 10)
    c = [Contract(EL, "Alt", key="a", start=date(2026, 1, 1), end=date(2026, 12, 31), unit_price_ct=30),
         Contract(EL, "Neu", key="n", start=date(2027, 1, 1), end=date(2027, 12, 31), unit_price_ct=25)]
    bs = MeterStatistics([m], c, "1", today=date(2026, 12, 1)).buckets(Period.CONTRACT)
    assert [b.name for b in bs] == ["Alt", "Neu"]  # "Neu" was missing until next year
    assert bs[1].data_start is None and bs[1].forecast_consumption == pytest.approx(3650)
