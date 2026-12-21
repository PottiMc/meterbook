"""API request and response models."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .domain import reminder_dates


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# Request bodies: NaN/Infinity are accepted by JSON parsers but are no meter readings or prices;
# stored once they turn every statistic of the property into NaN.
FINITE = ConfigDict(allow_inf_nan=False)


class MessageCode(BaseModel):
    """Translatable form of a backend text (see meterbook.messages): code plus raw parameters."""

    code: str
    params: dict[str, Any] = Field(default_factory=dict)


def message_codes(values) -> list[MessageCode]:
    """Parallel ``<singular>_codes`` list for a list of str/Msg (see meterbook.messages.codes)."""
    from .messages import codes

    return [MessageCode(**c) for c in codes(values)]


class PropertyIn(BaseModel):
    model_config = FINITE

    title: str
    object_type: str | None = Field(None, description="detached | semi_detached | terraced | apartment | "
                                                      "multi_family | commercial (or free text)")
    living_area: float | None = Field(None, gt=0, description="m²; empty = unknown")
    household_size: int | None = Field(None, ge=1, description="Persons; empty = unknown")
    street: str | None = None
    postal_code: str | None = None
    locality: str | None = None
    country: str | None = Field(None, description="ISO 3166-1 alpha-2; decides the usual tax rates and fields")
    currency: str = "EUR"

    @field_validator("object_type")
    @classmethod
    def _english_object_type(cls, value: str | None) -> str | None:
        """Old clients send the German labels (Einfamilienhaus, Wohnung, …)."""
        from .domain.legacy_values import object_type
        return object_type(value)


class PropertyOut(ORM):
    id: int
    title: str
    object_type: str | None
    living_area: float | None
    household_size: int | None
    street: str | None
    postal_code: str | None
    locality: str | None
    country: str | None
    currency: str


class MeterBase(BaseModel):
    kind: str
    name: str
    unit: str
    direction: str = "rising"
    energy_factor: float = 1.0
    share: float = 1.0
    successor_id: int | None = None
    retired: bool = False
    seasonal: bool = False
    exclude_from_statistics: bool = False
    meter_number: str | None = None
    market_location_id: str | None = None
    decimals: int | None = None
    ha_entity_id: str | None = None
    reading_reminder_days: int | None = Field(
        None, ge=0, le=3660,
        description="Reading reminder: null = installation default, 0 = off, else days without a reading until due",
    )
    reading_reminder_dates: list[str] = Field(
        default_factory=list,
        description="Further reminders on fixed days of the year, \"MM-DD\" (e.g. \"12-31\" for the yearly reading)",
    )
    parent_id: int | None = Field(None, description="Submeter: consumption is included in this meter")
    tariff: str = Field(
        "own",
        description="own = contracts of the meter's kind; parent = unit price of the parent's contracts, no base price",
    )
    tariff_register: str = Field("single", description="single | ht | nt (NT register is billed with the NT price)")
    formula: str | None = Field(None, description="Virtual meter, e.g. '[2] - [5]' or '[7] / [5]'")
    costs_enabled: bool = True
    waste_water_exempt: bool = Field(False, description="Garden meter: deducted from the parent's waste water")
    allow_negative: bool = Field(False, description="Small drops count as negative consumption")
    notes: str | None = None
    portal_url: str | None = None
    room_id: int | None = None
    temperature_dependent: str = Field("auto", description="auto (from the household setup) | yes | no")
    expected_annual: float | None = Field(None, ge=0, description="Yearly consumption the supplier expects "
                                          "(advance plan): kWh for gas, else the meter unit")

    @field_validator("reading_reminder_dates", mode="before")
    @classmethod
    def _reminder_dates(cls, value: Any) -> list[str]:
        # stored as "MM-DD,MM-DD" in the database: read tolerantly, a list from the API strictly
        return reminder_dates.from_db(value) if isinstance(value, str) else reminder_dates.normalize(value)


class MeterIn(MeterBase):
    model_config = FINITE


class MeterPatch(BaseModel):
    model_config = FINITE

    kind: str | None = None
    name: str | None = None
    unit: str | None = None
    direction: str | None = None
    energy_factor: float | None = None
    share: float | None = None
    successor_id: int | None = None
    retired: bool | None = None
    seasonal: bool | None = None
    exclude_from_statistics: bool | None = None
    meter_number: str | None = None
    market_location_id: str | None = None
    decimals: int | None = None
    ha_entity_id: str | None = None
    reading_reminder_days: int | None = Field(None, ge=0, le=3660)
    reading_reminder_dates: list[str] | None = None
    parent_id: int | None = None
    tariff: str | None = None
    excluded_contract_ids: list[int] | None = None
    tariff_register: str | None = None
    formula: str | None = None
    costs_enabled: bool | None = None
    waste_water_exempt: bool | None = None
    allow_negative: bool | None = None
    notes: str | None = None
    portal_url: str | None = None
    room_id: int | None = None
    temperature_dependent: str | None = None
    expected_annual: float | None = Field(None, ge=0)

    @field_validator("reading_reminder_dates", mode="before")
    @classmethod
    def _reminder_dates(cls, value: Any) -> list[str] | None:
        return None if value is None else reminder_dates.normalize(value)


class MeterOut(MeterBase, ORM):
    id: int
    property_id: int
    excluded_contract_ids: list[int] = []
    reading_count: int = 0
    last_reading_at: datetime | None = None
    first_reading_at: datetime | None = None
    last_value: float | None = None
    predecessor_id: int | None = None


class ReadingIn(BaseModel):
    model_config = FINITE

    at: datetime
    value: float | None = Field(None, description="Meter reading; or give `consumption` instead")
    consumption: float | None = Field(
        None, description="Consumption since the previous reading; the reading is calculated from it"
    )
    comment: str | None = None
    status: str = "valid"


class ReadingPatch(BaseModel):
    model_config = FINITE

    at: datetime | None = None
    value: float | None = None
    comment: str | None = None
    status: str | None = None


class ReadingOut(ORM):
    id: int
    meter_id: int
    at: datetime
    value: float
    source: str
    status: str
    comment: str | None
    warnings: list[str] = Field(default_factory=list, description="Plausibility hints (only when creating)")
    warning_codes: list[MessageCode] = Field(default_factory=list, description="Parallel to warnings")


class ReadingBatchItem(BaseModel):
    model_config = FINITE

    meter_id: int
    value: float | None = None
    consumption: float | None = None
    comment: str | None = None


class ReadingBatchIn(BaseModel):
    at: datetime
    items: list[ReadingBatchItem]


class ReadingBatchResult(BaseModel):
    meter_id: int
    ok: bool
    reading: ReadingOut | None = None
    error: str | None = None
    error_code: str | None = None
    error_params: dict[str, Any] | None = None


class PriceChangeIO(BaseModel):
    valid_from: date
    unit_price_ct: float | None = None
    unit_price_nt_ct: float | None = None
    base_price: float | None = Field(None, description="Per base_price_period_months of the contract")
    waste_water_price_ct: float | None = Field(None, description="Cent per m³")
    waste_water_base_price: float | None = Field(None, description="Gross per year")
    advance_amount: float | None = Field(None, description="New advance per payment, same schedule")
    tax_rate: float | None = Field(None, description="VAT for unit and base price as fraction, 0.05 = 5 %")
    waste_water_advance_amount: float | None = Field(None, description="New waste water advance per payment")
    power_price: float | None = Field(None, description="New price per kW and base price period")
    credit_yearly: float | None = Field(None, description="New recurring credit per year, gross")
    register_prices: dict[str, float] | None = Field(
        None, description="New unit prices of rates 3–6 (r3 … r6) in cent; rates left out stay unchanged")


class PriceTierIO(BaseModel):
    model_config = FINITE

    up_to: float = Field(gt=0, description="Upper limit of the block in price units per tier period")
    price_ct: float = Field(description="Price in cent per price unit inside the block")


class ContractBase(BaseModel):
    kind: str
    name: str
    number: str | None = None
    customer_number: str | None = None
    start: date | None = None
    end: date | None = None
    cancellation_weeks: int | None = None
    reminder_days: int | None = None
    unit_price_ct: float = Field(
        0.0, description="Cent per energy unit: kWh for electricity/heat/gas (gas via energy_factor), m³ for water"
    )
    unit_price_nt_ct: float | None = Field(None, description="NT price for two-rate meters (register nt)")
    unit_price_gross: bool = True
    base_price: float = 0.0
    base_price_gross: bool = True
    base_price_period_months: int = 12
    meter_costs_yearly: float = 0.0
    bonus_first_year: float = Field(0.0, description="Spread over the first 365 contract days")
    bonus_percent: float = Field(0.0, description="% of energy costs in the first 365 days")
    bonus_once: float = 0.0
    bonus_once_date: date | None = Field(None, description="Date of the one-off bonus (default: contract start)")
    tax_rate: float = Field(0.19, description="Fraction, 0.19 = 19 %")
    waste_water_price_ct: float = Field(0.0, description="Cent per price unit of water (m³ unless price_unit)")
    waste_water_gross: bool = True
    waste_water_tax_rate: float = 0.0
    waste_water_base_price: float = Field(0.0, description="Gross per year")
    advance_amount: float = 0.0
    advance_period_months: float = Field(1.0, description="Months between advance payments (1, 2, 3, 6, 12)")
    advance_day: int = 1
    advance_first_due: date | None = None
    advance_skip_months: list[int] | None = Field(default_factory=list, description="Months without payment, e.g. [12]")
    waste_water_advance_amount: float = Field(0.0, description="Water: separate advance for the waste water")
    waste_water_advance_period_months: float | None = Field(
        None, description="Own interval of the waste water advance; empty = same dates as the main advance")
    waste_water_advance_day: int | None = None
    waste_water_advance_first_due: date | None = None
    price_changes: list[PriceChangeIO] = Field(default_factory=list)
    cap_reduced_price_ct: float | None = None
    cap_contingent: float | None = Field(None, description="Energy units per cap period at the reduced price")
    cap_start: date | None = None
    cap_end: date | None = None
    price_unit: str | None = Field(
        None, description="Unit of the unit price: empty = kWh for energy, the meter unit for water; "
                          "meter (per meter unit, e.g. gas per m³), kWh, MWh, MJ, therm, m³, l, gal, kgal, ccf")
    base_price_per_day: bool = Field(False, description="Base and power price are per day")
    power_kw: float | None = Field(None, ge=0, description="Contracted or billed power (kW/kVA)")
    power_price: float = Field(0.0, description="Price per kW and base price period")
    credit_yearly: float = Field(0.0, description="Recurring credit per year, gross")
    waste_water_share: float = Field(1.0, ge=0, le=1, description="Share of the water volume billed as waste water")
    price_tiers: list[PriceTierIO] = Field(
        default_factory=list, description="Tiered prices: lower blocks; above the last one the unit price applies")
    tier_period: str = Field("year", description="year | month: period of the tier limits")
    register_prices: dict[str, float] = Field(
        default_factory=dict, description="Unit prices of rates 3–6 (r3 … r6) in cent")
    feed_in_mode: str = Field("tariff", description="Feed-in: tariff | net_metering (credited at the electricity price)")
    notes: str | None = None

    # stored as NULL in older rows
    @field_validator("price_tiers", mode="before")
    @classmethod
    def _tiers_none(cls, value: Any) -> Any:
        return [] if value is None else value

    @field_validator("register_prices", mode="before")
    @classmethod
    def _registers_none(cls, value: Any) -> Any:
        return {} if value is None else value


# advance schedules: longer intervals or impossible days made the payment dates overflow (only on input:
# stored contracts are still answered as they are)
MAX_ADVANCE_PERIOD_MONTHS = 120


class ContractIn(ContractBase):
    model_config = FINITE

    advance_period_months: float = Field(1.0, le=MAX_ADVANCE_PERIOD_MONTHS,
                                         description="Months between advance payments (1, 2, 3, 6, 12)")
    advance_day: int = Field(1, ge=0, le=31)
    waste_water_advance_period_months: float | None = Field(
        None, le=MAX_ADVANCE_PERIOD_MONTHS,
        description="Own interval of the waste water advance; empty = same dates as the main advance")
    waste_water_advance_day: int | None = Field(None, ge=0, le=31)

    # empty: the usual rate of the property's country (see domain/countries.py)
    tax_rate: float | None = Field(None, description="Fraction, 0.19 = 19 %; empty = the country's usual rate")
    waste_water_tax_rate: float | None = Field(None, description="Fraction; empty = the country's usual rate")


class ContractOut(ContractBase, ORM):
    id: int
    property_id: int


class CostsOut(BaseModel):
    """Cost parts; for a feed-in meter the remuneration (positive = money to you), whose base price and
    meter costs are negative (deducted) and whose bonuses are positive (added)."""

    energy: float = Field(description="Consumption × unit price; feed-in: kWh × remuneration")
    waste_water: float
    base: float = Field(description="Base price share (feed-in: negative, deducted from the remuneration)")
    meter: float = Field(description="Meter costs share (feed-in: negative, deducted from the remuneration)")
    bonus: float = Field(description="Bonuses and credits: negative (feed-in: positive, added to the remuneration)")
    total: float


class BucketException(BaseModel):
    """A marked period (holiday, burst pipe …) that overlaps a bucket; its days are not learned from."""

    label: str
    kind: str = Field(description="holiday | damage | other")
    start: date
    end: date


class AdvancePaymentOut(BaseModel):
    """One advance payment as far as it is set against the costs of a bucket."""

    stream: Literal["water", "waste_water"] = Field(description="water: the main advance; waste_water: separate waste water advance")
    due: date
    amount: float = Field(description="The whole payment")
    counted: float = Field(description="Part set against the bucket's costs")
    days: int | None = Field(None, description="Days of its interval counted; null = counted in full")
    interval_days: int = Field(description="Days until the next payment is due")
    paid: bool = Field(description="Due on or before today")


class BucketOut(BaseModel):
    label: str
    label_code: str | None = None
    label_params: dict[str, Any] | None = None
    name: str | None = Field(None, description="Contract name for contract periods")
    start: date
    end: date
    days: int
    data_start: date | None = Field(None, description="First day with measured data inside the bucket")
    data_end: date | None = Field(None, description="Last day with measured data inside the bucket")
    complete: bool = Field(description="Bucket fully covered by readings")
    consumption: float = Field(description="Measured consumption (data_start..data_end)")
    costs: CostsOut = Field(description="Costs of the measured part")
    previous_consumption: float | None = Field(None, description="Same span one period earlier")
    change_pct: float | None = None
    forecast_consumption: float = Field(0.0, description="Expected consumption after the last reading until bucket end")
    forecast_low: float = 0.0
    forecast_high: float = 0.0
    forecast_costs: CostsOut
    projected_consumption: float = Field(description="consumption + forecast_consumption")
    projected_costs: float = Field(description="costs.total + forecast_costs.total")
    advances_total: float = Field(0.0, description="Advance payments due in the bucket")
    advances_paid: float = Field(0.0, description="Advance payments due up to today")
    advance_payments: list[AdvancePaymentOut] = Field(default_factory=list, description="The payments behind advances_total")
    advances_prorated: bool = Field(False, description="Advances counted by the share of their days inside the "
                                    "bucket (week, month, year) instead of on their due date (contract period)")
    price_cap: bool = Field(False, description="A contract's price cap applies to some of the bucket's days")
    has_contract: bool = Field(True, description="A contract (tariff) is in force on some day of the bucket; "
                               "false: no tariff, so the costs are 0 (not a free period)")
    estimated_from: date | None = Field(None, description="Contract days before the first reading: their consumption "
                                        "and costs are estimated and part of the forecast fields")
    estimated_to: date | None = None
    estimated_consumption: float = Field(0.0, description="Part of forecast_consumption before the first reading")
    estimated_costs: float = Field(0.0, description="Part of forecast_costs before the first reading")
    estimate_basis: str | None = Field(None, description="What the estimate before the first reading rests on: "
                                       "readings | supplier (yearly figure) | advance | household (setup)")
    balance: float | None = Field(None, description="What the settlement brings, positive = money to you: "
                                   "advances_total - projected_costs (refund); feed-in: projected_costs - "
                                   "advances_total (remuneration still owed)")
    recommended_advance: float | None = Field(None, description="Advance per payment period covering projected costs")
    advance_amount: float | None = Field(None, description="Current advance per payment period")
    advance_period_months: float | None = None
    waste_water_advances_total: float = Field(0.0, description="Part of advances_total paid as waste water advance")
    waste_water_advances_paid: float = 0.0
    waste_water_advance_amount: float | None = Field(None, description="Current separate waste water advance")
    waste_water_advance_period_months: float | None = None
    recommended_waste_water_advance: float | None = Field(
        None, description="Waste water advance covering the projected waste water costs; recommended_advance "
                          "then covers the rest")
    covered_from: date | None = Field(
        None, description="First day with costs; after start: advances/balance/recommended_advance cover only "
                          "covered_from..end")
    previous_consumption_full: float | None = Field(
        None, description="Consumption of the whole previous period; None if it is not fully measured")
    previous_costs_full: float | None = Field(None, description="Costs of the whole previous period")
    projected_costs_low: float | None = None
    projected_costs_high: float | None = None
    exceptions: list[BucketException] = Field(default_factory=list,
                                              description="Marked periods overlapping the bucket")
    t_mean: float | None = Field(None, description="Mean outdoor temperature of the measured days (°C)")
    t_normal: float | None = Field(None, description="Long-term mean temperature of the same days (°C)")
    hdd: float | None = Field(None, description="Heating degree days of the measured days")
    hdd_normal: float | None = Field(None, description="Heating degree days of the same days in an average year")
    weather_adjusted: float | None = Field(None, description="Consumption as if the weather had been average")
    weather_adjusted_change_pct: float | None = Field(None, description="Change vs. previous period, weather-adjusted")
    previous_weather_adjusted: float | None = Field(None, description="Weather-adjusted consumption one period earlier")


class WeatherModelOut(BaseModel):
    base_temp: float = Field(description="Heating limit temperature (°C)")
    base_load: float = Field(description="Consumption per day without heating demand")
    per_degree_day: float = Field(description="Additional consumption per heating degree day")
    r2: float = Field(description="Share of the daily variation explained by temperature (0–1)")
    days: int
    fitted_from: date
    fitted_to: date


class YearEstimateOut(BaseModel):
    """Forecast for the 365 days after the last reading, for meters with less than a year of readings."""

    start: date
    end: date
    consumption: float
    low: float
    high: float
    costs: float | None = Field(None, description="Costs of the year; None without contract")


class StatisticsOut(BaseModel):
    meter_id: int
    chain: list[int]
    unit: str
    period: str
    today: date
    billed_via_parent: bool = Field(False, description="Submeter billed with the parent's unit price only")
    forecast_enabled: bool
    is_ratio: bool = Field(False, description="Virtual meter with a ratio formula (no costs)")
    forecast_method: str = Field("profile", description="weather | profile | estimate")
    estimate_source: str | None = Field(None, description="Basis of a start estimate: supplier | advance | household")
    temperature_dependent: bool = False
    temperature_reason: str | None = None
    temperature_reason_code: str | None = None
    temperature_reason_params: dict[str, Any] | None = None
    weather_model: WeatherModelOut | None = None
    year_estimate: YearEstimateOut | None = Field(
        None, description="Next 365 days while the readings span less than a year")
    buckets: list[BucketOut]


class HeatmapMonth(BaseModel):
    month: int
    value: float | None
    state: str = Field(description="actual | partial | forecast | none")


class HeatmapYear(BaseModel):
    year: int
    total: float | None
    months: list[HeatmapMonth]


class HeatmapOut(BaseModel):
    meter_id: int
    unit: str
    years: list[HeatmapYear]


class OverviewMeterOut(BaseModel):
    meter_id: int
    today: date
    year: int
    months: list[float | None] = Field(default_factory=list, description="12 projected monthly values this year")
    month_states: list[str] = Field(default_factory=list, description="actual | partial | forecast | none per month")
    months_previous: list[float | None] = Field(default_factory=list, description="12 monthly values last year")
    consumption: float
    costs: float
    previous_consumption: float | None
    change_pct: float | None
    projected_consumption: float
    projected_costs: float
    forecast_low: float
    forecast_high: float
    advances_total: float
    advances_paid: float
    balance: float | None
    recommended_advance: float | None
    advance_amount: float | None
    advance_period_months: float | None = None
    waste_water_advances_total: float = 0.0
    waste_water_advances_paid: float = 0.0
    waste_water_advance_amount: float | None = None
    waste_water_advance_period_months: float | None = None
    recommended_waste_water_advance: float | None = None
    costs_detail: CostsOut
    forecast_costs_detail: CostsOut
    projected_costs_low: float | None = None
    projected_costs_high: float | None = None
    per_m2: float | None = Field(None, description="Projected consumption per m² living area")
    is_ratio: bool = False
    covered_from: date | None = Field(None, description="First day with costs (see BucketOut.covered_from)")
    has_contract: bool = Field(True, description="A contract is in force on some day of the year "
                               "(see BucketOut.has_contract)")
    previous_consumption_full: float | None = Field(None, description="Consumption of the whole previous year")
    previous_costs_full: float | None = Field(None, description="Costs of the whole previous year")
    year_estimate: YearEstimateOut | None = Field(
        None, description="Next 365 days; only if the readings begin after 1 January of this year")


class RoomIn(BaseModel):
    model_config = FINITE

    name: str
    area: float | None = None


class RoomOut(RoomIn, ORM):
    model_config = ConfigDict(from_attributes=True, allow_inf_nan=True)

    id: int
    property_id: int


class RoomKindStats(BaseModel):
    kind: str
    unit: str
    consumption: float
    costs: float = Field(description="Costs, or revenue when is_income (feed-in)")
    is_income: bool = False
    meter_ids: list[int]


class RoomStatisticsOut(BaseModel):
    room_id: int | None
    name: str
    name_code: str | None = None
    name_params: dict[str, Any] | None = None
    area: float | None
    kinds: list[RoomKindStats]


class ExceptionIn(BaseModel):
    meter_id: int | None = None
    start: date
    end: date
    label: str
    kind: str = "other"


class ExceptionOut(ExceptionIn, ORM):
    id: int
    property_id: int


class ImportPreviewMeter(BaseModel):
    key: str
    name: str
    kind: str
    unit: str
    readings: int
    first: datetime | None
    last: datetime | None
    last_value: float | None
    retired: bool
    successor_key: str | None


class ImportPreviewContract(BaseModel):
    key: str
    kind: str
    name: str
    start: date | None
    end: date | None
    unit_price_ct: float
    base_price_yearly: float
    advance_amount: float
    has_price_cap: bool


class ImportSummary(BaseModel):
    property: str
    meters: int
    readings: int
    contracts: int
    first_reading: datetime | None
    last_reading: datetime | None
    skipped_duplicates: int
    warnings: int


class ImportMergeStats(BaseModel):
    new_meters: int
    new_readings: int
    new_contracts: int


class ImportPreviewOut(BaseModel):
    token: str
    filename: str | None
    property_title: str
    currency: str = Field("EUR", description="Currency of the imported property (ISO 4217)")
    summary: ImportSummary
    warnings: list[str]
    warning_codes: list[MessageCode] = Field(default_factory=list, description="Parallel to warnings")
    meters: list[ImportPreviewMeter]
    contracts: list[ImportPreviewContract]
    existing_property_id: int | None = Field(None, description="Property imported earlier from the same EHW+ object")
    merge: ImportMergeStats | None = Field(None, description="What a merge into the existing property would add")


class ImportCommitIn(BaseModel):
    token: str
    mode: str = Field("auto", description="auto (merge if the object exists, else new) | merge | new")


class ImportCommitOut(BaseModel):
    property_id: int
    mode: str
    meters: int
    readings: int
    contracts: int
