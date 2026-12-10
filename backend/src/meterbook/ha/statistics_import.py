"""Daily consumption and costs as long-term statistics of Home Assistant.

Every active meter becomes an external statistic (``meterbook:meter_<id>_consumption``, and
``…_costs`` with contracts) that the energy dashboard can use, including the years before Home
Assistant was there: the whole history is sent, one row per day at local midnight with the running
total. Rows with the same start replace the earlier ones, so a corrected reading or a later import
fixes the statistics on the next run.

The sensors from push.py hold the current values; these statistics hold the history.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from .. import context, models
from ..instance import display_name, ha_prefix
from ..domain.formula import FormulaError
from ..messages import Msg, of_exception
from . import settings
from .client import HAClient, HAError
from .units import _normalize

log = logging.getLogger("meterbook.ha")

# statistics source: "meterbook", or "meterbook_beta" for the beta instance (see meterbook.instance)
CHUNK = 2000  # rows per command (years of daily rows in a few messages)

# Home Assistant's spelling and unit class of the meter units (others go without unit class)
HA_UNITS = {
    "wh": ("Wh", "energy"), "kwh": ("kWh", "energy"), "mwh": ("MWh", "energy"), "gwh": ("GWh", "energy"),
    "mj": ("MJ", "energy"), "gj": ("GJ", "energy"),
    "m³": ("m³", "volume"), "m3": ("m³", "volume"), "l": ("L", "volume"), "liter": ("L", "volume"),
    "litre": ("L", "volume"),
}


@dataclass
class StatisticSeries:
    statistic_id: str
    name: str
    unit: str | None
    unit_class: str | None
    days: dict[date, float]  # value of each day (a running total is built from it)
    meter_id: int


@dataclass
class ImportResult:
    property_id: int
    statistics: list[str] = field(default_factory=list)
    rows: int = 0
    errors: list[Msg] = field(default_factory=list)


def statistic_id(meter_id: int, what: str) -> str:
    return f"{ha_prefix()}:meter_{meter_id}_{what}"


def series_for_property(session: Session, property_id: int, today: date) -> list[StatisticSeries]:
    ctx = context.load(session, property_id, today)
    currency = ctx.property.currency if ctx.property else "EUR"
    out: list[StatisticSeries] = []
    for m in ctx.meters:
        if m.retired:
            continue  # its readings are part of its successor's statistics
        try:
            stats = ctx.statistics(m.key)
        except FormulaError:
            continue
        if stats.is_ratio or stats.first is None or stats.last is None:
            continue
        unit, unit_class = HA_UNITS.get(_normalize(m.unit), (m.unit or None, None))
        last = min(stats.last, today)
        days: dict[date, float] = {}
        day = stats.first
        while day <= last:
            days[day] = stats.series.values.get(day, 0.0)
            day += timedelta(days=1)
        meter_id = int(m.key)
        out.append(StatisticSeries(statistic_id(meter_id, "consumption"), f"{m.name} ({display_name()})", unit, unit_class,
                                   days, meter_id))
        if m.costs_enabled:
            costs = {d: v for d, v in stats.daily_costs().items() if d <= last}
            if costs:
                out.append(StatisticSeries(statistic_id(meter_id, "costs"), f"{m.name} costs ({display_name()})", currency,
                                           None, costs, meter_id))
    return out


def metadata(series: StatisticSeries, legacy: bool = False) -> dict:
    meta = {"source": ha_prefix(), "statistic_id": series.statistic_id, "name": series.name,
            "unit_of_measurement": series.unit, "has_sum": True}
    if legacy:  # Home Assistant before 2025.4
        meta["has_mean"] = False
    else:
        meta["mean_type"] = 0  # no mean
        # always given (None for costs and unknown units): Home Assistant warns when it is missing
        meta["unit_class"] = series.unit_class
    return meta


def rows(series: StatisticSeries, tz: ZoneInfo) -> list[dict]:
    total = 0.0
    out = []
    for day in sorted(series.days):
        total += series.days[day]
        start = datetime.combine(day, datetime.min.time(), tzinfo=tz)
        out.append({"start": start.isoformat(), "sum": round(total, 6), "state": round(total, 6)})
    return out


def _legacy_format(reply: dict) -> bool:
    """The error of an older Home Assistant that does not know ``mean_type``/``unit_class`` yet."""
    message = str((reply.get("error") or {}).get("message", ""))
    return "mean_type" in message or "unit_class" in message or "has_mean" in message


def _send(client: HAClient, batches: list[tuple[StatisticSeries, list[dict]]], legacy: bool) -> list[dict]:
    return client.import_statistics([(metadata(s, legacy), part) for s, part in batches])


def import_property(session: Session, client: HAClient, prop: models.Property, tz: ZoneInfo,
                    today: date) -> ImportResult:
    result = ImportResult(prop.id)
    batches: list[tuple[StatisticSeries, list[dict]]] = []
    for series in series_for_property(session, prop.id, today):
        all_rows = rows(series, tz)
        batches.extend((series, all_rows[i:i + CHUNK]) for i in range(0, len(all_rows), CHUNK))
    if not batches:
        return result
    try:
        replies = _send(client, batches, legacy=False)
        if any(not r.get("success") and _legacy_format(r) for r in replies):
            replies = _send(client, batches, legacy=True)
    except HAError as exc:
        result.errors.append(of_exception(exc))
        return result
    done: set[str] = set()
    for (series, part), reply in zip(batches, replies):
        if reply.get("success"):
            done.add(series.statistic_id)
            result.rows += len(part)
        else:
            error = str((reply.get("error") or {}).get("message", "unknown"))
            result.errors.append(Msg("ha.statistics_import_failed",
                                     f"Statistics {series.statistic_id} could not be written: {error}",
                                     statistic=series.statistic_id, error=error))
    result.statistics = sorted(done)
    return result


def _state(session: Session) -> dict:
    try:
        state = json.loads(settings.get(session, "statistics_state") or "{}")
    except ValueError:
        return {}
    return state if isinstance(state, dict) else {}


def due(session: Session, prop: models.Property, now_local: datetime) -> bool:
    """Once a day, after the pull time (the day's values are in then)."""
    if now_local.time() < settings.pull_time(session):
        return False
    return _state(session).get(str(prop.id)) != now_local.date().isoformat()


def run(session: Session, client: HAClient, props: list[models.Property], tz: ZoneInfo, now_local: datetime,
        force: bool = False) -> list[ImportResult]:
    """Import the statistics of ``props`` (all using ``client``'s instance) when due, or now with ``force``."""
    results = []
    state = _state(session)
    for prop in props:
        if not force and not due(session, prop, now_local):
            continue
        result = import_property(session, client, prop, tz, now_local.date())
        results.append(result)
        # also after a failure: the next attempt follows tomorrow (or on request), not every few minutes
        state[str(prop.id)] = now_local.date().isoformat()
        if result.errors:
            log.warning("Statistics of property %s: %s", prop.id, "; ".join(map(str, result.errors[:3])))
    if results:
        settings.put(session, "statistics_state", json.dumps(state))
        session.commit()
    return results
