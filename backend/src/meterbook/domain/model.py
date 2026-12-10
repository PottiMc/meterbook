"""Plain domain objects used by the calculation core.

They are independent of the database layer so the calculations can be tested
and reused (import preview, statistics, forecasts) without a session.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Literal


class MeterKind(StrEnum):
    ELECTRICITY = "electricity"
    ELECTRICITY_FEED_IN = "electricity_feed_in"
    HEAT_PUMP = "heat_pump"
    WATER_COLD = "water_cold"
    WATER_HOT = "water_hot"
    GAS = "gas"
    HEAT = "heat"
    OIL = "oil"
    OTHER = "other"


class Tariff(StrEnum):
    OWN = "own"  # contracts of the meter's own kind (e.g. a separate heat pump tariff)
    PARENT = "parent"  # submeter: unit price of the parent meter's contracts, no base price


class Register(StrEnum):
    SINGLE = "single"
    HT = "ht"  # high tariff (day) register of a two-rate meter
    NT = "nt"  # low tariff (night) register: billed with the contract's NT price


class Direction(StrEnum):
    RISING = "rising"  # classic meter: value grows with usage
    FALLING = "falling"  # level gauge: value drops with usage, refills reset it
    INDIVIDUAL = "individual"  # every reading is a consumption value on its own


@dataclass(frozen=True)
class Reading:
    at: datetime  # naive local time
    value: float


@dataclass(frozen=True)
class PriceCap:
    """Price cap like the German "Strom-/Gaspreisbremse" 2023."""

    reduced_price_ct: float  # gross price per energy unit inside the contingent
    contingent: float  # energy units per cap period that get the reduced price
    start: date
    end: date  # inclusive


AdvanceStream = Literal["water", "waste_water"]
ADVANCE_STREAMS: tuple[AdvanceStream, ...] = ("water", "waste_water")


@dataclass(frozen=True)
class AdvanceSchedule:
    period_months: float = 1.0
    day: int = 1
    first_due: date | None = None  # None: the contract start
    skip_months: tuple[int, ...] = ()


@dataclass(frozen=True)
class PriceChange:
    """New prices from a date on, inside the same contract (``None`` = unchanged).

    Prices follow the contract's gross/net flags and tax rates. A new advance
    keeps the contract's payment schedule (period, day, skipped months).
    """

    valid_from: date
    unit_price_ct: float | None = None
    unit_price_nt_ct: float | None = None
    base_price: float | None = None  # per base_price_period_months of the contract
    waste_water_price_ct: float | None = None  # per m³
    waste_water_base_price: float | None = None  # per year, gross
    advance_amount: float | None = None  # per payment from the first due date on valid_from
    tax_rate: float | None = None  # VAT for unit and base price (e.g. reduced rate in 2020)
    waste_water_advance_amount: float | None = None  # per waste water payment from valid_from on


@dataclass(frozen=True)
class Contract:
    kind: MeterKind
    name: str
    key: str = ""
    start: date | None = None
    end: date | None = None  # inclusive
    number: str | None = None
    customer_number: str | None = None
    cancellation_weeks: int | None = None
    unit_price_ct: float = 0.0  # per energy unit (kWh for gas), see energy_factor
    unit_price_nt_ct: float | None = None  # NT price for two-rate meters
    unit_price_gross: bool = True
    base_price: float = 0.0  # for base_price_period_months
    base_price_gross: bool = True
    base_price_period_months: int = 12
    meter_costs_yearly: float = 0.0
    bonus_first_year: float = 0.0  # spread over the first 365 days
    bonus_percent: float = 0.0  # % of energy costs in the first 365 days
    bonus_once: float = 0.0  # one-off credit on bonus_once_date (or contract start)
    bonus_once_date: date | None = None
    tax_rate: float = 0.19
    waste_water_price_ct: float = 0.0  # per base unit (m³)
    waste_water_gross: bool = True
    waste_water_tax_rate: float = 0.0
    waste_water_base_price: float = 0.0  # per year, gross
    advance_amount: float = 0.0
    advance_period_months: float = 1.0
    advance_day: int = 1
    advance_first_due: date | None = None
    advance_skip_months: tuple[int, ...] = ()  # months without a payment (e.g. 11 instalments)
    # water: separate advance for the waste water (in Germany often billed apart, even by another body).
    # Without an own period it shares the drinking water's schedule (period, day, first due, skipped months).
    waste_water_advance_amount: float = 0.0
    waste_water_advance_period_months: float | None = None
    waste_water_advance_day: int | None = None
    waste_water_advance_first_due: date | None = None
    price_cap: PriceCap | None = None
    price_changes: tuple[PriceChange, ...] = ()

    def covers(self, day: date) -> bool:
        if self.start is not None and day < self.start:
            return False
        if self.end is not None and day > self.end:
            return False
        return True

    def _gross(self, value: float, is_gross: bool, tax_rate: float | None = None) -> float:
        return value if is_gross else value * (1 + (self.tax_rate if tax_rate is None else tax_rate))

    def _effective(self, day: date | None, attr: str, default: float | None) -> float | None:
        value = default
        if day is not None:
            for change in sorted(self.price_changes, key=lambda c: c.valid_from):
                if change.valid_from <= day and getattr(change, attr) is not None:
                    value = getattr(change, attr)
        return value

    def tax_rate_on(self, day: date | None = None) -> float:
        """VAT rate for unit and base price on a day (waste water has its own rate)."""
        rate = self._effective(day, "tax_rate", self.tax_rate)
        return self.tax_rate if rate is None else rate

    def unit_price_on(self, day: date | None = None, register: Register = Register.SINGLE) -> float:
        """Gross unit price in cent on a day (NT price for the NT register if set)."""
        price = self._effective(day, "unit_price_ct", self.unit_price_ct) or 0.0
        if register == Register.NT:
            nt = self._effective(day, "unit_price_nt_ct", self.unit_price_nt_ct)
            if nt is not None:
                price = nt
        return self._gross(price, self.unit_price_gross, self.tax_rate_on(day))

    def base_price_yearly_on(self, day: date | None = None) -> float:
        months = self.base_price_period_months or 12
        base = self._effective(day, "base_price", self.base_price) or 0.0
        return self._gross(base, self.base_price_gross, self.tax_rate_on(day)) * 12 / months

    @property
    def unit_price_gross_ct(self) -> float:
        return self.unit_price_on(None)

    @property
    def base_price_gross_yearly(self) -> float:
        return self.base_price_yearly_on(None)

    def waste_water_price_on(self, day: date | None = None) -> float:
        """Gross waste water price in cent per m³ on a day."""
        price = self._effective(day, "waste_water_price_ct", self.waste_water_price_ct) or 0.0
        return self._gross(price, self.waste_water_gross, self.waste_water_tax_rate)

    def waste_water_base_price_on(self, day: date | None = None) -> float:
        """Gross yearly waste water base price (e.g. storm water fee) on a day."""
        return self._effective(day, "waste_water_base_price", self.waste_water_base_price) or 0.0

    def advance_amount_on(self, day: date | None = None) -> float:
        return self._effective(day, "advance_amount", self.advance_amount) or 0.0

    def waste_water_advance_amount_on(self, day: date | None = None) -> float:
        return self._effective(day, "waste_water_advance_amount", self.waste_water_advance_amount) or 0.0

    def schedule(self, stream: AdvanceStream = "water") -> AdvanceSchedule:
        """Payment schedule of the drinking water / main advance or of the separate waste water advance."""
        if stream == "waste_water" and self.waste_water_advance_period_months:
            return AdvanceSchedule(
                period_months=self.waste_water_advance_period_months,
                day=self.waste_water_advance_day or 1,
                first_due=self.waste_water_advance_first_due,
                skip_months=(),
            )
        return AdvanceSchedule(self.advance_period_months, self.advance_day, self.advance_first_due,
                               self.advance_skip_months)

    def advance_on(self, day: date | None, stream: AdvanceStream = "water") -> float:
        return self.waste_water_advance_amount_on(day) if stream == "waste_water" else self.advance_amount_on(day)

    @property
    def waste_water_gross_ct(self) -> float:
        return self.waste_water_price_on(None)


@dataclass
class Meter:
    key: str
    kind: MeterKind
    name: str
    unit: str
    readings: list[Reading] = field(default_factory=list)
    direction: Direction = Direction.RISING
    energy_factor: float = 1.0  # energy units (kWh) per base unit, e.g. gas m³ → kWh
    share: float = 1.0  # proportional share of the consumption
    successor_key: str | None = None
    retired: bool = False
    seasonal: bool = False
    exclude_from_statistics: bool = False
    meter_number: str | None = None
    decimals: int | None = None
    excluded_contracts: set[str] = field(default_factory=set)
    parent_key: str | None = None  # submeter: its consumption is included in the parent meter
    tariff: Tariff = Tariff.OWN
    register: Register = Register.SINGLE
    formula: str | None = None  # virtual meter, e.g. "[2] - [5]" or "[7] / [5]"
    costs_enabled: bool = True
    waste_water_exempt: bool = False  # garden meter: deducted from the parent's waste water
    allow_negative: bool = False  # small drops count as negative consumption
    room_key: str | None = None
    temperature_dependent: str = "auto"  # auto | yes | no
