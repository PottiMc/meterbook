"""Publish Meterbook values as sensors in Home Assistant.

Uses ``POST /api/states``: the sensors appear immediately, keep their history in
the recorder and are refreshed after every pull and periodically (states set
this way do not survive a Home Assistant restart until the next refresh).

Entity ids and names are English (``sensor.meterbook_<meter>_<id>_consumption_year``); older
versions pushed German ones (``…_verbrauch_jahr``), see ``domain/legacy_values.HA_ENTITY_SUFFIX``.
"""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import context, models
from ..instance import display_name, ha_prefix
from ..domain.formula import FormulaError
from ..domain.model import Direction
from ..domain.periods import Period
from ..messages import Msg, of_exception
from .client import HAClient, HAError

DEVICE_CLASS = {
    "electricity": "energy",
    "electricity_feed_in": "energy",
    "heat_pump": "energy",
    "heat": "energy",
    "gas": "gas",
    "water_cold": "water",
    "water_hot": "water",
}

STATE_CLASS = {
    Direction.RISING: "total_increasing",
    Direction.FALLING: "total",
    Direction.INDIVIDUAL: "measurement",
}


def slug(text: str, fallback: str = "meter") -> str:
    text = unicodedata.normalize("NFKD", text.replace("ß", "ss")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or fallback


def sensors_for_property(session: Session, property_id: int, today: date | None = None) -> list[tuple[str, object, dict]]:
    """(entity_id, state, attributes) for every active meter of the property."""
    today = today or date.today()
    ctx = context.load(session, property_id, today)
    meters = ctx.meters
    prop = ctx.property
    currency = prop.currency if prop else "EUR"
    out: list[tuple[str, object, dict]] = []
    for m in meters:
        if m.retired:
            continue
        try:
            stats = ctx.statistics(m.key)
        except FormulaError:
            continue
        base = f"sensor.{ha_prefix()}_{slug(m.name)}_{m.key}"
        common = {"meterbook_meter_id": int(m.key), "attribution": display_name()}
        if not m.formula and m.readings:
            last = max(m.readings, key=lambda r: r.at)
            attrs = common | {
                "friendly_name": f"{m.name} reading",
                "unit_of_measurement": m.unit,
                # total_increasing makes Home Assistant read every drop as a meter reset; a level gauge
                # (falling) goes up and down, a meter with individual readings is no counter at all
                "state_class": STATE_CLASS.get(m.direction, "total"),
                "last_reading": last.at.isoformat(),
            }
            if DEVICE_CLASS.get(m.kind.value) and m.direction != Direction.INDIVIDUAL:
                attrs["device_class"] = DEVICE_CLASS[m.kind.value]
            out.append((f"{base}_reading", round(last.value, 4), attrs))
        b = stats.bucket(date(today.year, 1, 1), date(today.year, 12, 31), str(today.year), period=Period.YEAR)
        if b is None:
            continue
        unit = "" if stats.is_ratio else m.unit
        out.append((f"{base}_consumption_year", round(b.consumption, 3),
                    common | {"friendly_name": f"{m.name} consumption {today.year}", "unit_of_measurement": unit,
                              "projected": round(b.projected_consumption, 3),
                              "change_pct": round(b.change_pct, 1) if b.change_pct is not None else None}))
        out.append((f"{base}_projection_year", round(b.projected_consumption, 3),
                    common | {"friendly_name": f"{m.name} projection {today.year}", "unit_of_measurement": unit,
                              "low": round(b.consumption + b.forecast_low, 3),
                              "high": round(b.consumption + b.forecast_high, 3)}))
        if stats.is_ratio or not m.costs_enabled:
            continue
        money = {"unit_of_measurement": currency, "device_class": "monetary"}
        out.append((f"{base}_costs_year", round(b.costs.total, 2),
                    common | money | {"friendly_name": f"{m.name} costs {today.year}"}))
        out.append((f"{base}_costs_projection", round(b.projected_costs, 2),
                    common | money | {"friendly_name": f"{m.name} costs projection {today.year}"}))
        if b.balance is not None:
            out.append((f"{base}_advance_balance", round(b.balance, 2),
                        common | money | {"friendly_name": f"{m.name} advance balance (+ still owed to you)" if b.feed_in
                                          else f"{m.name} advance balance (+ refund)",
                                          "advances_paid": round(b.advances_paid, 2),
                                          "advances_total": round(b.advances_total, 2)}))
        if b.recommended_advance is not None:
            out.append((f"{base}_recommended_advance", round(b.recommended_advance, 2),
                        common | money | {"friendly_name": f"{m.name} expected payout" if b.feed_in
                                          else f"{m.name} recommended advance",
                                          "current_advance": b.advance_amount}))
        if b.recommended_waste_water_advance is not None:
            out.append((f"{base}_recommended_waste_water_advance", round(b.recommended_waste_water_advance, 2),
                        common | money | {"friendly_name": f"{m.name} recommended waste water advance",
                                          "current_advance": b.waste_water_advance_amount}))
    review = session.scalar(
        select(func.count(models.Reading.id))
        .join(models.Meter)
        .where(models.Meter.property_id == property_id, models.Reading.status == "review")
    )
    out.append((f"sensor.{ha_prefix()}_{slug(prop.title if prop else '', 'property')}_review", review or 0,
                {"friendly_name": f"{display_name()} review", "unit_of_measurement": "values",
                 "icon": "mdi:clipboard-check-outline", "attribution": display_name()}))
    return out


def _finite(value: object) -> object:
    """NaN/inf are no JSON: Home Assistant would reject the whole request."""
    return None if isinstance(value, float) and not math.isfinite(value) else value


def push_all(session: Session, client: HAClient, property_ids: list[int] | None = None) -> tuple[int, list[Msg]]:
    """Push the sensors of all properties (or of ``property_ids``: those using this instance). Returns (count, errors)."""
    count, errors = 0, []
    query = select(models.Property.id)
    if property_ids is not None:
        query = query.where(models.Property.id.in_(property_ids))
    for prop_id in session.scalars(query):
        for entity_id, state, attrs in sensors_for_property(session, prop_id):
            state = _finite(state)
            attrs = {k: _finite(v) for k, v in attrs.items()}
            try:
                client.set_state(entity_id, "unknown" if state is None else state, attrs)
                count += 1
            except HAError as exc:
                errors.append(of_exception(exc))
    return count, errors
