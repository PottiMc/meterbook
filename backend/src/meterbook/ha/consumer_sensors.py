"""Measured consumption of household consumers ("other consumers", e-cars) from Home Assistant.

A consumer can name a cumulative sensor (state_class total/total_increasing,
e.g. the energy counter of a smart plug or of a wallbox). Its daily consumption comes from the
recorder's long-term statistics (``change`` per day, kept forever), converted
explicitly to kWh (m³ for water consumers) and stored in ``consumer_day``.
The household model then uses these values instead of the estimate.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import models
from ..domain.consumers import MeasuredSeries
from ..domain.legacy_values import english_setup
from ..messages import Msg, of_exception
from . import settings
from .client import HAClient, HAError
from .units import convert

HISTORY_DAYS = 3650
OVERLAP_DAYS = 3  # re-fetch the last days (HA may still correct them)


@dataclass(frozen=True)
class SensorLink:
    entity_id: str
    unit: str  # target unit: kWh | m³
    name: str
    gas: bool = True  # a volume (m³) may be gas, converted with the calorific value


@dataclass
class RefreshResult:
    days: int = 0
    messages: list[Msg] = field(default_factory=list)


def target_unit(carrier: str | None) -> str:
    return "m³" if carrier == "water" else "kWh"


def links(prop: models.Property) -> list[SensorLink]:
    """Sensors named by the consumers of the property's setup (one link per sensor)."""
    out: dict[str, SensorLink] = {}
    setup = english_setup(prop.setup) or {}
    for o in setup.get("other") or []:
        entity = (o.get("ha_entity") or "").strip()
        if entity and entity not in out:
            out[entity] = SensorLink(entity, target_unit(o.get("carrier")), o.get("name") or entity)
    for ev in setup.get("ev") or []:  # wallbox: energy charged at home
        entity = (ev.get("ha_entity") or "").strip()
        if entity and entity not in out:
            out[entity] = SensorLink(entity, "kWh", ev.get("name") or entity, gas=False)
    return list(out.values())


def _gas_factor(session: Session, prop: models.Property) -> float:
    """kWh per m³ for gas sensors that count volume: from the property's gas meter, else 10."""
    factor = session.scalar(select(models.Meter.energy_factor).where(
        models.Meter.property_id == prop.id, models.Meter.kind == "gas", models.Meter.retired.is_(False)))
    return factor if factor and factor > 1 else 10.0


def _day_of(start, tz: ZoneInfo) -> date:
    when = (datetime.fromtimestamp(start / 1000, tz) if isinstance(start, (int, float))
            else datetime.fromisoformat(str(start)).astimezone(tz))
    return when.date()


def _convert(value: float, sensor_unit: str | None, link: SensorLink, gas_factor: float) -> float | None:
    out = convert(value, sensor_unit, link.unit)
    if out is None and link.unit == "kWh" and link.gas:
        m3 = convert(value, sensor_unit, "m³")  # gas counted in m³
        out = m3 * gas_factor if m3 is not None else None
    return out


def refresh_link(session: Session, client: HAClient, prop: models.Property, link: SensorLink, tz: ZoneInfo,
                 today: date, gas_factor: float) -> int:
    """Fetch and store the daily consumption of one sensor; returns the number of stored days."""
    last = session.scalar(select(func.max(models.ConsumerDay.day)).where(
        models.ConsumerDay.property_id == prop.id, models.ConsumerDay.entity_id == link.entity_id,
        models.ConsumerDay.unit == link.unit))
    first = last - timedelta(days=OVERLAP_DAYS) if last else today - timedelta(days=HISTORY_DAYS)
    sensor_unit = client.state(link.entity_id).get("attributes", {}).get("unit_of_measurement")
    if _convert(1.0, sensor_unit, link, gas_factor) is None:
        raise HAError(Msg("consumer_sensor.unit_mismatch",
                          f"{link.name}: unit “{sensor_unit or 'none'}” cannot be converted to {link.unit}",
                          name=link.name, entity_id=link.entity_id, unit=sensor_unit, target_unit=link.unit))
    start = datetime.combine(first, datetime.min.time(), tz)
    end = datetime.combine(today, datetime.min.time(), tz)
    rows = client.statistics_daily(link.entity_id, start, end, types=("change",))
    if not last:  # first fetch or unit changed: start clean
        session.execute(delete(models.ConsumerDay).where(
            models.ConsumerDay.property_id == prop.id, models.ConsumerDay.entity_id == link.entity_id))
    stored = 0
    for r in rows:
        change = r.get("change")
        if change is None or r.get("start") is None:
            continue
        day = _day_of(r["start"], tz)
        value = _convert(float(change), sensor_unit, link, gas_factor)
        if day >= today or value is None or value < 0:  # today is incomplete; negative = counter reset
            continue
        session.merge(models.ConsumerDay(property_id=prop.id, entity_id=link.entity_id, day=day,
                                         value=round(value, 4), unit=link.unit, fetched_at=datetime.now()))
        stored += 1
    session.commit()
    return stored


def refresh_property(session: Session, prop: models.Property, client: HAClient | None = None) -> RefreshResult:
    """Fetch the measured consumption of every consumer sensor of the property."""
    result = RefreshResult()
    sensor_links = links(prop)
    if not sensor_links:
        return result
    if client is None:
        conn = settings.connection(session, prop)
        if conn is None:
            result.messages.append(Msg("consumer_sensor.not_connected", "Home Assistant is not connected"))
            return result
        with conn.client() as own:
            return refresh_property(session, prop, own)
    try:
        tz = ZoneInfo(settings.get(session, "timezone") or client.config().get("time_zone") or "Europe/Berlin")
    except HAError as exc:
        result.messages.append(of_exception(exc))
        return result
    today = datetime.now(tz).date()
    gas_factor = _gas_factor(session, prop)
    for link in sensor_links:
        try:
            result.days += refresh_link(session, client, prop, link, tz, today, gas_factor)
        except HAError as exc:
            session.rollback()
            cause = of_exception(exc)
            if cause.code.startswith("consumer_sensor."):
                result.messages.append(cause)
            else:
                result.messages.append(Msg("consumer_sensor.error", f"{link.name}: {exc}", name=link.name,
                                           entity_id=link.entity_id, error=str(exc), cause=cause.as_dict()))
    if fill_setup(session, prop):
        session.commit()
    return result


def yearly(days: dict[date, float]) -> float | None:
    """Yearly consumption from the measured days: mean of the last 365 days of data × 365."""
    if len(days) < MeasuredSeries.MIN_DAYS:
        return None
    last = max(days)
    year = [v for d, v in days.items() if (last - d).days < 365]
    return sum(year) / len(year) * 365


def fill_setup(session: Session, prop: models.Property) -> bool:
    """Write the measured yearly consumption into the consumers' details (no own input needed).

    The details stay as fallback for the model if the sensor is removed later.
    Returns whether the setup changed (not committed).
    """
    setup = copy.deepcopy(english_setup(prop.setup) or {})
    values = measured(session, prop.id)
    changed = False
    for o in setup.get("other") or []:
        entity = (o.get("ha_entity") or "").strip()
        kwh = yearly(values.get(entity, {})) if entity else None
        if kwh is None:
            continue
        computed = {"kwh_year": round(kwh, 1), "watt": None, "hours_per_day": None, "season": "all_year"}
        if any(o.get(k) != v for k, v in computed.items()):
            o.update(computed)
            changed = True
    if changed:
        prop.setup = setup
    return changed


def measured(session: Session, property_id: int) -> dict[str, dict[date, float]]:
    """Stored daily values per sensor: entity_id → {day: value}."""
    out: dict[str, dict[date, float]] = {}
    for row in session.execute(select(models.ConsumerDay.entity_id, models.ConsumerDay.day, models.ConsumerDay.value)
                               .where(models.ConsumerDay.property_id == property_id)):
        out.setdefault(row.entity_id, {})[row.day] = row.value
    return out
