"""Reading plan as calendar file (iCalendar, RFC 5545).

One all-day event per meter and reminder: the interval reminder starts on the next due day and
repeats every interval; a fixed reading day repeats every year. Each event carries an alarm at the
reminder time. The file is a snapshot: after a reading the interval moves, so download it again
(or use the reminder through Home Assistant, which always follows the readings).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from .domain import reminder_dates
from .ha.reminders import MeterSchedule

TEXTS = {
    "de": {
        "calendar": "Meterbook – Ablesetermine",
        "read": "Zähler ablesen: {name}",
        "every": "Ablesen alle {days} Tage.",
        "fixed": "Stichtag für die Ablesung.",
        "last": "Zuletzt abgelesen am {date}.",
        "never": "Noch nie abgelesen.",
    },
    "en": {
        "calendar": "Meterbook – reading dates",
        "read": "Read meter: {name}",
        "every": "Read every {days} days.",
        "fixed": "Fixed reading day.",
        "last": "Last read on {date}.",
        "never": "Never read so far.",
    },
}


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> list[str]:
    """Lines longer than 75 octets continue on the next line after a space (RFC 5545 3.1)."""
    out: list[str] = []
    current = ""
    for char in line:
        if len((current + char).encode("utf-8")) > (75 if not out else 74):
            out.append(current)
            current = char
        else:
            current += char
    out.append(current)
    return [out[0]] + [" " + part for part in out[1:]]


def _day(d: date) -> str:
    return d.strftime("%Y%m%d")


def _alarm(at: time) -> list[str]:
    # relative to the start of the all-day event (midnight)
    return ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Meterbook",
            f"TRIGGER:PT{at.hour}H{at.minute}M", "END:VALARM"]


def build(schedules: list[MeterSchedule], lang: str, today: date, alarm_at: time,
          property_title: str | None = None, now: datetime | None = None) -> str:
    texts = TEXTS["de" if lang == "de" else "en"]
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = texts["calendar"] + (f" ({property_title})" if property_title else "")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Meterbook//Reading reminders//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{_escape(name)}"]

    def event(uid: str, start: date, rule: str, summary: str, description: str) -> None:
        lines.extend([
            "BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{_day(start)}", f"RRULE:{rule}",
            f"SUMMARY:{_escape(summary)}", f"DESCRIPTION:{_escape(description)}",
            "TRANSP:TRANSPARENT", *_alarm(alarm_at), "END:VEVENT",
        ])

    for s in schedules:
        last = (texts["last"].format(date=s.last_reading.date().strftime("%d.%m.%Y" if lang == "de" else "%Y-%m-%d"))
                if s.last_reading else texts["never"])
        summary = texts["read"].format(name=s.name)
        if s.interval_days > 0:
            # due already (or never read): from today on
            start = s.last_reading.date() + timedelta(days=s.interval_days) if s.last_reading else today
            start = max(start, today)
            event(f"meterbook-meter-{s.meter_id}-interval", start, f"FREQ=DAILY;INTERVAL={s.interval_days}",
                  summary, f"{texts['every'].format(days=s.interval_days)} {last}")
        for value in s.dates:
            first = reminder_dates.next_occurrence(value, today)
            month, day = value.split("-")
            rule = "FREQ=YEARLY" + (";BYMONTH=2;BYMONTHDAY=-1" if value == "02-29" else "")
            event(f"meterbook-meter-{s.meter_id}-day-{month}{day}", first, rule, summary, f"{texts['fixed']} {last}")
    lines.append("END:VCALENDAR")
    return "\r\n".join(part for line in lines for part in _fold(line)) + "\r\n"
