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


# --- feed-in: the "costs" are the remuneration ------------------------------------------------

FEED = MeterKind.ELECTRICITY_FEED_IN


def test_feed_in_fees_are_deducted_and_bonuses_added():
    # 1000 kWh × 8 ct, a feed-in meter for 20 € a year, a bonus of 50 € in the first year
    c = Contract(FEED, "PV", start=date(2025, 1, 1), unit_price_ct=8, tax_rate=0, meter_costs_yearly=20,
                 bonus_first_year=50)
    daily = {date(2025, 1, 1) + (date(2025, 1, 2) - date(2025, 1, 1)) * i: 1000 / 365 for i in range(365)}
    total = costs_for_range(daily, [c], date(2025, 1, 1), date(2025, 12, 31))
    assert total.energy == pytest.approx(80)
    assert total.meter == pytest.approx(-20)
    assert total.bonus == pytest.approx(50)
    assert total.total == pytest.approx(80 - 20 + 50)


def test_feed_in_base_price_credit_and_once_bonus_signs():
    c = Contract(FEED, "PV", start=date(2025, 1, 1), unit_price_ct=8, tax_rate=0, base_price=36,
                 base_price_period_months=12, credit_yearly=365, bonus_once=10, bonus_percent=10)
    day = date(2025, 1, 1)
    cost = day_cost(day, 100, c)
    assert cost.energy == pytest.approx(8)
    assert cost.base == pytest.approx(-36 / 365)
    # credit 1 €/day, the one-off bonus on the start day, 10 % of the remuneration
    assert cost.bonus == pytest.approx(1 + 10 + 0.8)
    assert cost.total == pytest.approx(8 - 36 / 365 + 11.8)


def test_consumption_signs_stay_as_they_were():
    c = Contract(EL, "A", start=date(2025, 1, 1), unit_price_ct=30, tax_rate=0, meter_costs_yearly=365,
                 bonus_once=10)
    cost = day_cost(date(2025, 1, 1), 10, c)
    assert cost.meter == pytest.approx(1)
    assert cost.bonus == pytest.approx(-10)
    assert cost.total == pytest.approx(3 + 1 - 10)


def test_feed_in_ignores_a_price_cap():
    cap = PriceCap(start=date(2025, 1, 1), end=date(2025, 12, 31), contingent=3650, reduced_price_ct=2)
    c = Contract(FEED, "PV", start=date(2025, 1, 1), unit_price_ct=8, tax_rate=0, price_cap=cap)
    assert day_cost(date(2025, 6, 1), 10, c).energy == pytest.approx(0.8)


def test_net_metering_feed_in_deducts_its_meter_fee():
    from meterbook.repository import with_net_metering

    el = Contract(EL, "Utility", key="e", start=date(2025, 1, 1), unit_price_ct=30, tax_rate=0)
    feed = Contract(FEED, "Net metering", key="f", start=date(2025, 1, 1), feed_in_mode="net_metering",
                    tax_rate=0, meter_costs_yearly=365)
    net = with_net_metering([el, feed])[1]
    cost = day_cost(date(2025, 3, 1), 10, net)
    assert cost.energy == pytest.approx(3.0)
    assert cost.meter == pytest.approx(-1)
    assert cost.total == pytest.approx(2.0)


# --- no tariff: costs of 0 because no contract is in force ------------------------------------


def test_any_contract_follows_contract_on():
    from meterbook.domain.costs import any_contract

    a = Contract(EL, "A", start=date(2024, 1, 1), end=date(2024, 3, 31))
    b = Contract(EL, "B", start=date(2024, 5, 1), end=date(2024, 12, 31))
    assert not any_contract(date(2023, 1, 1), date(2023, 12, 31), [a, b])  # before the first contract
    assert not any_contract(date(2024, 4, 2), date(2024, 4, 30), [a, b])  # gap between them
    assert any_contract(date(2024, 4, 2), date(2024, 5, 1), [a, b])
    assert any_contract(date(2026, 1, 1), date(2026, 12, 31), [a, b])  # the newest keeps running
    assert not any_contract(date(2024, 1, 1), date(2024, 12, 31), [])


def test_bucket_says_whether_a_tariff_covers_it():
    from datetime import datetime, timedelta

    from meterbook.domain.model import Meter, Reading
    from meterbook.domain.periods import Period
    from meterbook.domain.service import MeterStatistics

    readings = [Reading(datetime(2025, 1, 1) + timedelta(days=d), d * 5.0) for d in range(0, 400, 10)]
    m = Meter("m", EL, "Strom", "kWh", readings=readings)
    without = MeterStatistics([m], [], "m", today=date(2026, 1, 20))
    year = without.bucket(date(2025, 1, 1), date(2025, 12, 31), "2025", period=Period.YEAR)
    assert year is not None and not year.has_contract and year.costs.total == 0
    # a contract from July: the year has a tariff on part of its days
    c = Contract(EL, "A", start=date(2025, 7, 1), unit_price_ct=30, tax_rate=0)
    with_contract = MeterStatistics([m], [c], "m", today=date(2026, 1, 20))
    assert with_contract.bucket(date(2025, 1, 1), date(2025, 12, 31), "2025", period=Period.YEAR).has_contract
    assert not with_contract.bucket(date(2025, 3, 1), date(2025, 3, 31), "03/2025", period=Period.MONTH).has_contract
    # a contract but no consumption: still a tariff (0 € is the real cost)
    flat = Meter("f", EL, "Strom", "kWh", readings=[Reading(r.at, 100.0) for r in readings])
    stats = MeterStatistics([flat], [Contract(EL, "A", start=date(2025, 1, 1), tax_rate=0)], "f",
                            today=date(2026, 1, 20))
    march = stats.bucket(date(2025, 3, 1), date(2025, 3, 31), "03/2025", period=Period.MONTH)
    assert march is not None and march.has_contract and march.costs.total == 0
