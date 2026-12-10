// Country of a property: the list to choose from and the profile that sets contract defaults and
// visible fields (backend domain/countries.py). The profile only suggests; every field stays
// reachable through "show all fields".

import { useCountries } from "../api/hooks";
import type { CountryProfile } from "../api/types";
import { currentLang, currentLocale, t, type TKey } from "../i18n";

/** ISO 3166-1 alpha-2 codes of all countries (names come from Intl in the active language). */
const CODES = (
  "AD AE AF AG AI AL AM AO AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BW BY BZ CA CD " +
  "CF CG CH CI CK CL CM CN CO CR CU CV CW CY CZ DE DJ DK DM DO DZ EC EE EG ER ES ET FI FJ FK FM FO FR GA GB GD GE " +
  "GF GG GH GI GL GM GN GP GQ GR GT GU GW GY HK HN HR HT HU ID IE IL IM IN IQ IR IS IT JE JM JO JP KE KG KH KI KM " +
  "KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW " +
  "MX MY MZ NA NC NE NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PR PS PT PW PY QA RE RO RS RU RW SA SB SC " +
  "SD SE SG SI SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TG TH TJ TL TM TN TO TR TT TV TW TZ UA UG US UY UZ VA VC " +
  "VE VG VI VN VU WS XK YE YT ZA ZM ZW"
).split(" ");

let namesCache: { locale: string; names: Intl.DisplayNames | null } | null = null;

/** Name of a country in the active language ("Deutschland", "Germany"); the code if unknown. */
export function countryName(code: string | null | undefined): string {
  if (!code) return "";
  const locale = currentLocale();
  if (!namesCache || namesCache.locale !== locale) {
    let names: Intl.DisplayNames | null = null;
    try {
      names = new Intl.DisplayNames([locale], { type: "region" });
    } catch {
      names = null;
    }
    namesCache = { locale, names };
  }
  try {
    return namesCache.names?.of(code.toUpperCase()) ?? code;
  } catch {
    return code;
  }
}

/**
 * Choices for the country picker, sorted by name: countries with a profile first (they adapt
 * the app), then all others. Keeps an unlisted `current`.
 */
export function countryOptions(profiled: Set<string>, current?: string | null): { code: string; label: string }[] {
  const collator = new Intl.Collator(currentLocale());
  const codes = current && !CODES.includes(current) ? [current, ...CODES] : CODES;
  const all = codes.map((code) => ({ code, label: countryName(code) }));
  const byName = (a: { label: string }, b: { label: string }) => collator.compare(a.label, b.label);
  return [...all.filter((c) => profiled.has(c.code)).sort(byName), ...all.filter((c) => !profiled.has(c.code)).sort(byName)];
}

/** Country of the language used where the browser names no region ("de" → DE). */
const LANG_COUNTRY: Record<string, string> = {
  de: "DE", fr: "FR", it: "IT", es: "ES", pt: "PT", pl: "PL", sv: "SE", da: "DK", nb: "NO", nl: "NL",
};

/** Country suggested for a new property: the browser's region (de-AT → AT), else the UI language's country. */
export function suggestCountry(): string {
  const wanted = typeof navigator !== "undefined" ? (navigator.languages?.length ? navigator.languages : [navigator.language]) : [];
  for (const w of wanted) {
    const region = w?.split("-")[1];
    if (region && /^[A-Za-z]{2}$/.test(region)) return region.toUpperCase();
  }
  return LANG_COUNTRY[currentLang()] ?? "";
}

/** Generic profile while the profiles load (and for countries without one): nothing assumed. */
export const GENERIC_PROFILE: CountryProfile = {
  code: "",
  currency: "EUR",
  tax: { electricity: 0, electricity_feed_in: 0, heat_pump: 0, gas: 0, heat: 0, oil: 0, water: 0, waste_water: 0, other: 0 },
  advances: true,
  waste_water_advance: false,
  bonuses: false,
  price_cap: false,
  waste_water: "volume",
  waste_water_share: 1,
  gas_price_unit: "kWh",
  heat_price_unit: "kWh",
  water_unit: "m³",
  gas_unit: "m³",
  water_price_unit: null,
  base_price_period_months: 12,
  base_price_per_day: false,
  power_price: false,
  tiers: false,
  credit_yearly: false,
  feed_in: "tariff",
  registers: [],
  location_id: "generic",
  temperature: "C",
  cancellation: true,
};

/** The profile of a country (generic for none or unknown) and whether the profiles have loaded. */
export function useCountryProfile(country: string | null | undefined): { profile: CountryProfile; ready: boolean; codes: Set<string> } {
  const { data, isError } = useCountries();
  const code = (country ?? "").toUpperCase();
  const profile = data?.profiles.find((p) => p.code === code) ?? data?.generic ?? GENERIC_PROFILE;
  // an older backend without the route: go on with the generic profile instead of waiting forever
  return { profile, ready: !!data || isError, codes: new Set(data?.profiles.map((p) => p.code) ?? []) };
}

/** Usual tax rate of a contract kind in a profile (fraction). */
export function profileTax(profile: CountryProfile, kind: string, wasteWater = false): number {
  if (wasteWater) return profile.tax.waste_water ?? 0;
  const key = kind === "water_cold" || kind === "water_hot" ? "water" : kind;
  return profile.tax[key] ?? profile.tax.other ?? 0;
}

const REGISTER_KEYS: TKey[] = [
  "common.rate.1",
  "common.rate.2",
  "common.rate.3",
  "common.rate.4",
  "common.rate.5",
  "common.rate.6",
];

/** Name of time-of-use rate `n` (1–6): the country's own name (HT, HP, F1, P1 …) or a generic one. */
export function rateName(profile: CountryProfile, n: number): string {
  return profile.registers[n - 1] ?? t(REGISTER_KEYS[n - 1] ?? "common.rate.6");
}

/** Register value of rate `n`: ht, nt, r3 … r6. */
export const registerOfRate = (n: number): string => (n === 1 ? "ht" : n === 2 ? "nt" : `r${n}`);
/** Rate number of a register value (0 for single). */
export const rateOfRegister = (register: string): number =>
  register === "ht" ? 1 : register === "nt" ? 2 : /^r[3-6]$/.test(register) ? Number(register.slice(1)) : 0;

const LOCATION_KEYS: Record<string, TKey> = {
  malo: "meter.location_id.malo",
  zaehlpunkt: "meter.location_id.zaehlpunkt",
  ean: "meter.location_id.ean",
  mpan: "meter.location_id.mpan",
  pdl: "meter.location_id.pdl",
  pod: "meter.location_id.pod",
  cups: "meter.location_id.cups",
  ppe: "meter.location_id.ppe",
  esi: "meter.location_id.esi",
  generic: "meter.location_id.generic",
};

/** Label of the supply point identifier field (market location ID, EAN code, MPAN …). */
export const locationIdLabel = (profile: CountryProfile): string => t(LOCATION_KEYS[profile.location_id] ?? "meter.location_id.generic");
