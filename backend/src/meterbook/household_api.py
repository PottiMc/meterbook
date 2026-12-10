"""API: detailed household setup (consumers), location, model preview and per-meter model."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import context, models
from .api import MsgRoute, _formula_error, _get, get_session
from .domain.consumers import migrate_v1, parse_setup
from .domain.consumers import labels as consumer_labels
from .domain.formula import FormulaError
from .domain.legacy_values import english_setup
from .domain.periods import Period
from .domain.service import model_role
from .domain.setup import Setup
from .ha import consumer_sensors
from .ha import settings as ha_settings
from .ha.client import HAError
from .messages import Msg, as_msg, fields, join, of_exception
from .weather import providers, store
from .weather.common import round_location

router = APIRouter(prefix="/api", route_class=MsgRoute)


# --- setup schema (version 2) -----------------------------------------------------


class Validity(BaseModel):
    id: str | None = Field(None, max_length=40, description="Stable id of a list entry (keeps keys when others are removed)")
    since: date | None = Field(None, description="Active from (empty = always)")
    until: date | None = Field(None, description="Active until (empty = still active)")


class HouseholdIn(BaseModel):
    persons: int | None = Field(None, ge=1, le=20)
    living_area: float | None = Field(None, gt=0)
    profile: str = Field("average", description="low | average | high")
    homeoffice_days: float = Field(0, ge=0, le=7)
    cooking: str = Field("electric", description="electric | gas")
    water_usage: str = Field("normal", description="low | normal | high")
    kwh_year: float | None = Field(None, description="Own value for the household base load (overrides)")


class Renovation(BaseModel):
    roof: bool = Field(False, description="Roof / top floor ceiling insulated")
    facade: bool = Field(False, description="Facade insulated")
    windows: bool = Field(False, description="Windows replaced")
    basement: bool = Field(False, description="Basement ceiling insulated")


class HeatingIn(Validity):
    type: str = Field(description="hp_air | hp_ground | hp_water | gas_condensing | gas_old | oil | pellets | "
                                  "district | electric_direct | night_storage")
    metering: str = Field("main", description="heat pump: main | submeter | separate")
    area: float | None = Field(None, description="Heated area m² (default: living area)")
    standard: str | None = Field(None, description="unrenovated | partly_renovated | renovated | new_2002 | "
                                                   "new_2016 | kfw55 | kfw40 | passive_house")
    kwh_m2: float | None = Field(None, description="Heat demand kWh/m²·a, e.g. from the energy certificate")
    room_temp: float | None = Field(None, ge=15, le=26)
    heating_limit: float | None = Field(None, ge=10, le=20)
    flow: str = Field("underfloor", description="underfloor | radiator (old choice, see flow_temp)")
    flow_temp: int | None = Field(None, description="Flow temperature 35 | 45 | 55 °C (floor heating ~35)")
    build_year: int | None = Field(None, ge=1800, le=2100, description="Construction year of the house")
    renovation: Renovation = Field(default_factory=lambda: Renovation())
    hp_power_kw: float | None = Field(None, gt=0, le=100, description="Heat pump heating capacity kW at A2/W35")
    scop: float | None = Field(None, gt=1, le=8, description="Seasonal performance factor (JAZ/SCOP)")
    heating_rod: bool = Field(True, description="Electric heating rod covers what the heat pump cannot")
    inverter: bool = Field(True, description="Modulating (inverter) heat pump; on/off units cycle more")
    cooling: bool = Field(False, description="Heat pump also cools in summer")
    cooling_limit: float | None = Field(None, ge=18, le=35, description="Cool on days with a maximum above (°C)")
    cooling_area: float | None = Field(None, description="Cooled area m² (default: heated area)")
    share: float | None = Field(None, gt=0, le=1, description="Share of the heat demand while several heating "
                                                               "systems run at the same time (hybrid); empty = even split")


class SolarThermalIn(BaseModel):
    enabled: bool = False
    area_m2: float = Field(6.0, gt=0, le=200, description="Collector area m²")
    collector: str = Field("flat", description="flat (flat plate) | tube (vacuum tubes)")
    orientation: str = Field("south", description="south | southeast | southwest | east_west | east | west | flat | "
                                                  "north")
    heating_support: bool = Field(False, description="Surplus supports space heating")


class HotWaterIn(Validity):
    type: str = Field(description="heating | heat_pump | electric_boiler | instant_heater | gas | solar")
    usage: str = Field("normal", description="low | normal | high")
    litres_per_person: float | None = Field(None, description="Litres at 45 °C per person and day")
    tank_litres: float | None = Field(None, ge=0, le=5000, description="Hot water tank in litres; 0 = no tank "
                                                                      "(combi boiler); empty = 300 (electric boiler 80)")
    circulation: bool = False
    backup: str | None = Field(None, description="Old type 'solar': backup heater electric_boiler | gas | heating")
    solar_thermal: SolarThermalIn = Field(default_factory=lambda: SolarThermalIn())



class PoolIn(Validity):
    enabled: bool = False
    volume_m3: float = Field(30, gt=0)
    season_from: int = Field(5, ge=1, le=12)
    season_to: int = Field(9, ge=1, le=12)
    pump_w: float = Field(500, ge=0)
    pump_hours: float = Field(8, ge=0, le=24)
    heating: str = Field("none", description="none | heat_pump | electric | solar | house_heat_pump")
    target_temp: float = Field(26, ge=15, le=35)
    cover: bool = True


class EvIn(Validity):
    name: str | None = None
    km_year: float | None = Field(12000, ge=0)
    km_week: float | None = None
    kwh_100km: float = Field(18, gt=0)
    home_share: float = Field(0.8, ge=0, le=1)
    losses: float = Field(0.1, ge=0, le=0.5)
    charging_days: str = Field("daily", description="daily | weekdays | weekends")
    pv_surplus: bool = False
    ha_entity: str | None = Field(None, max_length=200,
                                  description="Home Assistant sensor of the wallbox (cumulative kWh): the energy "
                                              "charged at home; its daily values replace the estimate")


class CoolingIn(Validity):
    enabled: bool = False
    area: float | None = None
    seer: float = Field(5.0, gt=0)
    limit_temp: float = Field(24, ge=18, le=32)
    usage: str = Field("normal", description="rarely | normal | often")


class PvIn(Validity):
    kwp: float = Field(0, ge=0)
    orientation: str = Field("south", description="south | southeast | southwest | east_west | east | west | flat | "
                                                  "north")
    battery_kwh: float = Field(0, ge=0)


class OtherIn(Validity):
    name: str
    kwh_year: float | None = None
    watt: float | None = None
    hours_per_day: float | None = None
    season: str = Field("all_year", description="all_year | winter | summer | weekdays")
    carrier: str = Field("electricity", description="electricity | gas | water | heat_pump")
    ha_entity: str | None = Field(None, max_length=200,
                                  description="Home Assistant sensor with the real consumption (cumulative kWh/m³); "
                                              "its daily values replace the estimate")


class SetupV2(BaseModel):
    """Household setup, version 2. Old German values (wp_luft, sued, …) are accepted and stored in English."""

    version: int = 2
    household: HouseholdIn = Field(default_factory=HouseholdIn)
    heating: list[HeatingIn] = Field(default_factory=list)
    hot_water: list[HotWaterIn] = Field(default_factory=list)
    pool: PoolIn = Field(default_factory=PoolIn)
    ev: list[EvIn] = Field(default_factory=list)
    cooling: CoolingIn = Field(default_factory=CoolingIn)
    pv: PvIn = Field(default_factory=PvIn)
    other: list[OtherIn] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _english_values(cls, data):
        """A setup from an old client (or stored before the rename) may carry the German values."""
        return english_setup(data) if isinstance(data, dict) else data


ENUMS = {
    "heating.type": ["hp_air", "hp_ground", "hp_water", "gas_condensing", "gas_old", "oil", "pellets", "district",
                     "electric_direct", "night_storage"],
    "heating.metering": ["main", "submeter", "separate"],
    "heating.standard": ["unrenovated", "partly_renovated", "renovated", "new_2002", "new_2016", "kfw55", "kfw40",
                         "passive_house"],
    "heating.flow": ["underfloor", "radiator"],
    "hot_water.type": ["heating", "heat_pump", "electric_boiler", "instant_heater", "gas", "solar"],
    "hot_water.usage": ["low", "normal", "high"],
    "hot_water.solar_thermal.collector": ["flat", "tube"],
    "household.profile": ["low", "average", "high"],
    "household.cooking": ["electric", "gas"],
    "household.water_usage": ["low", "normal", "high"],
    "pool.heating": ["none", "heat_pump", "electric", "solar", "house_heat_pump"],
    "ev.charging_days": ["daily", "weekdays", "weekends"],
    "cooling.usage": ["rarely", "normal", "often"],
    "pv.orientation": ["south", "southeast", "southwest", "east_west", "east", "west", "flat", "north"],
    "other.season": ["all_year", "winter", "summer", "weekdays"],
    "other.carrier": ["electricity", "gas", "water", "heat_pump"],
}


def _validate(setup: SetupV2) -> None:
    def check(path: str, value):
        if value is not None and value not in ENUMS[path]:
            raise HTTPException(422, Msg("household.unknown_value", f"{path}: unknown value “{value}”", path=path,
                                         value=value))

    check("household.profile", setup.household.profile)
    check("household.cooking", setup.household.cooking)
    check("household.water_usage", setup.household.water_usage)
    for h in setup.heating:
        check("heating.type", h.type), check("heating.metering", h.metering), check("heating.flow", h.flow)
        check("heating.standard", h.standard)
    for w in setup.hot_water:
        check("hot_water.type", w.type), check("hot_water.usage", w.usage)
        check("hot_water.solar_thermal.collector", w.solar_thermal.collector)
        if w.solar_thermal.orientation not in ENUMS["pv.orientation"]:
            check("pv.orientation", w.solar_thermal.orientation)
    check("pool.heating", setup.pool.heating)
    for ev in setup.ev:
        check("ev.charging_days", ev.charging_days)
    check("cooling.usage", setup.cooling.usage)
    check("pv.orientation", setup.pv.orientation)
    for o in setup.other:
        check("other.season", o.season), check("other.carrier", o.carrier)
    for group in (setup.heating, setup.hot_water, setup.ev, setup.other):
        for item in group:
            if item.since and item.until and item.until < item.since:
                raise HTTPException(422, Msg("household.until_before_since", "“until” is before “since”"))
    seen: set[str] = set()
    for item in [*setup.ev, *setup.other]:  # one sensor counted for two consumers would count twice
        entity = (item.ha_entity or "").strip()
        if entity and entity in seen:
            raise HTTPException(422, Msg("household.sensor_twice", f"Sensor {entity} is linked to two consumers",
                                         entity_id=entity))
        seen.add(entity)


class MeterImpact(BaseModel):
    meter_id: int
    meter_name: str
    kind: str
    unit: str
    role: str | None
    method: str
    year: int
    projected: float | None = Field(None, description="Projected consumption of the current year")
    breakdown: list[dict] = Field(default_factory=list,
                                  description="[{key, label, label_code, label_params, value}] per consumer")


class ConsumerSensorOut(BaseModel):
    entity_id: str
    unit: str = Field(description="kWh | m³")
    days: int = Field(description="Days with a measured value")
    first: date | None
    last: date | None
    last_365: float | None = Field(None, description="Sum of the last 365 days up to the newest value")
    per_day: float | None = Field(None, description="Mean per day over the last 365 days of data")


class PropertySetupOut(BaseModel):
    setup: SetupV2
    latitude: float | None
    longitude: float | None
    temperature_source: str
    temperature_entity: str | None
    weather_provider: str = Field("auto", description="Setting: auto | dwd | open-meteo")
    weather_service: str = Field("dwd", description="Service in use: dwd | open-meteo")
    weather_days: int
    weather_until: date | None
    options: dict[str, list[str]]
    consumer_sensors: list[ConsumerSensorOut] = Field(
        default_factory=list, description="Measured data of the consumer sensors (other consumers)")


class ConsumerSensorRefreshOut(BaseModel):
    days: int
    message: str
    message_code: str | None = None
    message_params: dict[str, Any] | None = None
    sensors: list[ConsumerSensorOut]
    setup: PropertySetupOut = Field(description="The setup after the refresh (yearly values filled in)")


class PropertySetupIn(BaseModel):
    setup: SetupV2 | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    temperature_source: str | None = Field(None, pattern="^(service|dwd|ha)$")  # dwd: legacy for service
    temperature_entity: str | None = None
    weather_provider: str | None = Field(None, pattern="^(auto|dwd|open-meteo)$")


def _as_v2(raw: dict | None, prop: models.Property) -> SetupV2:
    raw = dict(raw or {})
    if raw.get("version") != 2:
        raw = migrate_v1(raw)
    household = dict(raw.get("household") or {})
    raw["household"] = household
    if household.get("persons") is None:
        household["persons"] = prop.household_size
    if household.get("living_area") is None:
        household["living_area"] = prop.living_area
    # property fields have no lower bound: 0 persons or 0 m² mean "not given" (else the page fails)
    if household["persons"] is not None and household["persons"] < 1:
        household["persons"] = None
    if household["living_area"] is not None and household["living_area"] <= 0:
        household["living_area"] = None
    return SetupV2.model_validate(raw)


def _setup_out(session: Session, prop: models.Property) -> PropertySetupOut:
    days = session.scalars(select(models.WeatherDay.day).where(
        models.WeatherDay.property_id == prop.id, models.WeatherDay.kind == "historical")).all()
    return PropertySetupOut(
        setup=_as_v2(prop.setup, prop),
        latitude=prop.latitude, longitude=prop.longitude,
        temperature_source="ha" if prop.temperature_source == "ha" else "service",
        temperature_entity=prop.temperature_entity,
        weather_provider=prop.weather_provider or "auto", weather_service=providers.service_for(prop),
        weather_days=len(set(days)), weather_until=max(days) if days else None, options=ENUMS,
        consumer_sensors=_consumer_sensors(session, prop),
    )


def _consumer_sensors(session: Session, prop: models.Property) -> list[ConsumerSensorOut]:
    values = consumer_sensors.measured(session, prop.id)
    out = []
    for link in consumer_sensors.links(prop):
        days = values.get(link.entity_id, {})
        last = max(days) if days else None
        year = [v for d, v in days.items() if last and (last - d).days < 365]
        out.append(ConsumerSensorOut(
            entity_id=link.entity_id, unit=link.unit, days=len(days), first=min(days) if days else None, last=last,
            last_365=round(sum(year), 2) if len(year) >= 365 else None,
            per_day=round(sum(year) / len(year), 3) if year else None,
        ))
    return out


@router.post("/properties/{property_id}/consumer-sensors/refresh", response_model=ConsumerSensorRefreshOut)
def refresh_consumer_sensors(property_id: int, session: Session = Depends(get_session)):
    """Fetch the daily consumption of the consumer sensors from Home Assistant now."""
    prop = _get(session, models.Property, property_id)
    result = consumer_sensors.refresh_property(session, prop)
    message = join(result.messages, empty=Msg("consumer_sensor.updated", "updated"))
    out = _setup_out(session, prop)
    return ConsumerSensorRefreshOut(days=result.days, message=message, **fields("message", message),
                                    sensors=out.consumer_sensors, setup=out)


def _clear_weather_if_moved(session: Session, prop: models.Property,
                            before: tuple[float | None, float | None, str]) -> None:
    """Stored service data belongs to a location and a service: drop it when one of them changes."""
    if before != (prop.latitude, prop.longitude, providers.service_for(prop)):
        store.clear_service(session, prop)


@router.get("/properties/{property_id}/setup", response_model=PropertySetupOut)
def get_setup(property_id: int, session: Session = Depends(get_session)):
    return _setup_out(session, _get(session, models.Property, property_id))


@router.put("/properties/{property_id}/setup", response_model=PropertySetupOut)
def update_setup(property_id: int, body: PropertySetupIn, session: Session = Depends(get_session)):
    prop = _get(session, models.Property, property_id)
    data = body.model_dump(exclude_unset=True)
    before = (prop.latitude, prop.longitude, providers.service_for(prop))
    if body.setup is not None:
        _validate(body.setup)
        prop.setup = body.setup.model_dump(mode="json")
        if body.setup.household.persons:
            prop.household_size = body.setup.household.persons
        if body.setup.household.living_area:
            prop.living_area = body.setup.household.living_area
    if "latitude" in data or "longitude" in data:
        if (body.latitude is None) != (body.longitude is None):
            raise HTTPException(422, Msg("location.lat_lon_together", "Enter latitude and longitude together"))
        if body.latitude is not None:
            prop.latitude, prop.longitude = round_location(body.latitude, body.longitude)
        else:
            prop.latitude = prop.longitude = None
    if body.temperature_source:
        prop.temperature_source = "ha" if body.temperature_source == "ha" else "service"
    if "temperature_entity" in data:
        prop.temperature_entity = body.temperature_entity or None
    if body.weather_provider:
        prop.weather_provider = body.weather_provider
    _clear_weather_if_moved(session, prop, before)
    consumer_sensors.fill_setup(session, prop)  # consumers with a sensor: yearly value from the measurements
    session.commit()
    return _setup_out(session, prop)


@router.post("/properties/{property_id}/location/from-ha", response_model=PropertySetupOut)
def location_from_ha(property_id: int, session: Session = Depends(get_session)):
    """Take the (rounded) location configured in Home Assistant."""
    prop = _get(session, models.Property, property_id)
    conn = ha_settings.connection(session, prop)
    if conn is None:
        raise HTTPException(409, Msg("ha.not_connected",
                                     "Home Assistant is not connected yet (address and token are missing)"))
    try:
        with conn.client() as client:
            cfg = client.config()
    except HAError as exc:
        raise HTTPException(502, of_exception(exc)) from exc
    if cfg.get("latitude") is None or cfg.get("longitude") is None:
        raise HTTPException(422, Msg("ha.no_location", "Home Assistant has no location configured"))
    before = (prop.latitude, prop.longitude, providers.service_for(prop))
    prop.latitude, prop.longitude = round_location(cfg["latitude"], cfg["longitude"])
    _clear_weather_if_moved(session, prop, before)
    session.commit()
    return _setup_out(session, prop)


def _scaled(parts: dict[str, float], projected: float | None, fixed: set[str] | None = None) -> dict[str, float]:
    """Scale the model's split so that it adds up to the projection (measured + forecast).

    ``fixed``: consumers measured by their own sensor keep their value.
    """
    fixed = fixed or set()
    total = sum(v for k, v in parts.items() if k not in fixed)
    if projected is None or total <= 0 or projected <= 0:
        return parts
    factor = max(0.0, projected - sum(v for k, v in parts.items() if k in fixed)) / total
    return {k: v if k in fixed else v * factor for k, v in parts.items()}


def _label(names: dict[str, str], key: str, role: str | None) -> Msg:
    if key == "pv" and role == "feed_in":
        return Msg("consumer.pv_feed_in", "PV feed-in")
    if key == "submeter":
        return Msg("consumer.submeter", "Submeter (measured)")
    return as_msg(names.get(key, key))


def _breakdown(parts: dict[str, float], names: dict[str, str], role: str | None) -> list[dict]:
    out = []
    for k, v in sorted(parts.items(), key=lambda kv: -abs(kv[1])):
        if abs(v) <= 0.01:
            continue
        label = _label(names, k, role)
        out.append({"key": k, "label": str(label), **fields("label", label), "value": round(v, 2)})
    return out


def _impacts(session: Session, property_id: int, setup_override: SetupV2 | None = None) -> list[MeterImpact]:
    ctx = context.load(session, property_id)
    if setup_override is not None:
        ctx = ctx.private()  # the shared context keeps the saved setup
        prop = ctx.property
        raw = setup_override.model_dump(mode="json")
        # the flat setup decides temperature dependence and the first estimate (meters without history)
        ctx.setup = Setup.from_dict(raw, setup_override.household.persons or prop.household_size,
                                    setup_override.household.living_area or prop.living_area)
        ctx.household = parse_setup(raw, prop.household_size, prop.living_area)
        ctx.household.set_measured(consumer_sensors.measured(session, property_id))
        if ctx.scenarios is None:
            ctx.scenarios = store.weather_inputs(session, prop, ctx.today)
        if ctx.scenarios:
            ctx.household.set_climate(ctx.scenarios.climate_years())
    year = ctx.today.year
    names = consumer_labels(ctx.household) if ctx.household else {}
    out = []
    for m in ctx.meters:
        if m.retired or m.formula:
            continue
        try:
            stats = ctx.statistics(m.key)
        except FormulaError:
            continue
        b = stats.bucket(date(year, 1, 1), date(year, 12, 31), str(year), period=Period.YEAR)
        breakdown = []
        if stats.forecast_method == "model":
            parts = _scaled(stats.forecaster.breakdown(date(year, 1, 1), date(year, 12, 31)),
                            b.projected_consumption if b else None, ctx.household.measured_keys())
            breakdown = _breakdown(parts, names, stats.model_role)
        role = model_role(m, ctx.household) if ctx.household else None
        out.append(MeterImpact(
            meter_id=int(m.key), meter_name=m.name, kind=m.kind.value, unit=m.unit,
            role=role[0] if role else None, method=stats.forecast_method, year=year,
            projected=round(b.projected_consumption, 2) if b else None, breakdown=breakdown,
        ))
    return out


@router.get("/properties/{property_id}/setup/impact", response_model=list[MeterImpact])
def setup_impact(property_id: int, session: Session = Depends(get_session)):
    """Per active meter: method, projected consumption of the year and its split by consumers."""
    _get(session, models.Property, property_id)
    return _impacts(session, property_id)


@router.post("/properties/{property_id}/setup/preview", response_model=list[MeterImpact])
def setup_preview(property_id: int, body: SetupV2, session: Session = Depends(get_session)):
    """Like /setup/impact, but for an unsaved setup (live feedback while editing)."""
    _get(session, models.Property, property_id)
    _validate(body)
    return _impacts(session, property_id, body)


class ConsumerFactor(BaseModel):
    key: str
    label: str
    label_code: str | None = None
    label_params: dict[str, Any] | None = None
    factor: float


class MeterModelDetail(BaseModel):
    meter_id: int
    method: str
    role: str | None
    days: int
    r2: float | None
    mae: float | None
    mean_per_day: float | None = None  # measured mean per day of the fitted periods (scale of mae)
    rest_per_day: float | None
    factors: list[ConsumerFactor]
    breakdown_year: list[dict]


@router.get("/meters/{meter_id}/model", response_model=MeterModelDetail)
def meter_model(meter_id: int, session: Session = Depends(get_session)):
    """How the household model explains this meter: calibrated factors and the split of the year."""
    meter = _get(session, models.Meter, meter_id)
    ctx = context.load(session, meter.property_id)
    try:
        stats = ctx.statistics(str(meter_id))
    except FormulaError as exc:  # virtual meter with a circular, too deep or broken formula
        raise _formula_error(exc) from exc
    cal = stats.calibration
    names = consumer_labels(ctx.household) if ctx.household else {}
    year = ctx.today.year
    breakdown = []
    # same factor for a consumer on every meter: the heat pump's comes from its submeter
    factors = stats.forecaster.consumer_factors() if stats.forecast_method == "model" else (cal.factors if cal else {})
    if stats.forecast_method == "model":
        bucket = stats.bucket(date(year, 1, 1), date(year, 12, 31), str(year), period=Period.YEAR)
        parts = _scaled(stats.forecaster.breakdown(date(year, 1, 1), date(year, 12, 31)),
                        bucket.projected_consumption if bucket else None,
                        ctx.household.measured_keys() if ctx.household else None)
        breakdown = _breakdown(parts, names, stats.model_role)
    return MeterModelDetail(
        meter_id=meter_id, method=stats.forecast_method, role=stats.model_role,
        days=cal.days if cal else 0, r2=round(cal.r2, 3) if cal and cal.r2 is not None else None,
        mae=round(cal.mae, 3) if cal and cal.mae is not None else None,
        mean_per_day=round(cal.mean_actual, 3) if cal and cal.mean_actual is not None else None,
        rest_per_day=round(cal.rest, 3) if cal else None,
        factors=[ConsumerFactor(key=k, label=(label := _label(names, k, stats.model_role)), **fields("label", label),
                                factor=round(v, 3))
                 for k, v in factors.items()],
        breakdown_year=breakdown,
    )
