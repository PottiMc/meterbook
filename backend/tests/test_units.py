"""Energy meters in Wh, MWh, MJ or GJ: the energy factor converts the meter unit to kWh."""

from datetime import date

import pytest

from meterbook.domain.costs import day_cost
from meterbook.domain.model import Contract, Meter, MeterKind
from meterbook.domain.service import model_role
from meterbook.domain.setup import Setup, annual_estimate
from meterbook.domain.units import GAS_KWH_PER_M3, billing_factor, default_energy_factor

HEAT = MeterKind.HEAT


@pytest.mark.parametrize("kind, unit, factor", [
    ("heat", "Wh", 0.001),
    ("heat", "kWh", 1.0),
    ("heat", "MWh", 1000.0),
    ("heat", "MJ", 1 / 3.6),
    ("heat", "GJ", 1000 / 3.6),
    ("electricity", "Wh", 0.001),
    ("heat_pump", "MWh", 1000.0),
    ("gas", "m³", GAS_KWH_PER_M3),
    ("gas", "kWh", 1.0),
    ("gas", "MWh", 1000.0),
    ("water_cold", "m³", 1.0),
    ("oil", "l", 1.0),
    ("heat", "", 1.0),
])
def test_default_energy_factor_follows_the_unit(kind, unit, factor):
    assert default_energy_factor(kind, unit) == pytest.approx(factor)


def test_gj_factor_is_about_277_78():
    assert default_energy_factor("heat", "GJ") == pytest.approx(277.78, abs=0.01)


def test_mwh_meter_with_its_factor_is_billed_per_kwh_once():
    c = Contract(HEAT, "Fernwärme", start=date(2025, 1, 1), unit_price_ct=10, tax_rate=0)
    factor = default_energy_factor("heat", "MWh")
    # 1 MWh at 10 ct/kWh
    assert day_cost(date(2025, 2, 1), 1, c, energy_factor=factor, meter_unit="MWh").energy == pytest.approx(100)
    # a price per MWh: no second conversion of the meter unit
    per_mwh = Contract(HEAT, "Fernwärme", start=date(2025, 1, 1), unit_price_ct=10000, tax_rate=0, price_unit="MWh")
    assert billing_factor("heat", "MWh", factor, "MWh") == pytest.approx(1)
    assert day_cost(date(2025, 2, 1), 1, per_mwh, energy_factor=factor, meter_unit="MWh").energy == pytest.approx(100)


def test_stored_factor_of_one_stays_as_it_is():
    # an existing meter keeps its stored factor: billing takes it as entered
    c = Contract(HEAT, "Fernwärme", start=date(2025, 1, 1), unit_price_ct=10, tax_rate=0)
    assert day_cost(date(2025, 2, 1), 1, c, energy_factor=1.0, meter_unit="MWh").energy == pytest.approx(0.10)


def test_household_model_and_estimate_work_in_kwh_for_any_energy_unit():
    kwh = Meter("h", HEAT, "Wärme", "kWh")
    mwh = Meter("h", HEAT, "Wärme", "MWh")
    assert model_role(kwh, None) == ("heat", 1.0)
    assert model_role(mwh, None) == ("heat", 1000.0)
    hp_kwh = Meter("p", MeterKind.HEAT_PUMP, "WP", "kWh")
    hp_mwh = Meter("p", MeterKind.HEAT_PUMP, "WP", "MWh")
    setup = Setup()
    assert annual_estimate(hp_mwh, setup) == pytest.approx(annual_estimate(hp_kwh, setup) / 1000)
