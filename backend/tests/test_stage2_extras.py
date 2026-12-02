from datetime import date, datetime

import pytest

from meterbook.domain.advances import advances_in_range, due_dates
from meterbook.domain.consumption import daily_consumption
from meterbook.domain.costs import day_cost
from meterbook.domain.formula import FormulaError, parse
from meterbook.domain.model import Contract, Meter, MeterKind, PriceChange, Reading, Register, Tariff
from meterbook.domain.service import MeterStatistics
from meterbook.domain.statistics import chain

EL = MeterKind.ELECTRICITY
W = MeterKind.WATER_COLD


# --- contracts ---------------------------------------------------------------


def test_price_change_inside_contract():
    c = Contract(EL, "A", start=date(2024, 1, 1), unit_price_ct=30, base_price=120,
                 price_changes=(PriceChange(date(2024, 7, 1), unit_price_ct=35), PriceChange(date(2024, 10, 1), base_price=180)))
    assert day_cost(date(2024, 6, 30), 1, c).energy == pytest.approx(0.30)
    assert day_cost(date(2024, 7, 1), 1, c).energy == pytest.approx(0.35)
    assert day_cost(date(2024, 9, 30), 0, c).base == pytest.approx(120 / 366)
    assert day_cost(date(2024, 10, 1), 1, c).energy == pytest.approx(0.35)  # unit price stays
    assert day_cost(date(2024, 10, 1), 0, c).base == pytest.approx(180 / 366)


def test_price_change_for_waste_water_and_advance():
    c = Contract(W, "Wasser", start=date(2024, 1, 1), unit_price_ct=200, waste_water_price_ct=355,
                 advance_amount=100, advance_period_months=2,
                 price_changes=(PriceChange(date(2025, 1, 1), waste_water_price_ct=410, waste_water_base_price=120,
                                            advance_amount=130),))
    before = day_cost(date(2024, 12, 31), 1, c)
    after = day_cost(date(2025, 1, 1), 1, c)
    assert before.waste_water == pytest.approx(3.55)
    assert after.waste_water == pytest.approx(4.10 + 120 / 365)
    assert after.energy == pytest.approx(2.00)  # unit price unchanged
    payments = advances_in_range([c], date(2024, 1, 1), date(2025, 12, 31))
    assert [a for d, a in payments if d.year == 2024] == [100] * 6
    assert [a for d, a in payments if d.year == 2025] == [130] * 6


def test_price_change_with_reduced_vat():
    c = Contract(W, "Wasser", start=date(2019, 1, 1), unit_price_ct=200, unit_price_gross=False,
                 base_price=120, base_price_gross=False, tax_rate=0.07,
                 price_changes=(PriceChange(date(2020, 1, 1), tax_rate=0.05), PriceChange(date(2021, 1, 1), tax_rate=0.07)))
    assert day_cost(date(2019, 6, 1), 1, c).energy == pytest.approx(2.14)
    assert day_cost(date(2020, 6, 1), 1, c).energy == pytest.approx(2.10)
    assert day_cost(date(2020, 6, 1), 0, c).base == pytest.approx(126 / 366)
    assert day_cost(date(2021, 6, 1), 1, c).energy == pytest.approx(2.14)


def test_advance_only_in_price_changes():
    c = Contract(W, "Wasser", start=date(2024, 1, 1), advance_period_months=1,
                 price_changes=(PriceChange(date(2024, 7, 1), advance_amount=50),))
    payments = advances_in_range([c], date(2024, 1, 1), date(2024, 12, 31))
    assert [d.month for d, _ in payments] == list(range(7, 13))


def test_nt_register_uses_nt_price_including_changes():
    c = Contract(EL, "A", start=date(2024, 1, 1), unit_price_ct=30, unit_price_nt_ct=20,
                 price_changes=(PriceChange(date(2024, 6, 1), unit_price_nt_ct=22),))
    assert day_cost(date(2024, 2, 1), 1, c, register=Register.NT).energy == pytest.approx(0.20)
    assert day_cost(date(2024, 6, 1), 1, c, register=Register.NT).energy == pytest.approx(0.22)
    assert day_cost(date(2024, 6, 1), 1, c, register=Register.HT).energy == pytest.approx(0.30)


def test_percent_and_one_off_bonus():
    c = Contract(EL, "A", start=date(2024, 1, 1), unit_price_ct=30, bonus_percent=10, bonus_once=50,
                 bonus_once_date=date(2024, 3, 1))
    assert day_cost(date(2024, 2, 1), 10, c).bonus == pytest.approx(-0.30)
    assert day_cost(date(2024, 3, 1), 10, c).bonus == pytest.approx(-0.30 - 50)
    assert day_cost(date(2025, 2, 1), 10, c).bonus == 0


def test_waste_water_base_price_and_volume_override():
    c = Contract(W, "W", start=date(2023, 1, 1), unit_price_ct=200, waste_water_price_ct=300, waste_water_base_price=365)
    cost = day_cost(date(2023, 5, 1), 2, c, waste_water_volume=0.5)
    assert cost.energy == pytest.approx(4)
    assert cost.waste_water == pytest.approx(1.5 + 1)


def test_skip_months_gives_eleven_instalments():
    c = Contract(EL, "A", start=date(2024, 1, 1), advance_amount=100, advance_skip_months=(12,))
    assert len(due_dates(c, date(2024, 12, 31))) == 11


# --- meters --------------------------------------------------------------------


def test_backward_running_meter_allowed():
    readings = [Reading(datetime(2024, 1, 1), 100), Reading(datetime(2024, 1, 2), 98), Reading(datetime(2024, 1, 3), 101)]
    assert sum(daily_consumption(readings).values.values()) == pytest.approx(1)
    assert sum(daily_consumption(readings, allow_negative=True).values.values()) == pytest.approx(1)
    s = daily_consumption(readings, allow_negative=True)
    assert s.values[date(2024, 1, 1)] == pytest.approx(-2)


def test_several_old_meters_share_one_successor():
    a = Meter("a", EL, "A", "kWh", readings=[Reading(datetime(2020, 1, 1), 0)], successor_key="c", retired=True)
    b = Meter("b", EL, "B", "kWh", readings=[Reading(datetime(2021, 1, 1), 0)], successor_key="c", retired=True)
    c = Meter("c", EL, "C", "kWh", readings=[Reading(datetime(2022, 1, 1), 0)])
    assert [m.key for m in chain([c, b, a], "a")] == ["a", "b", "c"]


# --- formulas ------------------------------------------------------------------


def test_formula_parsing():
    f = parse("[2] - [5]")
    assert f.linear and f.coefficients() == {"2": 1.0, "5": -1.0}
    ratio = parse("[7] / [5]")
    assert not ratio.linear and ratio.evaluate({"7": 9, "5": 3}) == 3
    assert ratio.evaluate({"7": 1, "5": 0}) is None
    assert parse("([1] + [2]) * 0.5").coefficients() == {"1": 0.5, "2": 0.5}
    for bad in ("[1] + 5", "__import__('os')", "5", "[1] ** 2", "[1"):
        with pytest.raises(FormulaError):
            parse(bad)


def _meters():
    main = Meter("1", EL, "Strom", "kWh", readings=[Reading(datetime(2024, 1, 1), 0), Reading(datetime(2024, 1, 11), 100)])
    hp = Meter("2", MeterKind.HEAT_PUMP, "WP", "kWh",
               readings=[Reading(datetime(2024, 1, 1), 0), Reading(datetime(2024, 1, 11), 40)],
               parent_key="1", tariff=Tariff.PARENT)
    heat = Meter("3", MeterKind.HEAT, "Wärme", "kWh", readings=[Reading(datetime(2024, 1, 1), 0), Reading(datetime(2024, 1, 11), 160)])
    house = Meter("4", EL, "Haus ohne WP", "kWh", formula="[1] - [2]")
    cop = Meter("5", MeterKind.OTHER, "Arbeitszahl", "", formula="[3] / [2]")
    return [main, hp, heat, house, cop]


CONTRACTS = [Contract(EL, "Strom", key="c", start=date(2024, 1, 1), unit_price_ct=30, base_price=0)]


def test_linear_virtual_meter_has_daily_series_and_costs():
    st = MeterStatistics(_meters(), CONTRACTS, "4", today=date(2024, 1, 11))
    b = st.bucket(date(2024, 1, 1), date(2024, 1, 10), "x")
    assert b.consumption == pytest.approx(60)
    assert b.costs.energy == pytest.approx(18)


def test_ratio_virtual_meter_evaluates_totals():
    st = MeterStatistics(_meters(), CONTRACTS, "5", today=date(2024, 1, 11))
    assert st.is_ratio
    b = st.bucket(date(2024, 1, 1), date(2024, 1, 10), "x")
    assert b.consumption == pytest.approx(4)
    assert b.costs.total == 0


def test_garden_meter_reduces_waste_water():
    main = Meter("1", W, "Wasser", "m³", readings=[Reading(datetime(2024, 1, 1), 0), Reading(datetime(2024, 1, 11), 10)])
    garden = Meter("2", W, "Garten", "m³", readings=[Reading(datetime(2024, 1, 1), 0), Reading(datetime(2024, 1, 11), 4)],
                   parent_key="1", tariff=Tariff.PARENT, waste_water_exempt=True)
    c = [Contract(W, "W", key="w", start=date(2024, 1, 1), unit_price_ct=200, waste_water_price_ct=300)]
    st = MeterStatistics([main, garden], c, "1", today=date(2024, 1, 11))
    b = st.bucket(date(2024, 1, 1), date(2024, 1, 10), "x")
    assert b.costs.energy == pytest.approx(20) and b.costs.waste_water == pytest.approx(18)
    g = MeterStatistics([main, garden], c, "2", today=date(2024, 1, 11)).bucket(date(2024, 1, 1), date(2024, 1, 10), "x")
    assert g.costs.energy == pytest.approx(8) and g.costs.waste_water == 0


def test_costs_disabled():
    meters = [Meter("1", MeterKind.OTHER, "Regen", "mm", readings=[Reading(datetime(2024, 1, 1), 0), Reading(datetime(2024, 1, 3), 5)],
                    costs_enabled=False)]
    c = [Contract(MeterKind.OTHER, "x", start=date(2024, 1, 1), unit_price_ct=100, base_price=365)]
    b = MeterStatistics(meters, c, "1", today=date(2024, 1, 3)).bucket(date(2024, 1, 1), date(2024, 1, 2), "x")
    assert b.consumption == pytest.approx(5) and b.costs.total == 0
