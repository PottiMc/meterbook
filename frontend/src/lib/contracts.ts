import type { ContractBase, ContractIn, ContractOut, CountryProfile, ExtraRegister, PriceChange } from "../api/types";
import { GENERIC_PROFILE, profileTax } from "./countries";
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
  | "power_price"
  | "credit_yearly"
  | "tax_rate";

/** Value of a price field on a day, following the price changes (null in a change = unchanged). */
function effective(c: ContractBase, key: ChangeKey, day: string): number | null {
  let value: number | null = c[key] ?? null;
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

/** Unit price of rate 3–6 as entered (net or gross) on a day, null without an own price. */
function registerPrice(c: ContractBase, register: ExtraRegister, day: string): number | null {
  let value: number | null = c.register_prices?.[register] ?? null;
  for (const ch of sortedChanges(c)) {
    const v = ch.register_prices?.[register];
    if (ch.valid_from <= day && v !== null && v !== undefined) value = v;
  }
  return value;
}

/** Gross unit price of rate 3–6 in ct, or null without an own price. */
export const registerPriceGross = (c: ContractBase, register: ExtraRegister, day = todayISO()) => {
  const price = registerPrice(c, register, day);
  return price === null ? null : price * grossFactor(c.unit_price_gross, taxOn(c, day));
};

/** Gross base and power price per year in currency units (today, including price changes; a daily price × 365). */
export const basePriceGrossYearly = (c: ContractBase, day = todayISO()) => {
  const fixed = (effective(c, "base_price", day) ?? 0) + (effective(c, "power_price", day) ?? 0) * (c.power_kw ?? 0);
  const perYear = c.base_price_per_day ? fixed * 365 : (fixed * 12) / (c.base_price_period_months || 12);
  return perYear * grossFactor(c.base_price_gross, taxOn(c, day));
};

/** Number of time-of-use rates with a price of their own (1 = single rate). */
export function ratesOf(c: ContractBase): number {
  const extra = (["r3", "r4", "r5", "r6"] as const).filter(
    (r) => c.register_prices?.[r] !== undefined || (c.price_changes ?? []).some((ch) => ch.register_prices?.[r] !== undefined),
  );
  const highest = extra.length ? Number(extra[extra.length - 1]!.slice(1)) : 0;
  const nt = c.unit_price_nt_ct !== null || (c.price_changes ?? []).some((ch) => ch.unit_price_nt_ct !== null && ch.unit_price_nt_ct !== undefined);
  return Math.max(highest, nt ? 2 : 1);
}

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

/**
 * How the contract shown as the current one stands today, as the costs see it
 * (backend `in_force`):
 * - `current`: its term covers today;
 * - `continued`: its end has passed, but it is the newest contract of its kind, so it keeps
 *   running (renews until a successor is entered);
 * - `gap`: its end has passed and a later contract starts only after today: no contract
 *   applies until then.
 */
export type ContractStatus = "current" | "continued" | "gap";

export function contractStatus(c: ContractOut, contracts: ContractOut[], today: string = todayISO()): ContractStatus {
  if (!c.end || c.end >= today) return "current";
  const later = contracts.some((o) => o.id !== c.id && (o.start ?? "") > (c.start ?? ""));
  return later ? "gap" : "continued";
}

/** Price unit a new contract of this kind starts with in the country (null = the kind's usual unit). */
export function defaultPriceUnit(kind: string, profile: CountryProfile): string | null {
  if (kind === "gas") return profile.gas_price_unit === "kWh" ? null : profile.gas_price_unit;
  if (kind === "heat") return profile.heat_price_unit === "kWh" ? null : profile.heat_price_unit;
  if (kind === "water_cold" || kind === "water_hot") return profile.water_price_unit;
  return null;
}

/** A new contract with the country's usual tax rates, units and waste water model. */
export function emptyContract(kind: string, profile: CountryProfile = GENERIC_PROFILE): ContractIn {
  const water = kind === "water_cold" || kind === "water_hot";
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
    base_price_period_months: profile.base_price_period_months || 12,
    meter_costs_yearly: 0,
    bonus_first_year: 0,
    bonus_percent: 0,
    bonus_once: 0,
    bonus_once_date: null,
    tax_rate: profileTax(profile, kind),
    waste_water_price_ct: 0,
    waste_water_gross: true,
    waste_water_tax_rate: profileTax(profile, kind, true),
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
    price_unit: defaultPriceUnit(kind, profile),
    base_price_per_day: profile.base_price_per_day,
    power_kw: null,
    power_price: 0,
    credit_yearly: 0,
    waste_water_share: water ? profile.waste_water_share : 1,
    price_tiers: [],
    tier_period: "year",
    register_prices: {},
    feed_in_mode: kind === "electricity_feed_in" ? profile.feed_in : "tariff",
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
    power_price: effective(c, "power_price", last) ?? 0,
    credit_yearly: effective(c, "credit_yearly", last) ?? 0,
    register_prices: Object.fromEntries(
      (["r3", "r4", "r5", "r6"] as const).flatMap((r) => {
        const v = registerPrice(c, r, last);
        return v === null ? [] : [[r, v]];
      }),
    ),
    tax_rate: taxOn(c, last),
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
