// Active language and its Intl locale. Kept in a module of its own so lib/format.ts can read the
// locale without importing the translation machinery (no import cycle).

export const LANGS = ["de", "en", "fr", "it", "es", "pt", "pl", "sv", "da", "nb", "nl"] as const;
export type Lang = (typeof LANGS)[number];

/** Languages written by the project itself; all others are AI translations. */
export const REVIEWED_LANGS: readonly Lang[] = ["de", "en"];

/** BCP 47 locale used for Intl (numbers, dates, plural rules) per language. */
export const LOCALES: Record<Lang, string> = {
  de: "de-DE",
  en: "en-GB",
  fr: "fr-FR",
  it: "it-IT",
  es: "es-ES",
  pt: "pt-PT",
  pl: "pl-PL",
  sv: "sv-SE",
  da: "da-DK",
  nb: "nb-NO",
  nl: "nl-NL",
};

/** Native language names for the picker. */
export const LANG_NAMES: Record<Lang, string> = {
  de: "Deutsch",
  en: "English",
  fr: "Français",
  it: "Italiano",
  es: "Español",
  pt: "Português",
  pl: "Polski",
  sv: "Svenska",
  da: "Dansk",
  nb: "Norsk bokmål",
  nl: "Nederlands",
};

let current: Lang = "de";
let region: string | null = null;
const localeCache = new Map<string, string>();

export const currentLang = (): Lang => current;

/**
 * BCP 47 locale for Intl: the UI language in the country of the current property (en-US, de-CH,
 * fr-BE …) if the browser knows that combination, else the language's default locale.
 */
export const currentLocale = (): string => {
  if (!region) return LOCALES[current];
  const key = `${current}-${region}`;
  let loc = localeCache.get(key);
  if (loc === undefined) {
    loc = LOCALES[current];
    try {
      const wanted = `${current === "nb" ? "nb" : current}-${region}`;
      if (Intl.NumberFormat.supportedLocalesOf([wanted]).length) loc = wanted;
    } catch {
      /* invalid tag: keep the default */
    }
    localeCache.set(key, loc);
  }
  return loc;
};

/** Country (ISO 3166 alpha-2) of the current property; decides number and date formats with the language. */
export function setRegion(country: string | null | undefined): void {
  region = country && /^[A-Za-z]{2}$/.test(country) ? country.toUpperCase() : null;
}

export const currentRegion = (): string | null => region;

export function setCurrentLang(lang: Lang): void {
  current = lang;
}

export const isLang = (v: unknown): v is Lang => typeof v === "string" && (LANGS as readonly string[]).includes(v);
