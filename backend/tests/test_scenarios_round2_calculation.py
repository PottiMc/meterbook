"""Scenarios of the second round: advances before the first reading, gas estimate, comparison with the whole
previous period, translatable label of the period without contract."""

from datetime import date, datetime

import pytest

from meterbook.domain.advances import advances_covered
from meterbook.domain.model import Contract, Meter, MeterKind, Reading
from meterbook.domain.periods import Period
from meterbook.domain.service import MeterStatistics, model_role
from meterbook.domain.setup import GAS_KWH_PER_M3, Setup, annual_estimate, energy_per_unit

EL = MeterKind.ELECTRICITY
GAS = MeterKind.GAS


def _linear_meter(key: str, kind: MeterKind, start: datetime, end: datetime, per_day: float, **kw) -> Meter:
    days = (end - start).total_seconds() / 86400
    return Meter(key, kind, key, "kWh", readings=[Reading(start, 0), Reading(end, per_day * days)], **kw)


def _contract(**kw) -> list[Contract]:
    return [Contract(EL, "A", key="a", start=date(2026, 1, 1), unit_price_ct=32, base_price=150, advance_amount=100,
                     **kw)]


# --- the contract before the first reading is estimated ----------------------------------


def test_new_meter_estimates_the_contract_time_before_its_first_reading():
    # meter created on 01.12. with its first reading, contract (100 €/month) since 01.01.: the contract
    # ran (and was paid) all year, so January–November are estimated instead of costing nothing
    m = Meter("1", EL, "Strom", "kWh", readings=[Reading(datetime(2026, 12, 1, 10, 0), 1000)])
    st = MeterStatistics([m], _contract(), "1", today=date(2026, 12, 1), setup=Setup(persons=2, living_area=120))
    year = st.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year.covered_from == date(2026, 1, 1)
    assert (year.estimated_from, year.estimated_to) == (date(2026, 1, 1), date(2026, 11, 30))
    assert year.advances_total == pytest.approx(1200)
    # without the supplier's yearly figure the advance tells what the supplier expects
    assert st.annual_source == "advance" and year.estimate_basis == "advance"
    assert st.annual == pytest.approx((1200 - 150) / 0.32)
    assert year.balance == pytest.approx(0, abs=3)  # the first day is measured only from 10:00
    assert year.recommended_advance == pytest.approx(100, abs=0.5)
    contract = st.buckets(Period.CONTRACT)[0]
    assert contract.covered_from == date(2026, 1, 1) and contract.advances_total == pytest.approx(1200)


def test_supplier_figure_is_the_basis_of_the_estimate():
    m = Meter("1", EL, "Strom", "kWh", readings=[Reading(datetime(2026, 12, 1, 10, 0), 1000)], expected_annual=5000)
    st = MeterStatistics([m], _contract(), "1", today=date(2026, 12, 1))
    year = st.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year.estimate_basis == "supplier"
    assert year.projected_consumption == pytest.approx(5000 * 365 / 365, rel=0.01)
    # 5,000 kWh cost 1,750 € with the base price: the advances of 1,200 € leave a back payment
    assert year.balance == pytest.approx(1200 - (5000 * 0.32 + 150), abs=2)


def test_no_estimate_before_the_contract_start():
    m = Meter("1", EL, "Strom", "kWh", readings=[Reading(datetime(2026, 12, 1, 10, 0), 1000)])
    contract = [Contract(EL, "A", key="a", start=date(2026, 6, 1), unit_price_ct=32, base_price=150, advance_amount=100)]
    st = MeterStatistics([m], contract, "1", today=date(2026, 12, 1))
    year = st.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year.estimated_from == date(2026, 6, 1) and year.covered_from == date(2026, 6, 1)
    assert year.advances_total == pytest.approx(700)


def test_advances_of_months_and_days_add_up_to_the_year():
    m = Meter("1", EL, "Strom", "kWh", readings=[Reading(datetime(2026, 12, 15, 8, 0), 1000)])
    st = MeterStatistics([m], _contract(), "1", today=date(2026, 12, 16), setup=Setup(persons=2))
    year = st.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year.advances_total == pytest.approx(1200)
    months = [st.bucket(date(2026, k, 1), date(2026 + k // 12, k % 12 + 1, 1) - (date(2026, 1, 2) - date(2026, 1, 1)),
                        f"{k}/2026", period=Period.MONTH) for k in range(1, 13)]
    assert sum(b.advances_total for b in months) == pytest.approx(year.advances_total)
    days = st.buckets(Period.DAY, date(2026, 12, 1), date(2026, 12, 31))
    assert sum(b.advances_total for b in days) == pytest.approx(100)


def test_advances_covered_without_gap_is_the_plain_schedule():
    c = _contract(advance_skip_months=(12,))
    rows = advances_covered(c, date(2026, 1, 1), date(2026, 12, 31), date(2025, 6, 1))
    assert [d for d, _, _ in rows] == [date(2026, m, 1) for m in range(1, 12)]
    assert sum(a for _, _, a in rows) == 1100


def test_year_covered_by_readings_keeps_its_advances_and_balance():
    m = _linear_meter("1", EL, datetime(2025, 6, 1), datetime(2026, 12, 1), 10)
    st = MeterStatistics([m], _contract(), "1", today=date(2026, 12, 1))
    year = st.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year.covered_from == date(2026, 1, 1)
    assert year.advances_total == 1200 and year.advances_paid == 1200
    assert year.balance == pytest.approx(1200 - year.projected_costs)


# --- gas: first estimate (A5/A6) ---------------------------------------------------------


def _gas(factor: float = 1.0, unit: str = "m³") -> Meter:
    return Meter("1", GAS, "Gas", unit, energy_factor=factor)


def test_gas_with_heat_pump_heating_is_only_cooking():
    setup = Setup(heating="heat_pump", heat_pump_metering="main", hot_water="heat_pump", persons=2, living_area=130)
    assert annual_estimate(_gas(), setup) == pytest.approx(500 / GAS_KWH_PER_M3)  # was 1,402 "m³"


def test_gas_with_heat_pump_and_gas_hot_water():
    setup = Setup(heating="heat_pump", hot_water="gas", persons=3, living_area=130)
    assert annual_estimate(_gas(), setup) == pytest.approx(3 * 800 / GAS_KWH_PER_M3)


def test_gas_heating_uses_typical_calorific_value_for_factor_one():
    setup = Setup(heating="gas", persons=2, living_area=100)
    assert annual_estimate(_gas(), setup) == pytest.approx((100 * 110 + 2 * 800) / GAS_KWH_PER_M3)
    assert annual_estimate(_gas(10.8), setup) == pytest.approx((100 * 110 + 2 * 800) / 10.8)
    assert annual_estimate(_gas(1.0, "kWh"), setup) == pytest.approx(100 * 110 + 2 * 800)


def test_gas_cooking_from_the_detailed_setup():
    data = {"version": 2, "heating": [{"type": "hp_air"}], "hot_water": [{"type": "heating"}],
            "household": {"cooking": "gas"}}
    setup = Setup.from_dict(data, 2, 120)
    assert setup.heating == "heat_pump" and setup.cooking_gas
    data["hot_water"] = [{"type": "gas"}]
    assert annual_estimate(_gas(), Setup.from_dict(data, 2, 120)) == pytest.approx((1600 + 500) / GAS_KWH_PER_M3)


def test_energy_per_unit_and_household_model_divisor():
    assert energy_per_unit(_gas()) == GAS_KWH_PER_M3
    assert energy_per_unit(_gas(10.8)) == 10.8
    assert energy_per_unit(_gas(1.0, "kWh")) == 1.0
    assert energy_per_unit(Meter("2", EL, "Strom", "kWh")) == 1.0
    assert model_role(_gas(), None) == ("gas", GAS_KWH_PER_M3)  # was 1: kWh shown as m³ (17,055 m³)


# --- running week/month: the whole previous period -----------------------------------------


def test_running_week_has_the_whole_previous_week_next_to_the_measured_part():
    # 10 kWh/day; last reading Tuesday 01.12.2026 12:00
    m = _linear_meter("1", EL, datetime(2026, 10, 1), datetime(2026, 12, 1, 12, 0), 10)
    st = MeterStatistics([m], _contract(), "1", today=date(2026, 12, 1))
    week = st.bucket(date(2026, 11, 30), date(2026, 12, 6), "KW", period=Period.WEEK)
    assert week.previous_consumption == pytest.approx(15)  # Monday + half of Tuesday of the week before
    assert week.previous_consumption_full == pytest.approx(70)  # the whole week before
    prev = st.bucket(date(2026, 11, 23), date(2026, 11, 29), "KW", period=Period.WEEK)
    assert week.previous_costs_full == pytest.approx(prev.costs.total)
    # a previous period not fully measured has no whole value
    month = st.bucket(date(2026, 12, 1), date(2026, 12, 31), "12", period=Period.MONTH)
    assert month.previous_consumption is None and month.previous_consumption_full is None
    day = st.bucket(date(2026, 12, 1), date(2026, 12, 1), "d", period=Period.DAY)
    assert day.previous_consumption == pytest.approx(5) and day.previous_consumption_full == pytest.approx(10)


def test_previous_full_is_none_while_the_previous_period_is_not_fully_measured():
    m = _linear_meter("1", EL, datetime(2026, 11, 25), datetime(2026, 12, 1, 12, 0), 10)
    st = MeterStatistics([m], _contract(), "1", today=date(2026, 12, 1))
    week = st.bucket(date(2026, 11, 30), date(2026, 12, 6), "KW", period=Period.WEEK)
    assert week.previous_consumption_full is None


# --- period without contract: message code ------------------------------------------------


def test_period_without_contract_has_a_message_code():
    m = _linear_meter("1", EL, datetime(2025, 10, 1), datetime(2026, 12, 1), 10)
    st = MeterStatistics([m], _contract(), "1", today=date(2026, 12, 1))
    first = st.buckets(Period.CONTRACT)[0]
    assert first.label.code == "period.no_contract"
    assert first.label.params == {"start": "2025-10-01", "end": "2025-12-31"}
    assert str(first.label) == "No contract (2025-10-01 – 2025-12-31)" and first.name == "No contract"
    assert first.advances_total == 0


def test_oil_divisor_follows_the_volume_unit():
    # heating oil holds about 10 kWh per litre, however the litre is spelt or whatever volume is used
    for unit, litres in (("l", 1), ("L", 1), ("Liter", 1), ("litre", 1), ("m³", 1000)):
        assert model_role(Meter("o", MeterKind.OIL, "Öl", unit), None) == ("oil", pytest.approx(10.0 * litres))
    assert model_role(Meter("o", MeterKind.OIL, "Öl", "kWh"), None) == ("oil", 1.0)
