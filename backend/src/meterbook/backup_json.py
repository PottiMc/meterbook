"""Complete backup as JSON: every table with all its rows, readable by other tools.

The JSON file can be uploaded again like a database backup: it becomes a new database of kind
``upload`` (built with the current tables, checked like every other copy) that is then restored
from the backup list. Values a newer version does not know are left out, columns an older version
did not have get their defaults.

Secrets are not part of the file: the access token of a Home Assistant entered by hand has to be
entered again after a restore (the app needs none).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, create_engine, select
from sqlalchemy.engine import Engine

from . import __version__
from .db import Base

FORMAT = "meterbook-backup"
FORMAT_VERSION = 1
SECRET_SETTINGS = {"ha_token"}
SECRET_COLUMNS = {("property", "ha_token")}
# state of this installation, not data: a restore starts them fresh
SKIPPED_SETTINGS = {"integrity_notice"}


class JsonBackupError(ValueError):
    pass


def _tables():
    from . import models  # noqa: F401  (register the tables)

    return Base.metadata.sorted_tables


def _out(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return value


def export(engine: Engine, now: datetime | None = None) -> dict[str, Any]:
    """All data as one JSON-ready dictionary."""
    tables: dict[str, Any] = {}
    with engine.connect() as conn:
        for table in _tables():
            columns = [c.name for c in table.columns]
            rows = []
            for row in conn.execute(select(table)):
                values = dict(zip(columns, row))
                if table.name == "setting" and values.get("key") in SECRET_SETTINGS | SKIPPED_SETTINGS:
                    continue
                for (name, column) in SECRET_COLUMNS:
                    if name == table.name:
                        values[column] = None
                rows.append([_out(values[c]) for c in columns])
            tables[table.name] = {"columns": columns, "rows": rows}
    return {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "app_version": __version__,
        "created": (now or datetime.now()).isoformat(timespec="seconds"),
        "tables": tables,
    }


def dumps(data: dict[str, Any]) -> bytes:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def looks_like_json(data: bytes) -> bool:
    return data.removeprefix(b"\xef\xbb\xbf").lstrip()[:1] == b"{"  # also with a byte order mark


def _in(column, value: Any) -> Any:
    if value is None:
        return None
    try:
        if isinstance(column.type, DateTime):
            return datetime.fromisoformat(value)
        if isinstance(column.type, Date):
            return date.fromisoformat(value)
        if isinstance(column.type, Boolean):
            return bool(value)
    except (TypeError, ValueError) as exc:
        raise JsonBackupError(f"{column.table.name}.{column.name}: unusable value {value!r}") from exc
    return value


def parse(raw: bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:  # RecursionError: nested too deep
        raise JsonBackupError(f"no JSON file: {exc}") from exc
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise JsonBackupError("not a Meterbook JSON backup")
    version = data.get("format_version")
    if not isinstance(version, int) or version > FORMAT_VERSION:
        raise JsonBackupError(f"backup format {version!r} is newer than this version understands")
    tables = data.get("tables")
    if not isinstance(tables, dict) or not {"property", "meter", "reading"} <= tables.keys():
        raise JsonBackupError("the backup has no properties, meters or readings")
    for name, entry in tables.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("columns"), list) \
                or not isinstance(entry.get("rows"), list):
            raise JsonBackupError(f"table {name}: columns and rows are missing")
    return data


def to_database(data: dict[str, Any], target: Path) -> None:
    """Write the data of a JSON backup into the new database file ``target`` (current tables)."""
    engine = create_engine(f"sqlite:///{target}")
    try:
        Base.metadata.create_all(engine)
        with engine.begin() as conn:
            for table in _tables():
                entry = data["tables"].get(table.name)
                if not isinstance(entry, dict):
                    continue
                columns, rows = entry.get("columns"), entry.get("rows")
                if not isinstance(columns, list) or not isinstance(rows, list):
                    raise JsonBackupError(f"table {table.name}: columns and rows are missing")
                known = [(i, table.c[name]) for i, name in enumerate(columns) if name in table.c]
                values = []
                for row in rows:
                    if not isinstance(row, list) or len(row) != len(columns):
                        raise JsonBackupError(f"table {table.name}: a row does not match its columns")
                    values.append({column.name: _in(column, row[i]) for i, column in known})
                if values:
                    conn.execute(table.insert(), values)
    except JsonBackupError:
        raise
    except Exception as exc:  # noqa: BLE001 - constraint errors and the like: the file does not fit
        raise JsonBackupError(f"the data does not fit together: {exc}") from exc
    finally:
        engine.dispose()
    # foreign keys were not checked while inserting (rows of one table may refer to later ones)
    conn = sqlite3.connect(target)
    try:
        broken = conn.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        conn.close()
    if broken:
        raise JsonBackupError(f"{len(broken)} rows refer to rows that are missing (e.g. table {broken[0][0]})")
