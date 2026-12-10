import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useContract, useContractMutations, useMeters } from "../api/hooks";
import { METER_KINDS, type ContractIn, type PriceChange } from "../api/types";
import { Icon } from "../components/Icon";
import { ConfirmButton, ErrorBox, isNotFound, Loading, NotFound, SectionHeader } from "../components/ui";
import { copyContract, emptyContract, instalmentsPerYear } from "../lib/contracts";
import { currencyParams, fmtDate, fmtInput, fmtMoney, parseDecimal } from "../lib/format";
import { isFeedIn, isWater, kindInfo, MONTHS_LONG, MONTHS_SHORT } from "../lib/kinds";
import { useCurrentProperty } from "../lib/property";
import { t, type TKey } from "../i18n";
import { rich } from "./meter/rich";

type FieldType = "text" | "date" | "int" | "decimal" | "percent" | "bool";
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
  unit_price_ct: "decimal",
  unit_price_nt_ct: "decimal",
  unit_price_gross: "bool",
  base_price: "decimal",
  base_price_gross: "bool",
  base_price_period_months: "int",
  meter_costs_yearly: "decimal",
  bonus_first_year: "decimal",
  bonus_percent: "decimal",
  bonus_once: "decimal",
  bonus_once_date: "date",
  tax_rate: "percent",
  waste_water_price_ct: "decimal",
  waste_water_gross: "bool",
  waste_water_tax_rate: "percent",
  waste_water_base_price: "decimal",
  advance_amount: "decimal",
  advance_period_months: "decimal",
  advance_day: "int",
  advance_first_due: "date",
  waste_water_advance_amount: "decimal",
  waste_water_advance_period_months: "decimal",
  waste_water_advance_day: "int",
  waste_water_advance_first_due: "date",
  cap_reduced_price_ct: "decimal",
  cap_contingent: "decimal",
  cap_start: "date",
  cap_end: "date",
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
};

const num = (n: number) => fmtInput(n, 6);

function toForm(c: ContractIn): FormState {
  const s: FormState = {};
  for (const [key, type] of Object.entries(TYPES) as [Key, FieldType][]) {
    const v = c[key];
    if (type === "bool") s[key] = Boolean(v);
    else if (v === null || v === undefined) s[key] = "";
    else if (type === "percent") s[key] = num((v as number) * 100);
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
    out[key] = type === "percent" ? n / 100 : n;
  }
  const body = out as unknown as ContractIn;
  if (!body.name) return { error: t("contracts.form.error.name_missing") };
  if (body.start && body.end && body.end < body.start) return { error: t("contracts.form.error.end_before_start") };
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
] as const;
type ChangeValue = (typeof CHANGE_VALUES)[number];
type ChangeDraft = { valid_from: string } & Record<ChangeValue, string>;

const draftValue = (v: number | null | undefined) => (v === null || v === undefined ? "" : num(v));

const changeDraft = (c?: PriceChange): ChangeDraft => ({
  valid_from: c?.valid_from ?? "",
  unit_price_ct: draftValue(c?.unit_price_ct),
  unit_price_nt_ct: draftValue(c?.unit_price_nt_ct),
  base_price: draftValue(c?.base_price),
  waste_water_price_ct: draftValue(c?.waste_water_price_ct),
  waste_water_base_price: draftValue(c?.waste_water_base_price),
  advance_amount: draftValue(c?.advance_amount),
  waste_water_advance_amount: draftValue(c?.waste_water_advance_amount),
  // stored as a fraction, edited in percent like the contract's tax rate
  tax_rate: c?.tax_rate === null || c?.tax_rate === undefined ? "" : num(c.tax_rate * 100),
});

function parseChanges(
  rows: ChangeDraft[],
  start: string | null,
  withNt: boolean,
  withWater: boolean,
): { changes?: PriceChange[]; error?: string } {
  const out: PriceChange[] = [];
  for (const [i, r] of rows.entries()) {
    const n = i + 1;
    const blank = !r.valid_from && CHANGE_VALUES.every((k) => !r[k].trim());
    if (blank) continue;
    if (!r.valid_from) return { error: t("contracts.change.error.date_missing", { n }) };
    if (start && r.valid_from <= start) return { error: t("contracts.change.error.before_start", { n }) };
    const parse = (v: string, name: TKey): number | null | string => {
      if (!v.trim()) return null;
      const x = parseDecimal(v);
      return x === null ? t("contracts.change.error.invalid_number", { n, field: t(name) }) : x;
    };
    const unit = parse(r.unit_price_ct, "contracts.change.name.unit_price");
    const nt = withNt ? parse(r.unit_price_nt_ct, "contracts.change.name.nt_price") : null;
    const base = parse(r.base_price, "contracts.change.name.base_price");
    const waste = withWater ? parse(r.waste_water_price_ct, "contracts.change.name.waste_water_price") : null;
    const wasteBase = withWater ? parse(r.waste_water_base_price, "contracts.change.name.waste_water_base_price") : null;
    const advance = parse(r.advance_amount, "contracts.change.name.advance");
    const wasteAdvance = withWater ? parse(r.waste_water_advance_amount, "contracts.change.name.waste_water_advance") : null;
    const tax = parse(r.tax_rate, "contracts.field.tax_rate");
    const values = [unit, nt, base, waste, wasteBase, advance, tax, wasteAdvance];
    for (const v of values) if (typeof v === "string") return { error: v };
    if (values.every((v) => v === null))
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
    });
  }
  const dates = out.map((c) => c.valid_from);
  if (new Set(dates).size !== dates.length) return { error: t("contracts.change.error.duplicate_date") };
  return { changes: out.sort((a, b) => a.valid_from.localeCompare(b.valid_from)) };
}

function Section({ title, icon, children }: { title: string; icon: string; children: ReactNode }) {
  return (
    <section className="card pad form-section">
      <SectionHeader icon={icon} title={title} />
      {children}
    </section>
  );
}

function Editor({ initial, contractId, propertyId, currency }: { initial: ContractIn; contractId?: number; propertyId: number; currency: string }) {
  const navigate = useNavigate();
  const { create, update, remove } = useContractMutations(propertyId);
  const [s, setS] = useState<FormState>(() => toForm(initial));
  const [skip, setSkip] = useState<number[]>(() => initial.advance_skip_months ?? []);
  const [changes, setChanges] = useState<ChangeDraft[]>(() => (initial.price_changes ?? []).map(changeDraft));
  const [ntToggle, setNtToggle] = useState(
    () => initial.unit_price_nt_ct !== null || (initial.price_changes ?? []).some((c) => c.unit_price_nt_ct !== null),
  );
  const [wwOwnDates, setWwOwnDates] = useState(() => initial.waste_water_advance_period_months !== null);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: Key, v: string | boolean) => setS((prev) => ({ ...prev, [k]: v }));
  const { data: meters } = useMeters(propertyId);

  const kind = String(s.kind);
  // an NT price matters when an NT register is billed by this kind's contracts
  const ntMeters = (meters ?? []).filter((m) => {
    if (m.tariff_register !== "nt" || m.retired) return false;
    const parent = m.tariff === "parent" ? meters?.find((p) => p.id === m.parent_id) : undefined;
    return (parent ?? m).kind === kind;
  });
  const showNt = ntMeters.length > 0 || ntToggle;
  const anchor = Number(String(s.advance_first_due || s.start || "").slice(5, 7)) || 1;
  const periodMonths = parseDecimal(String(s.advance_period_months)) ?? 1;
  const rates = instalmentsPerYear(periodMonths, anchor, skip);
  const toggleSkip = (m: number) =>
    setSkip((prev) => (prev.includes(m) ? prev.filter((x) => x !== m) : [...prev, m].sort((a, b) => a - b)));
  const setChange = (i: number, k: keyof ChangeDraft, v: string) =>
    setChanges((prev) => prev.map((c, j) => (j === i ? { ...c, [k]: v } : c)));
  const feedIn = isFeedIn(kind);
  const water = isWater(kind);
  const unit = kindInfo(kind).priceUnit || t("common.unit");
  const cp = currencyParams(currency);
  const capSet = ["cap_reduced_price_ct", "cap_contingent", "cap_start", "cap_end"].some((k) => String(s[k] ?? "").trim());
  const filled = (k: Key) => {
    const v = String(s[k] ?? "").trim();
    return v !== "" && parseDecimal(v) !== 0;
  };
  // bonuses and price caps hardly exist for water: their sections stay hidden unless already filled in
  const showBonus = !water || ["bonus_first_year", "bonus_percent", "bonus_once"].some((k) => filled(k as Key));
  const showCap = !water || capSet;

  const text = (k: Key, opts: { type?: string; wide?: boolean; placeholder?: string; label?: string; hint?: ReactNode } = {}) => {
    const ft = TYPES[k];
    const inputType = opts.type ?? (ft === "date" ? "date" : "text");
    const inputMode = ft === "int" ? "numeric" : ft === "decimal" || ft === "percent" ? "decimal" : undefined;
    return (
      <label className={`field ${opts.wide ? "field-wide" : ""}`}>
        <span>{opts.label ?? fieldLabel(k, currency)}</span>
        <input type={inputType} inputMode={inputMode} value={String(s[k] ?? "")} placeholder={opts.placeholder} onChange={(e) => set(k, e.target.value)} />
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
              ? t("contracts.rates_without", { n: rates, months: skip.map((m) => MONTHS_SHORT[m - 1]).join(", ") })
              : t("contracts.rates", { n: rates }),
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
    // a new contract follows the usual VAT rate of its kind (drinking water 7 %) until the rate is edited
    if (!contractId && (String(s.tax_rate) === "19" || String(s.tax_rate) === "7")) set("tax_rate", isWater(next) ? "7" : "19");
  };

  const basePrice = parseDecimal(String(s.base_price)) ?? 0;
  const baseMonths = Number(s.base_price_period_months) || 0;
  const monthlyHint = baseMonths > 0 && basePrice > 0 ? t("contracts.monthly_hint", { amount: fmtMoney(basePrice / baseMonths, currency) }) : undefined;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const { body, error } = fromForm(s, currency);
    if (!body) return setErr(error ?? t("contracts.form.error.invalid_input"));
    if (!isWater(body.kind)) {
      body.waste_water_price_ct = 0;
      body.waste_water_base_price = 0;
      body.waste_water_advance_amount = 0;
    }
    if (!isWater(body.kind) || !wwOwnDates || !body.waste_water_advance_amount) {
      body.waste_water_advance_period_months = null;
      body.waste_water_advance_day = null;
      body.waste_water_advance_first_due = null;
    } else if (!body.waste_water_advance_period_months || body.waste_water_advance_period_months <= 0) {
      return setErr(t("contracts.form.error.waste_water_period"));
    }
    if (!showNt) body.unit_price_nt_ct = null;
    const parsed = parseChanges(changes, body.start, showNt, isWater(body.kind));
    if (!parsed.changes) return setErr(parsed.error ?? t("contracts.form.error.invalid_change"));
    if (skip.length >= 12) return setErr(t("contracts.form.error.no_paid_month"));
    body.price_changes = parsed.changes;
    body.advance_skip_months = skip;
    setErr(null);
    const done = () => navigate("/contracts");
    if (contractId) update.mutate({ id: contractId, body }, { onSuccess: done });
    else create.mutate(body, { onSuccess: done });
  };

  const busy = create.isPending || update.isPending;

  return (
    <form className="stack" id="contract-form" onSubmit={submit}>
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
          {text("cancellation_weeks")}
          {text("reminder_days")}
        </div>
      </Section>

      {!water && (
        <Section title={feedIn ? t("contracts.section.payout") : t("contracts.section.advance")} icon="wallet">
          {advanceFields}
        </Section>
      )}

      {water ? (
        <>
          <Section title={t("contracts.section.drinking_water")} icon="water_cold">
            <div className="form-grid">
              {text("unit_price_ct", { label: t("contracts.unit_price_label", { ...cp, unit }) })}
              {gross("unit_price_gross")}
              {text("tax_rate", { hint: t("contracts.water_tax_hint") })}
            </div>
            <h3 className="subsection-title">{t("contracts.section.base_price")}</h3>
            <div className="form-grid">
              {text("base_price", { hint: monthlyHint })}
              {text("base_price_period_months", { hint: t("contracts.base_period_hint") })}
              {gross("base_price_gross")}
              {text("meter_costs_yearly")}
            </div>
          </Section>

          <Section title={t("contracts.section.waste_water")} icon="drop">
            <p className="hint">{t("contracts.waste_water_intro")}</p>
            <div className="form-grid">
              {text("waste_water_price_ct")}
              {gross("waste_water_gross")}
              {text("waste_water_tax_rate")}
              {text("waste_water_base_price", { hint: t("contracts.waste_water_base_hint") })}
            </div>
          </Section>

          <Section title={t("contracts.section.advances")} icon="wallet">
            <h3 className="subsection-title">{t("contracts.section.drinking_water")}</h3>
            {advanceFields}
            <h3 className="subsection-title">{t("contracts.section.waste_water")}</h3>
            <div className="form-grid">
              {text("waste_water_advance_amount", { hint: t("contracts.waste_water_advance_hint") })}
            </div>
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
          </Section>
        </>
      ) : (
        <>
          <Section title={t("contracts.section.base_price")} icon="home">
            <div className="form-grid">
              {text("base_price", { hint: monthlyHint })}
              {text("base_price_period_months", { hint: t("contracts.base_period_hint") })}
              {gross("base_price_gross")}
              {text("meter_costs_yearly")}
            </div>
          </Section>

          <Section title={feedIn ? t("contracts.section.feed_in") : t("contracts.section.unit_price")} icon="electricity">
            <div className="form-grid">
              {text("unit_price_ct", {
                label: t(feedIn ? "contracts.feed_in_label" : showNt ? "contracts.ht_unit_price_label" : "contracts.unit_price_label", { ...cp, unit }),
              })}
              {showNt && text("unit_price_nt_ct", { label: t("contracts.nt_unit_price_label", { ...cp, unit }), hint: t("contracts.nt_hint") })}
              {gross("unit_price_gross")}
              {text("tax_rate")}
            </div>
            {!feedIn && (
              <label className={`check ${ntMeters.length ? "is-readonly" : ""}`}>
                <input type="checkbox" checked={showNt} disabled={ntMeters.length > 0} onChange={(e) => setNtToggle(e.target.checked)} />
                <span>
                  {t("contracts.two_rate")}
                  <small className="hint block">
                    {ntMeters.length
                      ? t("contracts.nt_registers", { names: ntMeters.map((m) => m.name).join(", ") })
                      : t("contracts.two_rate_hint")}
                  </small>
                </span>
              </label>
            )}
          </Section>
        </>
      )}

      {showBonus && (
        <Section title={t("contracts.section.bonus")} icon="gift">
          <div className="form-grid">
            {text("bonus_first_year", { hint: t("contracts.bonus_first_year_hint") })}
            {text("bonus_percent", { label: t("contracts.bonus_percent_label"), hint: t("contracts.bonus_percent_hint") })}
            {text("bonus_once", { hint: t("contracts.bonus_once_hint") })}
            {text("bonus_once_date", { hint: t("contracts.bonus_once_date_hint") })}
          </div>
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
                <label className="field">
                  <span>{t(showNt ? "contracts.change.ht_price" : feedIn ? "contracts.change.feed_in" : "contracts.change.unit_price", cp)}</span>
                  <input
                    inputMode="decimal"
                    value={c.unit_price_ct}
                    placeholder={t("contracts.change.unchanged")}
                    onChange={(e) => setChange(i, "unit_price_ct", e.target.value)}
                  />
                </label>
                {showNt && (
                  <label className="field">
                    <span>{t("contracts.change.nt_price", cp)}</span>
                    <input
                      inputMode="decimal"
                      value={c.unit_price_nt_ct}
                      placeholder={t("contracts.change.unchanged")}
                      onChange={(e) => setChange(i, "unit_price_nt_ct", e.target.value)}
                    />
                  </label>
                )}
                <label className="field">
                  <span>
                    {baseMonths === 1
                      ? t("contracts.change.base_price_month", cp)
                      : baseMonths === 12 || !baseMonths
                        ? t("contracts.change.base_price_year", cp)
                        : t("contracts.change.base_price_months", { ...cp, n: baseMonths })}
                  </span>
                  <input
                    inputMode="decimal"
                    value={c.base_price}
                    placeholder={t("contracts.change.unchanged")}
                    onChange={(e) => setChange(i, "base_price", e.target.value)}
                  />
                </label>
                <label className="field">
                  <span>{t("contracts.field.tax_rate")}</span>
                  <input
                    inputMode="decimal"
                    value={c.tax_rate}
                    placeholder={t("contracts.change.unchanged")}
                    onChange={(e) => setChange(i, "tax_rate", e.target.value)}
                  />
                </label>
                {water && (
                  <>
                    <label className="field">
                      <span>{t("contracts.field.waste_water_price_ct", cp)}</span>
                      <input
                        inputMode="decimal"
                        value={c.waste_water_price_ct}
                        placeholder={t("contracts.change.unchanged")}
                        onChange={(e) => setChange(i, "waste_water_price_ct", e.target.value)}
                      />
                    </label>
                    <label className="field">
                      <span>{t("contracts.field.waste_water_base_price", cp)}</span>
                      <input
                        inputMode="decimal"
                        value={c.waste_water_base_price}
                        placeholder={t("contracts.change.unchanged")}
                        onChange={(e) => setChange(i, "waste_water_base_price", e.target.value)}
                      />
                    </label>
                  </>
                )}
                {!feedIn && (
                  <label className="field">
                    <span>{t(water ? "contracts.water_advance_label" : "contracts.field.advance_amount", cp)}</span>
                    <input
                      inputMode="decimal"
                      value={c.advance_amount}
                      placeholder={t("contracts.change.unchanged")}
                      onChange={(e) => setChange(i, "advance_amount", e.target.value)}
                    />
                  </label>
                )}
                {water && (
                  <label className="field">
                    <span>{t("contracts.field.waste_water_advance_amount", cp)}</span>
                    <input
                      inputMode="decimal"
                      value={c.waste_water_advance_amount}
                      placeholder={t("contracts.change.unchanged")}
                      onChange={(e) => setChange(i, "waste_water_advance_amount", e.target.value)}
                    />
                  </label>
                )}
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

      {showCap && (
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

      <Section title={t("common.notes")} icon="file">
        <label className="field">
          <span className="sr-only">{t("common.notes")}</span>
          <textarea rows={3} value={String(s.notes ?? "")} onChange={(e) => set("notes", e.target.value)} />
        </label>
      </Section>

      {err && <p className="field-error">{err}</p>}
      <ErrorBox error={create.error ?? update.error ?? remove.error} />
      <div className={`form-actions sticky-actions ${contractId ? "" : "hide-sm"}`}>
        {contractId && (
          <ConfirmButton title={t("contracts.form.delete_title")} onConfirm={() => remove.mutate(contractId, { onSuccess: () => navigate("/contracts") })}>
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

  const initial = useMemo<ContractIn | undefined>(() => {
    if (editId) return source.data;
    if (copyId) return source.data ? copyContract(source.data) : undefined;
    return emptyContract(search.get("kind") ?? "electricity");
  }, [editId, copyId, source.data, search]);

  const navigate = useNavigate();
  useEffect(() => {
    document.documentElement.classList.add("has-modal");
    const onKey = (e: KeyboardEvent) => {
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
      <div className="fullsheet-body">
        {copyId && source.data && (
          <p className="muted small">{t("contracts.form.copy_source", { name: source.data.name })}</p>
        )}
        {source.isLoading && <Loading />}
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
          />
        )}
      </div>
    </div>
  );
}
