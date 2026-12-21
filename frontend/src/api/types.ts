// Mirrors backend/src/meterbook/schemas.py. Dates are ISO strings:
// `date` -> "YYYY-MM-DD", `datetime` -> "YYYY-MM-DDTHH:MM:SS" (no timezone).

export type ISODate = string;
export type ISODateTime = string;

export const METER_KINDS = [
  "electricity",
  "electricity_feed_in",
  "heat_pump",
  "water_cold",
  "water_hot",
  "gas",
  "heat",
  "oil",
  "other",
] as const;
export type MeterKind = (typeof METER_KINDS)[number];

export const DIRECTIONS = ["rising", "falling", "individual"] as const;
export type Direction = (typeof DIRECTIONS)[number];

export const READING_STATUSES = ["valid", "review", "rejected"] as const;
export type ReadingStatus = (typeof READING_STATUSES)[number];

export type ReadingSource = "manual" | "import" | "home_assistant" | string;

export const PERIODS = ["year", "contract", "month", "week", "day", "custom"] as const;
export type Period = (typeof PERIODS)[number];

/** Structured backend message: stable code + raw params (see backend messages.py). */
export interface MessageCode {
  code: string;
  params: Record<string, unknown>;
}

export interface PropertyIn {
  title: string;
  object_type: string | null;
  living_area: number | null;
  household_size: number | null;
  street: string | null;
  postal_code: string | null;
  locality: string | null;
  country: string | null;
  currency: string;
}

export interface PropertyOut extends PropertyIn {
  id: number;
}

export const TARIFFS = ["own", "parent"] as const;
export type Tariff = (typeof TARIFFS)[number];

/** time-of-use register: ht = rate 1, nt = rate 2, r3 … r6 = further rates (Tempo, F1–F3, P1–P3) */
export const TARIFF_REGISTERS = ["single", "ht", "nt", "r3", "r4", "r5", "r6"] as const;
export type TariffRegister = (typeof TARIFF_REGISTERS)[number];

export interface MeterBase {
  kind: MeterKind | string;
  name: string;
  unit: string;
  direction: Direction | string;
  energy_factor: number;
  share: number;
  successor_id: number | null;
  retired: boolean;
  seasonal: boolean;
  exclude_from_statistics: boolean;
  meter_number: string | null;
  market_location_id: string | null;
  decimals: number | null;
  ha_entity_id: string | null;
  /** reading reminder: null = installation default, 0 = off, else days without a reading until due */
  reading_reminder_days?: number | null;
  /** further reminders on fixed days of the year, "MM-DD" (e.g. "12-31" for the yearly reading) */
  reading_reminder_dates?: string[];
  /** Submeter of this meter: its consumption is already included in the parent's. */
  parent_id: number | null;
  /** own = contracts of the meter's kind; parent = unit price of the parent's contracts, no base price */
  tariff: Tariff | string;
  /** single | ht | nt – the NT register is billed with the contract's NT price */
  tariff_register: TariffRegister | string;
  /** virtual meter, e.g. "[2] - [5]" (linear) or "[7] / [5]" (ratio, no costs) */
  formula: string | null;
  costs_enabled: boolean;
  /** garden meter: its consumption is deducted from the parent's waste water */
  waste_water_exempt: boolean;
  /** small drops count as negative consumption */
  allow_negative: boolean;
  notes: string | null;
  portal_url: string | null;
  /** rooms are hidden in the UI for now; kept by the backend */
  room_id?: number | null;
  /** auto (from the household setup) | yes | no */
  temperature_dependent?: TemperatureDependent | string;
  /** yearly consumption the supplier expects (advance plan): kWh for gas, else the meter unit */
  expected_annual?: number | null;
}

export const TEMPERATURE_DEPENDENT = ["auto", "yes", "no"] as const;
export type TemperatureDependent = (typeof TEMPERATURE_DEPENDENT)[number];

export type MeterIn = MeterBase;
export type MeterPatch = Partial<MeterBase> & { excluded_contract_ids?: number[] };

export interface MeterOut extends MeterBase {
  id: number;
  property_id: number;
  excluded_contract_ids: number[];
  reading_count: number;
  last_reading_at: ISODateTime | null;
  first_reading_at?: ISODateTime | null;
  last_value: number | null;
  predecessor_id: number | null;
}

export interface ReadingIn {
  at: ISODateTime;
  /** meter reading; or give `consumption` instead */
  value?: number | null;
  /** consumption since the previous reading; the server adds it to that reading (individual meters: the value) */
  consumption?: number | null;
  comment?: string | null;
  status?: ReadingStatus;
}

export interface ReadingPatch {
  at?: ISODateTime;
  value?: number;
  comment?: string | null;
  status?: ReadingStatus;
}

export interface ReadingOut {
  id: number;
  meter_id: number;
  at: ISODateTime;
  value: number;
  source: ReadingSource;
  status: ReadingStatus | string;
  comment: string | null;
  /** plausibility hints (only in the answer to creating a reading) */
  warnings?: string[];
  /** codes parallel to `warnings` (translated by the frontend) */
  warning_codes?: MessageCode[];
}

export interface ReadingBatchItem {
  meter_id: number;
  value?: number | null;
  consumption?: number | null;
  comment?: string | null;
}

export interface ReadingBatchIn {
  at: ISODateTime;
  items: ReadingBatchItem[];
}

export interface ReadingBatchResult {
  meter_id: number;
  ok: boolean;
  reading: ReadingOut | null;
  error: string | null;
  error_code?: string | null;
  error_params?: Record<string, unknown> | null;
}

export interface PriceChange {
  valid_from: ISODate;
  unit_price_ct: number | null;
  unit_price_nt_ct: number | null;
  /** per base_price_period_months of the contract */
  base_price: number | null;
  /** ct per m³ (water contracts) */
  waste_water_price_ct?: number | null;
  /** gross per year (water contracts) */
  waste_water_base_price?: number | null;
  /** new advance per payment, same schedule */
  advance_amount?: number | null;
  /** VAT for unit and base price as fraction (0.05 = 5 %) */
  tax_rate?: number | null;
  /** new separate waste water advance per payment (water contracts) */
  waste_water_advance_amount?: number | null;
  /** new price per kW and base price period */
  power_price?: number | null;
  /** new recurring credit per year, gross */
  credit_yearly?: number | null;
  /** new unit prices of rates 3–6 (only the ones that change) */
  register_prices?: Partial<Record<ExtraRegister, number>> | null;
}

export const EXTRA_REGISTERS = ["r3", "r4", "r5", "r6"] as const;
export type ExtraRegister = (typeof EXTRA_REGISTERS)[number];

/** block of a tiered price: up to `up_to` price units per tier period at `price_ct` */
export interface PriceTier {
  up_to: number;
  price_ct: number;
}

/** units a contract price can refer to; "meter" = the meter's own unit (gas per m³ or Smc) */
export const PRICE_UNITS = ["kWh", "MWh", "MJ", "therm", "meter", "m³", "l", "gal", "kgal", "ccf"] as const;
export type PriceUnit = (typeof PRICE_UNITS)[number];

export interface ContractBase {
  kind: MeterKind | string;
  name: string;
  number: string | null;
  customer_number: string | null;
  start: ISODate | null;
  end: ISODate | null;
  cancellation_weeks: number | null;
  reminder_days: number | null;
  unit_price_ct: number;
  /** NT price for two-rate meters (register nt); null = same as unit_price_ct */
  unit_price_nt_ct: number | null;
  unit_price_gross: boolean;
  base_price: number;
  base_price_gross: boolean;
  base_price_period_months: number;
  meter_costs_yearly: number;
  /** spread over the first 365 contract days */
  bonus_first_year: number;
  /** % of energy costs in the first 365 days */
  bonus_percent: number;
  bonus_once: number;
  /** date of the one-off bonus (default: contract start) */
  bonus_once_date: ISODate | null;
  /** fraction, e.g. 0.19 */
  tax_rate: number;
  waste_water_price_ct: number;
  waste_water_gross: boolean;
  /** fraction, e.g. 0.07 */
  waste_water_tax_rate: number;
  /** gross per year */
  waste_water_base_price: number;
  advance_amount: number;
  advance_period_months: number;
  advance_day: number;
  advance_first_due: ISODate | null;
  /** month numbers (1–12) without payment */
  advance_skip_months: number[] | null;
  /** water: separate advance for the waste water (0 = none, the main advance covers everything) */
  waste_water_advance_amount: number;
  /** own interval of the waste water advance; null = same dates as the main advance */
  waste_water_advance_period_months: number | null;
  waste_water_advance_day: number | null;
  waste_water_advance_first_due: ISODate | null;
  /** prices from a date on inside the contract; null = unchanged */
  price_changes: PriceChange[];
  cap_reduced_price_ct: number | null;
  cap_contingent: number | null;
  cap_start: ISODate | null;
  cap_end: ISODate | null;
  /** unit of the unit price; null = the kind's usual one (kWh, the meter unit for water) */
  price_unit: PriceUnit | string | null;
  /** base and power price are per day */
  base_price_per_day: boolean;
  /** contracted or billed power (kW/kVA) */
  power_kw: number | null;
  /** per kW and base price period */
  power_price: number;
  /** recurring credit per year, gross */
  credit_yearly: number;
  /** share of the water volume billed as waste water (0–1) */
  waste_water_share: number;
  /** lower price blocks; above the last one the unit price applies */
  price_tiers: PriceTier[];
  tier_period: "year" | "month";
  /** unit prices of rates 3–6 */
  register_prices: Partial<Record<ExtraRegister, number>>;
  /** feed-in: fixed payout or credited at the electricity price */
  feed_in_mode: "tariff" | "net_metering";
  notes: string | null;
}

/** tax rates may be left empty on input: the backend takes the country's usual rate */
export type ContractIn = ContractBase;

/** How utilities are usually billed in a country (backend domain/countries.py). */
export interface CountryProfile {
  /** ISO 3166-1 alpha-2, "" for the generic profile */
  code: string;
  currency: string;
  /** usual tax rates (fractions) per contract kind, plus water and waste_water */
  tax: Record<string, number>;
  advances: boolean;
  waste_water_advance: boolean;
  bonuses: boolean;
  price_cap: boolean;
  waste_water: "volume" | "fixed" | "included";
  waste_water_share: number;
  gas_price_unit: string;
  heat_price_unit: string;
  water_unit: string;
  gas_unit: string;
  water_price_unit: string | null;
  base_price_period_months: number;
  base_price_per_day: boolean;
  power_price: boolean;
  tiers: boolean;
  credit_yearly: boolean;
  feed_in: "tariff" | "net_metering";
  /** names of the time-of-use rates, rate 1 first; empty = generic names */
  registers: string[];
  location_id: string;
  temperature: "C" | "F";
  cancellation: boolean;
}

export interface CountriesOut {
  profiles: CountryProfile[];
  generic: CountryProfile;
}

export interface ContractOut extends ContractBase {
  id: number;
  property_id: number;
}

export interface CostsOut {
  energy: number;
  waste_water: number;
  base: number;
  meter: number;
  bonus: number;
  total: number;
}

/** an exception period as listed on a bucket */
export interface BucketException {
  label: string;
  kind: ExceptionKind | string;
  start: ISODate;
  end: ISODate;
}

/** One advance payment as far as it is set against the costs of a bucket. */
export interface AdvancePayment {
  stream: "water" | "waste_water";
  due: ISODate;
  /** the whole payment */
  amount: number;
  /** part set against the bucket's costs */
  counted: number;
  /** days of its interval counted; null = counted in full */
  days: number | null;
  /** days until the next payment is due */
  interval_days: number;
  /** due on or before today */
  paid: boolean;
}

export interface BucketOut {
  label: string;
  label_code?: string | null;
  label_params?: Record<string, unknown> | null;
  /** contract name for contract periods ("No contract", "…, renewed" included) */
  name: string | null;
  start: ISODate;
  end: ISODate;
  days: number;
  /** first/last day with measured data inside the bucket */
  data_start: ISODate | null;
  data_end: ISODate | null;
  complete: boolean;
  /** measured consumption (data_start..data_end) */
  consumption: number;
  /** costs of the measured part */
  costs: CostsOut;
  previous_consumption: number | null;
  change_pct: number | null;
  /** expected consumption after the last reading until bucket end; low/high = range of that part */
  forecast_consumption: number;
  forecast_low: number;
  forecast_high: number;
  forecast_costs: CostsOut;
  /** consumption + forecast_consumption */
  projected_consumption: number;
  /** costs.total + forecast_costs.total */
  projected_costs: number;
  advances_total: number;
  advances_paid: number;
  /** advances counted by the share of their days inside the bucket (week, month, year), not on their due date */
  advances_prorated?: boolean;
  /** a contract's price cap applies to some of the bucket's days */
  price_cap?: boolean;
  /** a contract (tariff) is in force on some day of the bucket; false: no tariff, the costs are 0 for that */
  has_contract?: boolean;
  /** contract days before the first reading: consumption and costs estimated, part of the forecast fields */
  estimated_from?: ISODate | null;
  estimated_to?: ISODate | null;
  /** part of forecast_consumption / forecast_costs before the first reading */
  estimated_consumption?: number;
  estimated_costs?: number;
  /** what the estimate before the first reading rests on */
  estimate_basis?: "readings" | "supplier" | "advance" | "household" | null;
  /** the payments behind advances_total */
  advance_payments?: AdvancePayment[];
  /** what the settlement brings, positive = money to you: advances_total - projected_costs (refund);
   *  feed-in: projected_costs - advances_total (remuneration still owed) */
  balance: number | null;
  recommended_advance: number | null;
  advance_amount: number | null;
  advance_period_months: number | null;
  /** part of advances_total paid as separate waste water advance */
  waste_water_advances_total: number;
  waste_water_advances_paid: number;
  waste_water_advance_amount: number | null;
  waste_water_advance_period_months: number | null;
  /** waste water advance covering the waste water costs; recommended_advance then covers the rest */
  recommended_waste_water_advance: number | null;
  /** range of projected_costs from the forecast range (null without forecast) */
  projected_costs_low: number | null;
  projected_costs_high: number | null;
  /** first day with costs (measured or forecast); after start if the readings begin inside the bucket */
  covered_from?: ISODate | null;
  /** exception periods overlapping the bucket (their days are not learned from) */
  exceptions: BucketException[];
  /** mean outdoor temperature of the measured days (°C) */
  t_mean?: number | null;
  /** heating degree days of the measured days */
  hdd?: number | null;
  /** heating degree days of the same days in an average year */
  hdd_normal?: number | null;
  /** consumption as if the weather had been average */
  weather_adjusted?: number | null;
  /** change vs. the comparison period, weather-adjusted */
  weather_adjusted_change_pct?: number | null;
}

export type ForecastMethod = "model" | "weather" | "profile" | "estimate";

export interface WeatherModelOut {
  /** heating limit temperature (°C) */
  base_temp: number;
  /** consumption per day without heating demand */
  base_load: number;
  /** additional consumption per heating degree day */
  per_degree_day: number;
  /** share of the daily variation explained by temperature (0–1) */
  r2: number;
  days: number;
  fitted_from: ISODate;
  fitted_to: ISODate;
}

export interface StatisticsOut {
  meter_id: number;
  chain: number[];
  unit: string;
  period: Period;
  today: ISODate;
  /** submeter billed with the parent's unit price only */
  billed_via_parent: boolean;
  forecast_enabled: boolean;
  /** virtual meter with a ratio formula (no costs) */
  is_ratio: boolean;
  forecast_method?: ForecastMethod | string;
  /** basis of a start estimate: supplier | advance | household */
  estimate_source?: string | null;
  temperature_dependent?: boolean;
  temperature_reason?: string | null;
  temperature_reason_code?: string | null;
  temperature_reason_params?: Record<string, unknown> | null;
  weather_model?: WeatherModelOut | null;
  /** next 365 days while the readings span less than a year */
  year_estimate?: YearEstimateOut | null;
  buckets: BucketOut[];
}

export type HeatmapState = "actual" | "partial" | "forecast" | "none";

export interface HeatmapMonth {
  month: number;
  value: number | null;
  state: HeatmapState | string;
}

export interface HeatmapYear {
  year: number;
  total: number | null;
  months: HeatmapMonth[];
}

export interface HeatmapOut {
  meter_id: number;
  unit: string;
  years: HeatmapYear[];
}

/** Current year per active meter (GET /properties/{id}/overview). */
export interface OverviewMeterOut {
  meter_id: number;
  today: ISODate;
  year: number;
  /** measured year to date */
  consumption: number;
  costs: number;
  previous_consumption: number | null;
  change_pct: number | null;
  /** year to date + forecast until 31.12. */
  projected_consumption: number;
  projected_costs: number;
  /** whole-year range (measured + forecast range) */
  forecast_low: number;
  forecast_high: number;
  advances_total: number;
  advances_paid: number;
  /** positive = refund, negative = additional payment */
  balance: number | null;
  recommended_advance: number | null;
  advance_amount: number | null;
  waste_water_advance_amount?: number | null;
  recommended_waste_water_advance?: number | null;
  costs_detail: CostsOut;
  forecast_costs_detail: CostsOut;
  projected_costs_low: number | null;
  projected_costs_high: number | null;
  /** projected consumption per m² living area */
  per_m2: number | null;
  /** virtual meter with a ratio formula (no costs) */
  is_ratio?: boolean;
  /** 12 projected monthly values this year */
  months?: (number | null)[];
  /** actual | partial | forecast | none per month */
  month_states?: (HeatmapState | string)[];
  /** 12 monthly values last year */
  months_previous?: (number | null)[];
  /** first day with costs: after 1 January if the readings begin this year */
  covered_from?: ISODate | null;
  /** a contract is in force on some day of the year; false: no tariff (see BucketOut.has_contract) */
  has_contract?: boolean;
  /** next 365 days; only if the readings begin this year (then the year's projection is only a part) */
  year_estimate?: YearEstimateOut | null;
}

/** Forecast for the 365 days after the last reading, while the readings span less than a year. */
export interface YearEstimateOut {
  start: ISODate;
  end: ISODate;
  consumption: number;
  low: number;
  high: number;
  /** null without contract */
  costs: number | null;
}

export const EXCEPTION_KINDS = ["holiday", "damage", "other"] as const;
export type ExceptionKind = (typeof EXCEPTION_KINDS)[number];

export interface ExceptionIn {
  /** null = whole property */
  meter_id: number | null;
  start: ISODate;
  end: ISODate;
  label: string;
  kind: ExceptionKind | string;
}

export interface ExceptionOut extends ExceptionIn {
  id: number;
  property_id: number;
}

export interface ImportPreviewMeter {
  key: string;
  name: string;
  kind: MeterKind | string;
  unit: string;
  readings: number;
  first: ISODateTime | null;
  last: ISODateTime | null;
  last_value: number | null;
  retired: boolean;
  successor_key: string | null;
}

export interface ImportPreviewContract {
  key: string;
  kind: MeterKind | string;
  name: string;
  start: ISODate | null;
  end: ISODate | null;
  unit_price_ct: number;
  base_price_yearly: number;
  advance_amount: number;
  has_price_cap: boolean;
}

export interface ImportSummary {
  property: string;
  meters: number;
  readings: number;
  contracts: number;
  first_reading: ISODateTime | null;
  last_reading: ISODateTime | null;
  skipped_duplicates: number;
  warnings: number;
}

export interface ImportMergeStats {
  new_meters: number;
  new_readings: number;
  new_contracts: number;
}

export type ImportMode = "auto" | "merge" | "new";

export interface ImportPreviewOut {
  token: string;
  filename: string | null;
  property_title: string;
  /** currency of the imported property (ISO 4217) */
  currency?: string;
  summary: ImportSummary;
  warnings: string[];
  warning_codes?: MessageCode[];
  meters: ImportPreviewMeter[];
  contracts: ImportPreviewContract[];
  /** property imported earlier from the same EHW+ object */
  existing_property_id: number | null;
  /** what a merge into the existing property would add */
  merge: ImportMergeStats | null;
}

export interface ImportCommitOut {
  property_id: number;
  mode: ImportMode | string;
  meters: number;
  readings: number;
  contracts: number;
}

// ---- Home Assistant (backend/src/meterbook/ha_api.py) ----

export type HAMode = "addon" | "token" | "none";

export interface HASettings {
  /** addon = Supervisor token of the Home Assistant add-on */
  mode: HAMode | string;
  url: string;
  has_token: boolean;
  pull_enabled: boolean;
  /** "HH:MM" */
  pull_time: string;
  push_enabled: boolean;
  /** empty: Home Assistant's time zone */
  timezone: string;
  /** daily consumption and costs as long-term statistics (energy dashboard) */
  statistics_enabled: boolean;
  reminder_enabled: boolean;
  /** default interval of a meter in days (0: only meters with their own) */
  reminder_days: number;
  /** "HH:MM" */
  reminder_time: string;
  /** remind again after so many days (0: once) */
  reminder_repeat_days: number;
  /** notify service, e.g. notify.mobile_app_phone; empty: Home Assistant notification */
  reminder_target: string;
  /** opened when the notification is tapped; empty: reminder_default_link */
  reminder_link: string;
  reminder_default_link: string;
}

export interface HASettingsIn {
  url?: string | null;
  /** write-only; "" removes the token */
  token?: string | null;
  pull_enabled?: boolean;
  pull_time?: string;
  push_enabled?: boolean;
  timezone?: string | null;
  statistics_enabled?: boolean;
  reminder_enabled?: boolean;
  reminder_days?: number;
  reminder_time?: string;
  reminder_repeat_days?: number;
  reminder_target?: string;
  reminder_link?: string;
}

export interface NotifyTarget {
  /** e.g. notify.mobile_app_phone */
  target: string;
  /** a phone with the Home Assistant app */
  mobile_app: boolean;
}

export interface ReminderTestOut {
  delivered: boolean;
  /** notify | persistent | null */
  channel: string | null;
  due_meter_ids: number[];
  errors: string[];
  error_codes: MessageCode[];
}

export interface MeterSchedule {
  meter_id: number;
  name: string;
  last_reading: ISODateTime | null;
  /** 0: no interval reminder */
  interval_days: number;
  /** fixed reading days, "MM-DD" */
  dates: string[];
  /** read from Home Assistant: due only when the pull stops */
  automatic: boolean;
  /** due: since when; null: not due */
  due_since: ISODate | null;
  reason: "interval" | "date" | "never" | null;
  next_due: ISODate | null;
}

export interface ReadingPlan {
  reminder_enabled: boolean;
  default_days: number;
  meters: MeterSchedule[];
}

export interface StatisticsImportOut {
  statistics: string[];
  rows: number;
  errors: string[];
  error_codes: MessageCode[];
}

export interface HATestOut {
  ok: boolean;
  message: string;
  message_code?: string | null;
  message_params?: Record<string, unknown> | null;
  version: string | null;
  time_zone: string | null;
  location_name: string | null;
}

export interface HAEntity {
  entity_id: string;
  name: string;
  state: string;
  unit: string | null;
  device_class: string | null;
  state_class: string | null;
  /** cumulative meter sensor (state_class total/total_increasing) */
  suitable: boolean;
}

export interface HAPullIn {
  day?: ISODate | null;
  meter_id?: number | null;
}

export type SyncStatus = "ok" | "review" | "skipped" | "error";

export type HAHistoryPeriod = "day" | "week" | "month";

export interface HAHistoryPreviewIn {
  meter_id: number;
  period?: HAHistoryPeriod;
  start?: string | null;
  end?: string | null;
}

export interface HAHistoryRow {
  at: ISODateTime;
  value: number;
  status: "valid" | "review" | string;
  reasons: string[];
  reason_codes: MessageCode[];
}

export interface HAHistoryPreview {
  token: string;
  meter_id: number;
  entity_id: string;
  statistic_unit: string | null;
  unit: string;
  period: HAHistoryPeriod;
  found: number;
  new_readings: number;
  review: number;
  duplicates: number;
  empty: number;
  first: HAHistoryRow | null;
  last: HAHistoryRow | null;
  flagged: HAHistoryRow[];
}

export interface HAHistoryCommitOut {
  meter_id: number;
  readings: number;
  review: number;
  skipped: number;
}

export interface HAPullResult {
  meter_id: number;
  target: ISODateTime;
  status: SyncStatus | string;
  message: string;
  message_code?: string | null;
  message_params?: Record<string, unknown> | null;
  value: number | null;
  reading_id: number | null;
}

export interface SyncLogEntry {
  id: number;
  at: ISODateTime;
  meter_id: number;
  target: ISODateTime;
  entity_id: string;
  status: SyncStatus | string;
  raw_value: string | null;
  raw_unit: string | null;
  value: number | null;
  message: string | null;
  message_code?: string | null;
  message_params?: Record<string, unknown> | null;
  reading_id: number | null;
}

export interface ReviewReading {
  id: number;
  meter_id: number;
  meter_name: string;
  unit: string;
  at: ISODateTime;
  value: number;
  source: ReadingSource;
  /** "Home Assistant sensor.x: 123 L; <reason>; <reason>" */
  comment: string | null;
  previous_value: number | null;
  previous_at: ISODateTime | null;
}

export interface HAPushOut {
  pushed: number;
  errors: string[];
  error_codes?: MessageCode[];
  sensors: string[];
}

export interface HASensorPreview {
  entity_id: string;
  state: number | string | null;
  attributes: { friendly_name?: string; unit_of_measurement?: string; [key: string]: unknown };
}

// ---- CSV import (backend/src/meterbook/csv_api.py) ----

export type CsvAction = "add" | "create" | "error";

export interface CsvMeterPreview {
  name: string;
  kind: MeterKind | string | null;
  unit: string | null;
  target_meter_id: number | null;
  target_meter_name: string | null;
  action: CsvAction | string;
  readings: number;
  new_readings: number;
  duplicates: number;
  first: ISODateTime | null;
  last: ISODateTime | null;
  /** values were consumption amounts and have been added up into meter readings */
  consumption_mode: boolean;
  problem: string | null;
  problem_code?: string | null;
  problem_params?: Record<string, unknown> | null;
}

export interface CsvPreviewOut {
  token: string;
  filename: string | null;
  rows: number;
  delimiter: string;
  has_header: boolean;
  meters: CsvMeterPreview[];
  errors: string[];
  warnings: string[];
  error_codes?: MessageCode[];
  warning_codes?: MessageCode[];
}

export interface CsvCommitOut {
  property_id: number;
  created_meters: number;
  readings: number;
  skipped: number;
}

// ---- household setup v2 (backend/src/meterbook/household_api.py) ----

/** Validity of a consumer: empty "since" = always, empty "until" = still active. */
export interface Validity {
  since: ISODate | null;
  until: ISODate | null;
}

export interface HouseholdIO {
  persons: number | null;
  living_area: number | null;
  /** low | average | high */
  profile: string;
  homeoffice_days: number;
  /** electric | gas */
  cooking: string;
  /** low | normal | high */
  water_usage: string;
  /** own value for the base load (kWh/year), overrides the estimate */
  kwh_year: number | null;
}

export interface HeatingIO extends Validity {
  type: string;
  /** heat pump: main | submeter | separate */
  metering: string;
  area: number | null;
  standard: string | null;
  /** heat demand kWh/m²·a (energy certificate) */
  kwh_m2: number | null;
  room_temp: number | null;
  heating_limit: number | null;
  /** underfloor | radiator (older field; flow_temp is the newer, finer one) */
  flow: string;
  /** design flow temperature °C: 35 (underfloor) | 45 | 55 (radiators) */
  flow_temp?: number | null;
  /** year of construction */
  build_year?: number | null;
  /** insulated / renewed parts of the building */
  renovation?: Renovation;
  /** heat pump: heating capacity kW at A2/W35 */
  hp_power_kw?: number | null;
  /** heat pump: seasonal performance factor (JAZ/SCOP) */
  scop?: number | null;
  /** heat pump: backup heating rod installed (default true) */
  heating_rod?: boolean;
  /** heat pump: modulating (inverter) unit (default true) */
  inverter?: boolean;
  cooling: boolean;
  cooling_limit: number | null;
  cooling_area: number | null;
  /** share of the heat demand (0–1) while several heating systems run at the same time; null = even split */
  share?: number | null;
}

export interface Renovation {
  roof: boolean;
  facade: boolean;
  windows: boolean;
  basement: boolean;
}

export interface HotWaterIO extends Validity {
  type: string;
  usage: string;
  litres_per_person: number | null;
  /** litres; 0 = no tank (combi boiler); null = assumed 300 (electric boiler 80) */
  tank_litres: number | null;
  circulation: boolean;
  /** solar: electric_boiler | gas | heating */
  backup: string | null;
  /** solar thermal collectors supporting this hot water system */
  solar_thermal?: SolarThermalIO;
}

export interface SolarThermalIO {
  enabled: boolean;
  area_m2: number;
  /** flat | tube */
  collector: string;
  orientation: string;
  heating_support: boolean;
}

export interface PoolIO extends Validity {
  enabled: boolean;
  volume_m3: number;
  season_from: number;
  season_to: number;
  pump_w: number;
  pump_hours: number;
  heating: string;
  target_temp: number;
  cover: boolean;
}

export interface EvIO extends Validity {
  name: string | null;
  km_year: number | null;
  km_week: number | null;
  kwh_100km: number;
  /** 0–1 */
  home_share: number;
  /** 0–0.5 */
  losses: number;
  charging_days: string;
  pv_surplus: boolean;
  /** Home Assistant energy sensor of the wallbox (kWh charged at home) */
  ha_entity?: string | null;
}

export interface CoolingIO extends Validity {
  enabled: boolean;
  area: number | null;
  seer: number;
  limit_temp: number;
  usage: string;
}

export interface PvIO extends Validity {
  kwp: number;
  orientation: string;
  battery_kwh: number;
}

export interface OtherIO extends Validity {
  name: string;
  kwh_year: number | null;
  watt: number | null;
  hours_per_day: number | null;
  season: string;
  carrier: string;
  /** Home Assistant sensor with the real consumption (cumulative kWh / m³) */
  ha_entity?: string | null;
}

export interface SetupV2 {
  version: 2;
  household: HouseholdIO;
  heating: HeatingIO[];
  hot_water: HotWaterIO[];
  pool: PoolIO;
  ev: EvIO[];
  cooling: CoolingIO;
  pv: PvIO;
  other: OtherIO[];
}

export interface BreakdownItem {
  key: string;
  label: string;
  label_code?: string | null;
  label_params?: Record<string, unknown> | null;
  value: number;
}

export type ModelMethod = "model" | "weather" | "profile" | "estimate";

/** Effect of the setup on one meter: projected consumption of the current year. */
export interface MeterImpact {
  meter_id: number;
  meter_name: string;
  kind: string;
  unit: string;
  role: string | null;
  method: ModelMethod | string;
  year: number;
  projected: number | null;
  breakdown: BreakdownItem[];
}

export interface MeterModelDetail {
  meter_id: number;
  method: ModelMethod | string;
  role: string | null;
  days: number;
  /** share of the variation explained (may be negative for a poor fit) */
  r2: number | null;
  /** mean absolute error per day */
  mae: number | null;
  /** measured mean per day of the fitted periods (the scale of mae) */
  mean_per_day?: number | null;
  rest_per_day: number | null;
  factors: { key: string; label: string; label_code?: string | null; label_params?: Record<string, unknown> | null; factor: number }[];
  breakdown_year: BreakdownItem[];
}

/** service: the property's weather service (legacy value: dwd) · ha: own sensor */
export type TemperatureSource = "service" | "ha";
export type WeatherService = "dwd" | "open-meteo";
/** auto: DWD in Germany, Open-Meteo elsewhere */
export type WeatherProvider = "auto" | WeatherService;

export interface PropertySetupOut {
  setup: SetupV2;
  /** rounded to ~1 km */
  latitude: number | null;
  longitude: number | null;
  temperature_source: TemperatureSource | string;
  temperature_entity: string | null;
  weather_provider: WeatherProvider | string;
  /** service in use (resolved from weather_provider and the location) */
  weather_service: WeatherService | string;
  /** days with measured weather data */
  weather_days: number;
  weather_until: ISODate | null;
  /** allowed values per choice */
  options: Record<string, string[]>;
  /** measured data of the consumer sensors (other consumers) */
  consumer_sensors: ConsumerSensorOut[];
}

/** Daily values fetched from a consumer's Home Assistant sensor. */
export interface ConsumerSensorOut {
  entity_id: string;
  unit: "kWh" | "m³" | string;
  days: number;
  first: ISODate | null;
  last: ISODate | null;
  /** sum of the last 365 days (only with a full year of data) */
  last_365: number | null;
  per_day: number | null;
}

export interface ConsumerSensorRefreshOut {
  days: number;
  message: string;
  message_code?: string | null;
  message_params?: Record<string, unknown> | null;
  sensors: ConsumerSensorOut[];
  /** the setup after the refresh (yearly values computed from the measurements) */
  setup: PropertySetupOut;
}

export interface PropertySetupIn {
  setup?: SetupV2;
  latitude?: number | null;
  longitude?: number | null;
  temperature_source?: TemperatureSource;
  temperature_entity?: string | null;
  weather_provider?: WeatherProvider;
}

export interface WeatherRefreshOut {
  service: WeatherService | string;
  /** days stored from the weather service */
  service_days: number;
  ha_days: number;
  message: string;
  message_code?: string | null;
  message_params?: Record<string, unknown> | null;
}

export type WeatherKind = "measured" | "forecast" | "normal" | "mixed" | "none";

export interface WeatherPoint {
  start: ISODate;
  end: ISODate;
  t_mean: number | null;
  t_min: number | null;
  t_max: number | null;
  /** long-term mean of the same days */
  t_normal: number | null;
  hdd: number | null;
  hdd_normal: number | null;
  sunshine_h: number | null;
  kind: WeatherKind | string;
}

export interface WeatherOut {
  period: "day" | "month" | string;
  points: WeatherPoint[];
  /** mean difference own sensor − weather service over common days (°C) */
  ha_vs_service: number | null;
}

export interface MeterModelOut {
  meter_id: number;
  forecast_method: ForecastMethod | string;
  temperature_dependent: boolean;
  reason: string;
  reason_code?: string | null;
  reason_params?: Record<string, unknown> | null;
  /** What the automatic rule (household setup) would decide, independent of a manual override */
  auto_dependent?: boolean;
  auto_reason?: string;
  auto_reason_code?: string | null;
  auto_reason_params?: Record<string, unknown> | null;
  base_temp: number | null;
  base_load: number | null;
  per_degree_day: number | null;
  r2: number | null;
  days: number | null;
}

// ---- setup assistant (backend/src/meterbook/onboarding_api.py) ----

export type OnboardingState = "open" | "started" | "done" | "skipped";

export interface OnboardingOut {
  /** open = never run · started = unfinished · done · skipped */
  state: OnboardingState | string;
  /** last step reached in an unfinished run */
  step: string | null;
  updated_at: string | null;
  /** open the assistant on its own: never run and nothing set up yet */
  auto_start: boolean;
  /** the reminder on the overview to continue an unfinished run was dismissed */
  reminder_hidden?: boolean;
}

export interface OnboardingIn {
  state: OnboardingState;
  step?: string | null;
  /** hide the reminder on the overview (until the assistant saves its next step) */
  reminder_hidden?: boolean;
}

// ---- Home Assistant per property (backend/src/meterbook/ha_api.py) ----

/** default = installation-wide connection (add-on or address + token) · own = own instance · none */
export type PropertyHaMode = "default" | "own" | "none";

export interface PropertyHaConnection {
  property_id: number;
  mode: PropertyHaMode | string;
  /** address of the own instance */
  url: string;
  /** the own instance has a token (it is never sent back) */
  has_token: boolean;
  /** what is used: addon | token (installation-wide) | own | none */
  effective: string;
  /** the installation-wide connection: addon | token | none */
  default_mode: string;
}

export interface PropertyHaConnectionIn {
  mode?: PropertyHaMode;
  url?: string | null;
  /** write-only; "" removes it */
  token?: string | null;
}

// --- backups & system status -----------------------------------------------------------------

export type BackupKind = "daily" | "update" | "delete" | "import" | "manual" | "restore" | "snapshot" | "upload";

export interface BackupOut {
  name: string;
  kind: BackupKind;
  created: string;
  /** bytes */
  size: number;
}

export interface BackupList {
  /** false when the database has no file (no backups possible) */
  available: boolean;
  backups: BackupOut[];
  /** how many backups of each kind are kept */
  keep: Record<string, number>;
}

export interface RestoreOut {
  restored: string;
  /** backup of the state that the restore replaced */
  previous_state: string | null;
}

export interface IntegrityNotice {
  /** restored (from a backup) | no_backup (started with an empty database) */
  code: "restored" | "no_backup" | string;
  problem: string | null;
  damaged_file: string | null;
  backup: string | null;
  backup_created: string | null;
  at: string | null;
}

export interface SystemStatus {
  version: string;
  addon: boolean;
  database_ok: boolean;
  integrity_notice: IntegrityNotice | null;
  last_backup: BackupOut | null;
}
