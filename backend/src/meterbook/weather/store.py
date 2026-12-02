"""Cached daily temperatures per property and long-term daily normals."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import models
from ..domain.weather_model import Temperature
from . import providers

HISTORY_START = date(2015, 1, 1)
FORECAST_DAYS = 10
SETTLED_DAYS = 5  # observations older than this are final; a day still missing then stays missing
NORMAL_WINDOW = 7  # ± days smoothing for daily normals
MIN_COMMON_DAYS = 30  # days with own sensor and weather service needed to estimate the sensor's offset


def _first_needed_day(session: Session, prop: models.Property) -> date:
    first = session.scalar(
        select(func.min(models.Reading.at)).join(models.Meter).where(models.Meter.property_id == prop.id)
    )
    start = first.date() if first else date.today() - timedelta(days=365)
    # at least three years of history for the normals
    return max(HISTORY_START, min(start, date.today() - timedelta(days=3 * 365)))


def clear_service(session: Session, prop: models.Property) -> None:
    """Drop the stored data of the weather services (after a change of location or service); the
    next refresh fetches it again."""
    session.execute(delete(models.WeatherDay).where(models.WeatherDay.property_id == prop.id,
                                                    models.WeatherDay.source.in_(tuple(providers.SERVICES))))
    for service in providers.SERVICES:
        row = session.get(models.Setting, _checked_key(prop, service))
        if row is not None:
            session.delete(row)


def refresh_service(session: Session, prop: models.Property, today: date | None = None) -> int:
    """Fetch missing historical days and the current forecast from the property's weather service.

    Returns the number of stored days.
    """
    if prop.latitude is None or prop.longitude is None:
        return 0
    today = today or date.today()
    service = providers.service_for(prop)
    recent = today - timedelta(days=providers.refresh_days(service))
    existing = set(session.scalars(
        select(models.WeatherDay.day).where(models.WeatherDay.property_id == prop.id,
                                            models.WeatherDay.source == service,
                                            models.WeatherDay.kind == "historical",
                                            models.WeatherDay.solar_kwh_m2.is_not(None))
    ))
    start = _first_needed_day(session, prop)
    # days the service could not deliver in an earlier full fetch (station outage, no solar values)
    # are not asked for again: otherwise every refresh would download all years once more
    checked = _checked_range(session, prop, service)
    settled = checked[1] - timedelta(days=SETTLED_DAYS) if checked else None

    def needed(d: date) -> bool:
        return d not in existing and not (checked and settled and checked[0] <= d < settled)

    missing = [start + timedelta(days=i) for i in range((today - start).days) if needed(start + timedelta(days=i))]
    fetch_from = min(min(missing) if missing else today, recent)
    days = providers.fetch(service, prop.latitude, prop.longitude, fetch_from, today + timedelta(days=FORECAST_DAYS))
    covered_from = checked[0] if checked and checked[0] <= fetch_from <= checked[1] + timedelta(days=1) else fetch_from
    _set_checked_range(session, prop, service, covered_from, today)
    session.execute(delete(models.WeatherDay).where(
        models.WeatherDay.property_id == prop.id, models.WeatherDay.source == service,
        (models.WeatherDay.kind == "forecast") | (models.WeatherDay.day >= recent),
    ))
    stored = 0
    for w in days:
        if w.day in existing and w.day < recent:
            continue
        kind = "historical" if w.day < today and w.kind == "historical" else "forecast"
        session.merge(models.WeatherDay(property_id=prop.id, day=w.day, source=service, kind=kind,
                                        t_mean=round(w.t_mean, 2), t_min=w.t_min, t_max=w.t_max,
                                        sunshine_h=w.sunshine_h, solar_kwh_m2=w.solar_kwh_m2,
                                        fetched_at=datetime.now()))
        stored += 1
    session.commit()
    return stored


def _checked_key(prop: models.Property, service: str) -> str:
    return f"weather.{service}_checked.{prop.id}"


def _checked_range(session: Session, prop: models.Property, service: str) -> tuple[date, date] | None:
    """Days already requested from the service in full (first, last), see ``refresh_service``."""
    row = session.get(models.Setting, _checked_key(prop, service))
    try:
        first, last = (row.value or "").split("/") if row else ("", "")
        return date.fromisoformat(first), date.fromisoformat(last)
    except ValueError:
        return None


def _set_checked_range(session: Session, prop: models.Property, service: str, first: date, last: date) -> None:
    session.merge(models.Setting(key=_checked_key(prop, service), value=f"{first.isoformat()}/{last.isoformat()}"))


def _rows(session: Session, prop: models.Property) -> list[models.WeatherDay]:
    """Stored days of the property's current weather service and of the own sensor."""
    return list(session.scalars(select(models.WeatherDay).where(
        models.WeatherDay.property_id == prop.id,
        models.WeatherDay.source.in_((providers.service_for(prop), "ha")))))


def ha_offset(service: dict[date, float], ha: dict[date, float]) -> float:
    """Mean difference own sensor − weather service over the common days (0 with fewer than
    MIN_COMMON_DAYS).

    A sensor on a house wall reads warmer than the weather station or grid cell. Calibrated on the
    sensor but forecast with the service's values (forecast, past years, normals), every forecast
    would be biased.
    """
    diffs = [t - service[d] for d, t in ha.items() if d in service]
    return sum(diffs) / len(diffs) if len(diffs) >= MIN_COMMON_DAYS else 0.0


def weather_inputs(session: Session, prop: models.Property, today: date | None = None):
    """Weather for the household model: measured days, forecast days and complete past years."""
    from ..domain.consumers import Wx
    from ..domain.household_model import WeatherScenarios

    today = today or date.today()
    rows = _rows(session, prop)
    scen = WeatherScenarios()
    service: dict[date, models.WeatherDay] = {}
    forecast: list[models.WeatherDay] = []
    ha_temp: dict[date, float] = {}
    for r in rows:
        if r.source == "ha":
            if r.kind == "historical":
                ha_temp[r.day] = r.t_mean
        elif r.kind == "forecast" and r.day >= today:
            forecast.append(r)
        elif r.kind == "historical" and r.day < today:
            service[r.day] = r
    prefer_ha = prop.temperature_source == "ha"
    # the model is calibrated on the own sensor; forecast and past years (weather service) get its offset
    offset = ha_offset({d: r.t_mean for d, r in service.items()}, ha_temp) if prefer_ha else 0.0
    for r in forecast:
        scen.forecast[r.day] = Wx(r.t_mean + offset, r.t_min, r.t_max, r.solar_kwh_m2, r.sunshine_h)
    by_year: dict[int, dict[tuple[int, int], Wx]] = {}
    for d, r in service.items():
        t = ha_temp.get(d, r.t_mean + offset) if prefer_ha else r.t_mean
        wx = Wx(t, r.t_min, r.t_max, r.solar_kwh_m2, r.sunshine_h)
        scen.measured[d] = wx
        by_year.setdefault(d.year, {})[(d.month, d.day)] = Wx(r.t_mean + offset, r.t_min, r.t_max,
                                                               r.solar_kwh_m2, r.sunshine_h)
    scen.years = {y: v for y, v in by_year.items() if len(v) >= 360}
    return scen.with_damping()


def store_ha(session: Session, prop: models.Property, rows: list[tuple[date, float, float | None, float | None]]) -> int:
    for day, mean, low, high in rows:
        session.merge(models.WeatherDay(property_id=prop.id, day=day, source="ha", kind="historical",
                                        t_mean=round(mean, 2), t_min=low, t_max=high, fetched_at=datetime.now()))
    session.commit()
    return len(rows)


def temperatures(session: Session, prop: models.Property, start: date, end: date,
                 today: date | None = None) -> dict[date, Temperature]:
    """Daily temperatures for [start, end]: measured, forecast, else the long-term normal."""
    return temperature_sets(session, prop, start, end, today)[0]


def temperature_sets(session: Session, prop: models.Property, start: date, end: date,
                     today: date | None = None) -> tuple[dict[date, Temperature], dict[date, Temperature]]:
    """(daily temperatures, long-term normals) for [start, end]."""
    today = today or date.today()
    rows = _rows(session, prop)
    if not rows:
        return {}, {}
    prefer_ha = prop.temperature_source == "ha"
    measured: dict[date, float] = {}
    forecast: dict[date, float] = {}
    service_history: dict[date, float] = {}
    for r in rows:
        if r.kind == "forecast":
            if r.day >= today:
                forecast[r.day] = r.t_mean
            continue
        if r.source != "ha":
            service_history[r.day] = r.t_mean
        if r.source == "ha" and prefer_ha:
            measured[r.day] = r.t_mean
        elif r.source != "ha" and (not prefer_ha or r.day not in measured):
            measured.setdefault(r.day, r.t_mean)
    sensor_offset = 0.0
    if prefer_ha:  # HA values win where both exist
        ha = {r.day: r.t_mean for r in rows if r.source == "ha" and r.kind == "historical"}
        sensor_offset = ha_offset(service_history, ha)
        # the service's values (gaps of the sensor, forecast, normals) on the sensor's level
        measured = {d: t + sensor_offset for d, t in measured.items()}
        forecast = {d: t + sensor_offset for d, t in forecast.items()}
        measured.update(ha)

    by_doy: dict[int, list[float]] = defaultdict(list)
    for d, t in service_history.items():
        by_doy[min(d.timetuple().tm_yday, 365)].append(t)

    by_day_of_year: dict[int, Temperature | None] = {}

    def normal_of(doy: int) -> Temperature | None:
        values = []
        for offset in range(-NORMAL_WINDOW, NORMAL_WINDOW + 1):
            values.extend(by_doy.get((doy - 1 + offset) % 365 + 1, []))
        if len(values) < 10:
            return None
        mean = sum(values) / len(values)
        std = math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))
        return Temperature(mean + sensor_offset, "normal", std)

    def normal(d: date) -> Temperature | None:
        # the same 365 values for every year of the range
        doy = min(d.timetuple().tm_yday, 365)
        if doy not in by_day_of_year:
            by_day_of_year[doy] = normal_of(doy)
        return by_day_of_year[doy]

    out: dict[date, Temperature] = {}
    normals: dict[date, Temperature] = {}
    day = start
    while day <= end:
        n = normal(day)
        if n is not None:
            normals[day] = n
        if day < today and day in measured:
            out[day] = Temperature(measured[day], "measured")
        elif day in forecast:
            horizon = (day - today).days
            out[day] = Temperature(forecast[day], "forecast", 1.0 + 0.3 * horizon)
        elif n is not None:
            out[day] = n
        day += timedelta(days=1)
    return out, normals
