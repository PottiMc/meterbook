"""CSV import of meter readings.

Template columns (semicolon, German number and date format work as well as
ISO): ``meter;kind;unit;timestamp;value;comment``. The German headers of the
German template (``zaehler;art;einheit;zeitpunkt;stand;kommentar``) and German
kind names (Strom, Kaltwasser, …) are accepted as well. Several meters can be
in one file; they are matched by name (or meter number) in the property,
unknown names create new meters.

Also accepted: two columns without header (time, value), as exported per
meter by EHW+ and many other apps; then the target meter must be chosen.
A column ``consumption`` (``verbrauch``) instead of ``value`` adds up consumption values.
"""

from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from ..domain.consumption import daily_consumption
from ..domain.model import Reading
from ..messages import Msg

# kind names in the file (lower case): the meter kinds themselves, English and German words
KIND_LABELS = {
    "water": "water_cold", "cold_water": "water_cold", "hot_water": "water_hot", "feed_in": "electricity_feed_in",
    "district_heating": "heat", "heating_oil": "oil",
    "strom": "electricity", "stromzähler": "electricity", "electricity": "electricity",
    "einspeisung": "electricity_feed_in", "pv": "electricity_feed_in", "electricity_feed_in": "electricity_feed_in",
    "wärmepumpe": "heat_pump", "waermepumpe": "heat_pump", "heat_pump": "heat_pump",
    "wasser": "water_cold", "kaltwasser": "water_cold", "water_cold": "water_cold",
    "warmwasser": "water_hot", "water_hot": "water_hot",
    "gas": "gas", "wärme": "heat", "waerme": "heat", "fernwärme": "heat", "heat": "heat",
    "öl": "oil", "oel": "oil", "heizöl": "oil", "oil": "oil",
    "sonstiges": "other", "other": "other",
}
DEFAULT_UNITS = {"electricity": "kWh", "electricity_feed_in": "kWh", "heat_pump": "kWh", "water_cold": "m³",
                 "water_hot": "m³", "gas": "m³", "heat": "kWh", "oil": "l", "other": ""}

# column → accepted headers: the English name of the template first, then aliases (German template, other apps)
COLUMNS = {
    "meter": ("meter", "name", "zaehler", "zähler", "zaehlername"),
    "kind": ("kind", "type", "art", "typ", "zaehlerart"),
    "unit": ("unit", "einheit"),
    "number": ("number", "meter_number", "zaehlernummer", "zählernummer", "nummer"),
    "at": ("timestamp", "date", "time", "zeitpunkt", "datum", "zeit", "ablesedatum"),
    "value": ("value", "reading", "stand", "zaehlerstand", "zählerstand", "wert"),
    "consumption": ("consumption", "verbrauch"),
    "comment": ("comment", "kommentar", "bemerkung", "notiz"),
}

TEMPLATE_ROWS = {
    "en": [
        ["meter", "kind", "unit", "timestamp", "value", "comment"],
        ["Electricity meter", "electricity", "kWh", "2026-01-01 08:00", "12345.6", "start of the year"],
        ["Electricity meter", "electricity", "kWh", "2026-02-01 08:00", "12687.1", ""],
        ["Water meter", "water_cold", "m³", "01.01.2026", "345.25", "German dates work as well"],
        ["Water meter", "water_cold", "m³", "01.02.2026", "348.90", ""],
    ],
    "de": [
        ["zaehler", "art", "einheit", "zeitpunkt", "stand", "kommentar"],
        ["Stromzähler", "Strom", "kWh", "01.01.2026 08:00", "12345,6", "Jahresanfang"],
        ["Stromzähler", "Strom", "kWh", "01.02.2026 08:00", "12687,1", ""],
        ["Wasserzähler", "Kaltwasser", "m³", "2026-01-01", "345,25", "ISO-Datum geht auch"],
        ["Wasserzähler", "Kaltwasser", "m³", "2026-02-01", "348,90", ""],
    ],
}


def template_csv(lang: str = "en") -> bytes:
    """The template file: English headers and examples, or German ones (``lang="de"``)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerows(TEMPLATE_ROWS["de" if lang == "de" else "en"])
    return ("﻿" + buffer.getvalue()).encode("utf-8")  # BOM so Excel detects UTF-8


@dataclass
class CsvMeter:
    key: str  # lower-case name or meter number
    name: str
    kind: str | None = None
    unit: str | None = None
    file_unit: str | None = None  # unit given in the file (None: not given, ``unit`` is the kind's default)
    number: str | None = None
    readings: list[Reading] = field(default_factory=list)
    comments: dict[datetime, str] = field(default_factory=dict)
    consumption_mode: bool = False
    duplicates: int = 0  # rows repeating an earlier row of the file (same time and value)


@dataclass
class CsvResult:
    meters: list[CsvMeter]
    errors: list[str]
    warnings: list[str]
    rows: int
    delimiter: str
    has_header: bool


def _decode(raw: bytes) -> str:
    # Excel's "Unicode text" export is UTF-16 with BOM
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


_NUMBER = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")


def parse_number(text: str) -> float:
    t = text.strip().replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace("'", "")
    if not t:
        raise ValueError("empty")
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif t.count(",") > 1:  # 1,234,567: thousands separators only
        t = t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    elif t.count(".") > 1:  # 1.234.567: thousands separators only
        t = t.replace(".", "")
    # float() would also take "nan", "inf" or "1_000" - none of them is a meter reading
    if not _NUMBER.match(t):
        raise ValueError(f"not a number: {text}")
    value = float(t)
    if not math.isfinite(value):
        raise ValueError(f"not a number: {text}")
    return value


def detect_delimiter(text: str) -> str:
    """Semicolon or tab if every sample line has one (decimal commas make the comma ambiguous)."""
    lines = [line for line in text.splitlines()[:20] if line.strip()]
    for candidate in (";", "\t"):
        if lines and all(candidate in line for line in lines):
            return candidate
    return "," if lines and all("," in line for line in lines) else ";"


_GERMAN = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})(?:[ T,]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$")


def parse_time(text: str) -> datetime:
    parsed = _parse_time(text)
    # 9999 or 0202 are typos; such dates would also overflow the day-by-day statistics
    if parsed.year < 1900 or parsed.date() > date.today() + timedelta(days=366):
        raise ValueError(f"Date “{text.strip()}” is outside the possible range")
    return parsed


def _parse_time(text: str) -> datetime:
    t = text.strip()
    m = _GERMAN.match(t)
    if m:
        day, month, year, hour, minute, second = m.groups()
        year_i = int(year)
        if len(year) == 2:  # 31.12.99 is 1999, not 2099 (no meter reading lies decades ahead)
            year_i += 2000 if year_i <= date.today().year % 100 + 1 else 1900
        elif len(year) == 3:
            raise ValueError(f"Date “{t}” not recognised (e.g. 31.12.2026 20:00 or 2026-12-31T20:00)")
        return datetime(year_i, int(month), int(day), int(hour or 0), int(minute or 0), int(second or 0))
    try:
        parsed = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"Date “{t}” not recognised (e.g. 31.12.2026 20:00 or 2026-12-31T20:00)") from exc
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _column_map(header: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for i, name in enumerate(header):
        clean = name.strip().lower().replace(" ", "").replace("_", "")
        for col, aliases in COLUMNS.items():
            if col not in mapping and clean in {a.replace("_", "") for a in aliases}:
                mapping[col] = i
    return mapping


def parse(raw: bytes, default_meter: str | None = None) -> CsvResult:
    """Parse a CSV file. ``default_meter`` (a name) is used for files without meter column."""
    text = _decode(raw)
    delimiter = detect_delimiter(text)
    errors: list[str] = []
    warnings: list[str] = []
    # newline=None: also files with old Mac line ends (CR only) as some Excel versions write them
    reader = csv.reader(io.StringIO(text, newline=None), delimiter=delimiter)
    numbered: list[tuple[int, list[str]]] = []
    try:
        for r in reader:
            if any(c.strip() for c in r):
                numbered.append((reader.line_num, r))
    except csv.Error as exc:
        return CsvResult([], [Msg("csv.unreadable", f"File not readable (line {reader.line_num}): {exc}",
                                  line=reader.line_num, error=str(exc))], [], 0, delimiter, False)
    rows = [r for _, r in numbered]
    if not rows:
        return CsvResult([], [Msg("csv.empty_file", "The file is empty.")], [], 0, delimiter, False)

    mapping = _column_map(rows[0])
    has_header = "at" in mapping and ("value" in mapping or "consumption" in mapping)
    if has_header:
        data = numbered[1:]
    else:
        mapping = {"at": 0, "value": 1}
        data = numbered
        if len(rows[0]) > 2:
            warnings.append(Msg("csv.no_header",
                                "No header row found: only the first two columns (time, reading) are read."))
    if "meter" not in mapping and not default_meter:
        errors.append(Msg("csv.no_meter_column",
                          "The file has no “meter” column. Please choose the meter to import into."))
        return CsvResult([], errors, warnings, len(data), delimiter, has_header)

    def cell(row: list[str], col: str) -> str:
        i = mapping.get(col)
        return row[i].strip() if i is not None and i < len(row) else ""

    meters: dict[str, CsvMeter] = {}
    seen: set[tuple[str, datetime, float, bool]] = set()
    for line, row in data:
        if has_header and any(c.strip() for c in row[len(rows[0]):]):
            # e.g. "1234,5" unquoted in a comma separated file: the value would silently become 1234
            errors.append(Msg("csv.extra_columns",
                              f"Line {line}: more columns than in the header row (decimal comma in a file with "
                              "comma as separator? Put values in quotes or use semicolons)",
                              line=line))
            continue
        name = cell(row, "meter") or (default_meter or "")
        number = cell(row, "number")
        if not name and not number:
            errors.append(Msg("csv.meter_name_missing", f"Line {line}: meter name missing", line=line))
            continue
        key = (number or name).lower()
        meter = meters.setdefault(key, CsvMeter(key=key, name=name or number))
        kind_text = cell(row, "kind").lower()
        if kind_text:
            kind = KIND_LABELS.get(kind_text)
            if kind is None:
                errors.append(Msg("csv.unknown_kind",
                                  f"Line {line}: unknown type “{cell(row, 'kind')}” (e.g. electricity, gas, water_cold)",
                                  line=line, kind=cell(row, "kind")))
                continue
            meter.kind = meter.kind or kind
        meter.file_unit = meter.file_unit or (cell(row, "unit") or None)
        meter.unit = meter.unit or meter.file_unit
        meter.number = meter.number or (number or None)
        try:
            at = parse_time(cell(row, "at"))
        except ValueError as exc:
            errors.append(Msg("csv.bad_date", f"Line {line}: {exc}", line=line, text=cell(row, "at")))
            continue
        value_text, consumption_text = cell(row, "value"), cell(row, "consumption")
        try:
            if value_text:
                value = parse_number(value_text)
            elif consumption_text:
                value = parse_number(consumption_text)
                meter.consumption_mode = True
            else:
                raise ValueError("empty")
        except ValueError:
            errors.append(Msg("csv.bad_number", f"Line {line}: cannot read the number “{value_text or consumption_text}”",
                              line=line, text=value_text or consumption_text))
            continue
        row_key = (meter.key, at, value, not value_text)
        if row_key in seen:  # the same row twice (e.g. two exports pasted together)
            meter.duplicates += 1
            continue
        seen.add(row_key)
        meter.readings.append(Reading(at=at, value=value))
        if cell(row, "comment"):
            meter.comments[at] = cell(row, "comment")

    for meter in meters.values():
        meter.readings.sort(key=lambda r: r.at)
        if meter.kind and not meter.unit:
            meter.unit = DEFAULT_UNITS.get(meter.kind)
        if not meter.consumption_mode:
            for anomaly in daily_consumption(meter.readings).anomalies:
                warnings.append(Msg(
                    "csv.value_drops",
                    f"“{meter.name}” on {anomaly.at:%Y-%m-%d}: reading drops ({anomaly.previous:g} → {anomaly.value:g})",
                    meter=meter.name, at=anomaly.at.date(), previous=anomaly.previous, value=anomaly.value,
                ))
    return CsvResult(list(meters.values()), errors, warnings, len(data), delimiter, has_header)
