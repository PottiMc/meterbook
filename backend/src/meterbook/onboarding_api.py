"""State of the setup assistant (frontend route /setup).

Stored once per installation (not per browser), so the assistant opens on the first start
and offers to continue an unfinished run on every device.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models
from .api import get_session
from .domain.legacy_values import onboarding_step

router = APIRouter(prefix="/api/onboarding")

KEY = "onboarding"
State = Literal["open", "started", "done", "skipped"]


class OnboardingOut(BaseModel):
    state: State = Field(description="open (never run) | started (unfinished) | done | skipped")
    step: str | None = Field(None, description="last step reached in an unfinished run")
    updated_at: datetime | None = None
    auto_start: bool = Field(description="open the assistant on its own: never run and nothing set up yet")
    reminder_hidden: bool = Field(False, description="the reminder to continue an unfinished run was dismissed")


class OnboardingIn(BaseModel):
    state: State
    step: str | None = Field(None, max_length=40)
    reminder_hidden: bool = Field(False, description="hide the reminder on the overview (until the next step "
                                                     "saved in the assistant)")


def _load(session: Session) -> dict:
    row = session.get(models.Setting, KEY)
    if row is None or not row.value:
        return {}
    try:
        data = json.loads(row.value)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _out(session: Session, data: dict) -> OnboardingOut:
    state = data.get("state") if data.get("state") in ("open", "started", "done", "skipped") else "open"
    updated = data.get("updated_at")
    has_property = (session.scalar(select(func.count()).select_from(models.Property)) or 0) > 0
    return OnboardingOut(
        state=state,
        step=onboarding_step(data.get("step")) if state == "started" else None,
        updated_at=datetime.fromisoformat(updated) if isinstance(updated, str) else None,
        # an installation that already has data (e.g. from before the assistant existed) is left alone
        auto_start=state == "open" and not has_property,
        reminder_hidden=bool(data.get("reminder_hidden")) and state == "started",
    )


@router.get("", response_model=OnboardingOut)
def get_onboarding(session: Session = Depends(get_session)):
    return _out(session, _load(session))


@router.put("", response_model=OnboardingOut)
def update_onboarding(body: OnboardingIn, session: Session = Depends(get_session)):
    data = {
        "state": body.state,
        "step": onboarding_step(body.step) if body.state == "started" else None,
        "updated_at": datetime.now().replace(microsecond=0).isoformat(),
        "reminder_hidden": body.reminder_hidden,
    }
    row = session.get(models.Setting, KEY)
    value = json.dumps(data)
    if row is None:
        session.add(models.Setting(key=KEY, value=value))
    else:
        row.value = value
    session.commit()
    return _out(session, data)
