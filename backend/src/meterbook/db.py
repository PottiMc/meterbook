"""Database setup (SQLite via SQLAlchemy)."""

from __future__ import annotations

import itertools
import os
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def data_dir() -> Path:
    path = Path(os.environ.get("METERBOOK_DATA_DIR", "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path


_generation = itertools.count(1)
_current_generation = 0


def data_generation() -> int:
    """Number that changes with every committed write to any database of this process.

    Caches of derived data (statistics, forecasts) key on it, so a reading, meter, contract or
    weather change makes them recompute on the next request.
    """
    return _current_generation


def _bump_generation() -> None:
    global _current_generation
    _current_generation = next(_generation)


_DIRTY = "meterbook_dirty"
_BUMP_ON_CHECKIN = "meterbook_bump_on_checkin"


def _track_writes(engine: Engine) -> None:
    @event.listens_for(engine, "before_cursor_execute")
    def _mark(conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip()[:6].upper() not in ("SELECT", "PRAGMA"):
            conn.info[_DIRTY] = True

    @event.listens_for(engine, "commit")
    def _commit(conn):
        if conn.info.pop(_DIRTY, False):
            # this runs just before the commit: bump now and again once the connection is
            # returned (after the commit), so nobody caches the old state under the new number
            _bump_generation()
            conn.info[_BUMP_ON_CHECKIN] = True

    @event.listens_for(engine, "rollback")
    def _rollback(conn):
        conn.info.pop(_DIRTY, None)

    @event.listens_for(engine.pool, "checkin")
    def _checkin(_dbapi_connection, record):
        if record is not None and record.info.pop(_BUMP_ON_CHECKIN, False):
            _bump_generation()
        # autocommit writes (no explicit commit) also count
        if record is not None and record.info.pop(_DIRTY, False):
            _bump_generation()


def make_engine(url: str | None = None) -> Engine:
    url = url or f"sqlite:///{data_dir() / 'meterbook.sqlite'}"
    engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_connection, _record):  # pragma: no cover - trivial
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    _track_writes(engine)
    return engine


class Database:
    def __init__(self, url: str | None = None):
        self.engine = make_engine(url)
        self.sessionmaker = sessionmaker(self.engine, expire_on_commit=False)

    def create_all(self) -> None:
        from . import models  # noqa: F401  (register tables)

        Base.metadata.create_all(self.engine)
        self._add_missing_columns()
        self._migrate_values()

    def _migrate_values(self) -> None:
        """Rewrite values stored by older versions (German setup values, setup assistant steps)."""
        from .domain.legacy_values import migrate_database

        migrate_database(self.engine)

    def _add_missing_columns(self) -> None:
        """Add columns that newer versions introduced to existing SQLite tables."""
        if self.engine.dialect.name != "sqlite":
            return
        with self.engine.begin() as conn:
            for table in Base.metadata.sorted_tables:
                existing = {row[1] for row in conn.exec_driver_sql(f'PRAGMA table_info("{table.name}")')}
                for column in table.columns:
                    if column.name in existing:
                        continue
                    ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {column.type.compile(self.engine.dialect)}'
                    default = column.default.arg if column.default is not None and not callable(column.default.arg) else None
                    if default is not None:
                        literal = f"'{default}'" if isinstance(default, str) else str(int(default) if isinstance(default, bool) else default)
                        ddl += f" DEFAULT {literal}"
                    conn.exec_driver_sql(ddl)
                # indexes added by newer versions
                for index in table.indexes:
                    index.create(conn, checkfirst=True)

    def session(self) -> Iterator[Session]:
        with self.sessionmaker() as session:
            yield session
