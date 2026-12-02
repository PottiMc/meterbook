"""Default values of the consumption model (all documented, all overridable).

Sources/orientation: Stromspiegel für Deutschland 2023 (household electricity by
persons for single-family houses), typical German building energy standards,
manufacturer data for heat pumps (COP at A-7/A2/A7, W35/W55), DIN/VDI rules of
thumb for hot water and storage losses.
"""

from __future__ import annotations

# --- household electricity (kWh/year, single-family house, no electric hot water)
HOUSEHOLD_KWH = {1: 2300, 2: 3000, 3: 3600, 4: 4000, 5: 4700}
HOUSEHOLD_PER_EXTRA_PERSON = 600
HOUSEHOLD_PROFILE = {"low": 0.75, "average": 1.0, "high": 1.3}
HOUSEHOLD_SEASONAL_AMPLITUDE = 0.12  # more light/heating aux in winter
HOMEOFFICE_KWH_PER_DAY = 1.5  # per home-office day (computer, light, cooking)
GAS_COOKING_SAVES_KWH = 250  # electricity saved per year when cooking with gas
GAS_COOKING_KWH = 500  # gas used per year for cooking

# --- space heating: heat demand kWh per m² and year by building standard
HEAT_DEMAND_KWH_M2 = {
    "unrenovated": 200,
    "partly_renovated": 140,
    "renovated": 100,
    "new_2002": 70,
    "new_2016": 50,
    "kfw55": 40,
    "kfw40": 30,
    "passive_house": 15,
}
DEFAULT_STANDARD = "renovated"

# heat demand by construction year (unrenovated state, kWh/m²·a, IWU building typology, rounded)
HEAT_DEMAND_BY_YEAR = [
    (1948, 210), (1968, 190), (1978, 175), (1983, 150), (1994, 130), (2001, 110), (2008, 80), (2015, 60),
    (2020, 50), (9999, 40),
]
# share of the heat demand saved by a renovation measure (only for buildings before 1995)
RENOVATION_SAVINGS = {"roof": 0.15, "facade": 0.20, "windows": 0.10, "basement": 0.05}
RENOVATION_BEFORE = 1995


def heat_demand_from_year(build_year: int, renovation: dict | None) -> float:
    demand = next(v for year, v in HEAT_DEMAND_BY_YEAR if build_year <= year)
    if build_year < RENOVATION_BEFORE and renovation:
        saved = sum(share for key, share in RENOVATION_SAVINGS.items() if renovation.get(key))
        demand *= 1 - saved
    return demand

HEATING_LIMIT_C = 15.0

# reference climate while no complete weather year of the location is known: monthly mean temperatures
# of Germany 1991–2020 (DWD, area mean) with a day-to-day spread; gives ≈ 2,400 heating degree days at
# base 15 °C (1,650 at 12 °C, 3,290 at 18 °C)
REFERENCE_MONTHLY_T = (0.9, 1.5, 4.6, 8.8, 12.9, 16.3, 18.3, 17.9, 13.9, 9.4, 5.0, 1.9)
REFERENCE_DAILY_SPREAD_K = 3.5
_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def reference_degree_days(base: float) -> float:
    """Heating degree days Σ max(0, base − t) of a normal year of the reference climate."""
    import math

    s = REFERENCE_DAILY_SPREAD_K
    total = 0.0
    for days, mu in zip(_MONTH_DAYS, REFERENCE_MONTHLY_T):
        z = (base - mu) / s
        cdf = 0.5 * (1 + math.erf(z / math.sqrt(2)))
        pdf = math.exp(-z * z / 2) / math.sqrt(2 * math.pi)
        total += days * ((base - mu) * cdf + s * pdf)  # expected max(0, base − t) for t ~ N(mu, s)
    return total


ROOM_TEMP_C = 20.0
ROOM_TEMP_FACTOR_PER_K = 0.06  # +6 % demand per °C warmer room

# heating systems: efficiency (heat per final energy) or COP function
BOILER_EFFICIENCY = {
    "gas_condensing": 0.98,
    "gas_old": 0.85,
    "oil": 0.88,
    "pellets": 0.85,
    "district": 1.0,
    "electric_direct": 1.0,
    "night_storage": 0.95,
}
HEAT_PUMP_TYPES = ("hp_air", "hp_ground", "hp_water")


TYPICAL_SCOP = {"hp_air": 3.6, "hp_ground": 4.4, "hp_water": 4.9}  # at 35 °C flow, mean of the curve below
FLOW_TEMP_COP_PENALTY = {35: 0.0, 45: 0.55, 55: 1.1}  # COP lower per flow temperature


def flow_temp(value, flow: str | None = None) -> int:
    try:
        t = int(float(value))
    except (TypeError, ValueError):
        t = 45 if flow == "radiator" else 35
    return min(FLOW_TEMP_COP_PENALTY, key=lambda k: abs(k - t))


def heat_pump_cop(kind: str, t_out: float, flow: str = "underfloor", flow_t: int | None = None,
                  scop: float | None = None) -> float:
    """COP for space heating at outdoor temperature ``t_out`` and the given flow temperature.

    With a known SCOP / seasonal performance factor the curve is scaled so that its
    typical seasonal value matches it.
    """
    if kind == "hp_ground":
        cop = 4.3 + 0.02 * t_out
    elif kind == "hp_water":
        cop = 4.8 + 0.01 * t_out
    else:  # air source
        cop = 3.5 + 0.08 * t_out
    cop -= FLOW_TEMP_COP_PENALTY[flow_temp(flow_t, flow)]
    if scop:
        cop *= scop / (TYPICAL_SCOP.get(kind, 3.6) - FLOW_TEMP_COP_PENALTY[flow_temp(flow_t, flow)])
    return max(1.4, min(6.5, cop))


def heat_pump_capacity_kw(kind: str, nominal_kw: float, t_out: float) -> float:
    """Heating capacity at outdoor temperature (nominal at A2/W35); air units lose capacity in frost."""
    if kind != "hp_air":
        return nominal_kw
    return nominal_kw * max(0.6, min(1.3, 1 + 0.025 * (t_out - 2)))


HP_RUNTIME_SHARE = 0.9  # share of the day available for space heating (defrost, hot water)

# size-dependent auxiliary consumption and part-load behaviour
HP_FULL_LOAD_HOURS = 2000  # design load ≈ yearly heat demand / full-load hours (size estimate)
HP_STANDBY_W_BASE, HP_STANDBY_W_PER_KW = 12.0, 2.0  # controls, electronics, all year
HP_CRANKCASE_W_PER_KW = 4.0  # air heat pumps: crankcase/defrost heating below 10 °C
HP_PUMP_W_BASE, HP_PUMP_W_PER_KW = 15.0, 3.0  # heating circuit pump on heating days
HP_MIN_MODULATION = {True: 0.3, False: 1.0}  # inverter can go down to ~30 % of nominal power
HP_CYCLING_MAX_LOSS = 0.15  # COP loss when running far below the minimum modulation


def heat_pump_aux_kwh(kind: str, nominal_kw: float, t_out: float, heating_day: bool) -> float:
    """Daily auxiliary electricity of a heat pump of the given size."""
    watt = HP_STANDBY_W_BASE + HP_STANDBY_W_PER_KW * nominal_kw
    if kind == "hp_air" and t_out < 10:
        watt += HP_CRANKCASE_W_PER_KW * nominal_kw
    if heating_day:
        watt += HP_PUMP_W_BASE + HP_PUMP_W_PER_KW * nominal_kw
    return watt * 24 / 1000


def cycling_factor(load_fraction: float, inverter: bool) -> float:
    """COP multiplier: an oversized unit below its minimum modulation switches on and off."""
    minimum = HP_MIN_MODULATION[inverter]
    if load_fraction <= 0 or load_fraction >= minimum:
        return 1.0
    return 1 - HP_CYCLING_MAX_LOSS * (1 - load_fraction / minimum)


def heat_pump_cop_hot_water(kind: str, t_out: float) -> float:
    """COP for hot water (storage at ~50–55 °C, incl. legionella runs); field data of air units ~2.4–3.0."""
    base = 2.6 if kind == "hp_air" else 3.0
    return max(1.8, min(3.6, base + (0.03 * (t_out - 7) if kind == "hp_air" else 0.0)))


# --- hot water
HOT_WATER_LITRES = {"low": 25, "normal": 40, "high": 60}  # litres at 45 °C per person and day
TAP_TEMP_C = 45.0
COLD_WATER_MEAN_C = 10.0
COLD_WATER_AMPLITUDE_C = 4.0
CIRCULATION_KWH_PER_DAY = 1.5
ELECTRIC_BOILER_EFFICIENCY = 0.98
INSTANT_HEATER_EFFICIENCY = 0.99
GAS_HOT_WATER_EFFICIENCY = 0.90
SOLAR_THERMAL_MAX_SHARE = 0.95
SOLAR_THERMAL_FULL_AT_KWH_M2 = 6.0  # daily irradiation at which solar covers (almost) everything


# solar thermal: usable heat per m² collector and kWh/m² irradiation (system efficiency incl. pipes/storage)
SOLAR_COLLECTOR_EFFICIENCY = {"flat": 0.40, "tube": 0.50}
SOLAR_AREA_PER_PERSON_M2 = 1.5  # typical hot-water-only system
SOLAR_HEATING_SUPPORT_SHARE = 0.7  # usable share of the surplus for space heating


def tank_loss_kwh_per_day(litres: float) -> float:
    return 0.3 + 0.004 * litres


# --- water (m³)
WATER_LITRES_PER_PERSON = {"low": 95, "normal": 125, "high": 160}  # incl. hot water

# --- pool
POOL_DEPTH_M = 1.4
POOL_LOSS_KWH_PER_M2_K_DAY = 0.48  # open water, evaporation dominated
POOL_COVER_FACTOR = 0.4
POOL_SOLAR_ABSORPTION = 0.6
POOL_EVAPORATION_M_PER_DAY = 0.004
POOL_REFILL_SHARE_AT_START = 0.1


def pool_heat_pump_cop(t_air: float) -> float:
    return max(2.5, min(7.0, 4.0 + 0.1 * (t_air - 15)))


# --- e-mobility
EV_KWH_PER_100KM = 18.0
EV_HOME_SHARE = 0.8
EV_CHARGING_LOSS = 0.10
EV_COLD_FACTOR_PER_K = 0.015  # +1.5 % per °C below 15 °C

# --- cooling
COOLING_KWH_PER_M2_K_DAY = 0.08  # thermal
COOLING_LIMIT_C = 24.0
COOLING_SEER = 5.0
COOLING_USAGE = {"rarely": 0.5, "normal": 1.0, "often": 1.5}

# heat pump cooling (reversible heat pump, active surface cooling with ~18 °C flow; passive cooling
# with brine/water is far cheaper). Thermal load = building heat transfer (from the heat demand,
# kWh per K and day) × (daily maximum − cooling limit).
HP_COOLING_EER = {"hp_air": 4.5, "hp_ground": 12.0, "hp_water": 12.0}
HP_COOLING_LIMIT_C = 24.0  # damped daily maximum above which the house is cooled
# smoothing of the daily maximum in days (time constant). Checked against measured data of a
# reference house: τ = 2 with limit 24 °C matched 53 of 55 cooling days and R² 0.72 of daily cooling energy (undamped: R² 0.66,
# cooling predicted on single hot days in September that were never cooled).
HP_COOLING_DAMPING_DAYS = 2.0

# --- photovoltaics
PV_PERFORMANCE_RATIO = 0.85
PV_ORIENTATION_FACTOR = {"south": 1.12, "southeast": 1.08, "southwest": 1.08, "east_west": 0.98, "east": 0.95,
                         "west": 0.95, "flat": 1.0, "north": 0.75}
DAYTIME_LOAD_SHARE = 0.4  # share of household load that falls into PV hours
BATTERY_USABLE = 0.9
BATTERY_EFFICIENCY = 0.92

# --- calibration
FACTOR_MIN, FACTOR_MAX = 0.2, 4.0
# heating may need more: a wrongly chosen building standard alone is a factor of up to ~7
# (KfW 40: 30 kWh/m², unrenovated: 200). Capped at 4, the rest spilled into hot water (factor 4 there too).
FACTOR_MAX_BY_GROUP = {"heating": 8.0}
# robust prior: beyond this deviation from the details the pull towards them grows only linearly
ROBUST_PRIOR_FROM = 0.5
ROBUST_PRIOR_ROUNDS = 6
FACTOR_PRIOR_SD = 0.25  # how far the details may be off (one standard deviation), for the forecast range
# a forecast of a consumer far beyond what was measured keeps part of FACTOR_PRIOR_SD: the share
# forecast / (forecast + weight × observed); two winters measured leave ±2.5 % on the next one
EXTRAPOLATION_OBSERVED_WEIGHT = 4.0
PRIOR_DAYS = 60  # weight of the user's details, in days of data
# relative weight of the details per consumer (key prefix): hot water runs almost the same every day,
# so meter data can hardly tell it apart from base load and standby; it keeps closer to the details
PRIOR_STRENGTH = {"hot_water": 4.0}
