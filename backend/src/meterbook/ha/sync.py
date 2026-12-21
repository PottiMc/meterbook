"""Daily pull of meter values from Home Assistant with plausibility checks.

Rules (learned from EHW+ bugs):

* a pull never changes meter settings, it only adds readings;
* every value is converted explicitly from the sensor unit to the meter unit;
  unknown units are not guessed;
* suspicious values go to the review list (status "review") and do not count
  in statistics until confirmed;
* one value per meter and day; pulling the same day again changes nothing.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, repository
from ..domain.consumption import DailySeries
from ..domain.statistics import chain, chain_series
from ..messages import Msg, from_stored, join, of_exception
from .client import HAClient, HAError
from .units import convert

CATCH_UP_DAYS = 9
RETRY_AFTER = timedelta(hours=1)  # failed pulls are retried at most hourly  # Home Assistant keeps state history for 10 days by default
INVALID_STATES = {"unknown", "unavailable", "none", ""}


@dataclass
class PullResult:
    meter_id: int
    target: datetime
    status: str  # ok | review | skipped | error
    message: str  # a Msg (fallback text with code and params)
    value: float | None = None
    reading_id: int | None = None


def _typical(series: DailySeries, before: date) -> tuple[float, float] | None:
    """(average of the last 30 days, maximum of the last 365 days) before ``before``."""
    recent = [v for d, v in series.values.items() if before - timedelta(days=30) <= d < before]
    year = [v for d, v in series.values.items() if before - timedelta(days=365) <= d < before]
    if len(recent) < 7:
        return None
    return sum(recent) / len(recent), max(year) if year else 0.0


def _sig(value: float) -> float:
    """Rounded to 3 significant digits (as shown in the fallback text)."""
    return float(f"{value:.3g}")


def check(
    meter: models.Meter,
    value: float,
    at: datetime,
    last: models.Reading | None,
    series: DailySeries,
    following: models.Reading | None = None,
) -> list[Msg]:
    """Reasons why a value is suspicious (empty = plausible).

    ``last`` is the valid reading before ``at``, ``following`` the valid reading after it (a back-dated
    reading above a later one would turn the whole span in between into negative consumption).
    Only rising meters are checked: level gauges (falling) rise with every refill, and readings of
    "individual" meters are consumption values on their own.
    """
    reasons: list[Msg] = []
    if meter.direction != "rising":
        return reasons
    if value < 0:
        reasons.append(Msg("negative_value", f"Negative meter reading {value:g} {meter.unit}",
                           value=value, unit=meter.unit))
    if following is not None and value > following.value:
        small = following.value >= 0.5 * value
        if not (meter.allow_negative and small):
            reasons.append(Msg(
                "value_above_next",
                f"Meter reading {value:g} {meter.unit} is higher than the later reading of "
                f"{following.at:%Y-%m-%d} ({following.value:g} {meter.unit})",
                value=value, next=following.value, next_at=following.at.date(), unit=meter.unit,
            ))
    if last is None:
        return reasons
    if value < last.value:
        small = value >= 0.5 * last.value
        if not (meter.allow_negative and small):
            reasons.append(Msg("value_dropped", f"Meter reading drops from {last.value:g} to {value:g} {meter.unit}",
                               previous=last.value, value=value, unit=meter.unit))
        return reasons
    days = (at - last.at).total_seconds() / 86400
    if days <= 0:
        return reasons
    daily = (value - last.value) / days
    typical = _typical(series, at.date())
    if typical:
        avg30, max365 = typical
        limit = max(3 * avg30, 1.5 * max365)
        if limit > 0 and daily > limit:
            reasons.append(Msg(
                "consumption_high",
                f"Consumption of {daily:.3g} {meter.unit}/day is unusually high (typical {avg30:.3g}, limit {limit:.3g})",
                daily=_sig(daily), unit=meter.unit, typical=_sig(avg30), limit=_sig(limit),
            ))
    return reasons


def neighbours(
    session: Session, meter_id: int, at: datetime, exclude_id: int | None = None
) -> tuple[models.Reading | None, models.Reading | None]:
    """The valid readings right before and right after ``at`` (without the reading ``exclude_id``)."""
    base = select(models.Reading).where(models.Reading.meter_id == meter_id, models.Reading.status == "valid")
    if exclude_id is not None:
        base = base.where(models.Reading.id != exclude_id)
    last = session.scalars(
        base.where(models.Reading.at < at).order_by(models.Reading.at.desc(), models.Reading.id.desc()).limit(1)
    ).first()
    following = session.scalars(
        base.where(models.Reading.at > at).order_by(models.Reading.at, models.Reading.id).limit(1)
    ).first()
    return last, following


def _value_at(client: HAClient, entity_id: str, target_utc: datetime) -> tuple[str, str | None]:
    """Raw state and unit of the sensor at ``target_utc``."""
    points = client.history(entity_id, target_utc - timedelta(hours=6), target_utc)
    unit = None
    if points:
        point = points[-1]
        unit = point.attributes.get("unit_of_measurement")
        raw = point.state
    else:
        raise HAError(Msg("no_values", f"No values found for {entity_id} at {target_utc:%H:%M} UTC",
                          entity_id=entity_id, at=target_utc.astimezone(timezone.utc)))
    if unit is None:
        unit = client.state(entity_id).get("attributes", {}).get("unit_of_measurement")
    return raw, unit


def _logged(log: models.SyncLog, msg: Msg) -> Msg:
    """Set message, code and params of a sync log row; returns the message."""
    log.message, log.code, log.params = str(msg), msg.code, msg.params
    return msg


# The check whether a value was fetched already and its insert must not interleave: "pull now" clicked
# twice, or the daily job at the same moment, would store the reading twice. The history import
# (ha_api) takes it too.
PULL_LOCK = threading.Lock()


def pull_meter(
    session: Session, client: HAClient, meter: models.Meter, target: datetime, tz: ZoneInfo, force: bool = False
) -> PullResult:
    """Fetch the value at ``target`` (naive local time) and store it as reading."""
    with PULL_LOCK:
        return _pull_meter(session, client, meter, target, tz, force)


def _pull_meter(
    session: Session, client: HAClient, meter: models.Meter, target: datetime, tz: ZoneInfo, force: bool
) -> PullResult:
    entity_id = meter.ha_entity_id or ""
    done = session.scalars(
        select(models.SyncLog).where(
            models.SyncLog.meter_id == meter.id,
            models.SyncLog.target == target,
            models.SyncLog.status.in_(("ok", "review", "skipped")),
        )
    ).first()
    if done is not None:
        return PullResult(meter.id, target, "skipped", Msg("already_pulled", "already fetched"), done.value,
                          done.reading_id)

    same = session.scalars(
        select(models.Reading).where(
            models.Reading.meter_id == meter.id,
            models.Reading.at >= target - timedelta(hours=1),
            models.Reading.at <= target + timedelta(hours=1),
        )
    ).first()
    if same is not None:
        msg = Msg("reading_exists", "A reading already exists for this time")
        log = models.SyncLog(meter_id=meter.id, target=target, entity_id=entity_id, status="skipped",
                             value=same.value, reading_id=same.id)
        _logged(log, msg)
        session.add(log)
        session.commit()
        return PullResult(meter.id, target, "skipped", msg, same.value, same.id)

    recent_error = session.scalars(
        select(models.SyncLog).where(
            models.SyncLog.meter_id == meter.id,
            models.SyncLog.target == target,
            models.SyncLog.status == "error",
            models.SyncLog.at >= datetime.now() - RETRY_AFTER,
        )
    ).first()
    if recent_error is not None and not force:
        cause = from_stored(recent_error.message, recent_error.code, recent_error.params)
        return PullResult(meter.id, target, "skipped", Msg(
            "previous_attempt_failed", f"last attempt failed: {recent_error.message}",
            error=recent_error.message, cause=cause.as_dict() if cause is not None else None,
        ))

    log = models.SyncLog(meter_id=meter.id, target=target, entity_id=entity_id, status="error")
    session.add(log)
    try:
        raw, unit = _value_at(client, entity_id, target.replace(tzinfo=tz))
    except HAError as exc:
        msg = _logged(log, of_exception(exc))
        session.commit()
        return PullResult(meter.id, target, "error", msg)
    log.raw_value, log.raw_unit = raw[:100], unit
    if raw.strip().lower() in INVALID_STATES:
        msg = _logged(log, Msg("sensor_invalid_state", f"Sensor reports “{raw}”", state=raw))
        session.commit()
        return PullResult(meter.id, target, "error", msg)
    try:
        number = float(raw)
        if not math.isfinite(number):  # float() takes "nan" and "inf" as well
            raise ValueError(raw)
    except ValueError:
        msg = _logged(log, Msg("not_a_number", f"Not a number: “{raw}”", state=raw))
        session.commit()
        return PullResult(meter.id, target, "error", msg)
    value = convert(number, unit, meter.unit)
    if value is None:
        msg = _logged(log, Msg("unit_mismatch", f"Unit “{unit}” does not match the meter ({meter.unit})",
                         unit=unit, meter_unit=meter.unit))
        session.commit()
        return PullResult(meter.id, target, "error", msg)
    log.value = value

    last, following = neighbours(session, meter.id, target)
    meters, _ = repository.load_property_domain(session, meter.property_id)
    series = chain_series(chain(meters, str(meter.id)))
    reasons = check(meter, value, target, last, series, following)
    note = f"Home Assistant {entity_id}: {raw} {unit or ''}".strip()
    reading = models.Reading(
        meter_id=meter.id,
        at=target,
        value=value,
        source="home_assistant",
        status="review" if reasons else "valid",
        comment="; ".join([note, *reasons]),
    )
    session.add(reading)
    session.flush()
    log.status = "review" if reasons else "ok"
    msg = _logged(log, join(reasons, empty=Msg("accepted", "accepted")))
    log.reading_id = reading.id
    session.commit()
    return PullResult(meter.id, target, log.status, msg, value, reading.id)


def ha_timezone(session: Session, client: HAClient) -> ZoneInfo:
    from . import settings

    name = settings.get(session, "timezone")
    if not name:
        try:
            name = client.config().get("time_zone") or "Europe/Berlin"
        except HAError:
            name = "Europe/Berlin"
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):  # e.g. a time zone stored by an older version without check
        return ZoneInfo("Europe/Berlin")


def due_targets(session: Session, meter: models.Meter, pull_at: time, now_local: datetime) -> list[datetime]:
    """Target times not yet pulled: today (if past the pull time) and missed days within the history window."""
    last_day = now_local.date() if now_local.time() >= pull_at else now_local.date() - timedelta(days=1)
    first_day = last_day - timedelta(days=CATCH_UP_DAYS)
    newest_reading = session.scalars(
        select(models.Reading.at).where(models.Reading.meter_id == meter.id).order_by(models.Reading.at.desc()).limit(1)
    ).first()
    if newest_reading is not None:
        first_day = max(first_day, newest_reading.date())
    done = {
        row.date()
        for row in session.scalars(
            select(models.SyncLog.target).where(
                models.SyncLog.meter_id == meter.id,
                models.SyncLog.status.in_(("ok", "review", "skipped")),
                models.SyncLog.target >= datetime.combine(first_day, time.min),
            )
        )
        # an interim value of today ("Jetzt abrufen" before the pull time) does not replace the daily value
        if not (row.date() == now_local.date() and row.time() < pull_at)
    }
    targets = []
    day = first_day
    while day <= last_day:
        if day not in done:
            targets.append(datetime.combine(day, pull_at))
        day += timedelta(days=1)
    return targets


def linked_meters(session: Session, property_ids: list[int] | None = None) -> list[models.Meter]:
    """Meters with a Home Assistant sensor that get readings of their own (not retired, not virtual).

    ``property_ids``: only the meters of these properties (those using one Home Assistant instance).
    """
    query = select(models.Meter).where(
        models.Meter.ha_entity_id.is_not(None),
        models.Meter.ha_entity_id != "",
        models.Meter.retired.is_(False),
        models.Meter.formula.is_(None),
    )
    if property_ids is not None:
        query = query.where(models.Meter.property_id.in_(property_ids))
    return list(session.scalars(query).all())


def today_target(pull_at: time, now_local: datetime) -> datetime:
    """Today's value: at the pull time, or right now if the pull time has not come yet (naive local)."""
    target = datetime.combine(now_local.date(), pull_at)
    now = now_local.replace(second=0, microsecond=0)
    return min(target, now)


def pull_all(session: Session, client: HAClient, pull_at: time, now: datetime | None = None,
             property_ids: list[int] | None = None) -> list[PullResult]:
    """Everything due: missed days and today's value once the pull time has passed (the daily job)."""
    tz = ha_timezone(session, client)
    now_local = (now or datetime.now(tz)).astimezone(tz).replace(tzinfo=None)
    results: list[PullResult] = []
    for meter in linked_meters(session, property_ids):
        for target in due_targets(session, meter, pull_at, now_local):
            results.append(pull_meter(session, client, meter, target, tz))
    return results


def pull_now(session: Session, client: HAClient, pull_at: time, now: datetime | None = None,
             property_ids: list[int] | None = None) -> list[PullResult]:
    """The "Jetzt abrufen" button: everything due plus today's value of every meter.

    Before the pull time today's value is the current one (an interim value; the daily job still
    fetches the value at the pull time). One result per meter at least, so the user sees what
    happened to each meter instead of a bare "nothing due".
    """
    tz = ha_timezone(session, client)
    now_local = (now or datetime.now(tz)).astimezone(tz).replace(tzinfo=None)
    results = pull_all(session, client, pull_at, now_local.replace(tzinfo=tz), property_ids)
    have_today = {r.meter_id for r in results if r.target.date() == now_local.date()}
    target = today_target(pull_at, now_local)
    for meter in linked_meters(session, property_ids):
        if meter.id not in have_today:
            results.append(pull_meter(session, client, meter, target, tz, force=True))
    return results
