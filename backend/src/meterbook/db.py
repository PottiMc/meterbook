"""Database setup (SQLite via SQLAlchemy)."""

from __future__ import annotations

import itertools
import json
import logging
import os
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


log = logging.getLogger("meterbook.db")

# How long a write waits for another one to finish (the scheduler and a request can meet)
BUSY_TIMEOUT_S = 15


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
    sqlite_args = {"check_same_thread": False, "timeout": BUSY_TIMEOUT_S}
    engine = create_engine(url, connect_args=sqlite_args if url.startswith("sqlite") else {})

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_connection, _record):  # pragma: no cover - trivial
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            # every commit reaches the disk before it is confirmed (default, stated explicitly)
            cursor.execute("PRAGMA synchronous=FULL")
            cursor.close()

    _track_writes(engine)
    return engine


class Database:
    """The app's database.

    Opening it checks the file first: a damaged database is moved aside and replaced by the newest
    sound backup (``startup_notice`` then says what happened). :meth:`create_all` takes a backup
    before a new version migrates an existing database.
    """

    def __init__(self, url: str | None = None):
        from . import backup

        url = url or f"sqlite:///{data_dir() / 'meterbook.sqlite'}"
        self.startup_notice: dict | None = None
        db_file = backup.file_of_url(url)
        if db_file is not None:
            self.startup_notice = backup.recover_at_startup(db_file)
        self.engine = make_engine(url)
        self.sessionmaker = sessionmaker(self.engine, expire_on_commit=False)
        self.file = db_file

    def create_all(self, backup_before_migration: bool = True) -> None:
        from . import __version__, backup, models  # noqa: F401  (models: register tables)

        existed = "setting" in inspect(self.engine).get_table_names()
        stored = self._stored_version() if existed else None
        if existed and stored != __version__:
            logging.getLogger("meterbook").info("Update from %s to %s", stored or "an older version", __version__)
            if backup_before_migration:
                # migrations below change an existing database: keep the state before them
                backup.create_safely(self.engine, "update")
        Base.metadata.create_all(self.engine)
        self._add_missing_columns()
        self._migrate_values()
        with self.engine.begin() as conn:
            self._put(conn, "app_version", __version__)
            if self.startup_notice is not None:
                self._put(conn, "integrity_notice", json.dumps(self.startup_notice))
                self.startup_notice = None
        if self.file is not None:
            from .backup import restrict

            # holds the token of an own Home Assistant instance: readable by the app only
            restrict(self.file)

    def _stored_version(self) -> str | None:
        with self.engine.connect() as conn:
            return conn.execute(text("SELECT value FROM setting WHERE key = 'app_version'")).scalar()

    @staticmethod
    def _put(conn, key: str, value: str) -> None:
        conn.execute(text("DELETE FROM setting WHERE key = :key"), {"key": key})
        conn.execute(text("INSERT INTO setting (key, value) VALUES (:key, :value)"), {"key": key, "value": value})

    def healthy(self) -> bool:
        """The database answers a query."""
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:  # noqa: BLE001
            log.exception("Database health check failed")
            return False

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
