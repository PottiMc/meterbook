"""Backups in the app: list, create, download, upload, restore, delete; system status."""

from __future__ import annotations

import json
import threading
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import __version__, backup, backup_json, models
from .api import MsgRoute, get_session
from .db import Database, _bump_generation
from .messages import Msg
from .security import is_addon, read_upload

router = APIRouter(prefix="/api", route_class=MsgRoute)

MAX_UPLOAD_BYTES = 60 * 1_000_000
# one restore at a time; creating backups meanwhile would copy a half-restored state
_RESTORE_LOCK = threading.Lock()


class BackupOut(BaseModel):
    name: str
    kind: str = Field(description="daily | update | delete | import | manual | restore | snapshot | upload")
    created: datetime
    size: int = Field(description="bytes")


class BackupListOut(BaseModel):
    available: bool = Field(description="false for a database without a file (tests, in memory)")
    backups: list[BackupOut]
    keep: dict[str, int] = Field(description="how many backups of each kind are kept")


class RestoreOut(BaseModel):
    restored: str
    previous_state: str | None = Field(description="backup of the state that was replaced")


class IntegrityNotice(BaseModel):
    code: str = Field(description="restored (from a backup) | no_backup (started empty)")
    problem: str | None = None
    damaged_file: str | None = Field(None, description="the damaged database, kept next to the database")
    backup: str | None = None
    backup_created: str | None = None
    at: str | None = None


class SystemStatusOut(BaseModel):
    version: str
    addon: bool = Field(description="running as Home Assistant add-on")
    database_ok: bool
    integrity_notice: IntegrityNotice | None
    last_backup: BackupOut | None


def _db(request: Request) -> Database:
    return request.app.state.db


def _out(info: backup.BackupInfo) -> BackupOut:
    return BackupOut(name=info.name, kind=info.kind, created=info.created, size=info.size)


def _require_file(db: Database):
    if db.file is None:
        raise HTTPException(409, Msg("backup.unavailable", "Backups need a database file"))
    return db.file


def _path(db: Database, name: str):
    path = backup.resolve(db.file, name)
    if path is None:
        raise HTTPException(404, Msg("backup.not_found", f"Backup {name} not found", name=name))
    return path


@router.get("/backups", response_model=BackupListOut)
def list_backups(request: Request):
    db = _db(request)
    return BackupListOut(available=db.file is not None, backups=[_out(i) for i in backup.list_backups(db.file)],
                         keep=backup.KEEP)


@router.post("/backups", response_model=BackupOut, status_code=201)
def create_backup(request: Request):
    db = _db(request)
    _require_file(db)
    with _RESTORE_LOCK:
        try:
            info = backup.create(db.engine, "manual")
        except backup.BackupError as exc:
            raise HTTPException(500, Msg("backup.failed", f"Backup failed: {exc}", error=str(exc))) from exc
    if info is None:
        raise HTTPException(409, Msg("backup.unavailable", "Backups need a database file"))
    return _out(info)


@router.get("/backups/{name}/download")
def download_backup(name: str, request: Request):
    path = _path(_db(request), name)
    return FileResponse(path, media_type="application/vnd.sqlite3", filename=name,
                        headers={"Cache-Control": "no-store"})


@router.get("/backups/export.json")
def export_json(request: Request):
    """Complete backup as JSON (all tables; without the access token of a Home Assistant entered by hand)."""
    db = _db(request)
    now = datetime.now()
    body = backup_json.dumps(backup_json.export(db.engine, now))
    name = f"meterbook-{now.strftime('%Y%m%d-%H%M%S')}.json"
    return Response(body, media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.post("/backups/upload", response_model=BackupOut, status_code=201)
async def upload_backup(request: Request, file: UploadFile = File(...)):
    """Upload a database file or a JSON backup (e.g. from a standalone installation); it is offered for restore."""
    db = _db(request)
    db_file = _require_file(db)
    data = await read_upload(file, MAX_UPLOAD_BYTES)
    try:
        info = backup.add_upload(db_file, data)
    except backup.BackupError as exc:
        raise HTTPException(422, Msg("backup.upload_invalid", f"Not a usable Meterbook database: {exc}",
                                     error=str(exc))) from exc
    return _out(info)


@router.post("/backups/{name}/restore", response_model=RestoreOut)
def restore_backup(name: str, request: Request):
    """Replace all data with the backup. The current state is kept as backup of kind ``restore``."""
    db = _db(request)
    _path(db, name)
    with _RESTORE_LOCK:
        try:
            previous = backup.restore(db.engine, name)
        except backup.BackupError as exc:
            raise HTTPException(422, Msg("backup.damaged", f"The backup is damaged: {exc}", error=str(exc))) from exc
        # the backup may come from an older version: bring it up to date (no extra backup of it)
        db.create_all(backup_before_migration=False)
        _bump_generation()
    return RestoreOut(restored=name, previous_state=previous.name if previous else None)


@router.delete("/backups/{name}", status_code=204)
def delete_backup(name: str, request: Request):
    _path(_db(request), name).unlink(missing_ok=True)


# --- system status ------------------------------------------------------------------------------------


NOTICE_KEY = "integrity_notice"


@router.get("/system/status", response_model=SystemStatusOut)
def system_status(request: Request, session: Session = Depends(get_session)):
    db = _db(request)
    row = session.get(models.Setting, NOTICE_KEY)
    notice = None
    if row is not None and row.value:
        try:
            notice = IntegrityNotice(**json.loads(row.value))
        except (ValueError, TypeError):
            notice = None
    backups = backup.list_backups(db.file)
    return SystemStatusOut(version=__version__, addon=is_addon(), database_ok=db.healthy(),
                           integrity_notice=notice, last_backup=_out(backups[0]) if backups else None)


@router.delete("/system/integrity-notice", status_code=204)
def dismiss_integrity_notice(session: Session = Depends(get_session)):
    row = session.get(models.Setting, NOTICE_KEY)
    if row is not None:
        session.delete(row)
        session.commit()
