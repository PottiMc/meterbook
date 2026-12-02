// Active language and its Intl locale. Kept in a module of its own so lib/format.ts can read the
// locale without importing the translation machinery (no import cycle).

export const LANGS = ["de", "en", "fr", "it", "es", "pt", "pl", "sv", "da", "nb"] as const;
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
};

let current: Lang = "de";

export const currentLang = (): Lang => current;
export const currentLocale = (): string => LOCALES[current];

export function setCurrentLang(lang: Lang): void {
  current = lang;
}

export const isLang = (v: unknown): v is Lang => typeof v === "string" && (LANGS as readonly string[]).includes(v);
