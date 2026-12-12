"""Back-fill a meter's readings from the long-term statistics of Home Assistant.

The daily pull only reaches as far back as the recorder's state history (10 days by default). The
long-term statistics of a cumulative sensor (state_class total/total_increasing) are kept forever:
their ``state`` is the sensor's last value within each hour, day, week or month, i.e. the meter
reading at the end of that period. This module turns those values into readings.

Same rules as the daily pull (see :mod:`.sync`):

* only readings are added, meter settings are never changed;
* the statistic's unit is converted explicitly to the meter's unit, or the import is refused;
* suspicious values go to the review list (status "review") with the same checks;
* periods that already have a reading of the meter (within 12 hours) are skipped.

The import has two steps: :func:`plan` builds a preview, :func:`commit` writes it.
"""

from __future__ import annotations

import bisect
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, repository
from ..domain.consumption import DailySeries, _spread
from ..domain.statistics import chain, chain_series
from ..messages import Msg, of_exception
from .client import HAClient, HAError
from .sync import check
from .units import convert

PERIODS = ("day", "week", "month")
SAME_TIME = timedelta(hours=12)  # an existing reading this close to a period's end replaces it
EARLIEST = date(2000, 1, 1)
SOURCE = "home_assistant"


class HistoryError(Exception):
    """The import is not possible at all; carries a :class:`~meterbook.messages.Msg`."""

    def __init__(self, msg: Msg):
        super().__init__(str(msg))
        self.msg = msg


@dataclass
class Row:
    at: datetime  # naive local time: end of the statistics period
    value: float  # in the meter's unit
    raw: float  # in the statistic's unit
    reasons: list[Msg] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "review" if self.reasons else "valid"


@dataclass
class Plan:
    meter_id: int
    entity_id: str
    unit: str | None  # unit of the statistic
    period: str
    rows: list[Row]  # new readings, oldest first
    found: int = 0  # periods with a value in Home Assistant
    duplicates: int = 0  # periods that already have a reading
    empty: int = 0  # periods without a value (sensor unavailable)

    @property
    def review(self) -> int:
        return sum(1 for r in self.rows if r.reasons)


def _when(raw, tz: ZoneInfo) -> datetime:
    """A statistics timestamp (milliseconds since 1970, or ISO text in old versions) as aware time."""
    if isinstance(raw, (int, float)):
        return datetime.fromtimestamp(raw / 1000, tz)
    return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(tz)


def _meter_for_import(meter: models.Meter) -> str:
    entity_id = (meter.ha_entity_id or "").strip()
    if not entity_id:
        raise HistoryError(Msg("ha_history.no_sensor", "The meter has no Home Assistant sensor"))
    if meter.formula:
        raise HistoryError(Msg("ha_history.virtual_meter", "A virtual meter has no readings of its own"))
    if meter.direction != "rising":
        raise HistoryError(Msg("ha_history.not_rising",
                               "Only rising meters can be filled from the long-term statistics"))
    return entity_id


def _fetch(client: HAClient, entity_id: str, period: str, start: datetime, end: datetime):
    """(unit of the statistic, rows) of ``entity_id``; refuses statistics without a running total."""
    meta = client.statistics_metadata(entity_id)
    if meta is None:
        raise HistoryError(Msg("ha_history.no_statistics",
                               f"Home Assistant keeps no long-term statistics for {entity_id}",
                               entity_id=entity_id))
    if not meta.get("has_sum"):
        raise HistoryError(Msg("ha_history.not_cumulative",
                               f"{entity_id} is no meter sensor (state_class total or total_increasing)",
                               entity_id=entity_id))
    unit = meta.get("statistics_unit_of_measurement") or meta.get("unit_of_measurement")
    return unit, client.statistics_period(entity_id, start, end, period, ("state",))


def _window(values: dict[date, float], before: date) -> DailySeries:
    """The daily values of the year before ``before`` (what :func:`sync.check` looks at)."""
    days = (before - timedelta(days=n) for n in range(1, 366))
    return DailySeries(values={d: values[d] for d in days if d in values})


def plan(session: Session, client: HAClient, meter: models.Meter, tz: ZoneInfo, now_local: datetime,
         period: str = "day", start: date | None = None, end: date | None = None) -> Plan:
    """The readings the long-term statistics would add (nothing is written).

    ``start``/``end``: first and last day (inclusive); default: everything up to yesterday. Only
    complete periods count: the running day, week or month is left to the daily pull.
    """
    if period not in PERIODS:
        options = ", ".join(sorted(PERIODS))
        raise HistoryError(Msg("error.invalid_choice", f"period must be one of {options}",
                               field="period", value=period, allowed=options))
    entity_id = _meter_for_import(meter)
    today = datetime.combine(now_local.date(), time.min)
    first = datetime.combine(max(start or EARLIEST, EARLIEST), time.min)
    last = today if end is None else min(today, datetime.combine(end + timedelta(days=1), time.min))
    if first >= last:
        raise HistoryError(Msg("ha_history.empty_range", "The chosen period contains no complete day"))
    try:
        unit, stats = _fetch(client, entity_id, period, first.replace(tzinfo=tz), last.replace(tzinfo=tz))
    except HAError as exc:
        raise HistoryError(of_exception(exc)) from exc
    if convert(1.0, unit, meter.unit) is None:
        raise HistoryError(Msg("unit_mismatch", f"Unit “{unit}” does not match the meter ({meter.unit})",
                               unit=unit, meter_unit=meter.unit))

    existing = sorted(session.scalars(select(models.Reading).where(models.Reading.meter_id == meter.id)),
                      key=lambda r: (r.at, r.id))
    times = [r.at for r in existing]
    valid = [r for r in existing if r.status == "valid"]
    valid_times = [r.at for r in valid]
    meters, _ = repository.load_property_domain(session, meter.property_id)
    daily: defaultdict[date, float] = defaultdict(float, chain_series(chain(meters, str(meter.id))).values)

    out = Plan(meter_id=meter.id, entity_id=entity_id, unit=unit, period=period, rows=[])
    baseline: Row | None = None  # the newest imported reading the next one is compared with
    for stat in sorted(stats, key=lambda s: _when(s.get("start"), tz)):
        stop = _when(stat.get("end"), tz).replace(tzinfo=None)
        if stop > last:  # the running period
            continue
        state = stat.get("state")
        if not isinstance(state, (int, float)) or not math.isfinite(state):
            out.empty += 1
            continue
        out.found += 1
        lo, hi = bisect.bisect_left(times, stop - SAME_TIME), bisect.bisect_right(times, stop + SAME_TIME)
        if lo < hi:
            out.duplicates += 1
            continue
        value = convert(float(state), unit, meter.unit)
        assert value is not None  # the unit was checked above
        i = bisect.bisect_left(valid_times, stop)
        before = valid[i - 1] if i else None
        following = valid[i] if i < len(valid) else None
        previous: models.Reading | Row | None = before
        if baseline is not None and (before is None or baseline.at > before.at):
            previous = baseline
        reference = models.Reading(at=previous.at, value=previous.value) if isinstance(previous, Row) else previous
        reasons = check(meter, value, stop, reference, _window(daily, stop.date()), following)
        row = Row(at=stop, value=value, raw=float(state), reasons=reasons)
        out.rows.append(row)
        if not reasons:
            if reference is not None and value >= reference.value:
                _spread(daily, reference.at, stop, value - reference.value)
            baseline = row
        elif any(r.code == "value_dropped" for r in reasons):
            baseline = row  # a reset or a new meter: later values continue from here
    return out


def comment(entity_id: str, unit: str | None, row: Row) -> str:
    note = f"Home Assistant statistics {entity_id}: {row.raw:g} {unit or ''}".strip()
    return "; ".join([note, *(str(r) for r in row.reasons)])


@dataclass
class CommitResult:
    readings: int = 0
    review: int = 0
    skipped: int = 0


def commit(session: Session, meter: models.Meter, entity_id: str, unit: str | None, rows: list[Row]) -> CommitResult:
    """Write the planned readings; periods that got a reading since the preview are skipped."""
    times = sorted(session.scalars(select(models.Reading.at).where(models.Reading.meter_id == meter.id)))
    result = CommitResult()
    for row in rows:
        lo, hi = bisect.bisect_left(times, row.at - SAME_TIME), bisect.bisect_right(times, row.at + SAME_TIME)
        if lo < hi:
            result.skipped += 1
            continue
        session.add(models.Reading(meter_id=meter.id, at=row.at, value=row.value, source=SOURCE,
                                   status=row.status, comment=comment(entity_id, unit, row)))
        result.readings += 1
        result.review += 1 if row.reasons else 0
    return result
