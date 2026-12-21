"""Background job: pull at the configured time (default 20:00), catch up missed
days after a restart, refresh the Home Assistant sensors."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from ..db import Database
from . import push, reminders, settings, statistics_import, sync
from .client import HAError

log = logging.getLogger("meterbook.ha")

CHECK_INTERVAL = timedelta(minutes=5)
PUSH_INTERVAL = timedelta(minutes=15)
WEATHER_INTERVAL = timedelta(hours=6)


def refresh_weather(db: Database) -> int:
    """Refresh the weather service data (and the own sensor) for every property with a location."""
    from .. import models
    from ..weather_api import refresh_property_weather

    count = 0
    with db.sessionmaker() as session:
        for prop in session.query(models.Property).filter(models.Property.latitude.is_not(None)).all():
            try:
                result = refresh_property_weather(session, prop)
            except Exception:  # noqa: BLE001 - one property must not stop the others
                session.rollback()
                log.exception("Weather refresh of property %s failed", prop.id)
                continue
            count += result.service_days + result.ha_days
    return count


def refresh_consumer_sensors(db: Database) -> int:
    """Fetch the measured consumption of the household consumers (sensors of "Other consumers")."""
    from .. import models
    from . import consumer_sensors

    count = 0
    with db.sessionmaker() as session:
        props = [p for p in session.query(models.Property).all() if consumer_sensors.links(p)]
        groups = settings.connection_groups(session, [p.id for p in props]) if props else []
        for conn, group in groups:
            with conn.client() as client:
                for prop in group:
                    try:
                        result = consumer_sensors.refresh_property(session, prop, client)
                    except Exception:  # noqa: BLE001 - one property must not stop the others
                        session.rollback()
                        log.exception("Consumer sensors of property %s failed", prop.id)
                        continue
                    count += result.days
                    if result.messages:
                        log.warning("Consumer sensors: %s", "; ".join(str(m) for m in result.messages[:3]))
    return count


def run_once(db: Database, push_due: bool = False, force_push: bool = False, now: datetime | None = None) -> dict:
    """One tick: pull whatever is due; push sensors when enabled and due (or after new values)."""
    summary: dict = {"pulled": [], "pushed": 0, "reminded": [], "statistics": 0, "errors": [], "connected": False}
    with db.sessionmaker() as session:
        # one round per Home Assistant instance: properties can use different ones
        for conn, props in settings.connection_groups(session):
            summary["connected"] = True
            ids = [p.id for p in props]
            pulled: list = []
            with conn.client() as client:
                if settings.flag(session, "pull_enabled"):
                    try:
                        results = sync.pull_all(session, client, settings.pull_time(session), now, ids)
                        pulled = [r.__dict__ for r in results if r.status != "skipped"]
                    except HAError as exc:
                        summary["errors"].append(str(exc))
                wants_push = settings.flag(session, "push_enabled") and (push_due or pulled)
                if wants_push or force_push:
                    count, errors = push.push_all(session, client, ids)
                    summary["pushed"] += count
                    summary["errors"].extend(errors)
                if settings.flag(session, "statistics_enabled"):
                    try:
                        tz = sync.ha_timezone(session, client)
                        now_local = (now or datetime.now(tz)).astimezone(tz).replace(tzinfo=None)
                        for result in statistics_import.run(session, client, props, tz, now_local):
                            summary["statistics"] += result.rows
                            summary["errors"].extend(result.errors)
                    except HAError as exc:
                        summary["errors"].append(str(exc))
                    except Exception as exc:  # a bug here must not stop the other connections
                        session.rollback()
                        log.exception("statistics import failed")
                        summary["errors"].append(f"statistics import: {exc}")
                if settings.flag(session, "reminder_enabled"):
                    try:
                        tz = sync.ha_timezone(session, client)
                        now_local = (now or datetime.now(tz)).astimezone(tz).replace(tzinfo=None)
                        for result in reminders.run(session, client, props, now_local):
                            summary["reminded"].append(result.__dict__)
                            summary["errors"].extend(result.errors)
                    except HAError as exc:
                        summary["errors"].append(str(exc))
                    except Exception as exc:  # a bug here must not stop the other connections
                        session.rollback()
                        log.exception("reading reminder failed")
                        summary["errors"].append(f"reading reminder: {exc}")
            summary["pulled"].extend(pulled)
    return summary


def maintenance(db: Database) -> None:
    """Daily backup of the database and removal of import previews nobody committed."""
    from .. import backup
    from ..db import data_dir
    from ..security import remove_stale_previews

    if db.file is not None and backup.daily_due(db.file):
        backup.create_safely(db.engine, "daily")
    removed = remove_stale_previews(data_dir() / "imports")
    if removed:
        log.info("Removed %d old import previews", removed)


async def loop(db: Database) -> None:
    last_push: datetime | None = None
    last_weather: datetime | None = None
    while True:
        try:
            await asyncio.to_thread(maintenance, db)
        except Exception:  # noqa: BLE001 - keep the loop alive
            log.exception("Maintenance failed")
        try:
            if last_weather is None or datetime.now() - last_weather >= WEATHER_INTERVAL:
                last_weather = datetime.now()
                try:
                    days = await asyncio.to_thread(refresh_weather, db)
                    if days:
                        log.info("Weather: %d days updated", days)
                except Exception:  # noqa: BLE001 - keep the loop alive
                    log.exception("Weather refresh failed")
                consumer_days = await asyncio.to_thread(refresh_consumer_sensors, db)
                if consumer_days:
                    log.info("Consumer sensors: %d days updated", consumer_days)
        except Exception:  # noqa: BLE001 - keep the loop alive
            log.exception("Consumer sensor refresh failed")
        try:
            due = last_push is None or datetime.now() - last_push >= PUSH_INTERVAL
            summary = await asyncio.to_thread(run_once, db, due)
            if summary["pushed"]:
                last_push = datetime.now()
            if summary["pulled"]:
                log.info("Home Assistant: %d Werte abgerufen", len(summary["pulled"]))
            if summary["statistics"]:
                log.info("Home Assistant: %d statistics rows written", summary["statistics"])
            for reminded in summary["reminded"]:
                log.info("Reading reminder for property %s: %d meters (%s)", reminded["property_id"],
                         len(reminded["meter_ids"]), reminded["channel"] or "not delivered")
            if summary["errors"]:
                log.warning("Home Assistant: %s", "; ".join(str(e) for e in summary["errors"][:3]))
        except Exception:  # noqa: BLE001 - keep the loop alive
            log.exception("Home Assistant job failed")
        await asyncio.sleep(CHECK_INTERVAL.total_seconds())
