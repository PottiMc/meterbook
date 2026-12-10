// Form state of a property: used by the property page and the setup assistant.

import type { PropertyIn, PropertyOut } from "../api/types";
import { currentLang, currentLocale, t, type TKey } from "../i18n";
import { suggestCountry } from "./countries";
import { fmtNumber, parseDecimal } from "./format";

/** Object types as they are stored. Only the display is translated, see `objectTypeLabel`. */
export const OBJECT_TYPES = ["detached", "semi_detached", "terraced", "apartment", "multi_family", "commercial"];
const OBJECT_TYPE_KEYS: Record<string, TKey> = {
  detached: "property.object_type.detached",
  semi_detached: "property.object_type.semi_detached",
  terraced: "property.object_type.terraced",
  apartment: "property.object_type.apartment",
  multi_family: "property.object_type.multi_family",
  commercial: "property.object_type.commercial",
};
/** Display label of a stored object type; unknown or custom values are shown as they are. */
export function objectTypeLabel(value: string): string {
  const key = OBJECT_TYPE_KEYS[OBJECT_TYPE_ALIASES[value.toUpperCase()] ?? value];
  return key ? t(key) : value;
}
// EHW+ codes (the backend maps them on import and at startup; kept for data not yet migrated).
const OBJECT_TYPE_ALIASES: Record<string, string> = {
  HOUSE: "detached",
  APARTMENT: "apartment",
  FLAT: "apartment",
};
export const CURRENCIES = ["EUR", "CHF", "GBP", "USD", "CAD", "AUD", "DKK", "PLN", "CZK", "SEK", "NOK"];

/** Currency choices with their name in the active language ("CHF – Swiss Franc"); keeps an unlisted `current`. */
export function currencyOptions(current?: string): { code: string; label: string }[] {
  let names: Intl.DisplayNames | null = null;
  try {
    names = new Intl.DisplayNames(currentLocale(), { type: "currency" });
  } catch {
    /* no DisplayNames: codes only */
  }
  const codes = current && !CURRENCIES.includes(current) ? [current, ...CURRENCIES] : CURRENCIES;
  return codes.map((code) => {
    let name: string | undefined;
    try {
      name = names?.of(code);
    } catch {
      name = undefined;
    }
    return { code, label: name && name !== code ? `${code} – ${name}` : code };
  });
}

/** Currency suggested for a new property before a country is chosen: the UI language's, else the euro. */
const LANG_CURRENCY: Partial<Record<string, string>> = { da: "DKK", sv: "SEK", nb: "NOK", pl: "PLN" };
const COUNTRY_CURRENCY: Partial<Record<string, string>> = {
  CH: "CHF", LI: "CHF", GB: "GBP", US: "USD", CA: "CAD", AU: "AUD", DK: "DKK", PL: "PLN", CZ: "CZK", SE: "SEK", NO: "NOK",
};
export const defaultCurrency = (): string => COUNTRY_CURRENCY[suggestCountry()] ?? LANG_CURRENCY[currentLang()] ?? "EUR";

export type PropertyForm = Record<
  "title" | "object_type" | "living_area" | "household_size" | "street" | "postal_code" | "locality" | "country" | "currency",
  string
>;

export function toForm(p: PropertyOut | undefined): PropertyForm {
  return {
    title: p?.title ?? "",
    object_type: p?.object_type ? (OBJECT_TYPE_ALIASES[p.object_type.toUpperCase()] ?? p.object_type) : "",
    living_area: p?.living_area === null || p?.living_area === undefined ? "" : fmtNumber(p.living_area, 2).replace(/\./g, ""),
    household_size: p?.household_size === null || p?.household_size === undefined ? "" : String(p.household_size),
    street: p?.street ?? "",
    postal_code: p?.postal_code ?? "",
    locality: p?.locality ?? "",
    // a new property starts with the browser's country; an existing one keeps what it has
    country: p ? (p.country ?? "") : suggestCountry(),
    currency: p?.currency ?? defaultCurrency(),
  };
}

const opt = (s: string) => (s.trim() ? s.trim() : null);

export function fromForm(f: PropertyForm): { body?: PropertyIn; error?: string } {
  if (!f.title.trim()) return { error: t("property.error.name_missing") };
  const area = f.living_area.trim() ? parseDecimal(f.living_area) : null;
  if (f.living_area.trim() && (area === null || area <= 0)) return { error: t("property.error.living_area") };
  const persons = f.household_size.trim() ? Number(f.household_size) : null;
  if (persons !== null && (!Number.isInteger(persons) || persons < 1 || persons > 99))
    return { error: t("property.error.persons") };
  return {
    body: {
      title: f.title.trim(),
      object_type: opt(f.object_type),
      living_area: area,
      household_size: persons,
      street: opt(f.street),
      postal_code: opt(f.postal_code),
      locality: opt(f.locality),
      country: opt(f.country)?.toUpperCase() ?? null,
      currency: f.currency || "EUR",
    },
  };
}
