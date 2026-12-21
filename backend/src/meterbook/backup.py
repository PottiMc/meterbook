"""Backups of the SQLite database, its integrity check and restore.

Every copy is made with SQLite's online backup API, so it is consistent even while the app
writes; a plain file copy of a database in WAL mode is not (the ``-wal`` file holds the latest
changes and is copied at another moment). Copies are stored in ``backups/`` next to the database,
which for the app is its ``/data`` folder: Home Assistant backups include them.

Kinds of copies and how many of each are kept:

==========  ==========================================================  ====
daily       once a day (scheduler)                                      7
update      before a new version migrates the database at start-up     5
delete      before a property is deleted                                10
import      before an import is saved                                   10
manual      on request in the app                                       10
restore     the state that a restore replaced                           5
snapshot    right before a Home Assistant backup (``backup_pre``)       1
upload      a database file uploaded in the app (e.g. from a former     5
            standalone installation), offered for restore
==========  ==========================================================  ====

Command line (used by the app's ``backup_pre`` hook)::

    python -m meterbook.backup snapshot
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.engine import Engine, make_url

log = logging.getLogger("meterbook.backup")

KEEP = {"daily": 7, "update": 5, "delete": 10, "import": 10, "manual": 10, "restore": 5, "snapshot": 1,
        "upload": 5}
DIR_NAME = "backups"
# meterbook-20261202-174501-daily.sqlite (a second copy in the same second gets ".2")
_NAME = re.compile(r"^meterbook-(\d{8}-\d{6})(?:\.(\d+))?-([a-z]+)\.sqlite$")


class BackupError(RuntimeError):
    pass


@dataclass(frozen=True)
class BackupInfo:
    name: str
    kind: str
    created: datetime
    size: int


# --- locations ------------------------------------------------------------------------------------


def file_of_url(url: str) -> Path | None:
    """The database file of a SQLAlchemy URL; None for an in-memory or non-SQLite database."""
    parsed = make_url(url)
    if not parsed.get_backend_name() == "sqlite":
        return None
    name = parsed.database
    if not name or name == ":memory:" or name.startswith("file::memory:"):
        return None
    return Path(name)


def database_file(engine: Engine) -> Path | None:
    """The database file behind ``engine``."""
    return file_of_url(engine.url.render_as_string(hide_password=False))


def backup_dir(db_file: Path) -> Path:
    path = db_file.parent / DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def _info(path: Path) -> BackupInfo | None:
    match = _NAME.match(path.name)
    if not match:
        return None
    return BackupInfo(path.name, match[3], datetime.strptime(match[1], "%Y%m%d-%H%M%S"), path.stat().st_size)


def list_backups(db_file: Path | None) -> list[BackupInfo]:
    """All backups, newest first."""
    if db_file is None:
        return []
    directory = db_file.parent / DIR_NAME
    if not directory.is_dir():
        return []
    infos = [i for p in directory.iterdir() if p.is_file() and (i := _info(p)) is not None]
    return sorted(infos, key=_order, reverse=True)


def _order(info: BackupInfo) -> tuple[datetime, int]:
    """Oldest first: by time, then by the number of the copy in the same second (.10 after .9)."""
    match = _NAME.match(info.name)
    return info.created, int(match[2]) if match and match[2] else 1


def resolve(db_file: Path | None, name: str) -> Path | None:
    """Path of the backup ``name``; None if there is none (or the name is no backup name)."""
    if db_file is None or not _NAME.match(name):
        return None
    path = db_file.parent / DIR_NAME / name
    return path if path.is_file() else None


# --- integrity ------------------------------------------------------------------------------------


def _quick_check(conn: sqlite3.Connection) -> str | None:
    rows = [r[0] for r in conn.execute("PRAGMA quick_check").fetchall()]
    return None if rows == ["ok"] else "; ".join(str(r) for r in rows[:5])


def check_file(path: Path, read_only: bool = True) -> str | None:
    """None if ``path`` is a sound SQLite database, else what is wrong with it."""
    try:
        uri = f"{path.resolve().as_uri()}?mode=ro" if read_only else path.resolve().as_uri()
        conn = sqlite3.connect(uri, uri=True)
        try:
            problem = _quick_check(conn)
            if problem is None and read_only:
                # a file that is not a database at all fails only on the first real read
                conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
            return problem
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return str(exc) or exc.__class__.__name__


# --- creating -------------------------------------------------------------------------------------


def _target(directory: Path, kind: str, now: datetime) -> Path:
    """A new name, numbered after every copy of the same second (also after pruned ones: a reused
    lower number would sort as the oldest copy and be pruned at once)."""
    stamp = now.strftime("%Y%m%d-%H%M%S")
    numbers = [int(m[2]) if m[2] else 1 for p in directory.glob(f"meterbook-{stamp}*")
               if (m := _NAME.match(p.name.removesuffix(".part").removesuffix(".upload"))) and m[1] == stamp]
    if not numbers:
        return directory / f"meterbook-{stamp}-{kind}.sqlite"
    return directory / f"meterbook-{stamp}.{max(numbers) + 1}-{kind}.sqlite"


def restrict(path: Path) -> None:
    """Make a database file readable by its owner only (POSIX; a no-op on Windows)."""
    if os.name == "posix" and path.exists():
        os.chmod(path, 0o600)


def _copy_into(source: sqlite3.Connection, target: Path) -> None:
    """Consistent copy of ``source`` into the new file ``target`` (checked; removed on failure)."""
    part = target.with_name(target.name + ".part")
    part.unlink(missing_ok=True)
    dst = sqlite3.connect(part)
    try:
        source.backup(dst)
        # the copy is a single self-contained file, not a WAL database with -wal/-shm companions
        dst.execute("PRAGMA journal_mode=DELETE")
        problem = _quick_check(dst)
    except sqlite3.Error as exc:
        problem = str(exc)
    finally:
        dst.close()
    if problem is not None:
        part.unlink(missing_ok=True)
        raise BackupError(f"backup copy is not sound: {problem}")
    restrict(part)
    os.replace(part, target)


def prune(db_file: Path, kind: str) -> None:
    keep = KEEP.get(kind, 10)
    for info in [i for i in list_backups(db_file) if i.kind == kind][keep:]:
        (db_file.parent / DIR_NAME / info.name).unlink(missing_ok=True)


def create(engine: Engine, kind: str, now: datetime | None = None) -> BackupInfo | None:
    """A consistent copy of the database. None if there is no database file to copy."""
    if kind not in KEEP:
        raise ValueError(f"unknown backup kind {kind!r}")
    db_file = database_file(engine)
    if db_file is None or not db_file.exists():
        return None
    target = _target(backup_dir(db_file), kind, now or datetime.now())
    with engine.connect() as conn:
        _copy_into(conn.connection.driver_connection, target)
    prune(db_file, kind)
    log.info("Backup %s created", target.name)
    return _info(target)


def create_safely(engine: Engine, kind: str) -> BackupInfo | None:
    """Like :func:`create`, but a failure is only logged (the action it guards goes on)."""
    try:
        return create(engine, kind)
    except Exception:  # noqa: BLE001 - a missing backup must not block the user's action
        log.exception("Backup (%s) failed", kind)
        return None


def last_backup(db_file: Path | None, kind: str) -> BackupInfo | None:
    return next((i for i in list_backups(db_file) if i.kind == kind), None)


def daily_due(db_file: Path | None, now: datetime | None = None) -> bool:
    last = last_backup(db_file, "daily")
    return last is None or (now or datetime.now()) - last.created >= timedelta(hours=23)


def add_upload(db_file: Path, data: bytes, now: datetime | None = None) -> BackupInfo:
    """Store an uploaded database file as backup of kind ``upload`` (checked: a sound Meterbook database).

    A JSON backup (see backup_json) is turned into a database of the current version first.
    """
    from . import backup_json

    is_json = backup_json.looks_like_json(data)
    if not is_json and not data.startswith(b"SQLite format 3\x00"):
        raise BackupError("neither an SQLite database nor a Meterbook JSON backup")
    target = _target(backup_dir(db_file), "upload", now or datetime.now())
    part = target.with_name(target.name + ".upload")
    part.unlink(missing_ok=True)
    if is_json:
        try:
            backup_json.to_database(backup_json.parse(data), part)
        except backup_json.JsonBackupError as exc:
            part.unlink(missing_ok=True)
            raise BackupError(str(exc)) from exc
    else:
        content = bytearray(data)
        if len(content) > 19 and content[18] == 2 and content[19] == 2:
            # copied from a database in WAL mode: mark it as a plain file (bytes 18/19 = 1) so that it
            # opens read-only without -wal/-shm companions (what was only in the -wal is not in the file)
            content[18] = content[19] = 1
        part.write_bytes(bytes(content))
    try:
        problem = check_file(part)
        if problem is None:
            conn = sqlite3.connect(f"{part.resolve().as_uri()}?mode=ro", uri=True)
            try:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
                if not {"property", "meter", "reading"} <= tables:
                    problem = "not a Meterbook database"
                else:
                    # a single file even if the upload was a WAL database
                    _copy_into(conn, target)
            finally:
                conn.close()
        if problem is not None:
            raise BackupError(problem)
    finally:
        part.unlink(missing_ok=True)
    prune(db_file, "upload")
    return _info(target)


# --- restoring ------------------------------------------------------------------------------------


def restore(engine: Engine, name: str) -> BackupInfo | None:
    """Replace the content of the database with the backup ``name``.

    The current state is kept first as a ``restore`` backup (returned). The caller runs the
    migrations afterwards, since the backup may come from an older version.
    """
    db_file = database_file(engine)
    path = resolve(db_file, name)
    if path is None:
        raise FileNotFoundError(name)
    problem = check_file(path)
    if problem is not None:
        raise BackupError(f"backup {name} is damaged: {problem}")
    safety = create(engine, "restore")
    src = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        with engine.connect() as conn:
            src.backup(conn.connection.driver_connection)
    finally:
        src.close()
    log.warning("Database restored from backup %s (previous state: %s)", name, safety.name if safety else "-")
    return safety


def _companions(db_file: Path) -> list[Path]:
    return [db_file.with_name(db_file.name + suffix) for suffix in ("-wal", "-shm", "-journal")]


def recover_at_startup(db_file: Path, now: datetime | None = None) -> dict | None:
    """Check the database before it is opened. A damaged file is moved aside and replaced by the
    newest sound backup. Returns a notice for the user, or None if the database is fine.
    """
    if not db_file.exists() or db_file.stat().st_size == 0:
        return None
    problem = check_file(db_file, read_only=False)
    if problem is None:
        return None
    now = now or datetime.now()
    stamp = now.strftime("%Y%m%d-%H%M%S")
    damaged = db_file.with_name(f"{db_file.stem}-damaged-{stamp}{db_file.suffix}")
    log.error("Database %s is damaged (%s); moving it to %s", db_file, problem, damaged.name)
    os.replace(db_file, damaged)
    for companion in _companions(db_file):
        if companion.exists():
            os.replace(companion, damaged.with_name(damaged.name + companion.name[len(db_file.name):]))
    notice = {"code": "damaged", "problem": problem, "damaged_file": damaged.name, "at": now.isoformat(timespec="seconds")}
    for info in list_backups(db_file):
        path = db_file.parent / DIR_NAME / info.name
        if check_file(path) is not None:
            continue
        src = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            _copy_into(src, db_file)
        finally:
            src.close()
        log.error("Database restored from backup %s", info.name)
        return notice | {"code": "restored", "backup": info.name, "backup_created": info.created.isoformat()}
    log.error("No sound backup found; starting with an empty database")
    return notice | {"code": "no_backup"}


# --- Home Assistant backup hook ---------------------------------------------------------------------


def snapshot(db_file: Path) -> BackupInfo | None:
    """Consistent copy for a Home Assistant backup, and fold the WAL into the main file so that the
    live files in the backup are as complete as possible as well."""
    if not db_file.exists():
        return None
    conn = sqlite3.connect(db_file, timeout=30)
    try:
        target = _target(backup_dir(db_file), "snapshot", datetime.now())
        _copy_into(conn, target)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    prune(db_file, "snapshot")
    return _info(target)


def main(argv: list[str] | None = None) -> int:
    from .db import data_dir

    args = sys.argv[1:] if argv is None else argv
    if args != ["snapshot"]:
        print("usage: python -m meterbook.backup snapshot", file=sys.stderr)
        return 2
    try:
        info = snapshot(data_dir() / "meterbook.sqlite")
        print(f"meterbook: snapshot {info.name if info else '(no database)'}")
    except Exception as exc:  # noqa: BLE001 - never make the Home Assistant backup fail
        print(f"meterbook: snapshot failed: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
