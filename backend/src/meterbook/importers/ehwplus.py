"""Import of the EHW+ property export (JSON; menu "Sichern/Wiederherstellen → Export" of the German app).

Format notes (checked against a real export):

* Water and gas values are stored in litres although the unit says "m3".
  Unit prices for water refer to litres as well.
* For gas, ``entryValueFactor`` converts litres to kWh; ``gasCalorificValue``
  × ``gasConversionFactor`` is the same factor per m³.
* ``uuidOfSubsequentlyUsedCounter`` links a replaced meter to its successor.
* Contract end timestamps are inclusive (``…T23:59:59``).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from ..domain import legacy_values
from ..domain.consumption import daily_consumption
from ..domain.model import Contract, Direction, Meter, MeterKind, PriceCap, Reading, Tariff
from ..messages import Msg

COUNTER_KINDS = {
    "ELECTRICITY": MeterKind.ELECTRICITY,
    "ELECTRICITY_BACK": MeterKind.ELECTRICITY_FEED_IN,
    "HEAT_PUMP": MeterKind.HEAT_PUMP,
    "WATER_COLD": MeterKind.WATER_COLD,
    "WATER_WARM": MeterKind.WATER_HOT,
    "WATER_HOT": MeterKind.WATER_HOT,
    "GAS": MeterKind.GAS,
    "HEAT": MeterKind.HEAT,
    "DISTRICT_HEATING": MeterKind.HEAT,
    "OIL": MeterKind.OIL,
}

DIRECTIONS = {
    "FORWARD": Direction.RISING,
    "BACKWARD": Direction.FALLING,
}

LITRE_KINDS = {MeterKind.WATER_COLD, MeterKind.WATER_HOT, MeterKind.GAS}

UNITS = {"m3": "m³", "kwh": "kWh", "l": "l"}


@dataclass
class PropertyInfo:
    source_id: str
    title: str
    object_type: str | None = None
    living_area: float | None = None
    household_size: int | None = None
    postal_code: str | None = None
    locality: str | None = None
    street: str | None = None
    country: str | None = None
    currency: str = "EUR"
    rooms: list[str] = field(default_factory=list)


@dataclass
class ImportResult:
    property: PropertyInfo
    meters: list[Meter]
    contracts: list[Contract]
    warnings: list[str] = field(default_factory=list)
    skipped_duplicates: int = 0

    def summary(self) -> dict[str, Any]:
        readings = [r for m in self.meters for r in m.readings]
        return {
            "property": self.property.title,
            "meters": len(self.meters),
            "readings": len(readings),
            "contracts": len(self.contracts),
            "first_reading": min((r.at for r in readings), default=None),
            "last_reading": max((r.at for r in readings), default=None),
            "skipped_duplicates": self.skipped_duplicates,
            "warnings": len(self.warnings),
        }


# Dates outside this range are typos or damage (like the API's own check, api.EARLIEST); far-off
# dates also overflow the day-by-day series of the statistics.
EARLIEST = date(1900, 1, 1)
READING_FUTURE_DAYS = 366
CONTRACT_FUTURE_DAYS = 366 * 30
MAX_ADVANCE_PERIOD_MONTHS = 120  # like schemas.MAX_ADVANCE_PERIOD_MONTHS


def _dt(value: str | None, future_days: int = READING_FUTURE_DAYS) -> datetime | None:
    if not value:
        return None
    if not isinstance(value, str):
        raise ValueError(f"Invalid timestamp: {value!r}")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    # Meterbook stores local wall-clock times without zone (like EHW+ itself); an offset would
    # make aware and naive times meet in comparisons
    parsed = parsed.replace(tzinfo=None) if parsed.tzinfo else parsed
    if not EARLIEST <= parsed.date() <= date.today() + timedelta(days=future_days):
        raise ValueError(f"Timestamp outside the possible range: {value!r}")
    return parsed


def _date(value: str | None) -> date | None:
    parsed = _dt(value, CONTRACT_FUTURE_DAYS)
    return parsed.date() if parsed else None


def _text(value: Any, what: str, numbers: bool = False) -> str | None:
    """A text field; ``numbers``: a number is taken as its text (meter and customer numbers)."""
    if value is None or isinstance(value, str):
        return value
    if numbers and isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    raise ValueError(f"{what}: text expected, not {value!r}")


def _number(value: Any, what: str, whole: bool = False) -> float | int | None:
    """A finite number field (``whole``: a whole number that fits the database); None stays None."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or (whole and (not isinstance(value, int) or abs(value) >= 2**63)):
        raise ValueError(f"{what}: number expected, not {value!r}")
    return value


def _kind(raw: str | None, warnings: list[str], meter: str | None = None, contract: str | None = None) -> MeterKind:
    kind = COUNTER_KINDS.get(raw or "")
    if kind is None:
        if contract is not None:
            warnings.append(Msg("ehw.contract_unknown_kind",
                                f"Contract “{contract}”: unknown type “{raw}”, imported as “Other”.",
                                contract=contract, raw=raw))
        else:
            warnings.append(Msg("ehw.meter_unknown_kind",
                                f"Meter “{meter}”: unknown type “{raw}”, imported as “Other”.",
                                meter=meter, raw=raw))
        return MeterKind.OTHER
    return kind


def _float(value: Any, what: str, default: float = 0.0) -> float:
    """A price, amount or factor: a finite number (also given as text), ``default`` when empty."""
    if value is None or value == "":
        return default
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{what}: number expected, not {value!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"{what}: number expected, not {value!r}")
    return number


def _meter(counter: dict[str, Any], warnings: list[str]) -> tuple[Meter, int]:
    key = _text(counter["uuid"], "uuid")
    if not key:
        raise ValueError("A meter has no uuid.")
    name = _text(counter.get("counterName"), "counterName") or key
    kind = _kind(counter.get("counterType"), warnings, meter=name)
    entries = (counter.get("entries") or {}).get("entries") or []
    container = counter.get("entries") or {}
    raw_unit = (_text(counter.get("counterUnit"), "counterUnit") or "").strip()
    unit = UNITS.get(raw_unit.lower(), raw_unit)

    divisor = 1.0
    if kind in LITRE_KINDS and raw_unit.lower() == "m3":
        divisor = 1000.0

    direction = DIRECTIONS.get(counter.get("direction") or "FORWARD")
    if direction is None:
        warnings.append(Msg("ehw.unknown_direction",
                            f"Meter “{name}”: unknown counting direction “{counter.get('direction')}”, imported as rising.",
                            meter=name, raw=counter.get("direction")))
        direction = Direction.RISING

    energy_factor = 1.0
    if kind == MeterKind.GAS:
        cal, conv = container.get("gasCalorificValue"), container.get("gasConversionFactor")
        if cal and conv:
            energy_factor = cal * conv
        elif container.get("entryValueFactor"):
            energy_factor = container["entryValueFactor"] * divisor
        else:
            warnings.append(Msg("ehw.gas_no_calorific_value",
                                f"Meter “{name}”: no calorific value stored, gas is counted 1:1 as kWh.", meter=name))

    seen: set[tuple[datetime, float]] = set()
    readings: list[Reading] = []
    duplicates = 0
    for e in entries:
        at = _dt(e.get("date"))
        if at is None or e.get("value") is None:
            continue
        value = float(e["value"]) / divisor
        if not math.isfinite(value):
            raise ValueError(f"Meter “{name}”: invalid value {e['value']!r}")
        if (at, value) in seen:
            duplicates += 1
            continue
        seen.add((at, value))
        readings.append(Reading(at=at, value=value))
    readings.sort(key=lambda r: r.at)

    meter = Meter(
        key=key,
        kind=kind,
        name=name,
        unit=unit,
        readings=readings,
        direction=direction,
        energy_factor=energy_factor,
        successor_key=_text(counter.get("uuidOfSubsequentlyUsedCounter"), "uuidOfSubsequentlyUsedCounter"),
        retired=bool(counter.get("outdated")),
        seasonal=bool(counter.get("markedAsSeasonalCounter")),
        exclude_from_statistics=bool(counter.get("excludeFromStatistics")),
        meter_number=_text(counter.get("counterId"), "counterId", numbers=True) or None,
        decimals=_number(counter.get("customFractionDigits"), "customFractionDigits", whole=True),
        excluded_contracts={_text(c, "excludedContracts") for c in counter.get("excludedContracts") or []},
    )
    if divisor != 1.0:
        warnings.append(Msg("ehw.litres_converted",
                            f"Meter “{name}”: values converted from litres to m³ (EHW+ stores litres internally).",
                            meter=name))
    for anomaly in daily_consumption(readings, direction).anomalies:
        label = {
            "swap": "meter replacement detected",
            "reset": "reading jumps back, treated as a restart",
            "decrease": "reading drops slightly, treated as a correction",
            "refill": "level rises, treated as a refill",
        }[anomaly.kind]
        warnings.append(Msg(
            f"ehw.anomaly_{anomaly.kind}",
            f"Meter “{name}” on {anomaly.at:%Y-%m-%d}: {label} ({anomaly.previous:g} → {anomaly.value:g}).",
            meter=name, at=anomaly.at.date(), previous=anomaly.previous, value=anomaly.value,
        ))
    return meter, duplicates


def _advance_period(value: Any) -> float:
    months = _float(value, "periodInMonths") or 1.0
    if not 0 < months <= MAX_ADVANCE_PERIOD_MONTHS:
        raise ValueError(f"periodInMonths: {value!r} is no possible interval")
    return months


def _contract(raw: dict[str, Any], litre_based: bool, warnings: list[str], currency: str = "EUR") -> Contract:
    name = (_text(raw.get("name"), "contract name") or "").strip() or "Ohne Namen"
    kind = _kind(raw.get("contractType"), warnings, contract=name)
    unit_factor = 1000.0 if litre_based else 1.0  # price per litre → per m³

    cap = None
    limit = raw.get("upperPriceLimit") or {}
    if limit.get("upperPriceLimitEnabled") and limit.get("from") and limit.get("to"):
        cap = PriceCap(
            reduced_price_ct=_float(limit.get("reducedPriceInCents"), "reducedPriceInCents") * unit_factor,
            contingent=_float(limit.get("reliefContingentInKWh"), "reliefContingentInKWh"),
            start=_date(limit["from"]),
            end=_date(limit["to"]),
        )

    advance = raw.get("advancePaymentData") or {}
    contract = Contract(
        kind=kind,
        name=name,
        key=_text(raw.get("uuid"), "contract uuid") or "",
        start=_date(raw.get("contractStartTime")),
        end=_date(raw.get("contractEndTime")),
        number=_text(raw.get("number"), "contract number", numbers=True),
        customer_number=_text(raw.get("customerNumber"), "customerNumber", numbers=True),
        cancellation_weeks=_number(raw.get("cancellationPeriodInWeeks"), "cancellationPeriodInWeeks", whole=True),
        unit_price_ct=_float(raw.get("pricePerUnitInCentsRaw"), "pricePerUnitInCentsRaw") * unit_factor,
        unit_price_gross=bool(raw.get("pricePerUnitIsGross", True)),
        base_price=_float(raw.get("basePrice"), "basePrice"),
        base_price_gross=bool(raw.get("basePriceIsGross", True)),
        base_price_period_months=int(_float(raw.get("basePricePeriod"), "basePricePeriod") or 12),
        meter_costs_yearly=_float(raw.get("meterCosts"), "meterCosts"),
        bonus_first_year=_float(raw.get("bonusFirstYear"), "bonusFirstYear"),
        tax_rate=_float(raw.get("taxRate"), "taxRate"),
        waste_water_price_ct=_float(raw.get("pricePerUnitInCentsWasteWater"), "pricePerUnitInCentsWasteWater") * unit_factor,
        waste_water_gross=bool(raw.get("wasteWaterPriceIsGross", True)),
        waste_water_tax_rate=_float(raw.get("wasteWaterTaxRate"), "wasteWaterTaxRate"),
        advance_amount=_float(advance.get("amount"), "advance amount"),
        advance_period_months=_advance_period(advance.get("periodInMonths")),
        price_cap=cap,
    )
    if contract.bonus_first_year and contract.start is None:
        # without a start the contract runs since ever and has no first year to credit the bonus in
        warnings.append(Msg("ehw.bonus_no_start",
                            f"Contract “{name}”: the bonus is not credited, the contract has no start.",
                            contract=name))
    if kind in (MeterKind.ELECTRICITY, MeterKind.GAS, MeterKind.HEAT_PUMP) and contract.base_price:
        if contract.base_price_gross_yearly < 30:
            warnings.append(
                Msg("ehw.base_price_low",
                    f"Contract “{name}” from {contract.start:%Y-%m-%d}: a standing charge of {contract.base_price:g} "
                    f"{'€' if currency == 'EUR' else currency} for {contract.base_price_period_months} months looks very "
                    "low. Is it a monthly price?",
                    contract=name, start=contract.start, price=contract.base_price, currency=currency,
                    months=contract.base_price_period_months)
                if contract.start
                else Msg("ehw.base_price_low_no_start", f"Contract “{name}”: the standing charge looks very low.",
                         contract=name, price=contract.base_price, months=contract.base_price_period_months)
            )
    return contract



def parse(data: dict[str, Any] | str | bytes) -> ImportResult:
    if isinstance(data, (str, bytes)):
        try:
            data = json.loads(data)
        except RecursionError as exc:
            raise ValueError("The file is nested too deeply.") from exc
    if not isinstance(data, dict) or "counters" not in data:
        raise ValueError("Not an EHW+ property file: field “counters” is missing.")
    try:
        return _parse(data)
    except (KeyError, TypeError, AttributeError) as exc:
        # a damaged or hand-edited file: report it instead of failing with a server error
        raise ValueError(f"Unexpected structure of the EHW+ file ({type(exc).__name__}: {exc})") from exc


def _parse(data: dict[str, Any]) -> ImportResult:

    warnings: list[str] = []
    address = data.get("address") or {}
    prop = PropertyInfo(
        source_id=_text(data.get("objectId"), "objectId", numbers=True) or "",
        title=_text(data.get("title"), "title") or _text(data.get("houseName"), "houseName") or "Property",
        # EHW+ codes (HOUSE, APARTMENT) → the property types the frontend offers (detached, apartment, …)
        object_type=legacy_values.object_type(_text(data.get("objectType"), "objectType")),
        living_area=_number(data.get("livingAreaInQm"), "livingAreaInQm"),
        household_size=_number(data.get("houseHoldSize"), "houseHoldSize", whole=True),
        postal_code=_text(address.get("postalCode"), "postalCode", numbers=True),
        locality=_text(address.get("locality"), "locality"),
        street=_text(address.get("street"), "street"),
        country=_text(data.get("countryCode"), "countryCode"),
        currency=_text(data.get("currency"), "currency") or "EUR",
        rooms=[_text(r.get("name"), "room name") or _text(r.get("title"), "room title") or ""
               for r in data.get("rooms") or []],
    )

    meters: list[Meter] = []
    duplicates = 0
    for counter in data.get("counters") or []:
        meter, dup = _meter(counter, warnings)
        meters.append(meter)
        duplicates += dup

    litre_kinds = {m.kind for m in meters if m.kind in LITRE_KINDS and m.unit == "m³" and m.kind != MeterKind.GAS}
    contracts = [
        _contract(c, COUNTER_KINDS.get(c.get("contractType") or "") in litre_kinds, warnings, prop.currency)
        for c in data.get("contracts") or []
    ]

    contract_kinds = {c.kind for c in contracts}
    main_electricity = next((m for m in meters if m.kind == MeterKind.ELECTRICITY and not m.retired), None)
    for m in meters:
        if m.retired or m.kind in contract_kinds:
            continue
        if m.kind == MeterKind.HEAT_PUMP and main_electricity is not None and MeterKind.ELECTRICITY in contract_kinds:
            m.parent_key, m.tariff = main_electricity.key, Tariff.PARENT
            warnings.append(Msg(
                "ehw.heat_pump_as_submeter",
                f"Meter “{m.name}”: no separate heat pump tariff, set up as a submeter of “{main_electricity.name}” "
                "with its unit price. You can change this in the meter settings.",
                meter=m.name, parent=main_electricity.name,
            ))
            continue
        warnings.append(Msg("ehw.no_contract",
                            f"Meter “{m.name}”: no contract of this type, costs are not calculated yet.",
                            meter=m.name, kind=m.kind))

    return ImportResult(property=prop, meters=meters, contracts=contracts, warnings=warnings, skipped_duplicates=duplicates)
