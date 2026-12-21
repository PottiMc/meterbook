"""Units of meters and prices and the conversion between them.

Used for Home Assistant sensors (a sensor in Wh feeding a meter in kWh) and for billing (a meter
in gallons billed per 1,000 gallons, gas in kWh billed per therm).
"""

from __future__ import annotations

# factor to the base unit of each group (kWh, m³)
GROUPS: dict[str, dict[str, float]] = {
    "energy": {
        "wh": 0.001, "kwh": 1.0, "mwh": 1000.0, "gwh": 1_000_000.0, "mj": 1 / 3.6, "gj": 1000 / 3.6,
        "therm": 29.3071, "thm": 29.3071,
    },
    "volume": {
        "l": 0.001, "liter": 0.001, "litre": 0.001, "m³": 1.0, "m3": 1.0, "cbm": 1.0,
        "ft³": 0.0283168, "ccf": 2.83168, "hcf": 2.83168,
        "gal": 0.00378541, "kgal": 3.78541,
    },
}

ENERGY_KINDS = {"electricity", "electricity_feed_in", "heat_pump", "gas", "heat"}

GAS_KWH_PER_M3 = 10.5  # typical calorific value × z-number of natural gas (H gas ≈ 10–11.5 kWh/m³)
# kWh per unit of a gas meter that counts volume (typical values, the bill gives the real one)
GAS_KWH_PER_UNIT = {"m³": GAS_KWH_PER_M3, "m3": GAS_KWH_PER_M3, "cbm": GAS_KWH_PER_M3, "smc": GAS_KWH_PER_M3,
                    "ccf": 30.4, "hcf": 30.4, "ft³": 0.304}

# the unit a contract price refers to when the contract names none
DEFAULT_PRICE_UNIT = {
    "electricity": "kWh", "electricity_feed_in": "kWh", "heat_pump": "kWh", "gas": "kWh", "heat": "kWh",
}

# price unit "meter": per unit of the meter itself (gas billed per m³ or Smc instead of kWh)
METER_UNIT = "meter"
PRICE_UNITS = ("kWh", "MWh", "MJ", "therm", METER_UNIT, "m³", "l", "gal", "kgal", "ccf")


def normalize(unit: str | None) -> str:
    return (unit or "").strip().lower().replace("^3", "³")


def group(unit: str | None) -> tuple[str, float] | None:
    u = normalize(unit)
    for name, units in GROUPS.items():
        if u in units:
            return name, units[u]
    return None


def convert(value: float, from_unit: str | None, to_unit: str | None) -> float | None:
    """Convert ``value`` or return ``None`` if the units are not compatible."""
    src, dst = normalize(from_unit), normalize(to_unit)
    if src == dst:
        return value
    a, b = group(src), group(dst)
    if a is None or b is None or a[0] != b[0]:
        return None
    return value * a[1] / b[1]


def billing_factor(kind: str, meter_unit: str | None, energy_factor: float, price_unit: str | None) -> float:
    """Price units per meter unit.

    Without a price unit (or with the kind's usual one) it is the meter's energy factor, as before:
    gas m³ × calorific value → kWh, everything else 1:1. ``meter`` bills the meter unit itself
    (gas per m³/Smc). Other units convert from what the energy factor yields (kWh for energy kinds,
    the meter unit for water and oil) to the price unit; unknown combinations count 1:1.
    """
    if not price_unit:
        return energy_factor
    if price_unit == METER_UNIT:
        return 1.0
    base = "kWh" if kind in ENERGY_KINDS else (meter_unit or "")
    factor = convert(1.0, base, price_unit)
    if factor is None and kind in ENERGY_KINDS:
        # an energy meter that counts in MWh or Wh: the energy factor already gives kWh
        factor = 1.0
    return energy_factor * (factor if factor is not None else 1.0)


def energy_unit_kwh(unit: str | None) -> float | None:
    """kWh per unit if ``unit`` is an energy unit (Wh 0.001, MWh 1000, MJ 1/3.6, GJ 1000/3.6 …), else None."""
    g = group(unit)
    return g[1] if g is not None and g[0] == "energy" else None


def default_energy_factor(kind: str, unit: str | None) -> float:
    """Energy factor (kWh per meter unit) of a new meter.

    Gas counted by volume gets the typical calorific value; an energy meter counting Wh, MWh, MJ or GJ
    the conversion to kWh, because prices are per kWh and :func:`billing_factor` takes the energy factor
    as kWh per meter unit; everything else 1. Only for new meters: a stored factor stays as it is.
    """
    u = normalize(unit)
    if kind == "gas" and u in GAS_KWH_PER_UNIT:
        return GAS_KWH_PER_UNIT[u]
    if kind in ENERGY_KINDS:
        return energy_unit_kwh(u) or 1.0
    return 1.0
