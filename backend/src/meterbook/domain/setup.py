"""Household setup (household page) and what follows from it for forecasts.

The setup tells which meters depend on outdoor temperature and gives a first
estimate for new users without history.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..messages import Msg
from .legacy_values import english_setup
from .model import Meter, MeterKind
from .model_defaults import GAS_COOKING_KWH
from .units import GAS_KWH_PER_M3, energy_unit_kwh

HEATING = ("heat_pump", "gas", "oil", "district", "electric", "pellets", "other")
HEAT_PUMP_METERING = ("main", "submeter", "separate")  # via main meter | own meter behind main | own meter + tariff
HOT_WATER = ("heat_pump", "electric_boiler", "instant_heater", "gas", "solar", "district", "other")



@dataclass(frozen=True)
class Setup:
    heating: str | None = None
    heat_pump_metering: str | None = None
    hot_water: str | None = None
    pv_kwp: float | None = None
    battery_kwh: float | None = None
    ev: bool = False
    ev_km_year: float | None = None
    pool: bool = False
    cooling: bool = False
    persons: int | None = None
    living_area: float | None = None
    cooking_gas: bool = False

    @classmethod
    def from_dict(cls, data: dict | None, persons: int | None = None, living_area: float | None = None) -> Setup:
        data = data or {}
        if data.get("version") == 2:
            data = _flatten_v2(data)
        return cls(
            heating=data.get("heating"),
            heat_pump_metering=data.get("heat_pump_metering"),
            hot_water=data.get("hot_water"),
            pv_kwp=data.get("pv_kwp"),
            battery_kwh=data.get("battery_kwh"),
            ev=bool(data.get("ev")),
            ev_km_year=data.get("ev_km_year"),
            pool=bool(data.get("pool")),
            cooling=bool(data.get("cooling")),
            cooking_gas=data.get("cooking") == "gas",
            persons=persons,
            living_area=living_area,
        )


_V2_HEATING = {"hp_air": "heat_pump", "hp_ground": "heat_pump", "hp_water": "heat_pump", "gas_condensing": "gas",
               "gas_old": "gas", "oil": "oil", "district": "district", "electric_direct": "electric",
               "night_storage": "electric", "pellets": "pellets"}
_V2_HOT_WATER = {"heating": "heat_pump", "heat_pump": "heat_pump", "electric_boiler": "electric_boiler",
                 "instant_heater": "instant_heater", "gas": "gas", "solar": "solar"}


def _flatten_v2(data: dict) -> dict:
    """The detailed setup (version 2) reduced to the flat fields used for simple rules."""
    data = english_setup(data)
    current = [h for h in data.get("heating") or [] if not h.get("until")]
    heating = current[-1] if current else {}
    hot = [w for w in data.get("hot_water") or [] if not w.get("until")]
    water = hot[-1] if hot else {}
    hot_water = _V2_HOT_WATER.get(water.get("type"))
    if hot_water == "heat_pump" and _V2_HEATING.get(heating.get("type")) != "heat_pump":
        hot_water = _V2_HEATING.get(heating.get("type"))
    ev = data.get("ev") or []
    return {
        "heating": _V2_HEATING.get(heating.get("type")),
        "heat_pump_metering": heating.get("metering"),
        "hot_water": hot_water,
        "pv_kwp": (data.get("pv") or {}).get("kwp"),
        "battery_kwh": (data.get("pv") or {}).get("battery_kwh"),
        "ev": bool(ev),
        "ev_km_year": sum(float(e.get("km_year") or 0) for e in ev) or None,
        "pool": bool((data.get("pool") or {}).get("enabled")),
        "cooling": bool((data.get("cooling") or {}).get("enabled")),
        "cooking": (data.get("household") or {}).get("cooking"),
    }


REASON_MANUAL = Msg("temp.manual", "set manually")
REASON_HEATING = Msg("temp.heating", "heating")
REASON_GAS_HEATING = Msg("temp.gas_heating", "gas heating")
REASON_GAS_NO_HEATING = Msg("temp.gas_no_heating", "gas without heating")
REASON_OIL_HEATING = Msg("temp.oil_heating", "oil heating")
REASON_ELECTRIC_HEATING = Msg("temp.electric_heating", "electric heating")
REASON_HEAT_PUMP_ON_METER = Msg("temp.heat_pump_on_meter", "the heat pump runs through this meter")
REASON_NO_HEATING_POWER = Msg("temp.no_heating_power", "no heating electricity")
REASON_NOT_DEPENDENT = Msg("temp.not_dependent", "not temperature-dependent")
REASON_VIRTUAL_METER = Msg("temp.virtual_meter", "virtual meter")


def temperature_dependent(meter: Meter, setup: Setup, override: str = "auto") -> tuple[bool, Msg]:
    """Whether a meter's consumption follows the outdoor temperature, with a reason (``temp.*`` message)."""
    if override == "yes":
        return True, REASON_MANUAL
    if override == "no":
        return False, REASON_MANUAL
    kind = meter.kind
    if kind in (MeterKind.HEAT_PUMP, MeterKind.HEAT):
        return True, REASON_HEATING
    if kind == MeterKind.GAS:
        if setup.heating in (None, "gas"):
            return True, REASON_GAS_HEATING
        return False, REASON_GAS_NO_HEATING
    if kind == MeterKind.OIL:
        return setup.heating in (None, "oil"), REASON_OIL_HEATING
    if kind == MeterKind.ELECTRICITY:
        if setup.heating == "electric":
            return True, REASON_ELECTRIC_HEATING
        if setup.heating == "heat_pump" and setup.heat_pump_metering in (None, "main", "submeter"):
            return True, REASON_HEAT_PUMP_ON_METER
        return False, REASON_NO_HEATING_POWER
    return False, REASON_NOT_DEPENDENT


def energy_per_unit(meter: Meter) -> float:
    """kWh per meter unit. A gas meter in m³ without a real factor (≤ 1, the default of new meters) gets the
    typical calorific value, so that estimates in kWh are not shown as the same number of m³."""
    factor = meter.energy_factor or 0.0
    if meter.kind == MeterKind.GAS and meter.unit.strip().lower() in ("m³", "m3", "cbm") and factor <= 1:
        return GAS_KWH_PER_M3
    return factor if factor > 0 else 1.0


def kwh_per_meter_unit(meter: Meter) -> float:
    """kWh per unit of an electricity, heat pump, heat or feed-in meter: 1000 for a meter in MWh, 1 for kWh.

    From the unit, not the energy factor, so a stored factor never changes the household model or estimates.
    """
    return energy_unit_kwh(meter.unit) or 1.0


def expected_annual(meter: Meter, setup: Setup) -> float | None:
    """Yearly consumption in the meter unit: the supplier's figure from the advance plan if entered,
    else the rough estimate from the household setup."""
    if meter.expected_annual:
        return meter.expected_annual / energy_per_unit(meter) if meter.kind == MeterKind.GAS else meter.expected_annual
    return annual_estimate(meter, setup)


def annual_estimate(meter: Meter, setup: Setup) -> float | None:
    """Rough yearly consumption in the meter unit for users without history."""
    persons = setup.persons or 2
    area = setup.living_area or 100
    kind = meter.kind
    if kind == MeterKind.ELECTRICITY:
        total = 1000 + 600 * persons
        if setup.hot_water == "electric_boiler":
            total += 700 * persons
        elif setup.hot_water == "instant_heater":
            total += 500 * persons
        if setup.ev:
            total += (setup.ev_km_year or 12000) * 0.18
        if setup.pool:
            total += 1500
        if setup.heating == "heat_pump" and setup.heat_pump_metering in (None, "main", "submeter"):
            total += area * 15
        if setup.heating == "electric":
            total += area * 60
        return total / kwh_per_meter_unit(meter)
    if kind == MeterKind.HEAT_PUMP:
        return (area * 15 + (persons * 400 if setup.hot_water in (None, "heat_pump") else 0)) / kwh_per_meter_unit(meter)
    if kind == MeterKind.GAS:
        # space heating only with a gas heating (unknown heating counts as gas, as in temperature_dependent)
        heating = setup.heating in (None, "gas")
        hot_water = setup.hot_water == "gas" or (setup.hot_water is None and heating)
        kwh = (area * 110 if heating else 0) + (persons * 800 if hot_water else 0)
        if setup.cooking_gas or kwh == 0:
            kwh += GAS_COOKING_KWH  # a gas meter without heating and hot water is used for cooking
        return kwh / energy_per_unit(meter)
    if kind in (MeterKind.WATER_COLD,):
        return persons * 45  # m³
    if kind == MeterKind.WATER_HOT:
        return persons * 15
    if kind == MeterKind.ELECTRICITY_FEED_IN and setup.pv_kwp:
        return setup.pv_kwp * 950 * 0.6 / kwh_per_meter_unit(meter)  # yield minus self-consumption, very rough
    return None
