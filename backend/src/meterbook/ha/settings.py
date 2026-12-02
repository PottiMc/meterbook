"""Home Assistant settings stored in the database."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from .client import SUPERVISOR_URL, HAClient, supervisor_token

DEFAULTS = {
    "ha_url": "",
    "ha_token": "",
    "pull_enabled": "1",
    "pull_time": "20:00",
    "push_enabled": "0",
    "timezone": "",  # empty: use Home Assistant's time zone
    # daily consumption and costs as long-term statistics (see statistics_import.py)
    "statistics_enabled": "0",
    "statistics_state": "{}",  # internal: day of the last import, per property
    # reading reminder (see reminders.py)
    "reminder_enabled": "0",
    "reminder_days": "30",  # default interval of a meter; 0 = no reminder unless a meter sets its own
    "reminder_target": "",  # notify service, e.g. notify.mobile_app_phone; empty: Home Assistant notification
    "reminder_time": "18:00",
    "reminder_repeat_days": "3",  # 0 = remind once until the meters have been read
    "reminder_link": "",  # opened when the notification is tapped; empty: the add-on panel (if known)
    "reminder_state": "{}",  # internal: what was sent last, per property
}


def get(session: Session, key: str) -> str:
    row = session.get(models.Setting, key)
    return row.value if row and row.value is not None else DEFAULTS.get(key, "")


def put(session: Session, key: str, value: str) -> None:
    row = session.get(models.Setting, key)
    if row is None:
        session.add(models.Setting(key=key, value=value))
    else:
        row.value = value


@dataclass(frozen=True)
class Connection:
    url: str
    token: str
    mode: str  # addon | token

    def client(self) -> HAClient:
        return HAClient(self.url, self.token)


def default_connection(session: Session) -> Connection | None:
    """The installation-wide connection: the add-on's Supervisor access, else address and token from the settings."""
    token = supervisor_token()
    if token:
        return Connection(SUPERVISOR_URL, token, "addon")
    url, token = get(session, "ha_url"), get(session, "ha_token")
    if url and token:
        return Connection(url, token, "token")
    return None


PROPERTY_MODES = ("default", "own", "none")


def property_mode(prop: models.Property) -> str:
    return prop.ha_mode if prop.ha_mode in PROPERTY_MODES else "default"


def connection(session: Session, prop: models.Property | None = None) -> Connection | None:
    """The Home Assistant of a property: its own instance, none, or the installation-wide one.

    Without a property: the installation-wide connection.
    """
    if prop is not None:
        mode = property_mode(prop)
        if mode == "none":
            return None
        if mode == "own":
            return Connection(prop.ha_url, prop.ha_token, "own") if prop.ha_url and prop.ha_token else None
    return default_connection(session)


def connection_groups(session: Session, property_ids: list[int] | None = None) -> list[tuple[Connection, list[models.Property]]]:
    """Properties grouped by the Home Assistant instance they use (one client per instance)."""
    query = select(models.Property).order_by(models.Property.id)
    if property_ids is not None:
        query = query.where(models.Property.id.in_(property_ids))
    groups: dict[tuple[str, str], tuple[Connection, list[models.Property]]] = {}
    for prop in session.scalars(query):
        conn = connection(session, prop)
        if conn is not None:
            groups.setdefault((conn.url, conn.token), (conn, []))[1].append(prop)
    return list(groups.values())


def _time(session: Session, key: str, fallback: time) -> time:
    try:
        hours, minutes = get(session, key).split(":")
        return time(int(hours), int(minutes))
    except ValueError:
        return fallback


def pull_time(session: Session) -> time:
    return _time(session, "pull_time", time(20, 0))


def reminder_time(session: Session) -> time:
    return _time(session, "reminder_time", time(18, 0))


def number(session: Session, key: str) -> int:
    """A non-negative whole number setting; the default if the stored value is unusable."""
    for raw in (get(session, key), DEFAULTS.get(key, "0")):
        try:
            return max(0, int(raw))
        except ValueError:
            continue
    return 0


def flag(session: Session, key: str) -> bool:
    return get(session, key) in ("1", "true", "yes")
