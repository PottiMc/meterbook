"""API for the Home Assistant connection, sync log and review list."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import backup, models
from .api import MsgRoute, check_query_range, check_token, claimed_preview, get_session
from .db import data_dir
from .ha import history_import, push, reminders, settings, statistics_import, sync
from .ha.client import HAError
from .messages import Msg, codes, fields, from_stored, of_exception
from .schemas import MessageCode

router = APIRouter(prefix="/api/ha", route_class=MsgRoute)

ENERGY_LIKE = {"energy", "water", "gas", "volume"}
NOT_CONNECTED = Msg("ha.not_connected", "Home Assistant is not connected yet (address and token are missing)")


class HASettingsOut(BaseModel):
    mode: str = Field(description="addon (running as Home Assistant app: Supervisor token) | token | none")
    url: str
    has_token: bool
    pull_enabled: bool
    pull_time: str
    push_enabled: bool
    timezone: str
    statistics_enabled: bool = Field(description="Import the daily consumption and costs as long-term statistics")
    reminder_enabled: bool
    reminder_days: int = Field(description="Default interval of a meter in days (0: only meters with their own)")
    reminder_time: str
    reminder_repeat_days: int = Field(description="Remind again after so many days (0: once)")
    reminder_target: str = Field(description="notify service, e.g. notify.mobile_app_phone; empty: HA notification")
    reminder_link: str = Field(description="Opened when the notification is tapped; empty: the app panel")
    reminder_default_link: str = Field(description="What is opened without an own link (empty: nothing)")


TIME = r"^([01]\d|2[0-3]):[0-5]\d$"


class HASettingsIn(BaseModel):
    url: str | None = None
    token: str | None = Field(None, description="Long-lived access token; empty string removes it")
    pull_enabled: bool | None = None
    pull_time: str | None = Field(None, pattern=TIME)
    push_enabled: bool | None = None
    timezone: str | None = None
    statistics_enabled: bool | None = None
    reminder_enabled: bool | None = None
    reminder_days: int | None = Field(None, ge=0, le=3660)
    reminder_time: str | None = Field(None, pattern=TIME)
    reminder_repeat_days: int | None = Field(None, ge=0, le=365)
    reminder_target: str | None = Field(None, max_length=200)
    reminder_link: str | None = Field(None, max_length=500)


class PropertyConnectionOut(BaseModel):
    """Which Home Assistant a property uses."""

    property_id: int
    mode: str = Field(description="default (installation-wide) | own (own instance) | none")
    url: str = Field(description="address of the own instance")
    has_token: bool = Field(description="the own instance has a token (never returned)")
    effective: str = Field(description="what is used: addon (Home Assistant app) | token (installation-wide) | own | none")
    default_mode: str = Field(description="the installation-wide connection: addon (Home Assistant app) | token | none")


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
        statistics_enabled=settings.flag(session, "statistics_enabled"),
        reminder_enabled=settings.flag(session, "reminder_enabled"),
        reminder_days=settings.number(session, "reminder_days"),
        reminder_time=settings.reminder_time(session).strftime("%H:%M"),
        reminder_repeat_days=settings.number(session, "reminder_repeat_days"),
        reminder_target=settings.get(session, "reminder_target"),
        reminder_link=settings.get(session, "reminder_link"),
        reminder_default_link=reminders.default_link(),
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
    for key in ("pull_enabled", "push_enabled", "statistics_enabled", "reminder_enabled"):
        if key in data and data[key] is not None:
            settings.put(session, key, "1" if data[key] else "0")
    for key in ("pull_time", "reminder_time"):
        if data.get(key):
            settings.put(session, key, data[key])
    for key in ("reminder_days", "reminder_repeat_days"):
        if data.get(key) is not None:
            settings.put(session, key, str(data[key]))
    if "reminder_target" in data:
        target = (data["reminder_target"] or "").strip()
        if target and not reminders.TARGET.match(target):
            raise HTTPException(422, Msg("ha.reminder_target_invalid",
                                         f"“{target}” is no notify service (e.g. notify.mobile_app_phone)",
                                         target=target))
        settings.put(session, "reminder_target", target)
    if "reminder_link" in data:
        link = (data["reminder_link"] or "").strip()
        if link and not link.startswith(("/", "http://", "https://")):
            raise HTTPException(422, Msg("ha.reminder_link_invalid",
                                         "The link must start with /, http:// or https://"))
        settings.put(session, "reminder_link", link)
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



# --- reading reminder ----------------------------------------------------------------------------


class NotifyTargetOut(BaseModel):
    target: str = Field(description="e.g. notify.mobile_app_phone")
    mobile_app: bool = Field(description="a phone with the Home Assistant app (supports tapping and withdrawing)")


class ReminderTestOut(BaseModel):
    delivered: bool
    channel: str | None = Field(description="notify | persistent | None (not delivered)")
    due_meter_ids: list[int]
    errors: list[str]
    error_codes: list[MessageCode] = Field(default_factory=list, description="Parallel to errors")


@router.get("/notify-targets", response_model=list[NotifyTargetOut])
def notify_targets(property_id: int | None = None, session: Session = Depends(get_session)):
    """The notify services of Home Assistant, phones first (for the reminder target)."""
    with _client(session, property_id) as client:
        try:
            services = client.services()
        except HAError as exc:
            raise HTTPException(502, of_exception(exc)) from exc
    names = sorted(
        name for entry in services if entry.get("domain") == "notify"
        for name in (entry.get("services") or {}) if name not in ("send_message", "persistent_notification")
    )
    return sorted((NotifyTargetOut(target=f"notify.{n}", mobile_app=n.startswith("mobile_app_")) for n in names),
                  key=lambda t: (not t.mobile_app, t.target))


@router.post("/reminder/test", response_model=ReminderTestOut)
def reminder_test(property_id: int, session: Session = Depends(get_session)):
    """Send a test reminder now (with the meters due at the moment); the schedule stays as it is."""
    prop = _property(session, property_id)
    with _client(session, property_id) as client:
        tz = sync.ha_timezone(session, client)
        channel, errors, due = reminders.send_test(session, client, prop, datetime.now(tz).date())
    return ReminderTestOut(delivered=channel is not None, channel=channel, due_meter_ids=[d.meter_id for d in due],
                           errors=errors, error_codes=codes(errors))


# --- long-term statistics ----------------------------------------------------------------------------


class StatisticsImportOut(BaseModel):
    statistics: list[str] = Field(description="statistic ids written (meterbook:meter_<id>_consumption | _costs)")
    rows: int
    errors: list[str]
    error_codes: list[MessageCode] = Field(default_factory=list, description="Parallel to errors")


@router.post("/statistics/import", response_model=StatisticsImportOut)
def import_statistics_now(session: Session = Depends(get_session)):
    """Write the daily consumption and costs of every property into its Home Assistant now
    (also when the daily import is off)."""
    groups = settings.connection_groups(session)
    if not groups:
        raise HTTPException(409, NOT_CONNECTED)
    names: list[str] = []
    rows = 0
    errors: list = []
    for conn, props in groups:
        with conn.client() as client:
            tz = sync.ha_timezone(session, client)
            now_local = datetime.now(tz).replace(tzinfo=None)
            for result in statistics_import.run(session, client, props, tz, now_local, force=True):
                names.extend(result.statistics)
                rows += result.rows
                errors.extend(result.errors)
    return StatisticsImportOut(statistics=names, rows=rows, errors=errors, error_codes=codes(errors))


# --- back-fill from the long-term statistics ---------------------------------------------------------


class HistoryPreviewIn(BaseModel):
    meter_id: int
    period: Literal["day", "week", "month"] = Field("day", description="One reading per day, week or month")
    start: date | None = Field(None, description="First day (default: as far back as Home Assistant has statistics)")
    end: date | None = Field(None, description="Last day (default: yesterday)")


class HistoryRowOut(BaseModel):
    at: datetime
    value: float
    status: str = Field(description="valid | review")
    reasons: list[str]
    reason_codes: list[MessageCode] = Field(default_factory=list, description="Parallel to reasons")


class HistoryPreviewOut(BaseModel):
    token: str
    meter_id: int
    entity_id: str
    statistic_unit: str | None
    unit: str = Field(description="unit of the meter (values are converted)")
    period: str
    found: int = Field(description="periods with a value in Home Assistant")
    new_readings: int
    review: int = Field(description="new readings that go to the review list")
    duplicates: int = Field(description="periods that already have a reading (skipped)")
    empty: int = Field(description="periods without a value (sensor unavailable)")
    first: HistoryRowOut | None
    last: HistoryRowOut | None
    flagged: list[HistoryRowOut] = Field(description="the first readings for the review list (at most 50)")


class HistoryCommitIn(BaseModel):
    token: str


class HistoryCommitOut(BaseModel):
    meter_id: int
    readings: int
    review: int
    skipped: int = Field(description="periods that got a reading since the preview")


def _history_file(token: str):
    path = data_dir() / "imports"
    path.mkdir(parents=True, exist_ok=True)
    return path / f"{token}.ha-statistics.json"


def _row_out(row: history_import.Row) -> HistoryRowOut:
    return HistoryRowOut(at=row.at, value=row.value, status=row.status, reasons=row.reasons,
                         reason_codes=codes(row.reasons))


def _sensor_meter(session: Session, meter_id: int) -> models.Meter:
    meter = session.get(models.Meter, meter_id)
    if meter is None:
        raise HTTPException(404, Msg("error.not_found", f"Meter {meter_id} not found", entity="meter", id=meter_id))
    return meter


@router.post("/history/preview", response_model=HistoryPreviewOut)
def history_preview(body: HistoryPreviewIn, session: Session = Depends(get_session)):
    """What the long-term statistics of the meter's sensor would add as readings (nothing is written yet)."""
    check_query_range(body.start, body.end)
    meter = _sensor_meter(session, body.meter_id)
    with _client(session, meter.property_id) as client:
        tz = sync.ha_timezone(session, client)
        now_local = datetime.now(tz).replace(tzinfo=None)
        try:
            plan = history_import.plan(session, client, meter, tz, now_local, body.period, body.start, body.end)
        except history_import.HistoryError as exc:
            status = 502 if exc.msg.code.startswith("ha.") else 422
            raise HTTPException(status, exc.msg) from exc
    token = uuid.uuid4().hex
    _history_file(token).write_text(json.dumps({
        "meter_id": meter.id, "entity_id": plan.entity_id, "unit": plan.unit, "period": plan.period,
        "rows": [{"at": r.at.isoformat(), "value": r.value, "raw": r.raw,
                  "reasons": [{"code": m.code, "text": str(m), "params": m.params} for m in r.reasons]}
                 for r in plan.rows],
    }, default=str), encoding="utf-8")
    flagged = [r for r in plan.rows if r.reasons]
    return HistoryPreviewOut(
        token=token, meter_id=meter.id, entity_id=plan.entity_id, statistic_unit=plan.unit, unit=meter.unit,
        period=plan.period, found=plan.found, new_readings=len(plan.rows), review=len(flagged),
        duplicates=plan.duplicates, empty=plan.empty,
        first=_row_out(plan.rows[0]) if plan.rows else None, last=_row_out(plan.rows[-1]) if plan.rows else None,
        flagged=[_row_out(r) for r in flagged[:50]],
    )


@router.post("/history/import", response_model=HistoryCommitOut)
def history_commit(body: HistoryCommitIn, session: Session = Depends(get_session)):
    """Write the readings of a preview (once; a backup is made first)."""
    check_token(body.token)
    with claimed_preview(_history_file(body.token)) as claimed:
        data = json.loads(claimed.read_text(encoding="utf-8"))
        meter = _sensor_meter(session, data["meter_id"])
        rows = [history_import.Row(at=datetime.fromisoformat(r["at"]), value=r["value"], raw=r["raw"],
                                   reasons=[Msg(m["code"], m["text"], **(m["params"] or {})) for m in r["reasons"]])
                for r in data["rows"]]
        backup.create_safely(session.get_bind(), "import")
        # not at the same time as a pull of the same meters: both write readings and check them
        # against the newest one
        with sync.PULL_LOCK:
            result = history_import.commit(session, meter, data["entity_id"], data["unit"], rows)
        session.add(models.ImportLog(
            source="ha_statistics", filename=data["entity_id"], property_id=meter.property_id,
            archived_path=str(claimed.with_name(claimed.name.replace(".committing", ".imported"))),
            summary={"meter_id": meter.id, "period": data["period"], "readings": result.readings,
                     "review": result.review, "skipped": result.skipped},
            warnings=[],
        ))
        session.commit()
    return HistoryCommitOut(meter_id=meter.id, readings=result.readings, review=result.review, skipped=result.skipped)
