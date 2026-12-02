"""API for the Home Assistant connection, sync log and review list."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models
from .api import MsgRoute, get_session
from .ha import push, settings, sync
from .ha.client import HAError
from .messages import Msg, codes, fields, from_stored, of_exception
from .schemas import MessageCode

router = APIRouter(prefix="/api/ha", route_class=MsgRoute)

ENERGY_LIKE = {"energy", "water", "gas", "volume"}
NOT_CONNECTED = Msg("ha.not_connected", "Home Assistant is not connected yet (address and token are missing)")


class HASettingsOut(BaseModel):
    mode: str = Field(description="addon (Supervisor token) | token | none")
    url: str
    has_token: bool
    pull_enabled: bool
    pull_time: str
    push_enabled: bool
    timezone: str


class HASettingsIn(BaseModel):
    url: str | None = None
    token: str | None = Field(None, description="Long-lived access token; empty string removes it")
    pull_enabled: bool | None = None
    pull_time: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    push_enabled: bool | None = None
    timezone: str | None = None


class PropertyConnectionOut(BaseModel):
    """Which Home Assistant a property uses."""

    property_id: int
    mode: str = Field(description="default (installation-wide) | own (own instance) | none")
    url: str = Field(description="address of the own instance")
    has_token: bool = Field(description="the own instance has a token (never returned)")
    effective: str = Field(description="what is used: addon | token (installation-wide) | own | none")
    default_mode: str = Field(description="the installation-wide connection: addon | token | none")


class PropertyConnectionIn(BaseModel):
    mode: Literal["default", "own", "none"] | None = None
    url: str | None = None
    token: str | None = Field(None, description="Long-lived access token of the own instance; empty string removes it")


class HATestOut(BaseModel):
    ok: bool
    message: str
    message_code: str | None = None
    message_params: dict[str, Any] | None = None
    version: str | None = None
    time_zone: str | None = None
    location_name: str | None = None


class HAEntityOut(BaseModel):
    entity_id: str
    name: str
    state: str
    unit: str | None
    device_class: str | None
    state_class: str | None
    suitable: bool = Field(description="Cumulative meter sensor (state_class total/total_increasing)")


class PullIn(BaseModel):
    day: date | None = Field(None, description="Pull the value of this day (default: everything due)")
    meter_id: int | None = None


class PullResultOut(BaseModel):
    meter_id: int
    target: datetime
    status: str
    message: str
    message_code: str | None = None
    message_params: dict[str, Any] | None = None
    value: float | None
    reading_id: int | None


class SyncLogOut(BaseModel):
    id: int
    at: datetime
    meter_id: int
    target: datetime
    entity_id: str
    status: str
    raw_value: str | None
    raw_unit: str | None
    value: float | None
    message: str | None
    message_code: str | None = Field(None, description="Translation code of message (stored in sync_log.code)")
    message_params: dict[str, Any] | None = Field(None, description="Parameters of message (sync_log.params)")
    reading_id: int | None


class ReviewReadingOut(BaseModel):
    id: int
    meter_id: int
    meter_name: str
    unit: str
    at: datetime
    value: float
    source: str
    comment: str | None
    previous_value: float | None
    previous_at: datetime | None


class PushOut(BaseModel):
    pushed: int
    errors: list[str]
    error_codes: list[MessageCode] = Field(default_factory=list, description="Parallel to errors")
    sensors: list[str]


def _settings_out(session: Session) -> HASettingsOut:
    conn = settings.connection(session)
    return HASettingsOut(
        mode=conn.mode if conn else "none",
        url=settings.get(session, "ha_url"),
        has_token=bool(settings.get(session, "ha_token")),
        pull_enabled=settings.flag(session, "pull_enabled"),
        pull_time=settings.get(session, "pull_time"),
        push_enabled=settings.flag(session, "push_enabled"),
        timezone=settings.get(session, "timezone"),
    )


def _property(session: Session, property_id: int | None) -> models.Property | None:
    if property_id is None:
        return None
    prop = session.get(models.Property, property_id)
    if prop is None:
        raise HTTPException(404, Msg("error.not_found", f"Property {property_id} not found", entity="property",
                                     id=property_id))
    return prop


def _client(session: Session, property_id: int | None = None):
    """Client of a property's Home Assistant (without a property: the installation-wide one)."""
    conn = settings.connection(session, _property(session, property_id))
    if conn is None:
        raise HTTPException(409, NOT_CONNECTED)
    return conn.client()


def _check_url(raw: str | None) -> str:
    url = (raw or "").strip().rstrip("/")
    if url and not url.startswith(("http://", "https://")):
        raise HTTPException(422, Msg("ha.url_scheme", "The address must start with http:// or https://"))
    return url


TOKEN_FOR_NEW_URL = Msg("ha.token_required_for_new_url",
                        "Please enter the token again for the new address")


def _new_url_and_token(data: dict, old_url: str, old_token: str) -> tuple[str, str]:
    """URL and token after an update.

    The stored token belongs to the stored address: it is never sent to another one. Changing the
    address therefore needs the token again (else anybody who may change the address could send
    the token to a server of their own with "test connection"); an empty address drops it.
    """
    url = _check_url(data["url"]) if "url" in data else old_url
    token = (data.get("token") or "").strip() if "token" in data else old_token
    if url != old_url and "token" not in data and old_token:
        if url:
            raise HTTPException(422, TOKEN_FOR_NEW_URL)
        token = ""
    return url, token


@router.get("/settings", response_model=HASettingsOut)
def get_settings(session: Session = Depends(get_session)):
    return _settings_out(session)


@router.put("/settings", response_model=HASettingsOut)
def update_settings(body: HASettingsIn, session: Session = Depends(get_session)):
    data = body.model_dump(exclude_unset=True)
    if "url" in data or "token" in data:
        url, token = _new_url_and_token(data, settings.get(session, "ha_url"), settings.get(session, "ha_token"))
        settings.put(session, "ha_url", url)
        settings.put(session, "ha_token", token)
    for key in ("pull_enabled", "push_enabled"):
        if key in data and data[key] is not None:
            settings.put(session, key, "1" if data[key] else "0")
    if data.get("pull_time"):
        settings.put(session, "pull_time", data["pull_time"])
    if "timezone" in data:
        name = (data["timezone"] or "").strip()
        if name:
            try:
                ZoneInfo(name)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise HTTPException(422, Msg("ha.unknown_time_zone", f"Unknown time zone “{name}” (e.g. Europe/Berlin)",
                                                 name=name)) from exc
        settings.put(session, "timezone", name)
    session.commit()
    return _settings_out(session)


def _connection_out(session: Session, prop: models.Property) -> PropertyConnectionOut:
    default = settings.default_connection(session)
    conn = settings.connection(session, prop)
    return PropertyConnectionOut(
        property_id=prop.id, mode=settings.property_mode(prop), url=prop.ha_url or "", has_token=bool(prop.ha_token),
        effective=conn.mode if conn else "none", default_mode=default.mode if default else "none",
    )


@router.get("/properties/{property_id}/connection", response_model=PropertyConnectionOut)
def get_property_connection(property_id: int, session: Session = Depends(get_session)):
    return _connection_out(session, _property(session, property_id))


@router.put("/properties/{property_id}/connection", response_model=PropertyConnectionOut)
def update_property_connection(property_id: int, body: PropertyConnectionIn, session: Session = Depends(get_session)):
    """Own Home Assistant instance for a property (e.g. a second house), none, or the installation-wide one."""
    prop = _property(session, property_id)
    data = body.model_dump(exclude_unset=True)
    if "url" in data or "token" in data:
        url, token = _new_url_and_token(data, prop.ha_url or "", prop.ha_token or "")
        prop.ha_url, prop.ha_token = url or None, token or None
    if data.get("mode"):
        prop.ha_mode = data["mode"]
    if settings.property_mode(prop) == "own" and not prop.ha_url:
        raise HTTPException(422, Msg("ha.url_required", "Please enter the address of the own Home Assistant instance"))
    session.commit()
    return _connection_out(session, prop)


@router.post("/test", response_model=HATestOut)
def test_connection(property_id: int | None = None, session: Session = Depends(get_session)):
    """Test the installation-wide connection, or with ``property_id`` the one of that property."""
    conn = settings.connection(session, _property(session, property_id))
    if conn is None:
        msg = Msg("ha.missing_credentials", "Address and token are missing")
        return HATestOut(ok=False, message=msg, **fields("message", msg))
    try:
        with conn.client() as client:
            cfg = client.config()
    except HAError as exc:
        msg = of_exception(exc)
        return HATestOut(ok=False, message=msg, **fields("message", msg))
    msg = Msg("ha.connected", "Verbindung steht")
    return HATestOut(ok=True, message=msg, **fields("message", msg), version=cfg.get("version"),
                     time_zone=cfg.get("time_zone"), location_name=cfg.get("location_name"))


@router.get("/entities", response_model=list[HAEntityOut])
def list_entities(search: str | None = None, all: bool = False, device_class: str | None = None,
                  property_id: int | None = None, session: Session = Depends(get_session)):
    """Sensors for the meter picker. By default cumulative sensors (any device class — also water).

    ``property_id``: from the Home Assistant of that property.
    """
    with _client(session, property_id) as client:
        try:
            states = client.states()
        except HAError as exc:
            raise HTTPException(502, of_exception(exc)) from exc
    out = []
    needle = (search or "").lower()
    for s in states:
        entity_id = s.get("entity_id", "")
        if not entity_id.startswith("sensor."):
            continue
        attrs = s.get("attributes") or {}
        name = attrs.get("friendly_name") or entity_id
        if needle and needle not in entity_id.lower() and needle not in name.lower():
            continue
        state_class = attrs.get("state_class")
        suitable = state_class in ("total", "total_increasing")
        if device_class is not None:
            if attrs.get("device_class") != device_class:
                continue
            suitable = state_class == "measurement" if device_class == "temperature" else suitable
        elif not suitable and not all:
            continue
        out.append(HAEntityOut(entity_id=entity_id, name=name, state=str(s.get("state")),
                               unit=attrs.get("unit_of_measurement"), device_class=attrs.get("device_class"),
                               state_class=state_class, suitable=suitable))
    return sorted(out, key=lambda e: (not e.suitable, e.device_class not in ENERGY_LIKE, e.name.lower()))


@router.post("/pull", response_model=list[PullResultOut])
def pull_now(body: PullIn, session: Session = Depends(get_session)):
    """Pull now: everything due plus today's value of every meter, or the value of one day / one meter.

    Each property is pulled from its own Home Assistant (one round per instance).
    """
    pull_at = settings.pull_time(session)
    meters = None
    property_ids = None
    if body.day is not None or body.meter_id is not None:
        # virtual meters have no readings of their own (pull_all leaves them out as well)
        query = select(models.Meter).where(models.Meter.ha_entity_id.is_not(None), models.Meter.ha_entity_id != "",
                                           models.Meter.formula.is_(None))
        if body.meter_id is not None:
            query = query.where(models.Meter.id == body.meter_id)
        meters = list(session.scalars(query).all())
        if not meters:
            raise HTTPException(404, Msg("ha.no_sensor_meters", "No meter with a Home Assistant sensor found"))
        property_ids = sorted({m.property_id for m in meters})
    groups = settings.connection_groups(session, property_ids)
    if not groups:
        raise HTTPException(409, NOT_CONNECTED)
    results = []
    for conn, props in groups:
        ids = [p.id for p in props]
        with conn.client() as client:
            if meters is None:
                found = sync.pull_now(session, client, pull_at, property_ids=ids)
            else:
                tz = sync.ha_timezone(session, client)
                now_local = datetime.now(tz).replace(tzinfo=None)
                target = sync.today_target(pull_at, now_local) if body.day is None else datetime.combine(body.day, pull_at)
                if target > now_local:
                    target = now_local.replace(second=0, microsecond=0)
                found = [sync.pull_meter(session, client, m, target, tz, force=True) for m in meters if m.property_id in ids]
            if settings.flag(session, "push_enabled") and any(r.status in ("ok", "review") for r in found):
                push.push_all(session, client, ids)
        results.extend(found)
    return [PullResultOut(**r.__dict__, **fields("message", r.message)) for r in results]


@router.get("/log", response_model=list[SyncLogOut])
def sync_log(meter_id: int | None = None, limit: int = 100, session: Session = Depends(get_session)):
    query = select(models.SyncLog).order_by(models.SyncLog.at.desc(), models.SyncLog.id.desc()).limit(min(limit, 1000))
    if meter_id is not None:
        query = query.where(models.SyncLog.meter_id == meter_id)
    return [
        SyncLogOut(id=row.id, at=row.at, meter_id=row.meter_id, target=row.target, entity_id=row.entity_id,
                   status=row.status, raw_value=row.raw_value, raw_unit=row.raw_unit, value=row.value,
                   message=row.message, reading_id=row.reading_id,
                   **fields("message", from_stored(row.message, row.code, row.params)))
        for row in session.scalars(query)
    ]


@router.post("/push", response_model=PushOut)
def push_now(session: Session = Depends(get_session)):
    """Publish the sensors now (also when automatic publishing is off), each property to its own Home Assistant."""
    groups = settings.connection_groups(session)
    if not groups:
        raise HTTPException(409, NOT_CONNECTED)
    count, errors, sensors = 0, [], []
    for conn, props in groups:
        ids = [p.id for p in props]
        with conn.client() as client:
            n, errs = push.push_all(session, client, ids)
        count += n
        errors.extend(errs)
        sensors.extend(e for pid in ids for e, _, _ in push.sensors_for_property(session, pid))
    return PushOut(pushed=count, errors=errors, error_codes=codes(errors), sensors=sensors)


@router.get("/sensors/{property_id}")
def preview_sensors(property_id: int, session: Session = Depends(get_session)):
    """The sensors Meterbook would publish (without sending them)."""
    return [{"entity_id": e, "state": s, "attributes": a} for e, s, a in push.sensors_for_property(session, property_id)]


@router.get("/review/{property_id}", response_model=list[ReviewReadingOut])
def review_list(property_id: int, session: Session = Depends(get_session)):
    """Readings waiting for confirmation (status "review"), newest first."""
    rows = session.execute(
        select(models.Reading, models.Meter)
        .join(models.Meter)
        .where(models.Meter.property_id == property_id, models.Reading.status == "review")
        .order_by(models.Reading.at.desc())
    ).all()
    out = []
    for reading, meter in rows:
        previous = session.scalars(
            select(models.Reading)
            .where(models.Reading.meter_id == meter.id, models.Reading.status == "valid", models.Reading.at < reading.at)
            .order_by(models.Reading.at.desc())
            .limit(1)
        ).first()
        out.append(ReviewReadingOut(
            id=reading.id, meter_id=meter.id, meter_name=meter.name, unit=meter.unit, at=reading.at,
            value=reading.value, source=reading.source, comment=reading.comment,
            previous_value=previous.value if previous else None, previous_at=previous.at if previous else None,
        ))
    return out

