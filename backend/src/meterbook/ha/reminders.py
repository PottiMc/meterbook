"""Reading reminder: a notification through Home Assistant when a meter has not been read for a while.

A meter is due when its last reading (valid or waiting for review) is at least its interval old.
Meters read automatically from Home Assistant always have a fresh value and are never due, unless the
automatic pull stops working, which deserves a reminder as well. Virtual and retired meters are never due.

Sending: once a day at the earliest, after the reminder time. The same meters are reminded again after
``reminder_repeat_days`` (0 = only once); a meter that becomes due anew is reminded at once. When all
meters have been read, the notification is withdrawn (persistent notification, mobile app).
"""

from __future__ import annotations

import json
import logging
import re
import socket
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models
from ..domain import reminder_dates
from ..messages import Msg, of_exception
from . import settings
from .client import HAClient, HAError, supervisor_token

log = logging.getLogger("meterbook.ha")

# the add-on container's host name is "<repository>-<slug>", its panel "/hassio/ingress/<repository>_<slug>"
ADDON_HOST = re.compile(r"^([a-z0-9]+)-(meterbook)$")
TARGET = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)?$")

TEXTS = {
    "de": {
        "title": "Zählerstände ablesen",
        "title_property": "Zählerstände ablesen – {property}",
        "intro": "Bitte ablesen:",
        "last": "zuletzt {date}",
        "never": "noch nie abgelesen",
        "fixed": "Stichtag {date}",
        "open": "Meterbook öffnen",
        "test_title": "Meterbook: Test der Erinnerung",
        "test_none": "Die Erinnerung kommt hier an. Zurzeit ist kein Zähler fällig.",
    },
    "en": {
        "title": "Time to read your meters",
        "title_property": "Time to read your meters – {property}",
        "intro": "Please read:",
        "last": "last {date}",
        "never": "never read",
        "fixed": "reading day {date}",
        "open": "Open Meterbook",
        "test_title": "Meterbook: reminder test",
        "test_none": "The reminder arrives here. No meter is due at the moment.",
    },
}


@dataclass(frozen=True)
class MeterSchedule:
    """When a meter is to be read: its interval, its fixed days and what follows from its last reading."""

    meter_id: int
    name: str
    last_reading: datetime | None
    interval_days: int  # 0: no interval reminder
    dates: list[str]  # fixed days of the year, "MM-DD"
    automatic: bool  # read from Home Assistant
    due_since: date | None  # due today: since when (never read: today); None: not due
    reason: str | None  # interval | date | never (only when due)
    next_due: date | None  # not due: the next day it will be


# a reminder lists the due meters (kept as name for callers and tests)
DueMeter = MeterSchedule


@dataclass
class ReminderResult:
    property_id: int
    meter_ids: list[int]
    channel: str | None  # notify | persistent | None (not delivered)
    errors: list[Msg] = field(default_factory=list)


def interval_days(meter: models.Meter, default: int) -> int:
    return default if meter.reading_reminder_days is None else max(0, meter.reading_reminder_days)


def schedule(meter: models.Meter, last: datetime | None, today: date, default: int) -> MeterSchedule:
    days = interval_days(meter, default)
    dates = reminder_dates.from_db(meter.reading_reminder_dates)
    automatic = bool(meter.ha_entity_id)
    candidates: list[tuple[date, str]] = []
    upcoming: list[date] = []
    if days > 0:
        if last is None:
            candidates.append((today, "never"))
        else:
            interval_due = last.date() + timedelta(days=days)
            if interval_due <= today:
                candidates.append((interval_due, "interval"))
            else:
                upcoming.append(interval_due)
    if dates:
        fixed = reminder_dates.due_since(dates, last, today)
        if fixed is not None:
            candidates.append((fixed, "date"))
        nxt = reminder_dates.next_due(dates, last, today)
        if nxt is not None and nxt > today:
            upcoming.append(nxt)
    if candidates:
        since, reason = min(candidates)
        return MeterSchedule(meter.id, meter.name, last, days, dates, automatic, since, reason, None)
    return MeterSchedule(meter.id, meter.name, last, days, dates, automatic, None, None,
                         min(upcoming) if upcoming else None)


def schedules(session: Session, property_id: int, today: date) -> list[MeterSchedule]:
    """The reading plan of every active, real meter of the property (also those without a reminder)."""
    default = settings.number(session, "reminder_days")
    meters = [
        m for m in session.scalars(
            select(models.Meter)
            .where(models.Meter.property_id == property_id, models.Meter.retired.is_(False))
            .order_by(models.Meter.sort_order, models.Meter.id)
        )
        if not m.formula
    ]
    if not meters:
        return []
    last = dict(session.execute(
        select(models.Reading.meter_id, func.max(models.Reading.at))
        .where(models.Reading.meter_id.in_([m.id for m in meters]), models.Reading.status != "rejected")
        .group_by(models.Reading.meter_id)
    ).all())
    return [schedule(m, last.get(m.id), today, default) for m in meters]


def due_meters(session: Session, property_id: int, today: date) -> list[MeterSchedule]:
    """Meters of the property that are due: their interval has passed (or they were never read), or a
    fixed reading day has come without a reading on or shortly before it."""
    return [s for s in schedules(session, property_id, today) if s.due_since is not None]


# --- message ------------------------------------------------------------------


def language(client: HAClient) -> str:
    """German or English, after Home Assistant's language."""
    try:
        lang = str(client.config().get("language") or "de")
    except HAError:
        return "de"
    return "de" if lang.lower().startswith("de") else "en"


def _date(day: date, lang: str) -> str:
    return day.strftime("%d.%m.%Y") if lang == "de" else day.isoformat()


def compose(due: list[DueMeter], lang: str, property_title: str | None = None) -> tuple[str, str]:
    texts = TEXTS[lang]
    title = texts["title_property"].format(property=property_title) if property_title else texts["title"]
    items = []
    for d in due:
        notes = [texts["fixed"].format(date=_date(d.due_since, lang))] if d.reason == "date" and d.due_since else []
        notes.append(texts["last"].format(date=_date(d.last_reading.date(), lang)) if d.last_reading else texts["never"])
        items.append(f"{d.name} ({', '.join(notes)})")
    return title, f"{texts['intro']} {', '.join(items)}"


def link(session: Session) -> str:
    """Opened when the notification is tapped: the configured link, else the add-on's panel."""
    return settings.get(session, "reminder_link").strip() or default_link()


def default_link() -> str:
    if not supervisor_token():
        return ""
    match = ADDON_HOST.match(socket.gethostname())
    return f"/hassio/ingress/{match.group(1)}_{match.group(2)}" if match else ""


# --- sending ------------------------------------------------------------------


def parse_target(target: str) -> tuple[str, str] | None:
    """"notify.mobile_app_phone" or "mobile_app_phone" -> ("notify", "mobile_app_phone"); empty -> None."""
    target = target.strip()
    if not target:
        return None
    domain, _, service = target.partition(".")
    return (domain, service) if service else ("notify", domain)


def tag(property_id: int) -> str:
    return f"meterbook_reminder_{property_id}"


def _is_mobile_app(parsed: tuple[str, str] | None) -> bool:
    return parsed is not None and parsed[0] == "notify" and parsed[1].startswith("mobile_app_")


def send(client: HAClient, target: str, note_tag: str, title: str, text: str, url: str, lang: str) -> tuple[str | None, list[Msg]]:
    """Send through the notify service; if there is none or it fails, as a Home Assistant notification.

    Returns the channel used (``notify`` | ``persistent`` | None) and the errors on the way.
    """
    errors: list[Msg] = []
    parsed = parse_target(target)
    if parsed is not None:
        data: dict = {"title": title, "message": text}
        if _is_mobile_app(parsed):
            extra: dict = {"tag": note_tag}
            if url:
                extra |= {"url": url, "clickAction": url}  # iOS | Android
            data["data"] = extra
        try:
            client.call_service(*parsed, data)
            return "notify", errors
        except HAError as exc:
            errors.append(of_exception(exc))
    message = text + (f"\n\n[{TEXTS[lang]['open']}]({url})" if url else "")
    try:
        client.call_service("persistent_notification", "create",
                            {"notification_id": note_tag, "title": title, "message": message})
        return "persistent", errors
    except HAError as exc:
        errors.append(of_exception(exc))
        return None, errors


def withdraw(client: HAClient, target: str, note_tag: str, channel: str | None) -> None:
    """Remove the notification once the meters have been read (best effort)."""
    try:
        if channel == "persistent":
            client.call_service("persistent_notification", "dismiss", {"notification_id": note_tag})
        elif channel == "notify" and _is_mobile_app(parsed := parse_target(target)):
            client.call_service(*parsed, {"message": "clear_notification", "data": {"tag": note_tag}})
    except HAError as exc:
        log.info("Reminder could not be withdrawn: %s", exc)


def _load_state(session: Session) -> dict:
    try:
        state = json.loads(settings.get(session, "reminder_state") or "{}")
    except ValueError:
        return {}
    return state if isinstance(state, dict) else {}


def _sent_on(entry: dict) -> date | None:
    try:
        return date.fromisoformat(entry.get("date", ""))
    except (TypeError, ValueError):
        return None


def run(session: Session, client: HAClient, props: list[models.Property], now_local: datetime) -> list[ReminderResult]:
    """Remind the due meters of ``props`` (all using ``client``'s instance); ``now_local`` naive local time."""
    state = _load_state(session)
    today = now_local.date()
    target = settings.get(session, "reminder_target")
    repeat = settings.number(session, "reminder_repeat_days")
    after_time = now_local.time() >= settings.reminder_time(session)
    several = (session.scalar(select(func.count(models.Property.id))) or 0) > 1
    lang: str | None = None
    results: list[ReminderResult] = []
    changed = False
    for prop in props:
        key = str(prop.id)
        due = due_meters(session, prop.id, today)
        last = state.get(key) if isinstance(state.get(key), dict) else None
        if not due:
            if last is not None:
                withdraw(client, last.get("target", ""), tag(prop.id), last.get("channel"))
                del state[key]
                changed = True
            continue
        if not after_time:
            continue
        ids = [d.meter_id for d in due]
        if last is not None and (sent := _sent_on(last)) is not None:
            if sent >= today:
                continue
            new = set(ids) - set(last.get("meters") or [])
            if not new and (repeat == 0 or (today - sent).days < repeat):
                continue
        lang = lang or language(client)
        title, text = compose(due, lang, prop.title if several else None)
        channel, errors = send(client, target, tag(prop.id), title, text, link(session), lang)
        results.append(ReminderResult(prop.id, ids, channel, errors))
        # also after a failure: the next attempt follows tomorrow, not every few minutes
        state[key] = {"date": today.isoformat(), "meters": ids if channel else [], "channel": channel, "target": target}
        changed = True
    if changed:
        settings.put(session, "reminder_state", json.dumps(state))
        session.commit()
    return results


def send_test(session: Session, client: HAClient, prop: models.Property, today: date) -> tuple[str | None, list[Msg], list[DueMeter]]:
    """A test notification right now with the currently due meters; leaves the schedule untouched."""
    due = due_meters(session, prop.id, today)
    lang = language(client)
    if due:
        title, text = compose(due, lang, prop.title)
        title = f"{TEXTS[lang]['test_title']} · {title}"
    else:
        title, text = TEXTS[lang]["test_title"], TEXTS[lang]["test_none"]
    channel, errors = send(client, settings.get(session, "reminder_target"), f"meterbook_test_{prop.id}",
                           title, text, link(session), lang)
    return channel, errors, due
