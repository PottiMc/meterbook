from datetime import date

import pytest

from meterbook.domain.costs import contract_on, costs_for_range, day_cost
from meterbook.domain.model import Contract, MeterKind, PriceCap

EL = MeterKind.ELECTRICITY


def test_later_contract_wins_on_boundary_day():
    a = Contract(EL, "A", start=date(2024, 1, 1), end=date(2024, 6, 30))
    b = Contract(EL, "B", start=date(2024, 6, 30), end=date(2024, 12, 31))
    assert contract_on(date(2024, 6, 30), [a, b]) is b
    assert contract_on(date(2024, 6, 29), [a, b]) is a


def test_newest_contract_keeps_running_after_its_end():
    a = Contract(EL, "A", start=date(2024, 1, 1), end=date(2024, 12, 31))
    assert contract_on(date(2025, 3, 1), [a]) is a


def test_no_contract_before_first_or_in_gap():
    a = Contract(EL, "A", start=date(2024, 1, 1), end=date(2024, 3, 31))
    b = Contract(EL, "B", start=date(2024, 5, 1), end=None)
    assert contract_on(date(2023, 12, 31), [a, b]) is None
    assert contract_on(date(2024, 4, 15), [a, b]) is None


def test_net_prices_get_tax_and_base_price_is_prorated():
    c = Contract(EL, "A", start=date(2023, 1, 1), unit_price_ct=25, unit_price_gross=False, tax_rate=0.2,
                 base_price=10, base_price_gross=True, base_price_period_months=1)
    cost = day_cost(date(2023, 6, 1), 10, c)
    assert cost.energy == pytest.approx(10 * 0.30)
    assert cost.base == pytest.approx(120 / 365)


def test_gas_energy_factor_converts_m3_to_kwh():
    c = Contract(MeterKind.GAS, "G", start=date(2023, 1, 1), unit_price_ct=10)
    assert day_cost(date(2023, 1, 2), 2, c, energy_factor=10.45).energy == pytest.approx(2 * 10.45 * 0.10)


def test_price_cap_uses_daily_contingent():
    cap = PriceCap(reduced_price_ct=40, contingent=365, start=date(2023, 1, 1), end=date(2023, 12, 31))
    c = Contract(EL, "A", start=date(2023, 1, 1), unit_price_ct=50, price_cap=cap)
    # 1 kWh per day at 40 ct, the rest at 50 ct
    assert day_cost(date(2023, 3, 1), 3, c).energy == pytest.approx(0.40 + 2 * 0.50)
    # cap ignored when the contract price is lower
    cheap = Contract(EL, "B", start=date(2023, 1, 1), unit_price_ct=30, price_cap=cap)
    assert day_cost(date(2023, 3, 1), 3, cheap).energy == pytest.approx(0.90)


def test_bonus_spread_over_first_contract_year():
    c = Contract(EL, "A", start=date(2023, 7, 1), bonus_first_year=365)
    assert day_cost(date(2023, 7, 1), 0, c).bonus == pytest.approx(-1)
    assert day_cost(date(2024, 7, 1), 0, c).bonus == 0


def test_water_waste_water_per_m3():
    c = Contract(MeterKind.WATER_COLD, "W", start=date(2023, 1, 1), unit_price_ct=200, waste_water_price_ct=300)
    cost = day_cost(date(2023, 1, 1), 2, c)
    assert cost.energy == pytest.approx(4) and cost.waste_water == pytest.approx(6)


def test_costs_for_range_counts_base_price_on_days_without_consumption():
    c = Contract(EL, "A", start=date(2023, 1, 1), unit_price_ct=30, base_price=365)
    total = costs_for_range({date(2023, 1, 1): 10}, [c], date(2023, 1, 1), date(2023, 1, 10))
    assert total.energy == pytest.approx(3)
    assert total.base == pytest.approx(10)
    assert total.total == pytest.approx(13)
