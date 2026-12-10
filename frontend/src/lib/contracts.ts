import type { ContractBase, ContractIn, ContractOut, PriceChange } from "../api/types";
import { addDays, todayISO } from "./format";

export const grossFactor = (gross: boolean, taxRate: number) => (gross ? 1 : 1 + taxRate);

/** Price changes sorted by date. */
const sortedChanges = (c: ContractBase) => [...(c.price_changes ?? [])].sort((a, b) => a.valid_from.localeCompare(b.valid_from));

type ChangeKey =
  | "unit_price_ct"
  | "unit_price_nt_ct"
  | "base_price"
  | "waste_water_price_ct"
  | "waste_water_base_price"
  | "advance_amount"
  | "waste_water_advance_amount"
  | "tax_rate";

/** Value of a price field on a day, following the price changes (null in a change = unchanged). */
function effective(c: ContractBase, key: ChangeKey, day: string): number | null {
  let value: number | null = c[key];
  for (const ch of sortedChanges(c)) {
    const v = ch[key];
    if (ch.valid_from <= day && v !== null && v !== undefined) value = v;
  }
  return value;
}

/** VAT rate for unit and base price on a day (including changes). */
const taxOn = (c: ContractBase, day: string) => effective(c, "tax_rate", day) ?? c.tax_rate;

/** Advance per payment in force on a day (including changes). */
export const advanceOn = (c: ContractBase, day = todayISO()) => effective(c, "advance_amount", day) ?? 0;

/** Separate waste water advance per payment in force on a day (water contracts, including changes). */
export const wasteWaterAdvanceOn = (c: ContractBase, day = todayISO()) => effective(c, "waste_water_advance_amount", day) ?? 0;

/** Gross unit price in ct per unit (today, including price changes). */
export const unitPriceGross = (c: ContractBase, day = todayISO()) =>
  (effective(c, "unit_price_ct", day) ?? 0) * grossFactor(c.unit_price_gross, taxOn(c, day));

/** Gross NT unit price in ct, or null without an NT price. */
export const unitPriceNtGross = (c: ContractBase, day = todayISO()) => {
  const nt = effective(c, "unit_price_nt_ct", day);
  return nt === null ? null : nt * grossFactor(c.unit_price_gross, taxOn(c, day));
};

/** Gross base price per year in currency units (today, including price changes). */
export const basePriceGrossYearly = (c: ContractBase, day = todayISO()) =>
  (((effective(c, "base_price", day) ?? 0) * 12) / (c.base_price_period_months || 12)) *
  grossFactor(c.base_price_gross, taxOn(c, day));

/** The price change to mention in the contract list: the next upcoming one, else the latest. */
export function notablePriceChange(c: ContractBase, today = todayISO()): { change: PriceChange; upcoming: boolean } | null {
  const list = sortedChanges(c);
  const next = list.find((ch) => ch.valid_from > today);
  if (next) return { change: next, upcoming: true };
  const last = list[list.length - 1];
  return last ? { change: last, upcoming: false } : null;
}

/** Number of advance payments per year (12-month cycle) given the interval and the months without payment. */
export function instalmentsPerYear(periodMonths: number, anchorMonth: number, skip: number[]): number {
  const period = Math.max(1, Math.round(periodMonths || 1));
  let n = 0;
  for (let m = 1; m <= 12; m++) {
    if ((((m - anchorMonth) % period) + period) % period === 0 && !skip.includes(m)) n++;
  }
  return n;
}

/**
 * The contract that applies today for a group of same-kind contracts: one covering today,
 * otherwise the newest one that already started (contracts keep running after their end).
 */
export function currentContractId(contracts: ContractOut[]): number | undefined {
  const today = todayISO();
  const started = contracts.filter((c) => !c.start || c.start <= today);
  const covering = started.filter((c) => !c.end || c.end >= today);
  const pool = covering.length ? covering : started;
  const newest = [...pool].sort((a, b) => (b.start ?? "").localeCompare(a.start ?? ""))[0];
  return newest?.id;
}

export function emptyContract(kind: string): ContractIn {
  return {
    kind,
    name: "",
    number: null,
    customer_number: null,
    start: null,
    end: null,
    cancellation_weeks: null,
    reminder_days: null,
    unit_price_ct: 0,
    unit_price_nt_ct: null,
    unit_price_gross: true,
    base_price: 0,
    base_price_gross: true,
    base_price_period_months: 12,
    meter_costs_yearly: 0,
    bonus_first_year: 0,
    bonus_percent: 0,
    bonus_once: 0,
    bonus_once_date: null,
    // drinking water carries the reduced VAT rate in Germany
    tax_rate: kind === "water_cold" || kind === "water_hot" ? 0.07 : 0.19,
    waste_water_price_ct: 0,
    waste_water_gross: true,
    waste_water_tax_rate: 0,
    waste_water_base_price: 0,
    advance_amount: 0,
    advance_period_months: 1,
    advance_day: 1,
    advance_first_due: null,
    advance_skip_months: [],
    waste_water_advance_amount: 0,
    waste_water_advance_period_months: null,
    waste_water_advance_day: null,
    waste_water_advance_first_due: null,
    price_changes: [],
    cap_reduced_price_ct: null,
    cap_contingent: null,
    cap_start: null,
    cap_end: null,
    notes: null,
  };
}

/**
 * Copy of a contract for the follow-up period: starts the day after the old one ends. The
 * prices valid at the end of the old contract become the new base prices; one-off and
 * first-year bonuses are not carried over.
 */
export function copyContract(c: ContractOut): ContractIn {
  const { id: _id, property_id: _pid, ...rest } = c;
  const start = c.end ? addDays(c.end, 1) : null;
  let end: string | null = null;
  if (c.start && c.end && start) {
    // keep the same duration
    const days = Math.round((Date.parse(c.end) - Date.parse(c.start)) / 86_400_000);
    end = addDays(start, days);
  }
  const last = c.end ?? "9999-12-31";
  return {
    ...rest,
    start,
    end,
    unit_price_ct: effective(c, "unit_price_ct", last) ?? 0,
    unit_price_nt_ct: effective(c, "unit_price_nt_ct", last),
    base_price: effective(c, "base_price", last) ?? 0,
    price_changes: [],
    advance_first_due: null,
    waste_water_advance_amount: wasteWaterAdvanceOn(c, last),
    waste_water_advance_first_due: null,
    bonus_first_year: 0,
    bonus_percent: 0,
    bonus_once: 0,
    bonus_once_date: null,
    cap_reduced_price_ct: null,
    cap_contingent: null,
    cap_start: null,
    cap_end: null,
  };
}
