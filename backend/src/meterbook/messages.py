"""Translatable messages: an English fallback text plus a stable code and parameters.

Backend texts shown in the UI (warnings, reasons, labels, …) are created as
:class:`Msg`. A ``Msg`` *is* a ``str`` (its value is the fallback text), so code
that treats messages as plain strings keeps working and Pydantic serialises
them as plain strings. Next to the text the API returns the machine-readable
``code`` and ``params`` so that the frontend can render the message in the
user's language.

Conventions
-----------

* Codes are lower-case snake_case, namespaced by area with dots
  (``ehw.litres_converted``, ``csv.bad_date``, ``ha.unauthorized``, …).
  Exception: the results of a Home Assistant pull and the plausibility checks
  of readings use un-prefixed codes (``unit_mismatch``, ``value_dropped``,
  ``consumption_high``, ``accepted``, …).
* Params are raw, JSON-serialisable values: numbers as numbers, dates as ISO
  ``YYYY-MM-DD``, datetimes as ISO datetimes, meter kinds/directions as their
  enum value. :class:`Msg` converts dates, datetimes and enums automatically.
* A plain ``str`` (without code), e.g. a user-entered name or a text from an
  external service, is represented as code ``"text"`` with params
  ``{"text": <the string>}`` — the frontend shows it as it is.
* Several messages joined into one string (``"; "``) use code ``"joined"``
  with params ``{"parts": [{code, params}, …]}``; the frontend renders each
  part and joins them with ``"; "``.

API fields: a ``list[str]`` field ``warnings`` gets a parallel
``warning_codes: list[MessageCode]`` (same length and order); a single
``str`` field ``message`` gets ``message_code`` and ``message_params``.

HTTP errors raised as ``HTTPException(status, Msg(...))`` answer
``{"detail": <fallback text>, "detail_code": …, "detail_params": …}`` (see
``api.MsgRoute``): ``detail`` stays a plain string for older clients.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date, datetime
from enum import Enum
from typing import Any

TEXT = "text"
JOINED = "joined"


def _jsonable(value: Any) -> Any:
    if isinstance(value, Msg):
        return value.as_dict()
    if isinstance(value, Enum):
        return _jsonable(value.value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


class Msg(str):
    """Fallback text with a translation code: ``Msg("csv.bad_number", "Line 3: …", line=3, text="x")``."""

    code: str
    params: dict[str, Any]

    def __new__(cls, code: str, text: str, /, **params: Any) -> Msg:
        obj = super().__new__(cls, text)
        obj.code = code
        obj.params = {k: _jsonable(v) for k, v in params.items()}
        return obj

    # copy/pickle support (str subclasses are rebuilt via __new__)
    def __getnewargs_ex__(self):
        return (self.code, str(self)), dict(self.params)

    def __repr__(self) -> str:
        return f"Msg({self.code!r}, {str(self)!r}, **{self.params!r})"

    @property
    def text(self) -> str:
        return str(self)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "params": dict(self.params)}


def as_msg(value: str) -> Msg:
    """``value`` itself if it is a Msg, else a ``text`` message wrapping it."""
    if isinstance(value, Msg):
        return value
    return Msg(TEXT, str(value), text=str(value))


def code_of(value: str | None) -> dict[str, Any] | None:
    """``{"code", "params"}`` of a message; plain strings become code ``text``; ``None`` stays ``None``."""
    if value is None:
        return None
    return as_msg(value).as_dict()


def codes(values: Iterable[str]) -> list[dict[str, Any]]:
    """Parallel list of ``{"code", "params"}`` for a list of str/Msg."""
    return [as_msg(v).as_dict() for v in values]


def fields(name: str, value: str | None) -> dict[str, Any]:
    """``{"<name>_code": …, "<name>_params": …}`` for a single message field (both ``None`` if value is None)."""
    data = code_of(value)
    return {f"{name}_code": data["code"] if data else None, f"{name}_params": data["params"] if data else None}


def join(parts: Iterable[str], empty: Msg | None = None, sep: str = "; ") -> Msg:
    """Join messages: none → ``empty``, one → that message, several → code ``joined``."""
    items = [as_msg(p) for p in parts]
    if not items:
        return empty if empty is not None else Msg(TEXT, "", text="")
    if len(items) == 1:
        return items[0]
    return Msg(JOINED, sep.join(items), parts=[m.as_dict() for m in items])


def of_exception(exc: BaseException) -> Msg:
    """The message an exception was raised with (``raise HAError(Msg(...))``), else its text."""
    first = exc.args[0] if exc.args else None
    if isinstance(first, Msg):
        return first
    return as_msg(str(exc))


def _number(text: str) -> float | str:
    try:
        return float(text)
    except ValueError:
        return text


# Texts of the Home Assistant pull stored without a code (sync_log rows written before codes were stored).
# Older versions wrote German texts: these patterns parse data and must keep matching them exactly.
_LEGACY: list[tuple[re.Pattern[str], str, Callable[[re.Match[str]], dict[str, Any]]]] = [
    (re.compile(r"^übernommen$"), "accepted", lambda m: {}),
    (re.compile(r"^bereits abgerufen$"), "already_pulled", lambda m: {}),
    (re.compile(r"^Ablesung zu diesem Zeitpunkt vorhanden$"), "reading_exists", lambda m: {}),
    (re.compile(r"^Sensor meldet „(.*)“$"), "sensor_invalid_state", lambda m: {"state": m[1]}),
    (re.compile(r"^Kein Zahlenwert: „(.*)“$"), "not_a_number", lambda m: {"state": m[1]}),
    (re.compile(r"^Einheit „(.*)“ passt nicht zum Zähler \((.*)\)$"), "unit_mismatch",
     lambda m: {"unit": m[1], "meter_unit": m[2]}),
    (re.compile(r"^Zählerstand fällt von (\S+) auf (\S+) ?(.*)$"), "value_dropped",
     lambda m: {"previous": _number(m[1]), "value": _number(m[2]), "unit": m[3]}),
    (re.compile(r"^Verbrauch (\S+) (.*)/Tag ist ungewöhnlich hoch \(üblich (\S+), Grenze (\S+)\)$"),
     "consumption_high",
     lambda m: {"daily": _number(m[1]), "unit": m[2], "typical": _number(m[3]), "limit": _number(m[4])}),
    (re.compile(r"^Home Assistant nicht erreichbar: (.*)$"), "ha.unreachable", lambda m: {"error": m[1]}),
    (re.compile(r"^Home Assistant lehnt den Zugriff ab \(Token ungültig\?\)$"), "ha.unauthorized", lambda m: {}),
    (re.compile(r"^Home Assistant meldet Fehler (\d+)$"), "ha.http_error", lambda m: {"status": int(m[1])}),
    (re.compile(r"^Nicht gefunden: (.*)$"), "ha.not_found", lambda m: {"path": m[1]}),
    # the English fallback texts of the same messages (newer rows also store the code; just in case)
    (re.compile(r"^accepted$"), "accepted", lambda m: {}),
    (re.compile(r"^already fetched$"), "already_pulled", lambda m: {}),
    (re.compile(r"^A reading already exists for this time$"), "reading_exists", lambda m: {}),
    (re.compile(r"^Sensor reports “(.*)”$"), "sensor_invalid_state", lambda m: {"state": m[1]}),
    (re.compile(r"^Not a number: “(.*)”$"), "not_a_number", lambda m: {"state": m[1]}),
    (re.compile(r"^Unit “(.*)” does not match the meter \((.*)\)$"), "unit_mismatch",
     lambda m: {"unit": m[1], "meter_unit": m[2]}),
    (re.compile(r"^Meter reading drops from (\S+) to (\S+) ?(.*)$"), "value_dropped",
     lambda m: {"previous": _number(m[1]), "value": _number(m[2]), "unit": m[3]}),
    (re.compile(r"^Consumption of (\S+) (.*)/day is unusually high \(typical (\S+), limit (\S+)\)$"),
     "consumption_high",
     lambda m: {"daily": _number(m[1]), "unit": m[2], "typical": _number(m[3]), "limit": _number(m[4])}),
    (re.compile(r"^Home Assistant not reachable: (.*)$"), "ha.unreachable", lambda m: {"error": m[1]}),
    (re.compile(r"^Home Assistant denies access \(invalid token\?\)$"), "ha.unauthorized", lambda m: {}),
    (re.compile(r"^Home Assistant reports error (\d+)$"), "ha.http_error", lambda m: {"status": int(m[1])}),
    (re.compile(r"^Not found: (.*)$"), "ha.not_found", lambda m: {"path": m[1]}),
]


def _legacy(text: str) -> Msg | None:
    for pattern, code, build in _LEGACY:
        match = pattern.match(text)
        if match:
            msg = Msg(code, text)
            msg.params = {k: _jsonable(v) for k, v in build(match).items()}
            return msg
    return None


def from_legacy_text(text: str) -> Msg:
    """A stored text without code: its code if it is a known (old German or English) text, also several
    joined by ``"; "``."""
    known = _legacy(text)
    if known is not None:
        return known
    parts = text.split("; ")
    if len(parts) > 1:
        mapped = [_legacy(p) for p in parts]
        if all(m is not None for m in mapped):
            return Msg(JOINED, text, parts=[m.as_dict() for m in mapped if m is not None])
    return as_msg(text)


def from_stored(text: str | None, code: str | None, params: dict | None) -> Msg | None:
    """Rebuild a message from database columns (rows written before codes existed: known texts get
    their code, others fall back to ``text``)."""
    if text is None:
        return None
    if not code:
        return from_legacy_text(text)
    msg = Msg(code, text)
    msg.params = dict(params or {})
    return msg
