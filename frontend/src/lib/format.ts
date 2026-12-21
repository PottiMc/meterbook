// Locale-aware formatting helpers (locale of the active UI language, see i18n/state.ts).
// Backend dates are naive ISO strings; dates are formatted as UTC calendar dates, so no
// timezone shifts can sneak in. The currency is the property's (PropertyOut.currency), independent
// of the UI language.

import { currentLocale } from "../i18n/state";

const nfCache = new Map<string, Intl.NumberFormat>();

function nf(min: number, max: number, grouping = true): Intl.NumberFormat {
  const loc = currentLocale();
  const key = `${loc}-${min}-${max}-${grouping}`;
  let f = nfCache.get(key);
  if (!f) {
    f = new Intl.NumberFormat(loc, { minimumFractionDigits: min, maximumFractionDigits: max, useGrouping: grouping });
    nfCache.set(key, f);
  }
  return f;
}

export function fmtNumber(value: number | null | undefined, maxDigits = 2, minDigits = 0): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "–";
  return nf(Math.min(minDigits, maxDigits), maxDigits).format(value);
}

/** Number for an input field: locale decimal mark, no digit grouping ("1234,5" / "1234.5"). */
export function fmtInput(value: number | null | undefined, maxDigits = 6): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "";
  return nf(0, maxDigits, false).format(value);
}

/** The locale's decimal mark ("," or "."). */
export function decimalSeparator(): string {
  return nf(1, 1, false).format(1.5).replace(/[0-9]/g, "") || ",";
}

/** Consumption values: fewer decimals the bigger the number. */
export function fmtAmount(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "–";
  const abs = Math.abs(value);
  const digits = abs >= 1000 ? 0 : abs >= 100 ? 1 : abs >= 1 ? 2 : 3;
  return fmtNumber(value, digits);
}

/** Meter readings: honour the meter's configured decimals, else up to 3. */
export function fmtReading(value: number | null | undefined, decimals: number | null | undefined): string {
  if (decimals === null || decimals === undefined) return fmtNumber(value, 3);
  return fmtNumber(value, decimals, decimals);
}

const moneyCache = new Map<string, Intl.NumberFormat>();

function moneyFormat(currency: string, whole: boolean): Intl.NumberFormat {
  const loc = currentLocale();
  const key = `${loc}-${currency}-${whole}`;
  let f = moneyCache.get(key);
  if (!f) {
    const digits = whole ? { maximumFractionDigits: 0, minimumFractionDigits: 0 } : {};
    try {
      f = new Intl.NumberFormat(loc, { style: "currency", currency, ...digits });
    } catch {
      f = new Intl.NumberFormat(loc, { style: "currency", currency: "EUR", ...digits });
    }
    moneyCache.set(key, f);
  }
  return f;
}

export function fmtMoney(value: number | null | undefined, currency = "EUR"): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  return moneyFormat(currency, false).format(value);
}

/** Whole currency units for headline figures: "1.257 €". */
export function fmtMoney0(value: number | null | undefined, currency = "EUR"): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  return moneyFormat(currency, true).format(value);
}

const symbolCache = new Map<string, string>();

/** Short symbol of a currency in the active locale: "€", "£", "$", "CHF", "kr." … */
export function currencySymbol(currency = "EUR"): string {
  const loc = currentLocale();
  const key = `${loc}-${currency}`;
  let s = symbolCache.get(key);
  if (s === undefined) {
    try {
      const parts = new Intl.NumberFormat(loc, { style: "currency", currency, currencyDisplay: "narrowSymbol" }).formatToParts(0);
      s = parts.find((p) => p.type === "currency")?.value ?? currency;
    } catch {
      s = currency;
    }
    symbolCache.set(key, s);
  }
  return s;
}

/** Params `{cur}` for texts with currency units ("Standing charge ({cur})", "{cur}/{unit}"). */
export function currencyParams(currency = "EUR"): { cur: string; currency: string } {
  return { cur: currencySymbol(currency), currency };
}

/*
 * Prices and amounts are shown and entered in whole currency units with at least two decimals
 * ("9,50 €", "0,3215 €/kWh"). Unit prices are stored in hundredths ("unit_price_ct", "price_ct")
 * as before: the form converts at the field, so prices saved earlier show unchanged in €.
 */

/** Stored hundredths ("32,15 ct") -> whole currency units (0.3215). */
export const fromCents = (ct: number): number => ct / 100;

/** Whole currency units -> stored hundredths, without float noise (0.3215 -> 32.15). */
export const toCents = (major: number): number => Math.round(major * 100 * 1e6) / 1e6;

/** An amount for an input field: at least two decimals ("9,50"); more only where the value has them. */
export function fmtMoneyInput(value: number | null | undefined, maxDigits = 6): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "";
  return nf(Math.min(2, maxDigits), maxDigits, false).format(value);
}

/** A unit price for an input field, from stored hundredths: 32.15 -> "0,3215", 30 -> "0,30". */
export const fmtPriceInput = (ct: number | null | undefined): string =>
  ct === null || ct === undefined || Number.isNaN(ct) ? "" : fmtMoneyInput(fromCents(ct), 8);

/** A unit price for display, from stored hundredths: 32.15 -> "0,3215", 30 -> "0,30". */
export function fmtUnitPrice(ct: number | null | undefined): string {
  if (ct === null || ct === undefined || Number.isNaN(ct)) return "–";
  return fmtNumber(fromCents(ct), 4, 2);
}

/** Icon for amounts: the euro sign only where the currency is the euro. */
export const moneyIcon = (currency = "EUR"): string => (currency === "EUR" ? "euro" : "coins");

const pctCache = new Map<string, Intl.NumberFormat>();

/** 12.5 -> "12,5 %" (de) / "12.5%" (en). */
export function fmtPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "–";
  const loc = currentLocale();
  const key = `${loc}-${digits}`;
  let f = pctCache.get(key);
  if (!f) {
    f = new Intl.NumberFormat(loc, { style: "percent", minimumFractionDigits: digits, maximumFractionDigits: digits });
    pctCache.set(key, f);
  }
  return f.format(value / 100);
}

const dfCache = new Map<string, Intl.DateTimeFormat>();

function df(kind: string, opts: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  const loc = currentLocale();
  const key = `${loc}-${kind}`;
  let f = dfCache.get(key);
  if (!f) {
    f = new Intl.DateTimeFormat(loc, { timeZone: "UTC", ...opts });
    dfCache.set(key, f);
  }
  return f;
}

/** "2026-03-04" -> Date of that calendar day at 00:00 UTC (null if malformed). */
function utcDate(iso: string): Date | null {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return null;
  return new Date(Date.UTC(y, m - 1, d));
}

/** "2026-03-04" or "2026-03-04T10:15:00" -> "04.03.2026" (de) / "04/03/2026" (en) */
export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const date = utcDate(iso);
  return date ? df("date", { day: "2-digit", month: "2-digit", year: "numeric" }).format(date) : iso;
}

/** "2026-03-04T10:15:00" -> "04.03.2026, 10:15" */
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "–";
  const time = iso.length > 10 ? iso.slice(11, 16) : "";
  return time ? `${fmtDate(iso)}, ${time}` : fmtDate(iso);
}

/** Clock time "HH:MM"; an ISO datetime with an offset ("…Z", "+01:00") is shown in local time. */
export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "–";
  if (/(Z|[+-]\d{2}:?\d{2})$/.test(iso)) {
    const d = new Date(iso);
    if (!Number.isNaN(d.getTime())) return d.toLocaleTimeString(currentLocale(), { hour: "2-digit", minute: "2-digit" });
  }
  return iso.slice(11, 16);
}

/** "2026-03" or "2026-03-04" -> "March 2026" (en, de: same with German month names); `short`: "Mar 2026"-style. */
export function fmtMonthYear(iso: string | null | undefined, month: "long" | "short" = "long"): string {
  if (!iso) return "–";
  const date = utcDate(iso.length === 7 ? `${iso}-01` : iso);
  return date ? df(`my-${month}`, { month, year: "numeric" }).format(date) : iso;
}

/** "2026-11-27" -> "27.11." (de) / "27/11" (en) */
export function fmtDayMonth(iso: string | null | undefined): string {
  if (!iso) return "–";
  const date = utcDate(iso);
  return date ? df("dm", { day: "2-digit", month: "2-digit" }).format(date) : iso;
}

/** "2026-12-01" -> "Tuesday, 1 December" (en), in the active language */
export function fmtWeekdayDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const date = utcDate(iso);
  return date ? df("wdm", { weekday: "long", day: "numeric", month: "long" }).format(date) : iso;
}

/** Compact reading time: "26.11. 23:52" this year, "26.11.25 23:52" before. */
export function fmtShortDateTime(iso: string | null | undefined, todayIso: string): string {
  if (!iso) return "–";
  const date = utcDate(iso);
  if (!date) return iso;
  const time = iso.length > 10 ? ` ${iso.slice(11, 16)}` : "";
  const text =
    iso.slice(0, 4) === todayIso.slice(0, 4)
      ? fmtDayMonth(iso)
      : df("short", { day: "2-digit", month: "2-digit", year: "2-digit" }).format(date);
  return `${text}${time}`;
}

/** Axis label: "1,2k" (de) / "1.2k" (en) from 1000 on. */
export function fmtCompact(v: number): string {
  const abs = Math.abs(v);
  if (abs >= 1000) return `${fmtNumber(v / 1000, 1)}k`;
  if (abs >= 10 || v === 0) return fmtNumber(Math.round(v), 0);
  return fmtNumber(v, 2);
}

const pad = (n: number) => String(n).padStart(2, "0");

export function toISODate(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function todayISO(): string {
  return toISODate(new Date());
}

/** Value for <input type="datetime-local"> at the current local time. */
export function nowLocalInput(): string {
  const d = new Date();
  return `${toISODate(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** Backend datetime -> datetime-local input value. */
export function toLocalInput(iso: string): string {
  return iso.slice(0, 16);
}

/** datetime-local input value -> backend datetime. */
export function fromLocalInput(value: string): string {
  return value.length === 16 ? `${value}:00` : value;
}

export function addDays(iso: string, days: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const date = new Date(y!, m! - 1, d! + days);
  return toISODate(date);
}

/**
 * Parse a decimal string typed in any UI locale ("1.234,5", "1,234.5", "1 234,5", "1234.5") into
 * a number. With both marks present the last one is the decimal mark; a lone comma is a decimal
 * comma, except "1,234"-style grouping in locales with a decimal point; a lone point is a decimal
 * point.
 */
export function parseDecimal(input: string): number | null {
  const s = input.trim().replace(/[\s']/g, "");
  if (!s) return null;
  let normalized = s;
  const lastComma = s.lastIndexOf(",");
  const lastDot = s.lastIndexOf(".");
  if (lastComma >= 0 && lastDot >= 0) {
    normalized = lastComma > lastDot ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  } else if (lastComma >= 0) {
    normalized = decimalSeparator() === "." && /^-?\d{1,3}(,\d{3})+$/.test(s) ? s.replace(/,/g, "") : s.replace(",", ".");
  }
  const n = Number(normalized);
  return Number.isFinite(n) ? n : null;
}

/** Days between two ISO dates, both inclusive. */
export function daysInclusive(start: string, end: string): number {
  const [y1, m1, d1] = start.slice(0, 10).split("-").map(Number);
  const [y2, m2, d2] = end.slice(0, 10).split("-").map(Number);
  return Math.round((Date.UTC(y2!, m2! - 1, d2!) - Date.UTC(y1!, m1! - 1, d1!)) / 86_400_000) + 1;
}

/** Ratio values (e.g. a coefficient of performance) need more decimals than amounts. */
export const fmtRatio = (v: number | null | undefined) => fmtNumber(v, Math.abs(v ?? 0) >= 10 ? 1 : Math.abs(v ?? 0) >= 1 ? 2 : 3);

/** Share of the year elapsed at `iso` (0..1). */
export function yearShare(iso: string): number {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const start = Date.UTC(y!, 0, 1);
  const end = Date.UTC(y! + 1, 0, 1);
  return Math.min(1, Math.max(0, (Date.UTC(y!, m! - 1, d!) + 86_400_000 - start) / (end - start)));
}
