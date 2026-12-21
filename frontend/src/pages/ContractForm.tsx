import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useContract, useContractMutations, useInvalidateMeterData, useMeters } from "../api/hooks";
import { api } from "../api/client";
import { EXTRA_REGISTERS, METER_KINDS, type ContractIn, type CountryProfile, type ExtraRegister, type MeterOut, type PriceChange } from "../api/types";
import { Icon } from "../components/Icon";
import { ConfirmButton, ErrorBox, isNotFound, Loading, NotFound, SectionHeader } from "../components/ui";
import { copyContract, defaultPriceUnit, emptyContract, instalmentsPerYear, ratesOf } from "../lib/contracts";
import { countryName, profileTax, rateName, rateOfRegister, useCountryProfile } from "../lib/countries";
import { currencyParams, fmtDate, fmtInput, fmtMoney, fmtMoneyInput, fmtPriceInput, fromLocalInput, parseDecimal, toCents } from "../lib/format";
import { isFeedIn, isWater, kindInfo, MONTHS_LONG, MONTHS_SHORT, priceUnitLabel } from "../lib/kinds";
import { useCurrentProperty } from "../lib/property";
import { LEAVE_WITHOUT_ASKING, useUnsavedChangesGuard } from "../lib/useUnsavedChangesGuard";
import { useSubmitOnce } from "../lib/useSubmitOnce";
import { t, type TKey } from "../i18n";
import { rich } from "./meter/rich";
import { ExpectedAnnualField, parseAnnual } from "./meter/ExpectedAnnualField";

/**
 * "money": an amount in the currency, at least two decimals ("9,50"). "price": a unit price, entered
 * in the currency ("0,3215 €/kWh") and stored in hundredths (`*_ct`).
 */
type FieldType = "text" | "date" | "int" | "decimal" | "money" | "price" | "percent" | "bool";
type Key = keyof ContractIn;
type FormState = Record<string, string | boolean>;

const TYPES: Partial<Record<Key, FieldType>> = {
  kind: "text",
  name: "text",
  number: "text",
  customer_number: "text",
  start: "date",
  end: "date",
  cancellation_weeks: "int",
  reminder_days: "int",
  unit_price_ct: "price",
  unit_price_nt_ct: "price",
  unit_price_gross: "bool",
  base_price: "money",
  base_price_gross: "bool",
  base_price_period_months: "int",
  meter_costs_yearly: "money",
  bonus_first_year: "money",
  bonus_percent: "decimal",
  bonus_once: "money",
  bonus_once_date: "date",
  tax_rate: "percent",
  waste_water_price_ct: "price",
  waste_water_gross: "bool",
  waste_water_tax_rate: "percent",
  waste_water_base_price: "money",
  advance_amount: "money",
  advance_period_months: "decimal",
  advance_day: "int",
  advance_first_due: "date",
  waste_water_advance_amount: "money",
  waste_water_advance_period_months: "decimal",
  waste_water_advance_day: "int",
  waste_water_advance_first_due: "date",
  cap_reduced_price_ct: "price",
  cap_contingent: "decimal",
  cap_start: "date",
  cap_end: "date",
  price_unit: "text",
  base_price_per_day: "bool",
  power_kw: "decimal",
  power_price: "money",
  credit_yearly: "money",
  waste_water_share: "percent",
  tier_period: "text",
  feed_in_mode: "text",
  notes: "text",
};

/** Values that the backend requires (non-nullable) fall back to these when left empty. */
const REQUIRED_DEFAULTS: Partial<Record<Key, number>> = {
  unit_price_ct: 0,
  base_price: 0,
  base_price_period_months: 12,
  meter_costs_yearly: 0,
  bonus_first_year: 0,
  bonus_percent: 0,
  bonus_once: 0,
  tax_rate: 0,
  waste_water_price_ct: 0,
  waste_water_tax_rate: 0,
  waste_water_base_price: 0,
  advance_amount: 0,
  advance_period_months: 1,
  advance_day: 1,
  waste_water_advance_amount: 0,
  power_price: 0,
  credit_yearly: 0,
  waste_water_share: 1,
};

const num = (n: number) => fmtInput(n, 6);

function toForm(c: ContractIn): FormState {
  const s: FormState = {};
  for (const [key, type] of Object.entries(TYPES) as [Key, FieldType][]) {
    const v = c[key];
    if (type === "bool") s[key] = Boolean(v);
    else if (v === null || v === undefined) s[key] = "";
    else if (type === "percent") s[key] = num((v as number) * 100);
    else if (type === "price") s[key] = fmtPriceInput(v as number);
    else if (type === "money") s[key] = fmtMoneyInput(v as number);
    else if (type === "decimal") s[key] = num(v as number);
    else s[key] = String(v);
  }
  return s;
}

function fromForm(s: FormState, currency: string): { body?: ContractIn; error?: string } {
  const out: Record<string, unknown> = {};
  for (const [key, type] of Object.entries(TYPES) as [Key, FieldType][]) {
    const raw = s[key];
    if (type === "bool") {
      out[key] = Boolean(raw);
      continue;
    }
    const str = String(raw ?? "").trim();
    if (type === "text" || type === "date") {
      out[key] = str || null;
      continue;
    }
    if (!str) {
      out[key] = REQUIRED_DEFAULTS[key] ?? null;
      continue;
    }
    const n = type === "int" ? Number(str) : parseDecimal(str);
    if (n === null || !Number.isFinite(n) || (type === "int" && !Number.isInteger(n))) {
      return { error: t("contracts.form.error.invalid_number", { field: fieldLabel(key, currency) }) };
    }
    out[key] = type === "percent" ? n / 100 : type === "price" ? toCents(n) : n;
  }
  const body = out as unknown as ContractIn;
  body.tier_period = body.tier_period === "month" ? "month" : "year";
  body.feed_in_mode = body.feed_in_mode === "net_metering" ? "net_metering" : "tariff";
  if (!body.name) return { error: t("contracts.form.error.name_missing") };
  if (body.start && body.end && body.end < body.start) return { error: t("contracts.form.error.end_before_start") };
  // without a start the contract runs since ever: a first-year or one-off bonus would never be credited
  if ((body.bonus_first_year || body.bonus_percent) && !body.start) return { error: t("contracts.form.error.bonus_needs_start") };
  if (body.bonus_once && !body.bonus_once_date && !body.start) return { error: t("contracts.form.error.bonus_once_needs_date") };
  if (body.waste_water_share < 0 || body.waste_water_share > 1) return { error: t("contracts.form.error.share") };
  if (body.base_price_period_months <= 0) return { error: t("contracts.form.error.base_period") };
  return { body };
}

const LABEL_KEYS: Partial<Record<Key, TKey>> = {
  name: "contracts.field.name",
  number: "contracts.field.number",
  customer_number: "contracts.field.customer_number",
  start: "contracts.field.start",
  end: "contracts.field.end",
  cancellation_weeks: "contracts.field.cancellation_weeks",
  reminder_days: "contracts.field.reminder_days",
  advance_amount: "contracts.field.advance_amount",
  advance_period_months: "contracts.field.advance_period_months",
  advance_day: "contracts.field.advance_day",
  advance_first_due: "contracts.field.advance_first_due",
  waste_water_advance_amount: "contracts.field.waste_water_advance_amount",
  waste_water_advance_period_months: "contracts.field.advance_period_months",
  waste_water_advance_day: "contracts.field.advance_day",
  waste_water_advance_first_due: "contracts.field.advance_first_due",
  base_price: "contracts.field.base_price",
  base_price_period_months: "contracts.field.base_price_period_months",
  meter_costs_yearly: "contracts.field.meter_costs_yearly",
  bonus_first_year: "contracts.field.bonus_first_year",
  bonus_percent: "contracts.field.bonus_percent",
  bonus_once: "contracts.field.bonus_once",
  bonus_once_date: "contracts.field.bonus_once_date",
  unit_price_ct: "contracts.field.unit_price_ct",
  unit_price_nt_ct: "contracts.field.unit_price_nt_ct",
  tax_rate: "contracts.field.tax_rate",
  waste_water_price_ct: "contracts.field.waste_water_price_ct",
  waste_water_tax_rate: "contracts.field.waste_water_tax_rate",
  waste_water_base_price: "contracts.field.waste_water_base_price",
  cap_reduced_price_ct: "contracts.field.cap_reduced_price_ct",
  cap_contingent: "contracts.field.cap_contingent",
  cap_start: "contracts.field.cap_start",
  cap_end: "contracts.field.cap_end",
  power_kw: "contracts.field.power_kw",
  power_price: "contracts.field.power_price",
  credit_yearly: "contracts.field.credit_yearly",
  waste_water_share: "contracts.field.waste_water_share",
};

/** Field label in the active language (the field key if it has none); amounts in `currency`. */
function fieldLabel(k: Key, currency: string): string {
  const key = LABEL_KEYS[k];
  return key ? t(key, currencyParams(currency)) : k;
}

const CHANGE_VALUES = [
  "unit_price_ct",
  "unit_price_nt_ct",
  "base_price",
  "waste_water_price_ct",
  "waste_water_base_price",
  "advance_amount",
  "waste_water_advance_amount",
  "tax_rate",
  "power_price",
  "credit_yearly",
  ...EXTRA_REGISTERS,
] as const;
type ChangeValue = (typeof CHANGE_VALUES)[number];
type ChangeDraft = { valid_from: string } & Record<ChangeValue, string>;

const draftMoney = (v: number | null | undefined) => (v === null || v === undefined ? "" : fmtMoneyInput(v));
/** A stored unit price (hundredths) as entered: in the currency. */
const draftPrice = (v: number | null | undefined) => fmtPriceInput(v);

/** An amount or price as typed, tidied when the field is left: "9,5" -> "9,50"; unreadable input stays. */
const tidyMoney = (v: string): string => {
  const n = parseDecimal(v);
  return n === null ? v : fmtMoneyInput(n, 8);
};

const changeDraft = (c?: PriceChange): ChangeDraft => ({
  valid_from: c?.valid_from ?? "",
  unit_price_ct: draftPrice(c?.unit_price_ct),
  unit_price_nt_ct: draftPrice(c?.unit_price_nt_ct),
  base_price: draftMoney(c?.base_price),
  waste_water_price_ct: draftPrice(c?.waste_water_price_ct),
  waste_water_base_price: draftMoney(c?.waste_water_base_price),
  advance_amount: draftMoney(c?.advance_amount),
  waste_water_advance_amount: draftMoney(c?.waste_water_advance_amount),
  // stored as a fraction, edited in percent like the contract's tax rate
  tax_rate: c?.tax_rate === null || c?.tax_rate === undefined ? "" : num(c.tax_rate * 100),
  power_price: draftMoney(c?.power_price),
  credit_yearly: draftMoney(c?.credit_yearly),
  r3: draftPrice(c?.register_prices?.r3),
  r4: draftPrice(c?.register_prices?.r4),
  r5: draftPrice(c?.register_prices?.r5),
  r6: draftPrice(c?.register_prices?.r6),
});

/** Which price change values the contract offers. */
interface ChangeFields {
  rates: number;
  water: boolean;
  power: boolean;
  credit: boolean;
}

function parseChanges(
  rows: ChangeDraft[],
  start: string | null,
  show: ChangeFields,
  profile: CountryProfile,
): { changes?: PriceChange[]; error?: string } {
  const out: PriceChange[] = [];
  for (const [i, r] of rows.entries()) {
    const n = i + 1;
    const blank = !r.valid_from && CHANGE_VALUES.every((k) => !r[k].trim());
    if (blank) continue;
    if (!r.valid_from) return { error: t("contracts.change.error.date_missing", { n }) };
    if (start && r.valid_from <= start) return { error: t("contracts.change.error.before_start", { n }) };
    const parse = (v: string, name: string): number | null | string => {
      if (!v.trim()) return null;
      const x = parseDecimal(v);
      return x === null ? t("contracts.change.error.invalid_number", { n, field: name }) : x;
    };
    // unit prices are entered in the currency and stored in hundredths
    const parsePrice = (v: string, name: string): number | null | string => {
      const x = parse(v, name);
      return typeof x === "number" ? toCents(x) : x;
    };
    const unit = parsePrice(r.unit_price_ct, t("contracts.change.name.unit_price"));
    const nt = show.rates >= 2 ? parsePrice(r.unit_price_nt_ct, rateName(profile, 2)) : null;
    const base = parse(r.base_price, t("contracts.change.name.base_price"));
    const waste = show.water ? parsePrice(r.waste_water_price_ct, t("contracts.change.name.waste_water_price")) : null;
    const wasteBase = show.water ? parse(r.waste_water_base_price, t("contracts.change.name.waste_water_base_price")) : null;
    const advance = parse(r.advance_amount, t("contracts.change.name.advance"));
    const wasteAdvance = show.water ? parse(r.waste_water_advance_amount, t("contracts.change.name.waste_water_advance")) : null;
    const tax = parse(r.tax_rate, t("contracts.field.tax_rate"));
    const power = show.power ? parse(r.power_price, t("contracts.change.name.power_price")) : null;
    const credit = show.credit ? parse(r.credit_yearly, t("contracts.change.name.credit")) : null;
    const registers: Partial<Record<ExtraRegister, number>> = {};
    for (const reg of EXTRA_REGISTERS) {
      if (rateOfRegister(reg) > show.rates) continue;
      const v = parsePrice(r[reg], rateName(profile, rateOfRegister(reg)));
      if (typeof v === "string") return { error: v };
      if (v !== null) registers[reg] = v;
    }
    const values = [unit, nt, base, waste, wasteBase, advance, tax, wasteAdvance, power, credit];
    for (const v of values) if (typeof v === "string") return { error: v };
    if (values.every((v) => v === null) && Object.keys(registers).length === 0)
      return { error: t("contracts.change.error.no_value", { n }) };
    out.push({
      valid_from: r.valid_from,
      unit_price_ct: unit as number | null,
      unit_price_nt_ct: nt as number | null,
      base_price: base as number | null,
      waste_water_price_ct: waste as number | null,
      waste_water_base_price: wasteBase as number | null,
      advance_amount: advance as number | null,
      waste_water_advance_amount: wasteAdvance as number | null,
      tax_rate: tax === null ? null : (tax as number) / 100,
      power_price: power as number | null,
      credit_yearly: credit as number | null,
      register_prices: Object.keys(registers).length ? registers : null,
    });
  }
  const dates = out.map((c) => c.valid_from);
  if (new Set(dates).size !== dates.length) return { error: t("contracts.change.error.duplicate_date") };
  return { changes: out.sort((a, b) => a.valid_from.localeCompare(b.valid_from)) };
}

interface TierDraft {
  up_to: string;
  price_ct: string;
}

/** Price units offered for a kind ("" = the kind's usual unit); none means the kind's unit is fixed. */
function priceUnitChoices(kind: string): string[] {
  if (kind === "gas") return ["", "meter", "therm", "MJ"];
  if (kind === "heat") return ["", "MWh"];
  if (isWater(kind)) return ["", "kgal", "ccf", "gal"];
  return [];
}

type WasteWaterMode = "volume" | "fixed" | "included";

/** Billing period of the standing charge as one select value: "day" or the number of months. */
const BASE_PERIODS = ["day", "1", "3", "6", "12"];

const BASE_PERIOD_KEYS: Record<string, TKey> = {
  day: "contracts.base_period.day",
  "1": "contracts.base_period.month",
  "3": "contracts.base_period.quarter",
  "6": "contracts.base_period.half_year",
  "12": "contracts.base_period.year",
};

function Section({ title, icon, children }: { title: string; icon: string; children: ReactNode }) {
  return (
    <section className="card pad form-section">
      <SectionHeader icon={icon} title={title} />
      {children}
    </section>
  );
}

function Editor({
  initial,
  contractId,
  propertyId,
  currency,
  profile,
}: {
  initial: ContractIn;
  contractId?: number;
  propertyId: number;
  currency: string;
  profile: CountryProfile;
}) {
  const navigate = useNavigate();
  const { create, update, remove } = useContractMutations(propertyId);
  const [s, setS] = useState<FormState>(() => toForm(initial));
  const [skip, setSkip] = useState<number[]>(() => initial.advance_skip_months ?? []);
  const [changes, setChanges] = useState<ChangeDraft[]>(() => (initial.price_changes ?? []).map(changeDraft));
  const [tiers, setTiers] = useState<TierDraft[]>(() =>
    (initial.price_tiers ?? []).map((tier) => ({ up_to: num(tier.up_to), price_ct: fmtPriceInput(tier.price_ct) })),
  );
  const [registerPrices, setRegisterPrices] = useState<Record<ExtraRegister, string>>(() => ({
    r3: draftPrice(initial.register_prices?.r3),
    r4: draftPrice(initial.register_prices?.r4),
    r5: draftPrice(initial.register_prices?.r5),
    r6: draftPrice(initial.register_prices?.r6),
  }));
  const [ratesChoice, setRatesChoice] = useState(() => ratesOf(initial));
  const [wwOwnDates, setWwOwnDates] = useState(() => initial.waste_water_advance_period_months !== null);
  const [wwMode, setWwMode] = useState<WasteWaterMode>(() => {
    if (initial.waste_water_price_ct > 0) return "volume";
    if (initial.waste_water_base_price > 0) return "fixed";
    return contractId ? "included" : profile.waste_water;
  });
  // without a profile for the country nothing is assumed: every field shows
  const [showAll, setShowAll] = useState(() => !profile.code);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: Key, v: string | boolean) => setS((prev) => ({ ...prev, [k]: v }));
  const { data: meters } = useMeters(propertyId);
  const invalidateMeters = useInvalidateMeterData();
  // per meter of the kind: the reading on the contract start and the supplier's yearly figure
  const [meterInputs, setMeterInputs] = useState<Record<number, { reading: string; annual?: string }>>({});
  const [sideError, setSideError] = useState<unknown>(null);
  // a new contract that was saved, but a reading or yearly figure after it failed: saving again
  // updates that contract instead of creating a second one
  const [createdId, setCreatedId] = useState<number | undefined>(undefined);
  const once = useSubmitOnce();

  const kind = String(s.kind);
  const feedIn = isFeedIn(kind);
  const water = isWater(kind);
  const netMetering = feedIn && s.feed_in_mode === "net_metering";
  // rates billed by this kind's contracts: the registers of its meters (submeters via their parent)
  const billedBy = (m: MeterOut) => (m.tariff === "parent" ? meters?.find((p) => p.id === m.parent_id) : undefined) ?? m;
  const kindMeters = (meters ?? []).filter((m) => !m.retired && billedBy(m).kind === kind);
  const rateMeters = kindMeters.filter((m) => rateOfRegister(m.tariff_register) >= 2);
  const minRates = Math.max(1, ...rateMeters.map((m) => rateOfRegister(m.tariff_register)));
  const rates = feedIn || water ? 1 : Math.max(ratesChoice, minRates);
  const meterUnit = kindMeters.find((m) => m.kind === kind && !m.formula)?.unit;
  const priceUnit = String(s.price_unit || "") || null;
  const unit = priceUnitLabel(kind, priceUnit, meterUnit) || t("common.unit");
  const cp = currencyParams(currency);
  const anchor = Number(String(s.advance_first_due || s.start || "").slice(5, 7)) || 1;
  const periodMonths = parseDecimal(String(s.advance_period_months)) ?? 1;
  const instalments = instalmentsPerYear(periodMonths, anchor, skip);
  const toggleSkip = (m: number) =>
    setSkip((prev) => (prev.includes(m) ? prev.filter((x) => x !== m) : [...prev, m].sort((a, b) => a - b)));
  const setChange = (i: number, k: keyof ChangeDraft, v: string) =>
    setChanges((prev) => prev.map((c, j) => (j === i ? { ...c, [k]: v } : c)));
  const filled = (k: Key) => {
    const v = String(s[k] ?? "").trim();
    return v !== "" && parseDecimal(v) !== 0;
  };
  const changesHave = (k: ChangeValue) => changes.some((c) => c[k].trim() !== "");
  const capSet = ["cap_reduced_price_ct", "cap_contingent", "cap_start", "cap_end"].some((k) => String(s[k] ?? "").trim());
  const share = parseDecimal(String(s.waste_water_share));

  // what is usual in the country, plus everything already filled in; "show all fields" shows the rest
  const show = {
    advances: feedIn || showAll || profile.advances || filled("advance_amount") || changesHave("advance_amount"),
    wwAdvance: showAll || profile.waste_water_advance || filled("waste_water_advance_amount") || changesHave("waste_water_advance_amount"),
    bonus: showAll || (!water && profile.bonuses) || ["bonus_first_year", "bonus_percent", "bonus_once"].some((k) => filled(k as Key)),
    credit: !feedIn && (showAll || profile.credit_yearly || filled("credit_yearly") || changesHave("credit_yearly")),
    // a price cap subsidises consumption: never for feed-in
    cap: !feedIn && (showAll || (!water && profile.price_cap) || capSet),
    power: !feedIn && (showAll || profile.power_price || filled("power_price") || filled("power_kw") || changesHave("power_price")),
    tiers: !feedIn && (showAll || profile.tiers || tiers.length > 0),
    share: showAll || profile.waste_water_share !== 1 || (share !== null && share !== 100),
    cancellation: showAll || profile.cancellation || filled("cancellation_weeks") || filled("reminder_days"),
  };
  const hiddenSomething = Object.values(show).some((v) => !v);
  // the meters this contract bills, for the reading on its start and the supplier's yearly figure
  const ownMeters = feedIn ? [] : kindMeters.filter((m) => m.kind === kind && !m.formula && m.direction === "rising" && m.costs_enabled);
  const startDate = /^\d{4}-\d{2}-\d{2}$/.test(String(s.start ?? "")) ? String(s.start) : null;
  const needsStartReading = (m: MeterOut) => !!startDate && (!m.first_reading_at || m.first_reading_at.slice(0, 10) > startDate);
  const annualOf = (m: MeterOut) => meterInputs[m.id]?.annual ?? fmtInput(m.expected_annual);
  const setMeterInput = (id: number, patch: { reading?: string; annual?: string }) =>
    setMeterInputs((prev) => ({ ...prev, [id]: { reading: prev[id]?.reading ?? "", annual: prev[id]?.annual, ...patch } }));

  const text = (k: Key, opts: { type?: string; wide?: boolean; placeholder?: string; label?: string; hint?: ReactNode } = {}) => {
    const ft = TYPES[k];
    const inputType = opts.type ?? (ft === "date" ? "date" : "text");
    const inputMode = ft === "int" ? "numeric" : ft === "decimal" || ft === "money" || ft === "price" || ft === "percent" ? "decimal" : undefined;
    return (
      <label className={`field ${opts.wide ? "field-wide" : ""}`}>
        <span>{opts.label ?? fieldLabel(k, currency)}</span>
        <input
          type={inputType}
          inputMode={inputMode}
          value={String(s[k] ?? "")}
          placeholder={opts.placeholder}
          onChange={(e) => set(k, e.target.value)}
          onBlur={ft === "money" || ft === "price" ? (e) => set(k, tidyMoney(e.target.value)) : undefined}
        />
        {opts.hint && <small className="hint">{opts.hint}</small>}
      </label>
    );
  };
  const gross = (k: Key) => (
    <label className="field">
      <span>{t("contracts.price_basis")}</span>
      <select value={s[k] ? "gross" : "net"} onChange={(e) => set(k, e.target.value === "gross")}>
        <option value="gross">{t("contracts.gross")}</option>
        <option value="net">{t("contracts.net")}</option>
      </select>
    </label>
  );

  const unitChoices = priceUnitChoices(kind);
  const unitOptions = priceUnit && !unitChoices.includes(priceUnit) ? [...unitChoices, priceUnit] : unitChoices;
  const priceUnitField = unitChoices.length > 0 && (
    <label className="field">
      <span>{t("contracts.field.price_unit")}</span>
      <select value={priceUnit ?? ""} onChange={(e) => set("price_unit", e.target.value)}>
        {unitOptions.map((u) => (
          <option key={u} value={u}>
            {u === "meter" || (u === "" && water)
              ? t("contracts.price_unit.meter", { unit: meterUnit || kindInfo(kind).defaultUnit })
              : priceUnitLabel(kind, u || null, meterUnit)}
          </option>
        ))}
      </select>
      <small className="hint">{t("contracts.price_unit_hint")}</small>
    </label>
  );

  const advanceFields = (
    <>
      <div className="form-grid">
        {text("advance_amount", { label: feedIn ? t("contracts.advance_payout_label", cp) : water ? t("contracts.water_advance_label", cp) : undefined })}
        {text("advance_period_months")}
        {text("advance_day")}
        {text("advance_first_due")}
      </div>
      <fieldset className="month-picker">
        <legend>{t("contracts.skip_months")}</legend>
        <div className="month-grid">
          {MONTHS_SHORT.map((label, i) => (
            <label key={label} className={`month-check ${skip.includes(i + 1) ? "is-on" : ""}`} title={MONTHS_LONG[i]}>
              <input type="checkbox" checked={skip.includes(i + 1)} onChange={() => toggleSkip(i + 1)} />
              <span>{label}</span>
            </label>
          ))}
        </div>
        <small className="hint">
          {rich(
            skip.length > 0
              ? t("contracts.rates_without", { n: instalments, months: skip.map((m) => MONTHS_SHORT[m - 1]).join(", ") })
              : t("contracts.rates", { n: instalments }),
          )}
        </small>
      </fieldset>
    </>
  );
  const wwAdvance = parseDecimal(String(s.waste_water_advance_amount)) ?? 0;
  const toggleWwOwnDates = (on: boolean) => {
    setWwOwnDates(on);
    // municipalities often collect quarterly: a starting point to adjust
    if (on && !String(s.waste_water_advance_period_months ?? "").trim()) set("waste_water_advance_period_months", "3");
  };
  const changeKind = (next: string) => {
    set("kind", next);
    if (contractId) return;
    // a new contract follows the usual tax rates and units of its kind until they are edited
    const pct = (v: number) => num(v * 100);
    if (String(s.tax_rate) === pct(profileTax(profile, kind))) set("tax_rate", pct(profileTax(profile, next)));
    if (String(s.waste_water_tax_rate) === pct(profileTax(profile, kind, true)))
      set("waste_water_tax_rate", pct(profileTax(profile, next, true)));
    if (String(s.price_unit || "") === (defaultPriceUnit(kind, profile) ?? "")) set("price_unit", defaultPriceUnit(next, profile) ?? "");
  };

  const basePrice = parseDecimal(String(s.base_price)) ?? 0;
  const baseMonths = Number(s.base_price_period_months) || 0;
  const perDay = Boolean(s.base_price_per_day);
  const basePeriod = perDay ? "day" : String(baseMonths || 12);
  const setBasePeriod = (v: string) => {
    if (v === "day") set("base_price_per_day", true);
    else {
      set("base_price_per_day", false);
      set("base_price_period_months", v);
    }
  };
  const periodLabel = (p: string) => {
    const key = BASE_PERIOD_KEYS[p];
    return key ? t(key) : t("contracts.base_period.months", { n: Number(p) });
  };
  const monthlyHint =
    !perDay && baseMonths > 1 && basePrice > 0 ? t("contracts.monthly_hint", { amount: fmtMoney(basePrice / baseMonths, currency) }) : undefined;

  const baseFields = (
    <>
      <div className="form-grid">
        {text("base_price", { label: t("contracts.base_price_label", { ...cp, period: periodLabel(basePeriod) }), hint: monthlyHint })}
        <label className="field">
          <span>{t("contracts.base_period")}</span>
          <select value={basePeriod} onChange={(e) => setBasePeriod(e.target.value)}>
            {(BASE_PERIODS.includes(basePeriod) ? BASE_PERIODS : [...BASE_PERIODS, basePeriod]).map((p) => (
              <option key={p} value={p}>
                {periodLabel(p)}
              </option>
            ))}
          </select>
        </label>
        {gross("base_price_gross")}
        {text("meter_costs_yearly")}
      </div>
      {show.power && (
        <div className="form-grid">
          {text("power_kw")}
          {text("power_price", {
            label: t("contracts.power_price_label", { ...cp, period: periodLabel(basePeriod) }),
            hint: t("contracts.power_hint"),
          })}
        </div>
      )}
    </>
  );

  const setTier = (i: number, k: keyof TierDraft, v: string) =>
    setTiers((prev) => prev.map((tier, j) => (j === i ? { ...tier, [k]: v } : tier)));
  const tierFields = show.tiers && (
    <>
      <h3 className="subsection-title">{t("contracts.tiers.title")}</h3>
      <p className="hint">{t("contracts.tiers.hint")}</p>
      {tiers.length > 0 && (
        <>
          <div className="form-grid">
            <label className="field">
              <span>{t("contracts.tiers.period")}</span>
              <select value={String(s.tier_period || "year")} onChange={(e) => set("tier_period", e.target.value)}>
                <option value="year">{t("contracts.tiers.period_year")}</option>
                <option value="month">{t("contracts.tiers.period_month")}</option>
              </select>
            </label>
          </div>
          <ul className="price-changes">
            {tiers.map((tier, i) => (
              <li key={i} className="price-change">
                <label className="field">
                  <span>{t("contracts.tiers.up_to", { unit })}</span>
                  <input inputMode="decimal" value={tier.up_to} onChange={(e) => setTier(i, "up_to", e.target.value)} />
                </label>
                <label className="field">
                  <span>{t("contracts.tiers.price", { ...cp, unit })}</span>
                  <input
                    inputMode="decimal"
                    value={tier.price_ct}
                    onChange={(e) => setTier(i, "price_ct", e.target.value)}
                    onBlur={(e) => setTier(i, "price_ct", tidyMoney(e.target.value))}
                  />
                </label>
                <button
                  type="button"
                  className="btn btn-danger-ghost btn-sm price-change-remove"
                  onClick={() => setTiers((prev) => prev.filter((_, j) => j !== i))}
                  aria-label={t("contracts.tiers.remove", { n: i + 1 })}
                >
                  <Icon name="trash" size={16} />
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      <button type="button" className="btn btn-ghost add-btn" onClick={() => setTiers((prev) => [...prev, { up_to: "", price_ct: "" }])}>
        <Icon name="plus" size={18} /> {t("contracts.tiers.add")}
      </button>
    </>
  );

  const rateFields = !feedIn && !water && (
    <>
      <div className="form-grid">
        <label className="field field-wide">
          <span>{t("contracts.rates_label")}</span>
          <select value={rates} onChange={(e) => setRatesChoice(Number(e.target.value))}>
            {[1, 2, 3, 4, 5, 6]
              .filter((n) => n >= minRates)
              .map((n) => (
                <option key={n} value={n}>
                  {n === 1 ? t("contracts.rates_single") : t("contracts.rates_n", { n })}
                </option>
              ))}
          </select>
          <small className="hint">
            {rateMeters.length
              ? t("contracts.rates_in_use", {
                  names: rateMeters.map((m) => `${m.name} (${rateName(profile, rateOfRegister(m.tariff_register))})`).join(", "),
                })
              : t("contracts.rates_hint")}
          </small>
        </label>
      </div>
      {rates >= 2 && (
        <div className="form-grid">
          {text("unit_price_nt_ct", { label: t("contracts.rate_price_label", { ...cp, unit, name: rateName(profile, 2) }), hint: t("contracts.nt_hint") })}
          {EXTRA_REGISTERS.filter((r) => rateOfRegister(r) <= rates).map((r) => (
            <label key={r} className="field">
              <span>{t("contracts.rate_price_label", { ...cp, unit, name: rateName(profile, rateOfRegister(r)) })}</span>
              <input
                inputMode="decimal"
                value={registerPrices[r]}
                placeholder={t("contracts.rate_price_placeholder")}
                onChange={(e) => setRegisterPrices((prev) => ({ ...prev, [r]: e.target.value }))}
                onBlur={(e) => setRegisterPrices((prev) => ({ ...prev, [r]: tidyMoney(e.target.value) }))}
              />
            </label>
          ))}
        </div>
      )}
    </>
  );

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const { body, error } = fromForm(s, currency);
    if (!body) return setErr(error ?? t("contracts.form.error.invalid_input"));
    const isW = isWater(body.kind);
    if (!isW || wwMode === "included") {
      body.waste_water_price_ct = 0;
      body.waste_water_base_price = 0;
    } else if (wwMode === "fixed") body.waste_water_price_ct = 0;
    if (!isW || wwMode !== "volume") body.waste_water_share = 1;
    if (!isW || wwMode === "included") body.waste_water_advance_amount = 0;
    if (!isW || !wwOwnDates || !body.waste_water_advance_amount) {
      body.waste_water_advance_period_months = null;
      body.waste_water_advance_day = null;
      body.waste_water_advance_first_due = null;
    } else if (!body.waste_water_advance_period_months || body.waste_water_advance_period_months <= 0) {
      return setErr(t("contracts.form.error.waste_water_period"));
    }
    if (!priceUnitChoices(body.kind).includes(body.price_unit ?? "")) body.price_unit = null;
    if (!show.power) {
      body.power_kw = null;
      body.power_price = 0;
    }
    if (!isFeedIn(body.kind)) body.feed_in_mode = "tariff";
    else {
      // feed-in has no price cap (it subsidises consumption)
      body.cap_reduced_price_ct = null;
      body.cap_contingent = null;
      body.cap_start = null;
      body.cap_end = null;
    }
    // rate prices only as far as the contract has rates
    if (rates < 2) body.unit_price_nt_ct = null;
    const registers: Partial<Record<ExtraRegister, number>> = {};
    for (const r of EXTRA_REGISTERS) {
      if (rateOfRegister(r) > rates || !registerPrices[r].trim()) continue;
      const v = parseDecimal(registerPrices[r]);
      if (v === null) return setErr(t("contracts.form.error.invalid_number", { field: rateName(profile, rateOfRegister(r)) }));
      registers[r] = toCents(v);
    }
    body.register_prices = registers;
    const parsedTiers: { up_to: number; price_ct: number }[] = [];
    if (show.tiers) {
      for (const [i, tier] of tiers.entries()) {
        if (!tier.up_to.trim() && !tier.price_ct.trim()) continue;
        const upTo = parseDecimal(tier.up_to);
        const price = parseDecimal(tier.price_ct);
        if (upTo === null || price === null || upTo <= 0) return setErr(t("contracts.form.error.tier", { n: i + 1 }));
        parsedTiers.push({ up_to: upTo, price_ct: toCents(price) });
      }
      if (new Set(parsedTiers.map((x) => x.up_to)).size !== parsedTiers.length) return setErr(t("contracts.form.error.tier_same"));
    }
    body.price_tiers = parsedTiers.sort((a, b) => a.up_to - b.up_to);
    const parsed = parseChanges(changes, body.start, { rates, water: isW, power: show.power, credit: show.credit }, profile);
    if (!parsed.changes) return setErr(parsed.error ?? t("contracts.form.error.invalid_change"));
    if (skip.length >= 12) return setErr(t("contracts.form.error.no_paid_month"));
    body.price_changes = parsed.changes;
    body.advance_skip_months = skip;
    // readings on the contract start and yearly figures of its meters
    const sideJobs: (() => Promise<unknown>)[] = [];
    for (const m of ownMeters) {
      const annual = parseAnnual(annualOf(m), parseDecimal);
      if (annual === undefined) return setErr(t("contracts.meters.err_annual", { meter: m.name }));
      if (annual !== (m.expected_annual ?? null)) sideJobs.push(() => api.updateMeter(m.id, { expected_annual: annual }));
      const raw = meterInputs[m.id]?.reading?.trim() ?? "";
      if (raw && needsStartReading(m) && startDate) {
        const value = parseDecimal(raw);
        if (value === null || value < 0) return setErr(t("contracts.meters.err_reading", { meter: m.name }));
        sideJobs.push(() => api.createReading(m.id, { at: fromLocalInput(`${startDate}T00:00`), value }));
      }
    }
    setErr(null);
    setSideError(null);
    const done = async () => {
      try {
        for (const job of sideJobs) await job();
      } catch (e) {
        setSideError(e);
        return;
      } finally {
        if (sideJobs.length) invalidateMeters();
      }
      navigate("/contracts", { state: LEAVE_WITHOUT_ASKING });
    };
    const savedId = contractId ?? createdId;
    // a fast double click must not save (or create) the contract twice
    void once(async () => {
      try {
        if (savedId) await update.mutateAsync({ id: savedId, body });
        else setCreatedId((await create.mutateAsync(body)).id);
      } catch {
        return; // shown via create.error / update.error
      }
      await done();
    });
  };

  const busy = create.isPending || update.isPending;
  const changeInput = (i: number, c: ChangeDraft, k: ChangeValue, label: string) => (
    <label className="field" key={k}>
      <span>{label}</span>
      <input
        inputMode="decimal"
        value={c[k]}
        placeholder={t("contracts.change.unchanged")}
        onChange={(e) => setChange(i, k, e.target.value)}
        onBlur={k === "tax_rate" ? undefined : (e) => setChange(i, k, tidyMoney(e.target.value))}
      />
    </label>
  );

  return (
    <form className="stack" id="contract-form" onSubmit={submit}>
      {profile.code && (hiddenSomething || showAll) && (
        <label className="check card pad">
          <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
          <span>
            {t("contracts.show_all")}
            <small className="hint block">{t("contracts.show_all_hint", { country: countryName(profile.code) })}</small>
          </span>
        </label>
      )}

      <Section title={t("contracts.section.term")} icon="calendar">
        <div className="form-grid">
          <label className="field">
            <span>{t("contracts.kind")}</span>
            <select value={kind} onChange={(e) => changeKind(e.target.value)}>
              {METER_KINDS.map((k) => (
                <option key={k} value={k}>
                  {kindInfo(k).label}
                </option>
              ))}
            </select>
          </label>
          {text("name", { placeholder: t("contracts.name_placeholder") })}
          {text("number")}
          {text("customer_number")}
          {text("start")}
          {text("end", { hint: t("contracts.end_hint") })}
          {show.cancellation && text("cancellation_weeks")}
          {show.cancellation && text("reminder_days")}
        </div>
      </Section>

      {!water && show.advances && (
        <Section title={feedIn ? t("contracts.section.payout") : t("contracts.section.advance")} icon="wallet">
          {advanceFields}
        </Section>
      )}

      {water ? (
        <>
          <Section title={t("contracts.section.drinking_water")} icon="water_cold">
            <div className="form-grid">
              {priceUnitField}
              {text("unit_price_ct", { label: t("contracts.unit_price_label", { ...cp, unit }) })}
              {gross("unit_price_gross")}
              {text("tax_rate", { hint: t("contracts.water_tax_hint") })}
            </div>
            {tierFields}
            <h3 className="subsection-title">{t("contracts.section.base_price")}</h3>
            {baseFields}
          </Section>

          <Section title={t("contracts.section.waste_water")} icon="drop">
            <div className="form-grid">
              <label className="field field-wide">
                <span>{t("contracts.ww_mode")}</span>
                <select value={wwMode} onChange={(e) => setWwMode(e.target.value as WasteWaterMode)}>
                  <option value="volume">{t("contracts.ww_mode.volume")}</option>
                  <option value="fixed">{t("contracts.ww_mode.fixed")}</option>
                  <option value="included">{t("contracts.ww_mode.included")}</option>
                </select>
              </label>
            </div>
            {wwMode === "volume" && (
              <div className="form-grid">
                {text("waste_water_price_ct", { label: t("contracts.waste_water_price_label", { ...cp, unit }) })}
                {show.share && text("waste_water_share", { hint: t("contracts.share_hint") })}
                {gross("waste_water_gross")}
                {text("waste_water_tax_rate")}
                {text("waste_water_base_price", { hint: t("contracts.waste_water_base_hint") })}
              </div>
            )}
            {wwMode === "fixed" && (
              <div className="form-grid">
                {text("waste_water_base_price", { label: t("contracts.ww_fixed_label", cp), hint: t("contracts.ww_fixed_hint") })}
                {text("waste_water_tax_rate")}
              </div>
            )}
          </Section>

          {(show.advances || (show.wwAdvance && wwMode !== "included")) && (
            <Section title={t("contracts.section.advances")} icon="wallet">
              {show.advances && (
                <>
                  <h3 className="subsection-title">{t("contracts.section.drinking_water")}</h3>
                  {advanceFields}
                </>
              )}
              {show.wwAdvance && wwMode !== "included" && (
                <>
                  <h3 className="subsection-title">{t("contracts.section.waste_water")}</h3>
                  <div className="form-grid">{text("waste_water_advance_amount", { hint: t("contracts.waste_water_advance_hint") })}</div>
                  {wwAdvance > 0 && (
                    <label className="check">
                      <input type="checkbox" checked={wwOwnDates} onChange={(e) => toggleWwOwnDates(e.target.checked)} />
                      <span>
                        {t("contracts.waste_water_own_dates")}
                        <small className="hint block">{t("contracts.waste_water_own_dates_hint")}</small>
                      </span>
                    </label>
                  )}
                  {wwAdvance > 0 && wwOwnDates && (
                    <div className="form-grid">
                      {text("waste_water_advance_period_months")}
                      {text("waste_water_advance_day")}
                      {text("waste_water_advance_first_due", { hint: t("contracts.bonus_once_date_hint") })}
                    </div>
                  )}
                </>
              )}
            </Section>
          )}
        </>
      ) : (
        <>
          <Section title={t("contracts.section.base_price")} icon="home">
            {feedIn && <p className="hint">{t("contracts.feed_in_fees_hint")}</p>}
            {baseFields}
          </Section>

          <Section title={feedIn ? t("contracts.section.feed_in") : t("contracts.section.unit_price")} icon="electricity">
            {feedIn && (
              <div className="form-grid">
                <label className="field field-wide">
                  <span>{t("contracts.feed_in_mode")}</span>
                  <select value={String(s.feed_in_mode || "tariff")} onChange={(e) => set("feed_in_mode", e.target.value)}>
                    <option value="tariff">{t("contracts.feed_in_mode.tariff")}</option>
                    <option value="net_metering">{t("contracts.feed_in_mode.net_metering")}</option>
                  </select>
                  {netMetering && <small className="hint">{t("contracts.net_metering_hint")}</small>}
                </label>
              </div>
            )}
            <div className="form-grid">
              {priceUnitField}
              {!netMetering &&
                text("unit_price_ct", {
                  label: feedIn
                    ? t("contracts.feed_in_label", { ...cp, unit })
                    : rates >= 2
                      ? t("contracts.rate_price_label", { ...cp, unit, name: rateName(profile, 1) })
                      : t("contracts.unit_price_label", { ...cp, unit }),
                })}
              {!netMetering && gross("unit_price_gross")}
              {text("tax_rate")}
            </div>
            {rateFields}
            {tierFields}
          </Section>
        </>
      )}

      {(show.bonus || show.credit) && (
        <Section title={show.bonus ? t("contracts.section.bonus") : t("contracts.section.credit")} icon="gift">
          {show.bonus && feedIn && <p className="hint">{t("contracts.feed_in_bonus_hint")}</p>}
          {show.bonus && (
            <div className="form-grid">
              {text("bonus_first_year", { hint: t("contracts.bonus_first_year_hint") })}
              {text("bonus_percent", { label: t("contracts.bonus_percent_label"), hint: t("contracts.bonus_percent_hint") })}
              {text("bonus_once", { hint: t("contracts.bonus_once_hint") })}
              {text("bonus_once_date", { hint: t("contracts.bonus_once_date_hint") })}
            </div>
          )}
          {show.credit && <div className="form-grid">{text("credit_yearly", { hint: t("contracts.credit_hint") })}</div>}
        </Section>
      )}

      <Section title={t("contracts.section.price_changes")} icon="trendUp">
        <p className="hint">{t("contracts.change.hint")}</p>
        {changes.length > 0 && (
          <ul className="price-changes">
            {changes.map((c, i) => (
              <li key={i} className="price-change">
                <label className="field">
                  <span>{t("contracts.change.valid_from")}</span>
                  <input
                    type="date"
                    value={c.valid_from}
                    min={String(s.start || "") || undefined}
                    onChange={(e) => setChange(i, "valid_from", e.target.value)}
                  />
                </label>
                {!netMetering &&
                  changeInput(
                    i,
                    c,
                    "unit_price_ct",
                    rates >= 2
                      ? t("contracts.change.rate_price", { ...cp, unit, name: rateName(profile, 1) })
                      : t(feedIn ? "contracts.change.feed_in" : "contracts.change.unit_price", { ...cp, unit }),
                  )}
                {rates >= 2 && changeInput(i, c, "unit_price_nt_ct", t("contracts.change.rate_price", { ...cp, unit, name: rateName(profile, 2) }))}
                {EXTRA_REGISTERS.filter((r) => rateOfRegister(r) <= rates).map((r) =>
                  changeInput(i, c, r, t("contracts.change.rate_price", { ...cp, unit, name: rateName(profile, rateOfRegister(r)) })),
                )}
                {changeInput(i, c, "base_price", t("contracts.change.base_price", { ...cp, period: periodLabel(basePeriod) }))}
                {show.power && changeInput(i, c, "power_price", t("contracts.change.power_price", { ...cp, period: periodLabel(basePeriod) }))}
                {changeInput(i, c, "tax_rate", t("contracts.field.tax_rate"))}
                {water && wwMode === "volume" && changeInput(i, c, "waste_water_price_ct", t("contracts.waste_water_price_label", { ...cp, unit }))}
                {water &&
                  wwMode !== "included" &&
                  changeInput(
                    i,
                    c,
                    "waste_water_base_price",
                    wwMode === "fixed" ? t("contracts.ww_fixed_label", cp) : t("contracts.field.waste_water_base_price", cp),
                  )}
                {show.advances &&
                  changeInput(
                    i,
                    c,
                    "advance_amount",
                    t(feedIn ? "contracts.advance_payout_label" : water ? "contracts.water_advance_label" : "contracts.field.advance_amount", cp),
                  )}
                {water && show.wwAdvance && wwMode !== "included" &&
                  changeInput(i, c, "waste_water_advance_amount", t("contracts.field.waste_water_advance_amount", cp))}
                {show.credit && changeInput(i, c, "credit_yearly", t("contracts.change.credit_yearly", cp))}
                <button
                  type="button"
                  className="btn btn-danger-ghost btn-sm price-change-remove"
                  onClick={() => setChanges((prev) => prev.filter((_, j) => j !== i))}
                  aria-label={c.valid_from ? t("contracts.change.remove_from", { date: fmtDate(c.valid_from) }) : t("contracts.change.remove")}
                >
                  <Icon name="trash" size={16} />
                </button>
              </li>
            ))}
          </ul>
        )}
        <button type="button" className="btn btn-ghost add-btn" onClick={() => setChanges((prev) => [...prev, changeDraft()])}>
          <Icon name="plus" size={18} /> {t("contracts.change.add")}
        </button>
      </Section>

      {show.cap && (
        <details className="card pad form-section collapsible" open={capSet}>
          <summary>
            <Icon name="chevron" size={16} className="summary-chevron" />
            <span className="section-title">{t("contracts.section.price_cap")}</span>
            {!capSet && <span className="muted small">{t("contracts.cap_not_set")}</span>}
          </summary>
          <div className="form-grid">
            {text("cap_reduced_price_ct", { label: t("contracts.cap_price_label", { ...cp, unit }) })}
            {text("cap_contingent", { label: t("contracts.cap_contingent_label", { unit }) })}
            {text("cap_start")}
            {text("cap_end")}
          </div>
        </details>
      )}

      {ownMeters.length > 0 && (
        <Section title={t("contracts.meters.title")} icon="gauge">
          <p className="hint">{t("contracts.meters.lead")}</p>
          {ownMeters.map((m) => (
            <div key={m.id} className="form-grid">
              {ownMeters.length > 1 && <h3 className="subsection-title field-wide">{m.name}</h3>}
              {needsStartReading(m) && startDate && (
                <label className="field">
                  <span>{t("contracts.meters.start_reading", { date: fmtDate(startDate) })}</span>
                  <div className="input-unit">
                    <input inputMode="decimal" value={meterInputs[m.id]?.reading ?? ""} onChange={(e) => setMeterInput(m.id, { reading: e.target.value })} />
                    {m.unit && <span className="unit" aria-hidden="true">{m.unit}</span>}
                  </div>
                  <small className="hint">
                    {m.first_reading_at
                      ? t("contracts.meters.start_reading_hint", { date: fmtDate(m.first_reading_at.slice(0, 10)) })
                      : t("contracts.meters.start_reading_hint_none")}
                  </small>
                </label>
              )}
              <ExpectedAnnualField kind={m.kind} unit={m.unit} value={annualOf(m)} onChange={(v) => setMeterInput(m.id, { annual: v })} />
            </div>
          ))}
        </Section>
      )}

      <Section title={t("common.notes")} icon="file">
        <label className="field">
          <span className="sr-only">{t("common.notes")}</span>
          <textarea rows={3} value={String(s.notes ?? "")} onChange={(e) => set("notes", e.target.value)} />
        </label>
      </Section>

      {err && <p className="field-error">{err}</p>}
      <ErrorBox error={create.error ?? update.error ?? remove.error ?? sideError} />
      <div className={`form-actions sticky-actions ${contractId ? "" : "hide-sm"}`}>
        {contractId && (
          <ConfirmButton title={t("contracts.form.delete_title")} onConfirm={() => remove.mutate(contractId, { onSuccess: () => navigate("/contracts", { state: LEAVE_WITHOUT_ASKING }) })}>
            <Icon name="trash" size={16} /> <span className="hide-sm">{t("common.delete")}</span>
          </ConfirmButton>
        )}
        <span className="spacer" />
        {contractId && (
          <Link to={`/contracts/new?copy=${contractId}`} className="btn btn-ghost" aria-label={t("contracts.form.copy")}>
            <Icon name="copy" size={16} /> <span className="hide-sm">{t("contracts.form.copy")}</span>
          </Link>
        )}
        <button type="submit" className="btn btn-primary hide-sm" disabled={busy}>
          {contractId ? t("common.save") : t("contracts.form.create")}
        </button>
      </div>
    </form>
  );
}

export function ContractForm() {
  const params = useParams();
  const [search] = useSearchParams();
  const editId = params.id ? Number(params.id) : undefined;
  const copyId = search.get("copy") ? Number(search.get("copy")) : undefined;
  const { current } = useCurrentProperty();
  const source = useContract(editId ?? copyId);
  const { profile, ready } = useCountryProfile(current?.country);

  const initial = useMemo<ContractIn | undefined>(() => {
    if (editId) return source.data;
    if (copyId) return source.data ? copyContract(source.data) : undefined;
    if (!ready) return undefined;
    return emptyContract(search.get("kind") ?? "electricity", profile);
  }, [editId, copyId, source.data, search, profile, ready]);

  const navigate = useNavigate();
  // Once something was entered, closing the form (close button, Esc, nav bar, back button, closing
  // the tab) asks first: after a click on a toggle the focus is on a button, and Esc would otherwise
  // throw away everything typed so far
  const touched = useRef(false);
  const guard = useUnsavedChangesGuard(() => touched.current);
  useEffect(() => {
    document.documentElement.classList.add("has-modal");
    const onKey = (e: KeyboardEvent) => {
      if (document.querySelector("dialog[open]")) return; // Esc belongs to the open dialog (e.g. that question)
      if (e.key === "Escape" && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement)) navigate("/contracts");
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.documentElement.classList.remove("has-modal");
      document.removeEventListener("keydown", onKey);
    };
  }, [navigate]);

  const title = editId ? t("contracts.form.title_edit") : copyId ? t("contracts.form.title_copy") : t("contracts.form.title_new");
  const propertyId = source.data?.property_id ?? current?.id;

  return (
    <div className="fullsheet">
      <header className="fullsheet-head">
        <Link to="/contracts" className="icon-btn" aria-label={t("contracts.form.close_aria")}>
          <Icon name="close" size={22} />
        </Link>
        <h1>{title}</h1>
        {initial && propertyId && (
          <button type="submit" form="contract-form" className="btn btn-primary btn-sm">
            {t("common.save")}
          </button>
        )}
      </header>
      <div
        className="fullsheet-body"
        onInput={() => (touched.current = true)}
        onClickCapture={(e) => {
          if ((e.target as HTMLElement).closest("button, input, select, label")) touched.current = true;
        }}
      >
        {copyId && source.data && (
          <p className="muted small">{t("contracts.form.copy_source", { name: source.data.name })}</p>
        )}
        {(source.isLoading || (!editId && !copyId && !ready)) && <Loading />}
        {isNotFound(source.error) ? (
          <NotFound error={source.error} to="/contracts" linkLabel={t("common.not_found.to_contracts")} />
        ) : (
          <ErrorBox error={source.error} />
        )}
        {!propertyId && !source.isLoading && <p className="muted">{t("contracts.form.no_property")}</p>}
        {initial && propertyId && (
          <Editor
            key={`${editId ?? ""}-${copyId ?? ""}`}
            initial={initial}
            contractId={editId}
            propertyId={propertyId}
            currency={current?.currency ?? "EUR"}
            profile={profile}
          />
        )}
      </div>
      {guard}
    </div>
  );
}
