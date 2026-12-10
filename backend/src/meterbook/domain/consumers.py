"""Consumers of a household and their daily consumption.

The household setup (stored as JSON on the property) is a list of consumers with
details and validity dates. For every day and weather each consumer yields its
expected consumption per *role*:

* ``house``  electricity of the household load (excluding heat pump)
* ``hp``     electricity of heat pump equipment (heating, hot water, pool heat pump)
* ``gas``    gas in kWh
* ``oil``    heating oil in kWh
* ``heat``   delivered heat in kWh (district heating meter)
* ``water``  water in m³
* ``pv``     PV yield in kWh (turned into self-consumption and feed-in per day)

Meters pick roles (see ``meter_roles``); PV self-consumption is computed from the
day's electric load and yield.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from ..messages import Msg
from . import model_defaults as D
from .legacy_values import english_setup


@dataclass(frozen=True)
class Wx:
    """Weather of one day."""

    t_mean: float
    t_min: float | None = None
    t_max: float | None = None
    solar: float | None = None  # global irradiation kWh/m²
    sunshine_h: float | None = None
    t_max_damped: float | None = None  # daily maximum smoothed over the last days (building inertia)


def damp(days: dict[date, Wx], previous: float | None = None, previous_day: date | None = None) -> dict[date, Wx]:
    """Days with ``t_max_damped`` set: exponential smoothing of the daily maximum.

    A massive house warms up over a few hot days; one hot day after cool ones needs no
    cooling. Heat pump controllers decide the same way (damped outdoor temperature). The
    smoothing restarts after a gap; ``previous`` continues a series (forecast after measured).
    """
    tau = D.HP_COOLING_DAMPING_DAYS
    out: dict[date, Wx] = {}
    x, last = previous, previous_day
    for d in sorted(days):
        wx = days[d]
        t = wx.t_max if wx.t_max is not None else wx.t_mean + 5
        x = t if x is None or last is None or (d - last).days != 1 else x + (t - x) / tau
        last = d
        out[d] = Wx(wx.t_mean, wx.t_min, wx.t_max, wx.solar, wx.sunshine_h, x)
    return out


def _d(value) -> date | None:
    if not value:
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _num(value, default: float) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


@dataclass
class Consumer:
    key: str
    group: str  # household | heating | hot_water | pool | ev | cooling | pv | other
    label: str  # a Msg with code consumer.* (English fallback text as value)
    data: dict
    since: date | None = None
    until: date | None = None

    def active(self, d: date) -> bool:
        return (self.since is None or d >= self.since) and (self.until is None or d <= self.until)


MEASURABLE = ("other", "ev")  # consumer groups that can name a Home Assistant sensor


class MeasuredSeries:
    """Daily consumption of a consumer measured by a Home Assistant sensor.

    Days with a value use it; other days (before the sensor, forecast) the mean of
    the same calendar month, else the mean of the last year of data. Below
    ``MIN_DAYS`` values there is no profile and those days keep the estimate.
    """

    MIN_DAYS = 7
    PROFILE_DAYS = 730

    def __init__(self, values: dict[date, float]):
        self.values = dict(values)
        days = sorted(self.values)[-self.PROFILE_DAYS:]
        self.mean: float | None = None
        self.by_month: dict[int, float] = {}
        if len(days) >= self.MIN_DAYS:
            last_year = [self.values[d] for d in days if (days[-1] - d).days < 365]
            self.mean = sum(last_year) / len(last_year)
            months: dict[int, list[float]] = {}
            for d in days:
                months.setdefault(d.month, []).append(self.values[d])
            self.by_month = {m: sum(v) / len(v) for m, v in months.items() if len(v) >= self.MIN_DAYS}

    @property
    def complete(self) -> bool:
        """Every day has a value (measured or from the profile)."""
        return self.mean is not None

    def value(self, d: date) -> float | None:
        if d in self.values:
            return self.values[d]
        return self.by_month.get(d.month, self.mean)


@dataclass
class Household:
    persons: int = 2
    living_area: float = 120.0
    consumers: list[Consumer] = field(default_factory=list)
    hp_metering: str = "main"  # main | submeter | separate (where heat pump electricity is metered)
    # daily mean temperatures of complete past years at the location (heating degree days per base)
    climate_years: list[list[float]] = field(default_factory=list)
    # fixed heating degree days at base 15 °C (tests, old callers); other bases follow the reference ratio
    heating_degree_days_year: float | None = None
    measured: dict[str, MeasuredSeries] = field(default_factory=dict)  # HA sensor entity_id → daily values
    _degree_days: dict[float, float] = field(default_factory=dict, repr=False)
    # day_features per (day, weather, …): calibrating several meters asks for the same days again
    _features: dict[tuple, dict[str, dict[str, float]]] = field(default_factory=dict, repr=False)

    def set_climate(self, years: list[list[float]]) -> None:
        """Daily mean temperatures of the complete past weather years (one list per year)."""
        self.climate_years = [list(y) for y in years if y]
        self._degree_days = {}
        self._features = {}

    def degree_days(self, base: float) -> float:
        """Heating degree days Σ max(0, base − t) of a normal year at the location.

        The heat demand of a heating is spread over the days by (heating limit − t). Normalising it
        with the degree days of that same limit keeps the yearly heat equal to the given demand,
        whatever heating limit is set (base 15 °C for a 12 °C limit lost 31 %, for 18 °C added 39 %).
        Without complete weather years the reference climate is used (2,400 at 15 °C, not 3,000).
        """
        key = round(float(base), 2)
        if key not in self._degree_days:
            if self.heating_degree_days_year:
                value = self.heating_degree_days_year * D.reference_degree_days(key) / D.reference_degree_days(15.0)
            elif self.climate_years:
                value = sum(sum(max(0.0, key - t) for t in year) for year in self.climate_years) / len(self.climate_years)
            else:
                value = D.reference_degree_days(key)
            self._degree_days[key] = max(200.0, value)
        return self._degree_days[key]

    def set_measured(self, values: dict[str, dict[date, float]]) -> None:
        self.measured = {entity: MeasuredSeries(days) for entity, days in values.items() if days}
        self._features = {}

    def measured_series(self, c: Consumer) -> MeasuredSeries | None:
        entity = (c.data.get("ha_entity") or "").strip() if c.group in MEASURABLE else ""
        return self.measured.get(entity) if entity else None

    def measured_keys(self) -> set[str]:
        """Consumers whose consumption is fully known from a sensor (taken as is, not calibrated)."""
        out = set()
        for c in self.consumers:
            series = self.measured_series(c)
            if series is not None and series.complete:
                out.add(c.key)
        return out


# ---------------------------------------------------------------------------
# setup parsing (v2 with migration from the first flat version)


def parse_setup(raw: dict | None, persons: int | None, living_area: float | None) -> Household:
    raw = dict(raw or {})
    if raw.get("version") != 2:
        raw = migrate_v1(raw)
    raw = english_setup(raw)  # values of old (German) setups
    hh_data = raw.get("household") or {}
    # 0 or negative values (old data, property fields without checks) count as not given:
    # 0 persons looked up the 5-person base load, negative ones gave negative water
    default_persons = persons if persons and persons > 0 else 2
    default_area = living_area if living_area and living_area > 0 else 120.0
    n_persons = int(_num(hh_data.get("persons"), default_persons))
    area = _num(hh_data.get("living_area"), default_area)
    hh = Household(
        persons=n_persons if n_persons > 0 else default_persons,
        living_area=area if area > 0 else default_area,
    )
    hh.consumers.append(Consumer("household", "household", Msg("consumer.household", "Household (base load)"), hh_data))
    for i, h in enumerate(raw.get("heating") or []):
        hh.consumers.append(Consumer(f"heating:{_key(h, i)}", "heating", _label("consumer.heating", "Heating", h), h,
                                     _d(h.get("since")), _d(h.get("until"))))
        if h.get("type") in D.HEAT_PUMP_TYPES and h.get("cooling"):
            hh.consumers.append(Consumer(f"hp_cooling:{_key(h, i)}", "hp_cooling",
                                         Msg("consumer.hp_cooling", "Cooling with the heat pump", type=h.get("type")), h,
                                         _d(h.get("since")), _d(h.get("until"))))
    for i, w in enumerate(raw.get("hot_water") or []):
        hh.consumers.append(Consumer(f"hot_water:{_key(w, i)}", "hot_water", _label("consumer.hot_water", "Hot water", w), w,
                                     _d(w.get("since")), _d(w.get("until"))))
    # the current heat pump: one without an end date, else the one that ends last (a planned
    # replacement still counts); days of other heat pumps use their own metering, see day_features
    heat_pumps = [h for h in raw.get("heating") or [] if h.get("type") in D.HEAT_PUMP_TYPES]
    if heat_pumps:
        current = max(heat_pumps, key=lambda h: (not h.get("until"), str(h.get("until") or ""),
                                                  str(h.get("since") or "")))
        hh.hp_metering = current.get("metering") or "main"
    pool = raw.get("pool") or {}
    if pool.get("enabled"):
        hh.consumers.append(Consumer("pool", "pool", Msg("consumer.pool", "Pool"), pool, _d(pool.get("since")),
                                     _d(pool.get("until"))))
    for i, ev in enumerate(raw.get("ev") or []):
        hh.consumers.append(Consumer(f"ev:{_key(ev, i)}", "ev", _named(ev, "consumer.ev", f"EV {i + 1}", i + 1), ev,
                                     _d(ev.get("since")), _d(ev.get("until"))))
    cooling = raw.get("cooling") or {}
    if cooling.get("enabled"):
        hh.consumers.append(Consumer("air_conditioning", "cooling", Msg("consumer.cooling", "Air conditioning"), cooling, _d(cooling.get("since")),
                                     _d(cooling.get("until"))))
    pv = raw.get("pv") or {}
    if _num(pv.get("kwp"), 0) > 0:
        hh.consumers.append(Consumer("pv", "pv", Msg("consumer.pv", "PV system"), pv, _d(pv.get("since")),
                                     _d(pv.get("until"))))
    for i, o in enumerate(raw.get("other") or []):
        hh.consumers.append(Consumer(f"other:{_key(o, i)}", "other", _named(o, "consumer.other", f"Consumer {i + 1}", i + 1), o,
                                     _d(o.get("since")), _d(o.get("until"))))
    return hh


def _key(data: dict, index: int) -> str:
    """Stable key of a list entry: its own id if it has one, else its position."""
    return str(data.get("id") or index)


_HEATING_LABELS = {
    "hp_air": "air-source heat pump", "hp_ground": "ground-source heat pump", "hp_water": "water-source heat pump",
    "gas_condensing": "gas condensing boiler", "gas_old": "gas heating (old)", "oil": "oil heating",
    "pellets": "pellets", "district": "district heating", "electric_direct": "direct electric heating",
    "night_storage": "night storage heating",
}
_HOT_WATER_LABELS = {
    "heat_pump": "heat pump", "electric_boiler": "electric water heater", "instant_heater": "instantaneous water heater",
    "gas": "gas", "solar": "solar thermal", "heating": "via the heating",
}
_TYPE_LABELS = {"consumer.heating": _HEATING_LABELS, "consumer.hot_water": _HOT_WATER_LABELS}


def _label(code: str, prefix: str, data: dict) -> Msg:
    """``Heating: air-source heat pump``; params ``type`` = raw type value (hp_air, gas_condensing, …)."""
    kind = data.get("type", "?")
    return Msg(code, f"{prefix}: {_TYPE_LABELS.get(code, {}).get(kind, kind)}", type=kind)


def _named(data: dict, code: str, default: str, number: int) -> Msg:
    """User-given name (code consumer.named) or a numbered default (``EV 2``, ``Consumer 1``)."""
    if data.get("name"):
        return Msg("consumer.named", data["name"], name=data["name"])
    return Msg(code, default, n=number)


def migrate_v1(old: dict) -> dict:
    """First setup format (flat keys) → version 2."""
    heating_map = {"heat_pump": "hp_air", "gas": "gas_condensing", "oil": "oil", "district": "district",
                   "electric": "electric_direct", "pellets": "pellets"}
    hot_map = {"heat_pump": "heating", "electric_boiler": "electric_boiler", "instant_heater": "instant_heater",
               "gas": "gas", "solar": "solar", "district": "heating"}
    new: dict = {"version": 2, "household": {}}
    if old.get("heating") in heating_map:
        new["heating"] = [{"type": heating_map[old["heating"]], "metering": old.get("heat_pump_metering") or "main"}]
    if old.get("hot_water") in hot_map:
        new["hot_water"] = [{"type": hot_map[old["hot_water"]]}]
    if old.get("pool"):
        new["pool"] = {"enabled": True}
    if old.get("ev"):
        new["ev"] = [{"km_year": old.get("ev_km_year") or 12000}]
    if old.get("cooling"):
        new["cooling"] = {"enabled": True}
    if old.get("pv_kwp"):
        new["pv"] = {"kwp": old["pv_kwp"], "battery_kwh": old.get("battery_kwh") or 0}
    return new


# ---------------------------------------------------------------------------
# daily consumption per consumer


def _doy_wave(d: date, peak_doy: int) -> float:
    """cos wave, 1 at ``peak_doy``, −1 half a year later."""
    return math.cos(2 * math.pi * (d.timetuple().tm_yday - peak_doy) / 365.25)


def cold_water_temp(d: date) -> float:
    return D.COLD_WATER_MEAN_C + D.COLD_WATER_AMPLITUDE_C * _doy_wave(d, 227)  # warmest mid-August


def household_kwh_year(hh: Household, data: dict) -> float:
    persons = hh.persons
    base = D.HOUSEHOLD_KWH.get(min(persons, 5), D.HOUSEHOLD_KWH[5]) + max(0, persons - 5) * D.HOUSEHOLD_PER_EXTRA_PERSON
    if data.get("kwh_year"):
        return _num(data.get("kwh_year"), base)
    base *= D.HOUSEHOLD_PROFILE.get(data.get("profile") or "average", 1.0)
    if data.get("cooking") == "gas":
        base -= D.GAS_COOKING_SAVES_KWH
    return base


def heat_demand_kwh_m2(data: dict) -> float:
    """Specific heat demand: energy certificate value > building standard > construction year."""
    if data.get("kwh_m2") not in (None, ""):
        return _num(data.get("kwh_m2"), 100)
    if data.get("standard"):
        return D.HEAT_DEMAND_KWH_M2.get(data["standard"], 100)
    if data.get("build_year"):
        return D.heat_demand_from_year(int(_num(data.get("build_year"), 1990)), data.get("renovation"))
    return D.HEAT_DEMAND_KWH_M2[D.DEFAULT_STANDARD]


def heat_demand_year(hh: Household, data: dict) -> float:
    """Yearly heat demand of the heated area in a normal year (kWh)."""
    area = _num(data.get("area"), hh.living_area)
    spec = heat_demand_kwh_m2(data)
    room = _num(data.get("room_temp"), D.ROOM_TEMP_C)
    return area * spec * (1 + D.ROOM_TEMP_FACTOR_PER_K * (room - D.ROOM_TEMP_C))


def heating_limit(data: dict) -> float:
    return _num(data.get("heating_limit"), D.HEATING_LIMIT_C)


def heat_demand_per_hdd(hh: Household, data: dict) -> float:
    """Heat per kelvin below the heating limit and day (kWh/K·d), so that a normal year gives the yearly demand."""
    return heat_demand_year(hh, data) / hh.degree_days(heating_limit(data))


def heating_share(hh: Household, c: Consumer, d: date) -> float:
    """Share of the heat demand this heating covers on day d.

    Several heating systems active at the same time (hybrid heat pump + gas boiler, or an old
    system whose end date is missing) split the demand instead of each covering all of it. Given
    shares are used as entered; heatings without one split what is left evenly.
    """
    active = [h for h in hh.consumers if h.group == "heating" and h.active(d)]
    if len(active) <= 1:
        return 1.0
    given = {h.key: _num(h.data.get("share"), 0.0) for h in active}
    given = {k: min(1.0, max(0.0, v)) for k, v in given.items() if v > 0}
    open_keys = [h.key for h in active if h.key not in given]
    rest = max(0.0, 1.0 - sum(given.values()))
    if c.key in given:
        total = sum(given.values())
        # shares adding up to more than 100 % (or all given) are scaled to 100 %
        return given[c.key] / total if (total > 1.0 or not open_keys) else given[c.key]
    return rest / len(open_keys) if open_keys else 0.0


def hot_water_need(hh: Household, data: dict, d: date) -> float:
    """Heat needed for hot water on day d incl. storage and circulation losses (kWh)."""
    litres = _num(data.get("litres_per_person"), D.HOT_WATER_LITRES.get(data.get("usage") or "normal", 40))
    need = litres * hh.persons * 4.186 * max(0.0, D.TAP_TEMP_C - cold_water_temp(d)) / 3600
    kind = data.get("type")
    tank = _num(data.get("tank_litres"), 80 if kind == "electric_boiler" else 300)
    if kind != "instant_heater" and tank > 0:  # 0 = no tank (combi boiler heats on demand)
        need += D.tank_loss_kwh_per_day(tank)
    if data.get("circulation"):
        need += D.CIRCULATION_KWH_PER_DAY
    return need


def solar_thermal(hh: Household, data: dict) -> dict | None:
    """Solar thermal settings of a hot water system (also the old type "solar")."""
    st = data.get("solar_thermal") or {}
    if st.get("enabled"):
        return st
    if data.get("type") == "solar":
        return {"enabled": True, "area_m2": D.SOLAR_AREA_PER_PERSON_M2 * hh.persons}
    return None


def solar_thermal_yield(st: dict, wx: Wx) -> float:
    """Usable solar heat of the collectors on one day (kWh)."""
    area = _num(st.get("area_m2"), 6.0)
    efficiency = D.SOLAR_COLLECTOR_EFFICIENCY.get(st.get("collector") or "flat", 0.4)
    orientation = D.PV_ORIENTATION_FACTOR.get(st.get("orientation") or "south", 1.0)
    return area * (wx.solar or 0.0) * efficiency * orientation


def solar_heating_support(hh: Household, d: date, wx: Wx) -> float:
    """Solar heat left over after hot water that supports space heating (kWh)."""
    for c in hh.consumers:
        if c.group != "hot_water" or not c.active(d):
            continue
        st = solar_thermal(hh, c.data)
        if st and st.get("heating_support"):
            surplus = solar_thermal_yield(st, wx) - hot_water_need(hh, c.data, d)
            return max(0.0, surplus) * D.SOLAR_HEATING_SUPPORT_SHARE
    return 0.0


def consumer_day(c: Consumer, hh: Household, d: date, wx: Wx) -> dict[str, float]:
    """Expected consumption of one consumer on one day, per role."""
    if not c.active(d):
        return {}
    data = c.data
    g = c.group
    if g == "household":
        kwh = household_kwh_year(hh, data) / 365.0
        kwh *= 1 + D.HOUSEHOLD_SEASONAL_AMPLITUDE * _doy_wave(d, 355)
        if d.weekday() >= 5:
            kwh *= 1.05
        elif _num(data.get("homeoffice_days"), 0) > 0:
            kwh += D.HOMEOFFICE_KWH_PER_DAY * min(5.0, _num(data.get("homeoffice_days"), 0)) / 5.0
        out = {"house": kwh}
        if data.get("cooking") == "gas":
            out["gas"] = D.GAS_COOKING_KWH / 365.0
        water_litres = D.WATER_LITRES_PER_PERSON.get(data.get("water_usage") or "normal", 125) * hh.persons
        out["water"] = water_litres / 1000.0
        return out
    if g == "heating":
        limit = heating_limit(data)
        share = heating_share(hh, c, d)
        heat = heat_demand_per_hdd(hh, data) * max(0.0, limit - wx.t_mean)
        if heat > 0:
            heat = max(0.0, heat - solar_heating_support(hh, d, wx)) * share
        kind = data.get("type")
        if kind in D.HEAT_PUMP_TYPES:
            cop = D.heat_pump_cop(kind, wx.t_mean, data.get("flow") or "underfloor", data.get("flow_temp"),
                                  _num(data.get("scop"), 0) or None)
            given = _num(data.get("hp_power_kw"), 0)
            # size: as given, otherwise estimated from the yearly heat demand it covers
            power = given or max(3.0, heat_demand_year(hh, data) * share / D.HP_FULL_LOAD_HOURS)
            capacity_day = D.heat_pump_capacity_kw(kind, power, wx.t_mean) * 24 * D.HP_RUNTIME_SHARE
            by_hp = min(heat, capacity_day) if given else heat
            rest = heat - by_hp
            load_fraction = heat / (D.heat_pump_capacity_kw(kind, power, wx.t_mean) * 24) if heat > 0 else 0.0
            cop *= D.cycling_factor(load_fraction, bool(data.get("inverter", True)))
            electricity = by_hp / cop + (rest if data.get("heating_rod", True) else 0.0)  # heating rod: COP 1
            # auxiliary energy (standby, pumps, crankcase heater) is its own feature: in summer it is
            # all a heat pump meter shows, and its factor must not decide the winter's heating
            return {"hp": electricity, "hp_aux": D.heat_pump_aux_kwh(kind, power, wx.t_mean, heat > 0)}
        eff = D.BOILER_EFFICIENCY.get(kind, 0.9)
        if kind in ("gas_condensing", "gas_old"):
            return {"gas": heat / eff}
        if kind == "oil":
            return {"oil": heat / eff}
        if kind == "district":
            return {"heat": heat}
        if kind in ("electric_direct", "night_storage"):
            return {"house": heat / eff}
        return {"heat": heat / eff}
    if g == "hp_cooling":
        # no fixed season: the damped daily maximum decides (single hot days do not count)
        limit = _num(data.get("cooling_limit"), D.HP_COOLING_LIMIT_C)
        t = wx.t_max_damped if wx.t_max_damped is not None else (wx.t_max if wx.t_max is not None else wx.t_mean + 5)
        if t <= limit:
            return {}
        # the building's heat transfer (kWh per kelvin and day, from the heat demand) also drives
        # the heat gain in summer; surface cooling only covers the cooled share of the area
        heated = _num(data.get("area"), hh.living_area)
        share = min(1.0, _num(data.get("cooling_area"), heated) / max(1.0, heated))
        thermal = heat_demand_per_hdd(hh, data) * share * max(0.0, t - limit)
        return {"hp": thermal / D.HP_COOLING_EER.get(data.get("type"), D.HP_COOLING_EER["hp_air"])}
    if g == "hot_water":
        need = hot_water_need(hh, data, d)
        kind = data.get("type")
        if kind == "solar":  # first setup format: solar with a backup heater
            kind = data.get("backup") or "electric_boiler"
        solar = solar_thermal(hh, data)
        if solar:
            need -= min(need * D.SOLAR_THERMAL_MAX_SHARE, solar_thermal_yield(solar, wx))
        if kind == "electric_boiler":
            return {"house": need / D.ELECTRIC_BOILER_EFFICIENCY}
        if kind == "instant_heater":
            return {"house": need / D.INSTANT_HEATER_EFFICIENCY}
        if kind == "gas":
            return {"gas": need / D.GAS_HOT_WATER_EFFICIENCY}
        if kind in ("heating", "heat_pump"):
            heating = next((h for h in hh.consumers if h.group == "heating" and h.active(d)), None)
            htype = heating.data.get("type") if heating else None
            if htype in D.HEAT_PUMP_TYPES or kind == "heat_pump":
                return {"hp": need / D.heat_pump_cop_hot_water(htype or "hp_air", wx.t_mean)}
            if htype in ("gas_condensing", "gas_old"):
                return {"gas": need / D.BOILER_EFFICIENCY[htype]}
            if htype == "oil":
                return {"oil": need / D.BOILER_EFFICIENCY["oil"]}
            if htype == "district":
                return {"heat": need}
            if htype == "pellets":
                return {"heat": need / D.BOILER_EFFICIENCY["pellets"]}
            return {"house": need}
        return {"house": need}
    if g == "pool":
        start_m, end_m = int(_num(data.get("season_from"), 5)), int(_num(data.get("season_to"), 9))
        in_season = start_m <= d.month <= end_m if start_m <= end_m else (d.month >= start_m or d.month <= end_m)
        if not in_season:
            return {}
        volume = _num(data.get("volume_m3"), 30)
        area = volume / D.POOL_DEPTH_M
        out = {"house": _num(data.get("pump_w"), 500) / 1000 * _num(data.get("pump_hours"), 8)}
        heating = data.get("heating") or "none"
        if heating not in ("none", "solar"):
            target = _num(data.get("target_temp"), 26)
            cover = D.POOL_COVER_FACTOR if data.get("cover", True) else 1.0
            loss = area * D.POOL_LOSS_KWH_PER_M2_K_DAY * cover * max(0.0, target - wx.t_mean)
            gain = (wx.solar or 0.0) * area * D.POOL_SOLAR_ABSORPTION
            heat = max(0.0, loss - gain)
            if heating == "electric":
                out["house"] += heat
            elif heating == "house_heat_pump":
                out["hp"] = heat / D.pool_heat_pump_cop(wx.t_mean)
            else:  # own pool heat pump
                out["house"] += heat / D.pool_heat_pump_cop(wx.t_mean)
        evaporation = D.POOL_EVAPORATION_M_PER_DAY * (0.3 if data.get("cover", True) else 1.0)
        water = area * evaporation
        if d.month == start_m and d.day == 1:
            water += volume * D.POOL_REFILL_SHARE_AT_START
        out["water"] = water
        return out
    if g == "ev":
        series = hh.measured_series(c)
        measured = series.value(d) if series is not None else None
        if measured is not None:  # charged at home, measured by the wallbox
            return {"house": measured}
        km = _num(data.get("km_year"), 12000)
        if data.get("km_week"):
            km = _num(data.get("km_week"), 0) * 52
        kwh_year = km / 100 * _num(data.get("kwh_100km"), D.EV_KWH_PER_100KM) * _num(data.get("home_share"), D.EV_HOME_SHARE)
        kwh_year *= 1 + _num(data.get("losses"), D.EV_CHARGING_LOSS)
        days = data.get("charging_days") or "daily"
        if days == "weekdays":
            if d.weekday() >= 5:
                return {}
            per_day = kwh_year / 261
        elif days == "weekends":
            if d.weekday() < 5:
                return {}
            per_day = kwh_year / 104
        else:
            per_day = kwh_year / 365
        cold = 1 + D.EV_COLD_FACTOR_PER_K * max(0.0, 15 - wx.t_mean)
        return {"house": per_day * cold / 1.08}  # 1.08 ≈ yearly mean of the cold factor
    if g == "cooling":
        limit = _num(data.get("limit_temp"), D.COOLING_LIMIT_C)
        t = wx.t_max if wx.t_max is not None else wx.t_mean + 5
        area = _num(data.get("area"), hh.living_area * 0.4)
        thermal = area * D.COOLING_KWH_PER_M2_K_DAY * max(0.0, t - limit)
        usage = D.COOLING_USAGE.get(data.get("usage") or "normal", 1.0)
        return {"house": thermal / _num(data.get("seer"), D.COOLING_SEER) * usage}
    if g == "pv":
        factor = D.PV_ORIENTATION_FACTOR.get(data.get("orientation") or "south", 1.0)
        yield_kwh = _num(data.get("kwp"), 0) * (wx.solar or 0.0) * factor * D.PV_PERFORMANCE_RATIO
        return {"pv": yield_kwh}
    if g == "other":
        role = {"gas": "gas", "water": "water", "heat_pump": "hp"}.get(data.get("carrier") or "electricity", "house")
        series = hh.measured_series(c)
        measured = series.value(d) if series is not None else None
        if measured is not None:  # real consumption from the Home Assistant sensor
            return {role: measured}
        season = data.get("season") or "all_year"
        if season == "winter" and d.month not in (10, 11, 12, 1, 2, 3):
            return {}
        if season == "summer" and d.month not in (4, 5, 6, 7, 8, 9):
            return {}
        if season == "weekdays" and d.weekday() >= 5:
            return {}
        if data.get("kwh_year"):
            divisor = {"winter": 182, "summer": 183, "weekdays": 261}.get(season, 365)
            kwh = _num(data.get("kwh_year"), 0) / divisor
        else:
            kwh = _num(data.get("watt"), 0) / 1000 * _num(data.get("hours_per_day"), 24)
        return {role: kwh}
    return {}


# ---------------------------------------------------------------------------
# PV self-consumption


def pv_split(load_kwh: float, yield_kwh: float, battery_kwh: float, ev_daytime_kwh: float = 0.0) -> tuple[float, float]:
    """(self-consumption, feed-in) of one day.

    ``ev_daytime_kwh``: part of ``load_kwh`` charged on PV surplus (an e-car charging in daytime);
    it counts fully as daytime load, the rest of the load with ``DAYTIME_LOAD_SHARE``.
    """
    if yield_kwh <= 0:
        return 0.0, 0.0
    direct = min(yield_kwh, float(_daytime(load_kwh, ev_daytime_kwh)))
    surplus = yield_kwh - direct
    night = max(0.0, load_kwh - direct)
    stored = min(battery_kwh * D.BATTERY_USABLE, surplus, night / D.BATTERY_EFFICIENCY)
    return direct + stored * D.BATTERY_EFFICIENCY, max(0.0, surplus - stored)


def _daytime(load, ev_daytime=0.0):
    """Load in PV hours: surplus charging fully, the rest of the load with its daytime share."""
    ev = np.minimum(np.maximum(ev_daytime, 0.0), load)
    return (load - ev) * D.DAYTIME_LOAD_SHARE + ev


def pv_split_array(load, yield_kwh, battery_kwh: float, ev_daytime=0.0):
    """Self-consumption per day (numpy arrays); see ``pv_split``."""
    daytime = _daytime(load, ev_daytime)
    direct = np.minimum(yield_kwh, daytime)
    surplus = yield_kwh - direct
    night = np.maximum(0.0, load - direct)
    stored = np.minimum(np.minimum(battery_kwh * D.BATTERY_USABLE, surplus), night / D.BATTERY_EFFICIENCY)
    return direct + stored * D.BATTERY_EFFICIENCY


def pv_surplus_keys(hh: Household) -> set[str]:
    """E-cars that charge on PV surplus (their load counts fully as daytime load)."""
    return {c.key for c in hh.consumers if c.group == "ev" and c.data.get("pv_surplus")}


def pv_yield(hh: Household, d: date, wx: Wx) -> tuple[float, float]:
    """(PV yield, battery capacity) on day d, (0, 0) without an active PV system."""
    pv = next((c for c in hh.consumers if c.group == "pv" and c.active(d)), None)
    if pv is None:
        return 0.0, 0.0
    return consumer_day(pv, hh, d, wx).get("pv", 0.0), _num(pv.data.get("battery_kwh"), 0)


# ---------------------------------------------------------------------------
# features per meter role


METER_ROLES = ("main", "heat_pump", "gas", "oil", "heat", "water", "feed_in")
# feature key suffix of a consumer's auxiliary energy (heat pump standby and pumps): calibrated with its
# own factor, shown together with the consumer
AUX_SUFFIX = "~aux"


def consumer_key(feature_key: str) -> str:
    """The consumer a feature belongs to (``heating:0~aux`` → ``heating:0``)."""
    return feature_key.split("~", 1)[0]


def hp_metering_on(hh: Household, d: date) -> str:
    """Where heat pump electricity is metered on day d: the heat pump active that day decides
    (an old one via the main meter, a new one with its own meter), else the current one."""
    for c in hh.consumers:
        if c.group == "heating" and c.data.get("type") in D.HEAT_PUMP_TYPES and c.active(d):
            return c.data.get("metering") or "main"
    return hh.hp_metering


def day_features(hh: Household, d: date, wx: Wx) -> dict[str, dict[str, float]]:
    """Per meter role: consumer key → expected value on day d (in the role's energy unit / m³).

    ``main`` includes heat pump electricity when the heat pump is metered through
    it (``main`` or ``submeter``) and carries a negative ``pv`` entry for the
    self-consumed PV energy.
    """
    # the simple settings are part of the key: tests and callers may change them on the fly
    key = (d, wx, len(hh.consumers), hh.persons, hh.living_area, hh.hp_metering, hh.heating_degree_days_year)
    cached = hh._features.get(key)
    if cached is None:
        cached = hh._features[key] = _day_features(hh, d, wx)
    # callers may change the inner dicts
    return {role: dict(values) for role, values in cached.items()}


def _day_features(hh: Household, d: date, wx: Wx) -> dict[str, dict[str, float]]:
    per_consumer = {c.key: consumer_day(c, hh, d, wx) for c in hh.consumers}
    roles: dict[str, dict[str, float]] = {r: {} for r in METER_ROLES}
    hp_in_main = hp_metering_on(hh, d) in ("main", "submeter")
    ev_daytime = 0.0
    for c in hh.consumers:
        values = per_consumer[c.key]
        if c.group == "ev" and c.data.get("pv_surplus") and values.get("house"):
            ev_daytime += values["house"]
        for role, v in values.items():
            key = c.key
            if role == "hp_aux":
                role, key = "hp", c.key + AUX_SUFFIX
            if role == "house":
                roles["main"][key] = roles["main"].get(key, 0.0) + v
            elif role == "hp":
                roles["heat_pump"][key] = roles["heat_pump"].get(key, 0.0) + v
                if hp_in_main:
                    roles["main"][key] = roles["main"].get(key, 0.0) + v
            elif role in ("gas", "oil", "heat", "water"):
                roles[role][key] = roles[role].get(key, 0.0) + v
    pv = next((c for c in hh.consumers if c.group == "pv"), None)
    if pv is not None and per_consumer[pv.key].get("pv"):
        load = sum(roles["main"].values())
        self_use, feed_in = pv_split(load, per_consumer[pv.key]["pv"], _num(pv.data.get("battery_kwh"), 0), ev_daytime)
        roles["main"]["pv"] = -self_use
        roles["feed_in"]["pv"] = feed_in
    return roles


def labels(hh: Household) -> dict[str, Msg]:
    """Display label per consumer key (Msg with code consumer.*), plus ``pv`` and ``rest``."""
    out: dict[str, Msg] = {c.key: c.label if isinstance(c.label, Msg) else Msg("consumer.named", c.label, name=c.label)
                           for c in hh.consumers}
    out["pv"] = Msg("consumer.pv_self_use", "PV self-consumption") if "pv" in out else Msg("consumer.pv_short", "PV")
    out["rest"] = Msg("consumer.rest", "unallocated")
    return out
