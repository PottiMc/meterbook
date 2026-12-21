"""REST API."""

from __future__ import annotations

import json
import math
import os
import re
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import backup, context, models, repository
from .db import data_dir
from .domain.costs import DayCost
from .domain.formula import FormulaError
from .domain.formula import parse as parse_formula
from .domain import countries
from .domain.model import EXTRA_REGISTERS, Direction, MeterKind, Register
from .domain.units import PRICE_UNITS
from .domain import reminder_dates
from .domain.periods import Period
from .domain.service import Bucket, MeterStatistics
from .importers import ehwplus
from .ha.units import convert
from .messages import Msg, codes, fields, of_exception
from .security import read_upload
from .weather import store as weather_store
from .schemas import (
    ReadingBatchIn,
    ReadingBatchResult,
    WeatherModelOut,
    YearEstimateOut,
    BucketException,
    AdvancePaymentOut,
    BucketOut,
    ExceptionIn,
    ExceptionOut,
    RoomIn,
    RoomKindStats,
    RoomOut,
    RoomStatisticsOut,
    HeatmapMonth,
    HeatmapOut,
    HeatmapYear,
    ImportMergeStats,
    ImportSummary,
    OverviewMeterOut,
    PropertyIn,
    ContractIn,
    ContractOut,
    CostsOut,
    ImportCommitIn,
    ImportCommitOut,
    ImportPreviewContract,
    ImportPreviewMeter,
    ImportPreviewOut,
    MeterIn,
    MeterOut,
    MeterPatch,
    PropertyOut,
    ReadingIn,
    ReadingOut,
    ReadingPatch,
    StatisticsOut,
    message_codes,
)


class MsgRoute(APIRoute):
    """Errors raised with a :class:`Msg` answer ``{"detail": <fallback text>, "detail_code", "detail_params"}``.

    ``detail`` stays a plain string so that clients reading only ``detail`` keep showing a text;
    the code and params let the frontend show the message in the user's language.
    """

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route(request: Request) -> Response:
            try:
                return await handler(request)
            except HTTPException as exc:
                if not isinstance(exc.detail, Msg):
                    raise
                return JSONResponse({"detail": str(exc.detail), **fields("detail", exc.detail)},
                                    status_code=exc.status_code, headers=exc.headers)

        return route


router = APIRouter(prefix="/api", route_class=MsgRoute)


def get_session(request: Request):
    yield from request.app.state.db.session()


def _r(value: float | None, digits: int) -> float | None:
    return round(value, digits) if value is not None else None


KINDS = {k.value for k in MeterKind}
DIRECTIONS = {d.value for d in Direction}
READING_STATUSES = ("valid", "review", "rejected")
# Dates outside this range are typos (01.01.0202, 9999); far-off dates also overflow the day-by-day series.
EARLIEST = date(1900, 1, 1)


# labels of the fields named in error messages (the frontend translates the field key)
DATE_FIELDS = {"start": "Start", "end": "End", "at": "Time", "contract_start": "Contract start",
               "contract_end": "Contract end"}


def _check_date(value: date | None, field: str, future_days: int = 366) -> None:
    """``field`` is one of DATE_FIELDS."""
    if value is None:
        return
    day = value.date() if isinstance(value, datetime) else value
    if day < EARLIEST or day > date.today() + timedelta(days=future_days):
        raise HTTPException(422, Msg("error.date_out_of_range",
                                     f"{DATE_FIELDS.get(field, field)}: date {day:%Y-%m-%d} is outside the possible "
                                     "range", field=field, date=day))


# how far ahead statistics and weather may be asked for (forecasts reach into the next years)
QUERY_FUTURE_DAYS = 366 * 10


def check_query_range(start: date | None, end: date | None) -> None:
    """``start``/``end`` of a statistics query: within the possible range (the series run day by day)."""
    _check_date(start, "start", future_days=QUERY_FUTURE_DAYS)
    _check_date(end, "end", future_days=QUERY_FUTURE_DAYS)


def _invalid_choice(field: str, value, allowed) -> HTTPException:
    options = ", ".join(sorted(allowed))
    return HTTPException(422, Msg("error.invalid_choice", f"{field} must be one of {options}",
                                  field=field, value=value, allowed=options))


def _check_not_null(model, data: dict) -> None:
    """PATCH bodies may send null; for columns that cannot be empty that is a client error, not a crash."""
    for key, value in data.items():
        column = model.__table__.columns.get(key)
        if value is None and column is not None and not column.nullable:
            raise HTTPException(422, Msg("error.not_null", f"{key} must not be empty", field=key))


# what a model is called in messages (code param ``entity``; the frontend translates it)
ENTITIES = {
    models.Property: ("property", "Property"),
    models.Meter: ("meter", "Meter"),
    models.Contract: ("contract", "Contract"),
    models.Reading: ("reading", "Reading"),
    models.Room: ("room", "Room"),
    models.ExceptionPeriod: ("exception", "Exception period"),
}


def not_found(model, obj_id: int) -> HTTPException:
    entity, label = ENTITIES.get(model, ("other", "Entry"))
    return HTTPException(404, Msg("error.not_found", f"{label} {obj_id} not found", entity=entity, id=obj_id))


def _get(session: Session, model, obj_id: int):
    obj = session.get(model, obj_id)
    if obj is None:
        raise not_found(model, obj_id)
    return obj


# --- properties -----------------------------------------------------------


@router.get("/countries")
def list_countries():
    """Country profiles: usual tax rates, price units and contract fields per country (see domain/countries.py)."""
    data = countries.all_profiles()
    return {"profiles": data.profiles, "generic": data.generic}


def _country(value: str | None) -> str | None:
    code = (value or "").strip().upper()
    if not code:
        return None
    if code == "UK":
        code = "GB"
    if not re.fullmatch(r"[A-Z]{2}", code):
        raise HTTPException(422, Msg("property.country_invalid", "The country must be a two-letter code (ISO 3166)",
                                     value=value))
    return code


@router.get("/properties", response_model=list[PropertyOut])
def list_properties(session: Session = Depends(get_session)):
    return session.scalars(select(models.Property).order_by(models.Property.id)).all()


@router.post("/properties", response_model=PropertyOut, status_code=201)
def create_property(body: PropertyIn, session: Session = Depends(get_session)):
    data = body.model_dump()
    data["country"] = _country(data.get("country"))
    prop = models.Property(source="manual", **data)
    session.add(prop)
    session.commit()
    return prop


@router.get("/properties/{property_id}", response_model=PropertyOut)
def get_property(property_id: int, session: Session = Depends(get_session)):
    return _get(session, models.Property, property_id)


@router.put("/properties/{property_id}", response_model=PropertyOut)
def update_property(property_id: int, body: PropertyIn, session: Session = Depends(get_session)):
    prop = _get(session, models.Property, property_id)
    data = body.model_dump()
    data["country"] = _country(data.get("country"))
    for key, value in data.items():
        setattr(prop, key, value)
    session.commit()
    return prop


@router.get("/properties/{property_id}/overview", response_model=list[OverviewMeterOut])
def property_overview(property_id: int, session: Session = Depends(get_session)):
    """Current year to date, change vs. same span last year and projection per active meter."""
    prop = _get(session, models.Property, property_id)
    ctx = context.load(session, property_id)
    today = ctx.today
    out: list[OverviewMeterOut] = []
    for m in ctx.meters:
        if m.retired:
            continue
        try:
            stats = ctx.statistics(m.key)
        except FormulaError:
            continue
        b = stats.bucket(date(today.year, 1, 1), date(today.year, 12, 31), str(today.year), period=Period.YEAR)
        if b is None:
            continue
        low, high = _cost_range(b)
        months, states, previous = [], [], []
        for month in range(1, 13):
            m_start = date(today.year, month, 1)
            m_end = date(today.year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
            mb = stats.bucket(m_start, m_end, "m")
            months.append(_r(mb.projected_consumption, 3) if mb else None)
            if mb is None:
                states.append("none")
            elif mb.data_start is None:
                states.append("forecast")
            elif mb.forecast_consumption or not mb.complete:
                states.append("partial")
            else:
                states.append("actual")
            pb = stats.bucket(m_start.replace(year=today.year - 1), m_end.replace(year=today.year - 1), "p")
            previous.append(_r(pb.consumption, 3) if pb and pb.data_start else None)
        out.append(
            OverviewMeterOut(
                meter_id=int(m.key),
                today=today,
                months=months,
                month_states=states,
                months_previous=previous,
                costs_detail=_costs_out(b.costs),
                forecast_costs_detail=_costs_out(b.forecast_costs),
                projected_costs_low=low,
                projected_costs_high=high,
                is_ratio=stats.is_ratio,
                per_m2=round(b.projected_consumption / prop.living_area, 4)
                if prop.living_area and not stats.is_ratio and m.kind.value != "electricity_feed_in"
                else None,
                year=today.year,
                consumption=round(b.consumption, 4),
                costs=round(b.costs.total, 2),
                previous_consumption=_r(b.previous_consumption, 4),
                change_pct=_r(b.change_pct, 1),
                projected_consumption=round(b.projected_consumption, 4),
                projected_costs=round(b.projected_costs, 2),
                forecast_low=round(b.consumption + b.forecast_low, 4),
                forecast_high=round(b.consumption + b.forecast_high, 4),
                advances_total=round(b.advances_total, 2),
                advances_paid=round(b.advances_paid, 2),
                balance=_r(b.balance, 2),
                recommended_advance=_r(b.recommended_advance, 2),
                advance_amount=b.advance_amount,
                advance_period_months=b.advance_period_months,
                waste_water_advances_total=round(b.waste_water_advances_total, 2),
                waste_water_advances_paid=round(b.waste_water_advances_paid, 2),
                waste_water_advance_amount=b.waste_water_advance_amount,
                waste_water_advance_period_months=b.waste_water_advance_period_months,
                recommended_waste_water_advance=_r(b.recommended_waste_water_advance, 2),
                covered_from=b.covered_from,
                has_contract=b.has_contract,
                previous_consumption_full=_r(b.previous_consumption_full, 4),
                previous_costs_full=_r(b.previous_costs_full, 2),
                # readings begin this year: the year's projection covers only the time since then
                year_estimate=_year_estimate_out(stats)
                if b.covered_from is not None and b.covered_from > b.start else None,
            )
        )
    return out


@router.delete("/properties/{property_id}", status_code=204)
def delete_property(property_id: int, session: Session = Depends(get_session)):
    """Deletes the property with its meters, readings, contracts, rooms, exceptions and weather."""
    prop = _get(session, models.Property, property_id)
    # everything of the property goes at once: keep the state before (Settings → Backups)
    backup.create_safely(session.get_bind(), "delete")
    # settings keyed by the id: SQLite may hand the id to the next new property
    weather_store.clear_service(session, prop)
    session.delete(prop)
    session.commit()


# --- rooms ----------------------------------------------------------------


@router.get("/properties/{property_id}/rooms", response_model=list[RoomOut])
def list_rooms(property_id: int, session: Session = Depends(get_session)):
    _get(session, models.Property, property_id)
    return session.scalars(select(models.Room).where(models.Room.property_id == property_id).order_by(models.Room.name)).all()


@router.post("/properties/{property_id}/rooms", response_model=RoomOut, status_code=201)
def create_room(property_id: int, body: RoomIn, session: Session = Depends(get_session)):
    _get(session, models.Property, property_id)
    room = models.Room(property_id=property_id, **body.model_dump())
    session.add(room)
    session.commit()
    return room


@router.put("/rooms/{room_id}", response_model=RoomOut)
def update_room(room_id: int, body: RoomIn, session: Session = Depends(get_session)):
    room = _get(session, models.Room, room_id)
    for key, value in body.model_dump().items():
        setattr(room, key, value)
    session.commit()
    return room


@router.delete("/rooms/{room_id}", status_code=204)
def delete_room(room_id: int, session: Session = Depends(get_session)):
    session.delete(_get(session, models.Room, room_id))
    session.commit()


@router.get("/properties/{property_id}/rooms/statistics", response_model=list[RoomStatisticsOut])
def room_statistics(
    property_id: int, start: date | None = None, end: date | None = None, session: Session = Depends(get_session)
):
    """Measured consumption and costs per room and meter kind (default: current year to date).

    Virtual meters and submeters billed through their parent are left out of the costs
    to avoid counting them twice; their consumption is still listed.
    """
    _get(session, models.Property, property_id)
    check_query_range(start, end)
    today = date.today()
    start = start or date(today.year, 1, 1)
    end = end or today
    ctx = context.load(session, property_id, today)
    rooms = {str(r.id): r for r in session.scalars(select(models.Room).where(models.Room.property_id == property_id))}
    groups: dict[str | None, dict[tuple[str, str], RoomKindStats]] = {}
    for m in ctx.meters:
        if m.retired or m.formula:
            continue
        try:
            stats = ctx.statistics(m.key)
        except FormulaError:
            continue
        b = stats.bucket(start, end, "room")
        if b is None:
            continue
        kinds = groups.setdefault(m.room_key if m.room_key in rooms else None, {})
        entry = kinds.setdefault((m.kind.value, m.unit), RoomKindStats(kind=m.kind.value, unit=m.unit, consumption=0,
                                                                        costs=0, meter_ids=[],
                                                                        is_income=m.kind.value == "electricity_feed_in"))
        entry.consumption = round(entry.consumption + b.consumption, 4)
        if not stats.energy_only:
            entry.costs = round(entry.costs + b.costs.total, 2)
        entry.meter_ids.append(int(m.key))
    out = []
    for key, kinds in groups.items():
        room = rooms.get(key) if key else None
        name = room.name if room else Msg("room.none", "No room")
        out.append(RoomStatisticsOut(room_id=room.id if room else None, name=name, **fields("name", name),
                                     area=room.area if room else None, kinds=list(kinds.values())))
    return sorted(out, key=lambda r: (r.room_id is None, r.name))


# --- exception periods ----------------------------------------------------


@router.get("/properties/{property_id}/exceptions", response_model=list[ExceptionOut])
def list_exceptions(property_id: int, session: Session = Depends(get_session)):
    _get(session, models.Property, property_id)
    return session.scalars(
        select(models.ExceptionPeriod)
        .where(models.ExceptionPeriod.property_id == property_id)
        .order_by(models.ExceptionPeriod.start.desc())
    ).all()


def _check_exception(session: Session, property_id: int, body: ExceptionIn) -> None:
    if body.end < body.start:
        raise HTTPException(422, Msg("error.end_before_start", "The end is before the start"))
    _check_date(body.start, "start", future_days=366 * 10)
    _check_date(body.end, "end", future_days=366 * 10)
    if body.meter_id is not None:
        meter = session.get(models.Meter, body.meter_id)
        if meter is None or meter.property_id != property_id:
            raise HTTPException(422, Msg("meter.other_property",
                                         f"Meter {body.meter_id} does not belong to this property",
                                         meter_id=body.meter_id))


@router.post("/properties/{property_id}/exceptions", response_model=ExceptionOut, status_code=201)
def create_exception(property_id: int, body: ExceptionIn, session: Session = Depends(get_session)):
    _get(session, models.Property, property_id)
    _check_exception(session, property_id, body)
    period = models.ExceptionPeriod(property_id=property_id, **body.model_dump())
    session.add(period)
    session.commit()
    return period


@router.put("/exceptions/{exception_id}", response_model=ExceptionOut)
def update_exception(exception_id: int, body: ExceptionIn, session: Session = Depends(get_session)):
    period = _get(session, models.ExceptionPeriod, exception_id)
    _check_exception(session, period.property_id, body)
    for key, value in body.model_dump().items():
        setattr(period, key, value)
    session.commit()
    return period


@router.delete("/exceptions/{exception_id}", status_code=204)
def delete_exception(exception_id: int, session: Session = Depends(get_session)):
    session.delete(_get(session, models.ExceptionPeriod, exception_id))
    session.commit()


# --- meters ---------------------------------------------------------------


def _meter_out(session: Session, meter: models.Meter) -> MeterOut:
    stats = session.execute(
        select(func.count(models.Reading.id), func.max(models.Reading.at), func.min(models.Reading.at)).where(
            models.Reading.meter_id == meter.id, models.Reading.status == "valid"
        )
    ).one()
    last = session.scalars(
        select(models.Reading)
        .where(models.Reading.meter_id == meter.id, models.Reading.status == "valid")
        .order_by(models.Reading.at.desc(), models.Reading.id.desc())
        .limit(1)
    ).first()
    predecessor = session.scalar(select(models.Meter.id).where(models.Meter.successor_id == meter.id))
    out = MeterOut.model_validate(meter)
    out.reading_count = stats[0]
    out.last_reading_at = stats[1]
    out.first_reading_at = stats[2]
    out.last_value = last.value if last else None
    out.predecessor_id = predecessor
    out.excluded_contract_ids = [c.id for c in meter.excluded_contracts]
    return out


@router.get("/properties/{property_id}/meters", response_model=list[MeterOut])
def list_meters(property_id: int, session: Session = Depends(get_session)):
    meters = session.scalars(
        select(models.Meter)
        .where(models.Meter.property_id == property_id)
        .order_by(models.Meter.retired, models.Meter.sort_order, models.Meter.id)
    ).all()
    return [_meter_out(session, m) for m in meters]


def _check_links(session: Session, property_id: int, meter_id: int | None, data: dict) -> None:
    """parent/successor must be another meter of the same property and must not form a cycle;
    formula references must exist; enums must be valid."""
    # an unknown kind or direction would make every statistic of the property fail
    if data.get("kind") is not None and data["kind"] not in KINDS:
        raise _invalid_choice("kind", data["kind"], KINDS)
    if data.get("direction") is not None and data["direction"] not in DIRECTIONS:
        raise _invalid_choice("direction", data["direction"], DIRECTIONS)
    for key, allowed in (("tariff", ("own", "parent")), ("temperature_dependent", ("auto", "yes", "no")),
                         ("tariff_register", tuple(r.value for r in Register))):
        if data.get(key) not in (None, *allowed):
            raise _invalid_choice(key, data[key], allowed)
    if data.get("room_id") is not None:
        room = session.get(models.Room, data["room_id"])
        if room is None or room.property_id != property_id:
            raise HTTPException(422, Msg("room.other_property", "Room does not belong to this property",
                                         room_id=data["room_id"]))
    if data.get("waste_water_exempt"):
        kind = data.get("kind") or (session.get(models.Meter, meter_id).kind if meter_id else None)
        parent = data.get("parent_id", session.get(models.Meter, meter_id).parent_id if meter_id else None)
        if kind not in ("water_cold", "water_hot") or parent is None:
            raise HTTPException(422, Msg("meter.garden_needs_water_parent",
                                         "A garden meter must be a water meter with a main meter"))
    if data.get("formula"):
        try:
            formula = parse_formula(data["formula"])
        except FormulaError as exc:
            raise _formula_error(exc) from exc
        for ref in formula.references:
            target = session.get(models.Meter, int(ref))
            if target is None or target.property_id != property_id:
                raise HTTPException(422, Msg("meter.formula_other_property",
                                             f"Formula: meter [{ref}] does not belong to this property", ref=str(ref)))
            if meter_id is not None and int(ref) == meter_id:
                raise HTTPException(422, Msg("meter.formula_self",
                                             "Formula: a meter cannot contain itself"))
    for key in ("parent_id", "successor_id"):
        target_id = data.get(key)
        if target_id is None:
            continue
        if target_id == meter_id:
            raise HTTPException(422, Msg("meter.link_self", "A meter cannot refer to itself",
                                         field=key))
        target = session.get(models.Meter, target_id)
        if target is None or target.property_id != property_id:
            raise HTTPException(422, Msg("meter.link_other_property",
                                         f"{key}: meter {target_id} does not belong to this property",
                                         field=key, meter_id=target_id))
        if meter_id is None:
            continue
        seen = {meter_id}
        current = target
        while current is not None and getattr(current, key) is not None:
            if getattr(current, key) in seen:
                raise HTTPException(422, Msg("meter.link_cycle", f"{key}: the reference would create a cycle", field=key))
            seen.add(current.id)
            current = session.get(models.Meter, getattr(current, key))
    _check_kinds(session, meter_id, data)


def _formula_error(exc: FormulaError) -> HTTPException:
    cause = of_exception(exc)
    return HTTPException(422, Msg("meter.formula_invalid", str(cause), error=str(cause), cause=cause))


# Kinds that may be submeters of each other (the units must match as well). "other" fits under and
# above every kind (e.g. a wallbox counted as "other" in kWh under the electricity meter).
KIND_GROUPS = (
    {"electricity", "electricity_feed_in", "heat_pump"},
    {"water_cold", "water_hot"},
    {"gas"},
    {"heat"},
    {"oil"},
)


def _same_unit(a: str | None, b: str | None) -> bool:
    """Same unit, also spelled differently (m3, m³). Wh and kWh are not: chained values are not converted."""
    factor = convert(1.0, a, b)
    return factor is not None and abs(factor - 1.0) < 1e-9


def _kinds_fit(child: str, parent: str) -> bool:
    if "other" in (child, parent):
        return True
    return any(child in group and parent in group for group in KIND_GROUPS)


def _check_kinds(session: Session, meter_id: int | None, data: dict) -> None:
    """A successor counts on with the same unit; a submeter must fit the kind and unit of its parent.

    Otherwise statistics of the replacement chain or the parent would add up m³ and kWh. Only checked
    when kind, unit, parent or successor change, so unrelated edits of older data keep working.
    """
    if not {"kind", "unit", "parent_id", "successor_id"} & data.keys():
        return
    row = session.get(models.Meter, meter_id) if meter_id is not None else None

    def value(key: str):
        return data[key] if key in data else (getattr(row, key) if row is not None else None)

    me = {"id": meter_id, "name": value("name"), "kind": value("kind"), "unit": value("unit")}
    # (earlier meter, later meter) and (submeter, parent) pairs touching this meter
    chains: list[tuple[dict, dict]] = []
    subs: list[tuple[dict, dict]] = []

    def info(m: models.Meter) -> dict:
        return {"id": m.id, "name": m.name, "kind": m.kind, "unit": m.unit}

    if value("successor_id") is not None and (successor := session.get(models.Meter, value("successor_id"))):
        chains.append((me, info(successor)))
    if value("parent_id") is not None and (parent := session.get(models.Meter, value("parent_id"))):
        subs.append((me, info(parent)))
    if meter_id is not None and ("kind" in data or "unit" in data):
        for other in session.scalars(select(models.Meter).where(models.Meter.successor_id == meter_id)):
            chains.append((info(other), me))
        for other in session.scalars(select(models.Meter).where(models.Meter.parent_id == meter_id)):
            subs.append((info(other), me))
    for earlier, later in chains:
        if not _same_unit(earlier["unit"], later["unit"]):
            raise HTTPException(422, Msg(
                "meter.successor_unit_mismatch",
                f"Predecessor “{earlier['name']}” ({earlier['unit']}) and successor “{later['name']}” "
                f"({later['unit']}) must have the same unit",
                previous=earlier["name"], previous_unit=earlier["unit"], next=later["name"], next_unit=later["unit"],
            ))
    for child, parent in subs:
        if not (_kinds_fit(child["kind"], parent["kind"]) and _same_unit(child["unit"], parent["unit"])):
            raise HTTPException(422, Msg(
                "meter.submeter_mismatch",
                f"Submeter “{child['name']}” ({child['unit']}) does not match the main meter "
                f"“{parent['name']}” ({parent['unit']}): kind and unit must match",
                meter=child["name"], kind=child["kind"], unit=child["unit"],
                parent=parent["name"], parent_kind=parent["kind"], parent_unit=parent["unit"],
            ))


@router.post("/properties/{property_id}/meters", response_model=MeterOut, status_code=201)
def create_meter(property_id: int, body: MeterIn, session: Session = Depends(get_session)):
    _get(session, models.Property, property_id)
    data = body.model_dump()
    _check_links(session, property_id, None, data)
    if data.get("formula") == "":
        data["formula"] = None
    data["reading_reminder_dates"] = reminder_dates.to_db(data.get("reading_reminder_dates"))
    meter = models.Meter(property_id=property_id, **data)
    session.add(meter)
    session.commit()
    return _meter_out(session, meter)


@router.get("/meters/{meter_id}", response_model=MeterOut)
def get_meter(meter_id: int, session: Session = Depends(get_session)):
    return _meter_out(session, _get(session, models.Meter, meter_id))


@router.patch("/meters/{meter_id}", response_model=MeterOut)
def update_meter(meter_id: int, body: MeterPatch, session: Session = Depends(get_session)):
    meter = _get(session, models.Meter, meter_id)
    data = body.model_dump(exclude_unset=True)
    _check_not_null(models.Meter, data)
    if "excluded_contract_ids" in data:
        ids = data.pop("excluded_contract_ids") or []
        meter.excluded_contracts = list(
            session.scalars(
                select(models.Contract).where(
                    models.Contract.id.in_(ids), models.Contract.property_id == meter.property_id
                )
            )
        )
    _check_links(session, meter.property_id, meter_id, data)
    if data.get("formula") == "":
        data["formula"] = None
    if data.get("parent_id", meter.parent_id) is None and data.get("tariff", meter.tariff) == "parent":
        data["tariff"] = "own"  # without a parent there is nothing to bill through
    if "reading_reminder_dates" in data:
        data["reading_reminder_dates"] = reminder_dates.to_db(data["reading_reminder_dates"])
    for key, value in data.items():
        setattr(meter, key, value)
    session.commit()
    return _meter_out(session, meter)


@router.delete("/meters/{meter_id}", status_code=204)
def delete_meter(meter_id: int, session: Session = Depends(get_session)):
    meter = _get(session, models.Meter, meter_id)
    users = []
    for other in session.scalars(
        select(models.Meter).where(models.Meter.property_id == meter.property_id, models.Meter.formula.is_not(None))
    ):
        try:
            refs = parse_formula(other.formula).references if other.formula else []
        except FormulaError:
            continue
        if str(meter_id) in {str(r) for r in refs}:
            users.append(other.name)
    if users:
        # a virtual meter whose formula names a missing meter has no statistics any more
        names = ", ".join(f"“{n}”" for n in users)
        raise HTTPException(409, Msg("meter.used_in_formula",
                                     f"The meter is used in the formula of {names}. "
                                     "Please change the formula or delete the virtual meter first.",
                                     meters=users, names=", ".join(users)))
    session.delete(meter)
    session.commit()


# --- readings -------------------------------------------------------------


@router.get("/meters/{meter_id}/readings", response_model=list[ReadingOut])
def list_readings(meter_id: int, session: Session = Depends(get_session)):
    _get(session, models.Meter, meter_id)
    return session.scalars(
        select(models.Reading)
        .where(models.Reading.meter_id == meter_id)
        .order_by(models.Reading.at.desc(), models.Reading.id.desc())
    ).all()


def _reading_out(reading: models.Reading, warnings: list[Msg]) -> ReadingOut:
    out = ReadingOut.model_validate(reading)
    out.warnings = list(warnings)
    out.warning_codes = message_codes(warnings)
    return out


# Check and insert of a reading must not interleave: a double click sends the same reading twice.
_READINGS_LOCK = threading.Lock()


@router.post("/meters/{meter_id}/readings", response_model=ReadingOut, status_code=201)
def create_reading(meter_id: int, body: ReadingIn, response: Response, session: Session = Depends(get_session)):
    """Add a reading. The same meter, time and value again (double click) returns the existing reading
    (status 200) instead of a second one. Suspicious values are stored with status "review" unless
    ``status`` is given explicitly; the reasons are in ``warnings``."""
    meter = _get(session, models.Meter, meter_id)
    data = body.model_dump()
    if "status" not in body.model_fields_set:
        data["status"] = None
    with _READINGS_LOCK:
        reading, warnings, created = _add_reading(session, meter, data)
        session.commit()
    if not created:
        response.status_code = 200
    return _reading_out(reading, warnings)


@router.post("/readings/batch", response_model=list[ReadingBatchResult])
def create_readings_batch(body: ReadingBatchIn, session: Session = Depends(get_session)):
    """Several readings at the same time (e.g. reading all meters in one go). Each item succeeds or fails on its own."""
    results = []
    for item in body.items:
        meter = session.get(models.Meter, item.meter_id)
        if meter is None:
            error = Msg("reading.meter_not_found", "Meter not found", meter_id=item.meter_id)
            results.append(ReadingBatchResult(meter_id=item.meter_id, ok=False, error=error, **fields("error", error)))
            continue
        try:
            with _READINGS_LOCK:
                reading, warnings, _created = _add_reading(session, meter, {
                    "at": body.at, "value": item.value, "consumption": item.consumption, "comment": item.comment,
                    "status": None})
                session.commit()
        except HTTPException as exc:
            session.rollback()
            error = exc.detail if isinstance(exc.detail, Msg) else str(exc.detail)
            results.append(ReadingBatchResult(meter_id=item.meter_id, ok=False, error=error, **fields("error", error)))
            continue
        results.append(ReadingBatchResult(meter_id=item.meter_id, ok=True, reading=_reading_out(reading, warnings)))
    return results


def _plausibility(
    session: Session, meter: models.Meter, value: float, at: datetime, exclude: models.Reading | None = None
) -> list[Msg]:
    """Plausibility of ``value`` at ``at`` against the valid readings before and after it (and the usual
    consumption); ``exclude`` is the reading being changed, it does not count."""
    from .domain.statistics import chain, chain_series
    from .ha.sync import check, neighbours

    last, following = neighbours(session, meter.id, at, exclude.id if exclude is not None else None)
    meters, _ = repository.load_property_domain(session, meter.property_id)
    if exclude is not None:
        own = next((m for m in meters if m.key == str(meter.id)), None)
        stored = next((r for r in own.readings if r.at == exclude.at and r.value == exclude.value), None) if own else None
        if stored is not None:
            own.readings.remove(stored)
    return check(meter, value, at, last, chain_series(chain(meters, str(meter.id))), following)


def _add_reading(
    session: Session, meter: models.Meter, data: dict
) -> tuple[models.Reading, list[Msg], bool]:
    """(reading, warnings, created). ``data["status"]`` None: "review" if the value is suspicious, else "valid".

    A reading with the same time and value as an existing one of the meter is not added again (double
    click); the existing one is returned with ``created`` False."""
    meter_id = meter.id
    if meter.formula:
        raise HTTPException(422, Msg("reading.virtual_meter", "Virtual meters have no readings"))
    _check_reading(data)
    consumption = data.pop("consumption", None)
    if data["value"] is None:
        if consumption is None:
            raise HTTPException(422, Msg("reading.value_required", "Enter a meter reading or a consumption"))
        if meter.direction == "individual":
            data["value"] = consumption
        else:
            previous = session.scalars(
                select(models.Reading)
                .where(models.Reading.meter_id == meter_id, models.Reading.status == "valid",
                       models.Reading.at < data["at"])
                .order_by(models.Reading.at.desc(), models.Reading.id.desc())
                .limit(1)
            ).first()
            if previous is None:
                raise HTTPException(422, Msg("reading.previous_required",
                                             "A consumption needs an earlier meter reading"))
            sign = -1 if meter.direction == "falling" else 1
            data["value"] = previous.value + sign * consumption
            note = f"calculated from a consumption of {consumption:g} {meter.unit}"
            data["comment"] = f"{data['comment']} ({note})" if data.get("comment") else note
    same = session.scalars(
        select(models.Reading)
        .where(models.Reading.meter_id == meter_id, models.Reading.at == data["at"])
        .order_by(models.Reading.id)
    ).all()
    duplicate = next((r for r in same if math.isclose(r.value, data["value"], rel_tol=1e-12, abs_tol=1e-9)), None)
    if duplicate is not None:
        return duplicate, _plausibility(session, meter, duplicate.value, duplicate.at, exclude=duplicate), False
    warnings = _plausibility(session, meter, data["value"], data["at"])
    if data.get("status") is None:
        data["status"] = "review" if warnings else "valid"
    reading = models.Reading(meter_id=meter_id, source="manual", **data)
    session.add(reading)
    session.flush()
    return reading, warnings, True


def _check_reading(data: dict) -> None:
    if data.get("status") is not None and data["status"] not in READING_STATUSES:
        raise _invalid_choice("status", data["status"], READING_STATUSES)
    if data.get("at") is not None:
        if data["at"].tzinfo is not None:  # readings are stored in local time without zone
            data["at"] = data["at"].replace(tzinfo=None)
        _check_date(data["at"], "at")


@router.patch("/readings/{reading_id}", response_model=ReadingOut)
def update_reading(reading_id: int, body: ReadingPatch, session: Session = Depends(get_session)):
    """Change a reading. A new value or time is checked like a new reading (against the readings before
    and after it); the reasons are in ``warnings``. Without an explicit ``status`` a suspicious value
    moves the reading to "review" (a rejected reading stays rejected)."""
    reading = _get(session, models.Reading, reading_id)
    data = body.model_dump(exclude_unset=True)
    _check_not_null(models.Reading, data)
    _check_reading(data)
    warnings: list[Msg] = []
    if "value" in data or "at" in data:
        meter = session.get(models.Meter, reading.meter_id)
        warnings = _plausibility(session, meter, data.get("value", reading.value), data.get("at", reading.at),
                                 exclude=reading)
        if warnings and "status" not in data and reading.status == "valid":
            data["status"] = "review"
    for key, value in data.items():
        setattr(reading, key, value)
    session.commit()
    return _reading_out(reading, warnings)


@router.delete("/readings/{reading_id}", status_code=204)
def delete_reading(reading_id: int, session: Session = Depends(get_session)):
    session.delete(_get(session, models.Reading, reading_id))
    session.commit()


# --- contracts ------------------------------------------------------------


@router.get("/properties/{property_id}/contracts", response_model=list[ContractOut])
def list_contracts(property_id: int, kind: str | None = None, session: Session = Depends(get_session)):
    query = select(models.Contract).where(models.Contract.property_id == property_id)
    if kind:
        query = query.where(models.Contract.kind == kind)
    rows = session.scalars(query).all()
    return sorted(rows, key=lambda c: (c.kind, c.start or date.min), reverse=False)


def _check_contract(body: ContractIn) -> None:
    if body.kind not in KINDS:
        raise _invalid_choice("kind", body.kind, KINDS)
    for field, value in (("contract_start", body.start), ("contract_end", body.end)):
        _check_date(value, field, future_days=366 * 30)
    if body.start and body.end and body.end < body.start:
        raise HTTPException(422, Msg("contract.end_before_start", "The contract end is before the start"))
    # a contract without start runs since ever: these bonuses would silently never be credited
    if (body.bonus_first_year or body.bonus_percent) and not body.start:
        raise HTTPException(422, Msg("contract.bonus_needs_start",
                                     "A bonus for the first contract year needs the contract start"))
    if body.bonus_once and not (body.bonus_once_date or body.start):
        raise HTTPException(422, Msg("contract.bonus_once_needs_date",
                                     "A one-off bonus needs its date or the contract start"))
    dates = [c.valid_from for c in body.price_changes]
    if len(dates) != len(set(dates)):
        raise HTTPException(422, Msg("contract.price_change_same_day", "Two price changes on the same day"))
    for c in body.price_changes:
        if (body.start and c.valid_from <= body.start) or (body.end and c.valid_from > body.end):
            raise HTTPException(422, Msg("contract.price_change_outside",
                                         f"Price change from {c.valid_from:%Y-%m-%d} is not within the "
                                         "contract", date=c.valid_from))
        values = (c.unit_price_ct, c.unit_price_nt_ct, c.base_price, c.waste_water_price_ct,
                  c.waste_water_base_price, c.advance_amount, c.tax_rate, c.waste_water_advance_amount,
                  c.power_price, c.credit_yearly, *(c.register_prices or {}).values())
        if any(v is not None and not math.isfinite(v) for v in values):
            raise HTTPException(422, Msg("contract.price_change_invalid_number",
                                         f"Price change from {c.valid_from:%Y-%m-%d}: invalid number",
                                         date=c.valid_from))
        if all(v is None for v in values):
            raise HTTPException(422, Msg("contract.price_change_empty",
                                         f"Price change from {c.valid_from:%Y-%m-%d} without a new price",
                                         date=c.valid_from))
    if any(m < 1 or m > 12 for m in body.advance_skip_months or []):
        raise HTTPException(422, Msg("contract.skip_months_range",
                                     "Months without an advance payment must be between 1 and 12"))
    if body.price_unit not in (None, "", *PRICE_UNITS):
        raise _invalid_choice("price_unit", body.price_unit, PRICE_UNITS)
    if body.tier_period not in ("year", "month"):
        raise _invalid_choice("tier_period", body.tier_period, ("year", "month"))
    if body.feed_in_mode not in ("tariff", "net_metering"):
        raise _invalid_choice("feed_in_mode", body.feed_in_mode, ("tariff", "net_metering"))
    for registers in [body.register_prices, *(c.register_prices or {} for c in body.price_changes)]:
        for key in registers:
            if key not in EXTRA_REGISTERS:
                raise _invalid_choice("register_prices", key, EXTRA_REGISTERS)
    limits = [t.up_to for t in body.price_tiers]
    if len(limits) != len(set(limits)):
        raise HTTPException(422, Msg("contract.tiers_same_limit", "Two price tiers have the same limit"))


def _contract_data(body: ContractIn, country: str | None) -> tuple[dict, list[dict]]:
    """Column values of a contract body; empty tax rates get the country's usual rate."""
    data = body.model_dump()
    changes = data.pop("price_changes")
    if data.get("tax_rate") is None:
        data["tax_rate"] = countries.tax_rate(country, body.kind)
    if data.get("waste_water_tax_rate") is None:
        data["waste_water_tax_rate"] = countries.tax_rate(country, body.kind, waste_water=True)
    data["price_unit"] = data.get("price_unit") or None
    data["price_tiers"] = sorted(data["price_tiers"], key=lambda t: t["up_to"]) or None
    data["register_prices"] = data["register_prices"] or None
    for c in changes:
        c["register_prices"] = c.get("register_prices") or None
    return data, changes


@router.post("/properties/{property_id}/contracts", response_model=ContractOut, status_code=201)
def create_contract(property_id: int, body: ContractIn, session: Session = Depends(get_session)):
    prop = _get(session, models.Property, property_id)
    _check_contract(body)
    data, changes = _contract_data(body, prop.country)
    contract = models.Contract(property_id=property_id, **data)
    contract.price_changes = [models.ContractPriceChange(**c) for c in changes]
    session.add(contract)
    session.commit()
    return contract


@router.get("/contracts/{contract_id}", response_model=ContractOut)
def get_contract(contract_id: int, session: Session = Depends(get_session)):
    return _get(session, models.Contract, contract_id)


@router.put("/contracts/{contract_id}", response_model=ContractOut)
def update_contract(contract_id: int, body: ContractIn, session: Session = Depends(get_session)):
    contract = _get(session, models.Contract, contract_id)
    _check_contract(body)
    data, changes = _contract_data(body, contract.property.country)
    for key, value in data.items():
        setattr(contract, key, value)
    contract.price_changes = [models.ContractPriceChange(**c) for c in changes]
    session.commit()
    return contract


@router.delete("/contracts/{contract_id}", status_code=204)
def delete_contract(contract_id: int, session: Session = Depends(get_session)):
    session.delete(_get(session, models.Contract, contract_id))
    session.commit()


# --- statistics -----------------------------------------------------------


def _costs_out(c: DayCost) -> CostsOut:
    return CostsOut(
        energy=round(c.energy, 2),
        waste_water=round(c.waste_water, 2),
        base=round(c.base, 2),
        meter=round(c.meter, 2),
        bonus=round(c.bonus, 2),
        total=round(c.total, 2),
    )


def _cost_range(b: Bucket) -> tuple[float | None, float | None]:
    if not b.forecast_consumption:
        return None, None
    energy = b.forecast_costs.energy

    def scaled(units: float) -> float:
        return b.projected_costs - energy + energy * units / b.forecast_consumption

    return round(scaled(b.forecast_low), 2), round(scaled(b.forecast_high), 2)


def _exception_labels(exceptions: list[models.ExceptionPeriod], start: date, end: date) -> list[BucketException]:
    return [
        BucketException(label=e.label, kind=e.kind, start=e.start, end=e.end)
        for e in sorted(exceptions, key=lambda e: e.start)
        if e.start <= end and e.end >= start
    ]


def _bucket_out(b: Bucket, exceptions: list[models.ExceptionPeriod] | None = None) -> BucketOut:
    low, high = _cost_range(b)
    return BucketOut(
        projected_costs_low=low,
        projected_costs_high=high,
        exceptions=_exception_labels(exceptions or [], b.start, b.end),
        t_mean=_r(b.t_mean, 1),
        t_normal=_r(b.t_normal, 1),
        hdd=_r(b.hdd, 1),
        hdd_normal=_r(b.hdd_normal, 1),
        weather_adjusted=_r(b.weather_adjusted, 4),
        weather_adjusted_change_pct=_r(b.weather_adjusted_change_pct, 1),
        previous_weather_adjusted=_r(b.previous_weather_adjusted, 4),
        label=b.label,
        **fields("label", b.label),
        name=b.name,
        start=b.start,
        end=b.end,
        days=(b.end - b.start).days + 1,
        data_start=b.data_start,
        data_end=b.data_end,
        complete=b.complete,
        consumption=round(b.consumption, 4),
        costs=_costs_out(b.costs),
        previous_consumption=_r(b.previous_consumption, 4),
        change_pct=_r(b.change_pct, 1),
        forecast_consumption=round(b.forecast_consumption, 4),
        forecast_low=round(b.forecast_low, 4),
        forecast_high=round(b.forecast_high, 4),
        forecast_costs=_costs_out(b.forecast_costs),
        projected_consumption=round(b.projected_consumption, 4),
        projected_costs=round(b.projected_costs, 2),
        advances_total=round(b.advances_total, 2),
        advances_paid=round(b.advances_paid, 2),
        advances_prorated=b.advances_prorated,
        price_cap=b.price_cap,
        has_contract=b.has_contract,
        estimated_from=b.estimated_from,
        estimated_to=b.estimated_to,
        estimated_consumption=round(b.estimated_consumption, 4),
        estimated_costs=round(b.estimated_costs, 2),
        estimate_basis=b.estimate_basis,
        advance_payments=[
            AdvancePaymentOut(stream=p.stream, due=p.due, amount=round(p.amount, 2), counted=round(p.counted, 2),
                                      days=p.days, interval_days=p.interval_days, paid=b.today is not None and p.due <= b.today)
            for p in b.advance_shares
        ],
        balance=_r(b.balance, 2),
        recommended_advance=_r(b.recommended_advance, 2),
        advance_amount=b.advance_amount,
        advance_period_months=b.advance_period_months,
        waste_water_advances_total=round(b.waste_water_advances_total, 2),
        waste_water_advances_paid=round(b.waste_water_advances_paid, 2),
        waste_water_advance_amount=b.waste_water_advance_amount,
        waste_water_advance_period_months=b.waste_water_advance_period_months,
        recommended_waste_water_advance=_r(b.recommended_waste_water_advance, 2),
        covered_from=b.covered_from,
        previous_consumption_full=_r(b.previous_consumption_full, 4),
        previous_costs_full=_r(b.previous_costs_full, 2),
    )


def _year_estimate_out(stats: MeterStatistics) -> YearEstimateOut | None:
    est = stats.year_estimate()
    if est is None:
        return None
    return YearEstimateOut(
        start=est.start,
        end=est.end,
        consumption=round(est.consumption, 4),
        low=round(est.low, 4),
        high=round(est.high, 4),
        costs=round(est.costs.total, 2) if stats.contracts else None,
    )


def _model_out(model) -> WeatherModelOut | None:
    if model is None:
        return None
    return WeatherModelOut(base_temp=model.base_temp, base_load=round(model.intercept, 4),
                           per_degree_day=round(model.slope, 4), r2=round(model.r2, 3), days=model.days,
                           fitted_from=model.fitted_from, fitted_to=model.fitted_to)


def _meter_statistics(session: Session, meter_id: int) -> MeterStatistics:
    meter_row = _get(session, models.Meter, meter_id)
    try:
        return context.load(session, meter_row.property_id).statistics(str(meter_id))
    except FormulaError as exc:
        raise _formula_error(exc) from exc


def _exceptions_for(session: Session, meter_id: int) -> list[models.ExceptionPeriod]:
    meter = _get(session, models.Meter, meter_id)
    return list(
        session.scalars(
            select(models.ExceptionPeriod).where(
                models.ExceptionPeriod.property_id == meter.property_id,
                (models.ExceptionPeriod.meter_id.is_(None)) | (models.ExceptionPeriod.meter_id == meter_id),
            )
        )
    )


@router.get("/meters/{meter_id}/statistics", response_model=StatisticsOut)
def meter_statistics(
    meter_id: int,
    period: Period = Period.YEAR,
    start: date | None = None,
    end: date | None = None,
    session: Session = Depends(get_session),
):
    """Buckets for the period. Statistics include predecessor meters (replacement chain).

    Without ``start``/``end`` the range runs from the first reading to the end of the
    current year (day period: the last 60 days). Buckets after the last reading carry
    a forecast; ``projected_*`` add it to the measured values.
    """
    check_query_range(start, end)
    stats = _meter_statistics(session, meter_id)
    exceptions = _exceptions_for(session, meter_id)
    return StatisticsOut(
        meter_id=meter_id,
        chain=[int(m.key) for m in stats.chain],
        unit=stats.current.unit,
        period=period.value,
        today=stats.today,
        billed_via_parent=stats.energy_only,
        forecast_enabled=stats.forecast_enabled,
        is_ratio=stats.is_ratio,
        forecast_method=stats.forecast_method,
        estimate_source=stats.annual_source if stats.forecast_method == "estimate" else None,
        temperature_dependent=stats.sensitive,
        temperature_reason=stats.sensitive_reason,
        **fields("temperature_reason", stats.sensitive_reason),
        weather_model=_model_out(stats.weather_model),
        year_estimate=_year_estimate_out(stats),
        buckets=[_bucket_out(b, exceptions) for b in stats.buckets(period, start, end)],
    )


@router.get("/meters/{meter_id}/heatmap", response_model=HeatmapOut)
def meter_heatmap(meter_id: int, include_next_year: bool = True, session: Session = Depends(get_session)):
    """Monthly consumption per year; months after the last reading are forecast."""
    stats = _meter_statistics(session, meter_id)
    years = []
    for year, months in stats.heatmap(include_next_year):
        values = [v for v, _ in months if v is not None]
        years.append(
            HeatmapYear(
                year=year,
                total=round(sum(values), 4) if values and not stats.is_ratio else None,
                months=[
                    HeatmapMonth(month=i + 1, value=_r(v, 4), state=state) for i, (v, state) in enumerate(months)
                ],
            )
        )
    return HeatmapOut(meter_id=meter_id, unit=stats.current.unit, years=years)


# --- import ---------------------------------------------------------------

_TOKEN = re.compile(r"^[0-9a-f]{32}$")
# an EHW+ export of years of daily readings is a few MB
MAX_IMPORT_BYTES = 50_000_000


def _import_dir():
    path = data_dir() / "imports"
    path.mkdir(parents=True, exist_ok=True)
    return path


@router.post("/import/ehwplus/preview", response_model=ImportPreviewOut)
async def import_preview(file: UploadFile = File(...), session: Session = Depends(get_session)):
    raw = await read_upload(file, MAX_IMPORT_BYTES)
    try:
        result = ehwplus.parse(raw)
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(422, Msg("import.unreadable", f"The file could not be read: {exc}",
                                     error=str(exc))) from exc
    token = uuid.uuid4().hex
    (_import_dir() / f"{token}.json").write_bytes(raw)
    (_import_dir() / f"{token}.name").write_text(file.filename or "", encoding="utf-8")
    existing = repository.find_import_target(session, result)
    merge = repository.merge_import(session, existing, result, dry_run=True) if existing else None
    return ImportPreviewOut(
        token=token,
        filename=file.filename,
        property_title=result.property.title,
        currency=result.property.currency,
        summary=ImportSummary(**result.summary()),
        existing_property_id=existing.id if existing else None,
        merge=ImportMergeStats(**merge) if merge else None,
        warnings=result.warnings,
        warning_codes=codes(result.warnings),
        meters=[
            ImportPreviewMeter(
                key=m.key,
                name=m.name,
                kind=m.kind.value,
                unit=m.unit,
                readings=len(m.readings),
                first=m.readings[0].at if m.readings else None,
                last=m.readings[-1].at if m.readings else None,
                last_value=m.readings[-1].value if m.readings else None,
                retired=m.retired,
                successor_key=m.successor_key,
            )
            for m in result.meters
        ],
        contracts=[
            ImportPreviewContract(
                key=c.key,
                kind=c.kind.value,
                name=c.name,
                start=c.start,
                end=c.end,
                unit_price_ct=c.unit_price_gross_ct,
                base_price_yearly=round(c.base_price_gross_yearly, 2),
                advance_amount=c.advance_amount,
                has_price_cap=c.price_cap is not None,
            )
            for c in sorted(result.contracts, key=lambda c: (c.kind.value, c.start or date.min))
        ],
    )


def check_token(token: str) -> None:
    if not _TOKEN.match(token):
        raise HTTPException(400, Msg("import.invalid_token", "Invalid token"))


@contextmanager
def claimed_preview(path: Path) -> Iterator[Path]:
    """Use the preview file ``path`` for exactly one commit (a double click must not import twice).

    The file is renamed atomically before the import: a second commit with the same token finds no
    file and gets 409. After success it stays as ``<name>.imported<ext>`` (archive); on an error it is
    put back so that the commit can be repeated.
    """
    busy = path.with_name(f"{path.stem}.committing{path.suffix}")
    done = path.with_name(f"{path.stem}.imported{path.suffix}")
    try:
        os.replace(path, busy)
    except FileNotFoundError:
        if busy.exists() or done.exists():
            raise HTTPException(409, Msg("import.already_committed",
                                         "This preview has already been imported")) from None
        raise HTTPException(404, Msg("import.expired", "The preview has expired, please upload the file again")) from None
    try:
        yield busy
    except BaseException:
        os.replace(busy, path)
        raise
    os.replace(busy, done)


@router.post("/import/ehwplus/commit", response_model=ImportCommitOut)
def import_commit(body: ImportCommitIn, session: Session = Depends(get_session)):
    check_token(body.token)
    if body.mode not in ("auto", "merge", "new"):
        raise _invalid_choice("mode", body.mode, ("auto", "merge", "new"))
    path = _import_dir() / f"{body.token}.json"
    with claimed_preview(path) as claimed:
        result = ehwplus.parse(claimed.read_bytes())
        backup.create_safely(session.get_bind(), "import")
        existing = repository.find_import_target(session, result) if body.mode != "new" else None
        if body.mode == "merge" and existing is None:
            raise HTTPException(409, Msg("import.nothing_to_merge",
                                         "No previously imported property found to add to"))
        if existing is not None:
            merged = repository.merge_import(session, existing, result)
            prop, mode = existing, "merge"
            counts = (merged["new_meters"], merged["new_readings"], merged["new_contracts"])
        else:
            prop, mode = repository.save_import(session, result), "new"
            counts = (len(result.meters), sum(len(m.readings) for m in result.meters), len(result.contracts))
        name_file = _import_dir() / f"{body.token}.name"
        session.add(
            models.ImportLog(
                source="ehwplus",
                filename=name_file.read_text(encoding="utf-8") if name_file.exists() else None,
                archived_path=str(path.with_name(f"{path.stem}.imported{path.suffix}")),
                property_id=prop.id,
                summary=json.loads(json.dumps(result.summary(), default=str)),
                warnings=result.warnings,
            )
        )
        session.commit()
    return ImportCommitOut(property_id=prop.id, mode=mode, meters=counts[0], readings=counts[1], contracts=counts[2])
