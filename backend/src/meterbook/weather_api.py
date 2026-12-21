"""API: household setup, location, weather data and forecast models."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import context, models
from .api import MsgRoute, _formula_error, _get, check_query_range, get_session
from .domain.formula import FormulaError
from .domain.setup import temperature_dependent
from .domain.weather_model import hdd
from .ha import settings as ha_settings
from .ha.client import HAError
from .messages import Msg, fields, join, of_exception
from .weather import providers, store
from .weather.common import WeatherError

router = APIRouter(prefix="/api", route_class=MsgRoute)


class WeatherRefreshOut(BaseModel):
    service: str = Field(description="Weather service used: dwd | open-meteo")
    service_days: int = Field(description="Days stored from the weather service")
    ha_days: int
    message: str
    message_code: str | None = None
    message_params: dict[str, Any] | None = None


class WeatherPoint(BaseModel):
    start: date
    end: date
    t_mean: float | None
    t_min: float | None
    t_max: float | None
    t_normal: float | None
    hdd: float | None
    hdd_normal: float | None
    sunshine_h: float | None
    kind: str  # measured | forecast | normal | mixed


class WeatherOut(BaseModel):
    period: str
    points: list[WeatherPoint]
    ha_vs_service: float | None = Field(None, description="Mean difference own sensor − weather service over "
                                                         "common days (°C)")


class MeterModelOut(BaseModel):
    meter_id: int
    forecast_method: str
    temperature_dependent: bool
    reason: str
    reason_code: str | None = None
    reason_params: dict[str, Any] | None = None
    auto_dependent: bool = Field(False, description="What the automatic rule (household setup) would decide")
    auto_reason: str = ""
    auto_reason_code: str | None = None
    auto_reason_params: dict[str, Any] | None = None
    base_temp: float | None = None
    base_load: float | None = None
    per_degree_day: float | None = None
    r2: float | None = None
    days: int | None = None


def refresh_property_weather(session: Session, prop: models.Property) -> WeatherRefreshOut:
    service = providers.service_for(prop)
    service_days = ha_days = 0
    messages: list[Msg] = []
    try:
        service_days = store.refresh_service(session, prop)
    except WeatherError as exc:
        messages.append(of_exception(exc))
    else:
        history = session.scalar(select(models.WeatherDay.day).where(
            models.WeatherDay.property_id == prop.id, models.WeatherDay.source == service,
            models.WeatherDay.kind == "historical").limit(1))
        if prop.latitude is not None and history is None:
            messages.append(Msg("weather.no_history", f"{providers.LABELS[service]} delivered no measurements for "
                                "this location", service=providers.LABELS[service]))
    if prop.temperature_source == "ha" and prop.temperature_entity:
        conn = ha_settings.connection(session, prop)
        if conn is None:
            messages.append(Msg("weather.sensor_not_connected", "Own sensor: Home Assistant is not connected"))
        else:
            try:
                with conn.client() as client:
                    tz = ZoneInfo(client.config().get("time_zone") or "Europe/Berlin")
                    end = datetime.now(tz)
                    rows = client.statistics_daily(prop.temperature_entity, end - timedelta(days=3650), end)
                parsed = []
                for r in rows:
                    if r.get("mean") is None:
                        continue
                    start = r["start"]
                    day = (datetime.fromtimestamp(start / 1000, tz) if isinstance(start, (int, float))
                           else datetime.fromisoformat(start).astimezone(tz)).date()
                    if day < end.date():
                        parsed.append((day, r["mean"], r.get("min"), r.get("max")))
                ha_days = store.store_ha(session, prop, parsed)
            except HAError as exc:
                cause = of_exception(exc)
                messages.append(Msg("weather.sensor_error", f"Own sensor: {exc}", error=str(exc),
                                    cause=cause.as_dict()))
    if prop.latitude is None:
        messages.append(Msg("weather.no_location",
                            "No location set – weather data needs the approximate location"))
    message = join(messages, empty=Msg("weather.updated", "updated"))
    return WeatherRefreshOut(service=service, service_days=service_days, ha_days=ha_days, message=message,
                             **fields("message", message))


@router.post("/properties/{property_id}/weather/refresh", response_model=WeatherRefreshOut)
def refresh_weather(property_id: int, session: Session = Depends(get_session)):
    return refresh_property_weather(session, _get(session, models.Property, property_id))


@router.get("/properties/{property_id}/weather", response_model=WeatherOut)
def weather(property_id: int, period: str = "month", start: date | None = None, end: date | None = None,
            session: Session = Depends(get_session)):
    """Outdoor temperatures per day or month (measured, forecast or normal) incl. degree days."""
    if period not in ("day", "month"):
        raise HTTPException(422, Msg("error.invalid_choice", "period must be one of day, month", field="period",
                                     value=period, allowed="day, month"))
    check_query_range(start, end)
    prop = _get(session, models.Property, property_id)
    today = date.today()
    end = end or date(today.year, 12, 31)
    start = start or (end - timedelta(days=60) if period == "day" else date(end.year - 4, 1, 1))
    temps, normals = store.temperature_sets(session, prop, start, end, today)
    sun = {r.day: r.sunshine_h for r in session.scalars(select(models.WeatherDay).where(
        models.WeatherDay.property_id == prop.id, models.WeatherDay.source == providers.service_for(prop),
        models.WeatherDay.day >= start, models.WeatherDay.day <= end))}
    groups: dict[tuple[date, date], list[date]] = {}
    day = start
    while day <= end:
        if period == "day":
            key = (day, day)
        else:
            first = day.replace(day=1)
            last = (first.replace(year=first.year + first.month // 12, month=first.month % 12 + 1) - timedelta(days=1))
            key = (first, last)
        groups.setdefault(key, []).append(day)
        day += timedelta(days=1)
    points = []
    for (g_start, g_end), days in groups.items():
        ts = [temps[d] for d in days if d in temps]
        ns = [normals[d] for d in days if d in normals]
        kinds = {t.kind for t in ts}
        sunshine = [sun[d] for d in days if sun.get(d) is not None]
        points.append(WeatherPoint(
            start=g_start, end=g_end,
            t_mean=round(sum(t.t_mean for t in ts) / len(ts), 1) if ts else None,
            t_min=None, t_max=None,
            t_normal=round(sum(n.t_mean for n in ns) / len(ns), 1) if ns else None,
            hdd=round(sum(hdd(t.t_mean, 15) for t in ts), 1) if len(ts) == len(days) else None,
            hdd_normal=round(sum(hdd(n.t_mean, 15) for n in ns), 1) if len(ns) == len(days) else None,
            sunshine_h=round(sum(sunshine), 1) if sunshine else None,
            kind=kinds.pop() if len(kinds) == 1 else ("mixed" if kinds else "none"),
        ))
    rows = session.scalars(select(models.WeatherDay).where(
        models.WeatherDay.property_id == prop.id, models.WeatherDay.kind == "historical")).all()
    by_day: dict[date, dict[str, float]] = {}
    for r in rows:
        by_day.setdefault(r.day, {})[r.source] = r.t_mean
    service = providers.service_for(prop)
    diffs = [v["ha"] - v[service] for v in by_day.values() if "ha" in v and service in v]
    return WeatherOut(period=period, points=points,
                      ha_vs_service=round(sum(diffs) / len(diffs), 2) if diffs else None)


@router.get("/meters/{meter_id}/forecast-model", response_model=MeterModelOut)
def forecast_model(meter_id: int, session: Session = Depends(get_session)):
    meter = _get(session, models.Meter, meter_id)
    ctx = context.load(session, meter.property_id)
    try:
        stats = ctx.statistics(str(meter_id))
    except FormulaError as exc:  # virtual meter with a circular, too deep or broken formula
        raise _formula_error(exc) from exc
    auto_dep, auto_reason = temperature_dependent(stats.current, ctx.setup, "auto")
    m = stats.weather_model
    return MeterModelOut(
        meter_id=meter_id, forecast_method=stats.forecast_method, temperature_dependent=stats.sensitive,
        reason=stats.sensitive_reason, auto_dependent=auto_dep, auto_reason=auto_reason,
        **fields("reason", stats.sensitive_reason), **fields("auto_reason", auto_reason),
        base_temp=m.base_temp if m else None, base_load=round(m.intercept, 4) if m else None,
        per_degree_day=round(m.slope, 4) if m else None, r2=round(m.r2, 3) if m else None,
        days=m.days if m else None,
    )
