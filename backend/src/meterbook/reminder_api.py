"""Reading plan of a property: which meter is due when, as list and as calendar file."""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import models, reminder_calendar
from .api import MsgRoute, get_session
from .ha import reminders, settings
from .messages import Msg

router = APIRouter(prefix="/api", route_class=MsgRoute)


class MeterScheduleOut(BaseModel):
    meter_id: int
    name: str
    last_reading: datetime | None
    interval_days: int = Field(description="0: no interval reminder")
    dates: list[str] = Field(description="fixed reading days, MM-DD")
    automatic: bool = Field(description="read from Home Assistant: due only when the pull stops")
    due_since: date | None = Field(description="due: since when; null: not due")
    reason: str | None = Field(description="interval | date | never")
    next_due: date | None


class ReadingPlanOut(BaseModel):
    reminder_enabled: bool = Field(description="reminders through Home Assistant are on")
    default_days: int
    meters: list[MeterScheduleOut]


def _property(session: Session, property_id: int) -> models.Property:
    prop = session.get(models.Property, property_id)
    if prop is None:
        raise HTTPException(404, Msg("error.not_found", f"Property {property_id} not found", entity="property",
                                     id=property_id))
    return prop


@router.get("/properties/{property_id}/reading-plan", response_model=ReadingPlanOut)
def reading_plan(property_id: int, today: date | None = None, session: Session = Depends(get_session)):
    _property(session, property_id)
    plan = reminders.schedules(session, property_id, today or date.today())
    return ReadingPlanOut(
        reminder_enabled=settings.flag(session, "reminder_enabled"),
        default_days=settings.number(session, "reminder_days"),
        meters=[MeterScheduleOut(**s.__dict__) for s in plan],
    )


@router.get("/properties/{property_id}/reading-plan.ics")
def reading_plan_calendar(property_id: int, lang: str = "de", session: Session = Depends(get_session)):
    """The reading dates as calendar file (manual meters with a reminder), to import into a calendar app."""
    prop = _property(session, property_id)
    today = date.today()
    plan = [s for s in reminders.schedules(session, property_id, today)
            if not s.automatic and (s.interval_days > 0 or s.dates)]
    body = reminder_calendar.build(plan, lang, today, settings.reminder_time(session), prop.title,
                                  country=prop.country)
    return Response(body, media_type="text/calendar; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="meterbook-reading-dates.ics"',
        "Cache-Control": "no-store",
    })
