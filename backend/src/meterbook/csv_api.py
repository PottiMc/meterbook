"""CSV import API: template, preview, commit."""

from __future__ import annotations

import bisect
import json
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import backup, models
from .api import MsgRoute, _get, _same_unit, check_token, claimed_preview, get_session
from .db import data_dir
from .domain.model import Reading
from .domain.units import default_energy_factor
from .ha.units import convert
from .importers import csv_import
from .messages import Msg, codes, fields
from .schemas import MessageCode
from .security import read_upload

router = APIRouter(prefix="/api/import/csv", route_class=MsgRoute)
_SAME_TIME = timedelta(seconds=60)


class CsvMeterPreview(BaseModel):
    name: str
    kind: str | None
    unit: str | None
    target_meter_id: int | None
    target_meter_name: str | None
    action: str  # add | create | skip | error
    readings: int
    new_readings: int
    duplicates: int
    first: datetime | None
    last: datetime | None
    consumption_mode: bool
    problem: str | None = None
    problem_code: str | None = None
    problem_params: dict | None = None


class CsvPreviewOut(BaseModel):
    token: str
    filename: str | None
    rows: int
    delimiter: str
    has_header: bool
    meters: list[CsvMeterPreview]
    errors: list[str]
    warnings: list[str]
    error_codes: list[MessageCode] = Field(default_factory=list, description="Parallel to errors")
    warning_codes: list[MessageCode] = Field(default_factory=list, description="Parallel to warnings")


class CsvCommitIn(BaseModel):
    token: str
    property_id: int
    meter_id: int | None = None


class CsvCommitOut(BaseModel):
    property_id: int
    created_meters: int
    readings: int
    skipped: int


def _dir():
    path = data_dir() / "imports"
    path.mkdir(parents=True, exist_ok=True)
    return path


@router.get("/template")
def template(lang: str = Query("en", pattern="^[a-z]{2}$", description="de: German headers and examples")):
    """Template file. English by default; ``?lang=de`` gives the German headers (both are accepted on import)."""
    name = "meterbook-template.de.csv" if lang == "de" else "meterbook-template.csv"
    return Response(
        csv_import.template_csv(lang),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/vorlage", include_in_schema=False)
def template_legacy():
    """Old path of the German template (see domain/legacy_values.API_PATHS)."""
    return template("de")


def _plan(session: Session, property_id: int, raw: bytes, meter_id: int | None):
    prop = _get(session, models.Property, property_id)
    target = None
    if meter_id is not None:
        target = _get(session, models.Meter, meter_id)
        if target.property_id != prop.id or target.formula:
            raise HTTPException(422, Msg("csv.target_invalid", "The meter does not belong to this property or is virtual",
                                         meter_id=meter_id))
    result = csv_import.parse(raw, default_meter=target.name if target else None)
    existing = [m for m in prop.meters if not m.formula]
    # a chosen target takes the readings of a file without meter column; a file listing several
    # meters must not be merged into one of them
    several = target is not None and len(result.meters) > 1
    plans = []
    for cm in result.meters:
        meter = target
        if meter is None:
            meter = next((m for m in existing if cm.number and m.meter_number and m.meter_number.lower() == cm.number.lower()), None)
            meter = meter or next((m for m in existing if m.name.strip().lower() == cm.name.strip().lower()), None)
        readings = list(cm.readings)
        unit_problem = None
        if meter is not None and cm.file_unit and meter.unit and not _same_unit(cm.file_unit, meter.unit):
            # the file's values (already in its first unit) into the unit of the existing meter
            factor = convert(1.0, cm.file_unit, meter.unit)
            if factor is None:
                unit_problem = Msg("csv.unit_mismatch_meter",
                                   f"Unit “{cm.file_unit}” of the file does not match the meter “{meter.name}” "
                                   f"({meter.unit})", unit=cm.file_unit, meter=meter.name, meter_unit=meter.unit)
            else:
                readings = [Reading(at=r.at, value=r.value * factor) for r in readings]
        if cm.consumption_mode:
            start = 0.0
            if meter is not None and readings:
                before = [r for r in meter.readings if r.status == "valid" and r.at < readings[0].at]
                start = max(before, key=lambda r: r.at).value if before else 0.0
            total, cumulative = start, []
            for r in readings:
                total += r.value
                cumulative.append(type(r)(at=r.at, value=total))
            readings = cumulative
        duplicates = cm.duplicates
        new = []
        if meter is not None:
            known = sorted((r.at, r.value) for r in meter.readings)
            times = [at for at, _ in known]
            for r in readings:
                # readings within a minute with the same value (binary search: files can be large)
                lo = bisect.bisect_left(times, r.at - _SAME_TIME)
                hi = bisect.bisect_right(times, r.at + _SAME_TIME)
                if any(abs(r.value - v) < 1e-6 for _, v in known[lo:hi]):
                    duplicates += 1
                else:
                    new.append(r)
        else:
            new = readings
        problem = None
        action = "add" if meter is not None else "create"
        if several:
            action, problem = "error", Msg(
                "csv.target_several_meters",
                f"The file contains {len(result.meters)} meters. A target meter can only be chosen for files without a "
                "“meter” column – please choose “assign automatically by name”.",
                meters=len(result.meters))
        elif unit_problem is not None:
            action, problem = "error", unit_problem
        elif not cm.readings:
            action, problem = "skip", Msg("csv.no_valid_rows", "No valid rows – will be skipped")
        elif meter is None and not cm.kind:
            action, problem = "error", Msg("csv.kind_missing",
                                           "New meter: column “kind” is missing (e.g. electricity, gas, water_cold)")
        plans.append((cm, meter, new, duplicates, action, problem))
    return result, plans


def _preview(token: str, filename: str | None, result, plans) -> CsvPreviewOut:
    return CsvPreviewOut(
        token=token, filename=filename, rows=result.rows, delimiter=result.delimiter, has_header=result.has_header,
        errors=result.errors, warnings=result.warnings,
        error_codes=codes(result.errors), warning_codes=codes(result.warnings),
        meters=[
            CsvMeterPreview(
                name=cm.name, kind=meter.kind if meter else cm.kind, unit=meter.unit if meter else cm.unit,
                target_meter_id=meter.id if meter else None, target_meter_name=meter.name if meter else None,
                action=action, readings=len(cm.readings), new_readings=len(new), duplicates=dup,
                first=cm.readings[0].at if cm.readings else None, last=cm.readings[-1].at if cm.readings else None,
                consumption_mode=cm.consumption_mode, problem=problem, **fields("problem", problem),
            )
            for cm, meter, new, dup, action, problem in plans
        ],
    )


@router.post("/preview", response_model=CsvPreviewOut)
async def preview(
    file: UploadFile = File(...),
    property_id: int = Form(...),
    meter_id: int | None = Form(None),
    session: Session = Depends(get_session),
):
    raw = await read_upload(file, 20_000_000)
    result, plans = _plan(session, property_id, raw, meter_id)
    token = uuid.uuid4().hex
    (_dir() / f"{token}.csv").write_bytes(raw)
    (_dir() / f"{token}.json").write_text(json.dumps({"filename": file.filename}), encoding="utf-8")
    return _preview(token, file.filename, result, plans)


@router.post("/commit", response_model=CsvCommitOut)
def commit(body: CsvCommitIn, session: Session = Depends(get_session)):
    check_token(body.token)
    path = _dir() / f"{body.token}.csv"
    with claimed_preview(path) as claimed:
        backup.create_safely(session.get_bind(), "import")
        return _commit(session, body, claimed, path.with_name(f"{path.stem}.imported{path.suffix}"))


def _commit(session: Session, body: CsvCommitIn, path, archived) -> CsvCommitOut:
    result, plans = _plan(session, body.property_id, path.read_bytes(), body.meter_id)
    failed = next((problem for *_, action, problem in plans if action == "error"), None)
    if failed is not None:
        cause = Msg(failed.code, str(failed), **failed.params) if isinstance(failed, Msg) else Msg("text", str(failed), text=str(failed))
        raise HTTPException(422, Msg("csv.import_failed", f"Import not possible: {failed}", error=str(failed),
                                     cause=cause))
    created = added = skipped = 0
    for cm, meter, new, dup, action, _problem in plans:
        if action == "skip":
            continue
        if meter is None:
            unit = cm.unit or csv_import.DEFAULT_UNITS.get(cm.kind or "other", "")
            meter = models.Meter(property_id=body.property_id, kind=cm.kind, name=cm.name, unit=unit,
                                 energy_factor=default_energy_factor(cm.kind or "other", unit),
                                 meter_number=cm.number, source_key=f"csv:{cm.key}")
            session.add(meter)
            session.flush()
            created += 1
        for r in new:
            comment = cm.comments.get(r.at)
            session.add(models.Reading(meter_id=meter.id, at=r.at, value=r.value, source="import",
                                       comment=f"CSV: {comment}" if comment else "CSV-Import"))
            added += 1
        skipped += dup
    meta = json.loads((_dir() / f"{body.token}.json").read_text(encoding="utf-8"))
    session.add(models.ImportLog(source="csv", filename=meta.get("filename"), archived_path=str(archived),
                                 property_id=body.property_id,
                                 summary={"created_meters": created, "readings": added, "skipped": skipped},
                                 warnings=result.warnings + result.errors))
    session.commit()
    return CsvCommitOut(property_id=body.property_id, created_meters=created, readings=added, skipped=skipped)

