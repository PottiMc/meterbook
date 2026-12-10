// Translations. German is the source language; every language (German included) is a lazy
// chunk (locales/<lang>/index.ts bundles that language's namespace files), so only the active
// language is downloaded.
//
// Keys are "<namespace>.<key>", the namespace being the JSON file name in locales/<lang>/.
// `t()` is a plain function (usable outside components); the app root is keyed on the language,
// so a switch re-renders everything. Values are ICU-like templates, see icu.ts.

import { useSyncExternalStore } from "react";
import { formatMessage, type Params } from "./icu";
import type { TKey } from "./keys";
import { currentLang, isLang, LANGS, LOCALES, REVIEWED_LANGS, setCurrentLang, type Lang } from "./state";

export type { TKey } from "./keys";
export type { Params } from "./icu";
export { LANGS, LANG_NAMES, LOCALES, REVIEWED_LANGS, currentLang, currentLocale, currentRegion, setRegion, type Lang } from "./state";

type Dict = Record<string, string>;

const LOADERS: Record<Lang, () => Promise<{ default: Dict }>> = {
  de: () => import("./locales/de/index"),
  en: () => import("./locales/en/index"),
  fr: () => import("./locales/fr/index"),
  it: () => import("./locales/it/index"),
  es: () => import("./locales/es/index"),
  pt: () => import("./locales/pt/index"),
  pl: () => import("./locales/pl/index"),
  sv: () => import("./locales/sv/index"),
  da: () => import("./locales/da/index"),
  nb: () => import("./locales/nb/index"),
  nl: () => import("./locales/nl/index"),
};

const STORAGE_KEY = "meterbook.lang";

let dict: Dict = {};
const listeners = new Set<() => void>();

/** Translate a key. Missing keys (should not happen, see `pnpm i18n:check`) show the key. */
export function t(key: TKey, params?: Params): string {
  const template = dict[key];
  return template === undefined ? key : formatMessage(template, params);
}

/** Translate a key built at runtime (e.g. `common.kind.${kind}`); `fallback` if it is unknown. */
export function tx(key: string, params?: Params, fallback?: string): string {
  const template = dict[key];
  if (template === undefined) return fallback ?? key;
  return formatMessage(template, params);
}

/** Whether a (runtime-built) key exists in the active language. */
export const hasKey = (key: string): boolean => dict[key] !== undefined;

/** A list stored as one "a|b|c" value (month names, weekdays). */
export function tList(key: TKey): string[] {
  return (dict[key] ?? "").split("|");
}

/** A structured backend message ({code, params}). */
export interface MessageCode {
  code: string;
  params?: Record<string, unknown> | null;
}

const isMessageCode = (v: unknown): v is MessageCode =>
  typeof v === "object" && v !== null && typeof (v as { code?: unknown }).code === "string";

/**
 * Text of a backend message: translated by its code (key "msg.<code>"), else the German text the
 * backend sent along. Nested messages in params (e.g. `cause`) are rendered first.
 */
export function tMsg(m: MessageCode | null | undefined, fallback: string): string {
  if (!m) return fallback;
  const params: Record<string, unknown> = { ...(m.params ?? {}) };
  if (m.code === "text") return typeof params.text === "string" ? params.text : fallback;
  if (m.code === "joined" && Array.isArray(params.parts)) {
    const parts = params.parts.filter(isMessageCode).map((p) => tMsg(p, ""));
    return parts.every(Boolean) ? parts.join("; ") : fallback;
  }
  for (const [k, v] of Object.entries(params)) {
    if (isMessageCode(v)) params[k] = tMsg(v, "");
  }
  // A nested cause beats the German error text it was built from.
  if (typeof params.cause === "string" && params.cause) params.error = params.cause;
  return tx(`msg.${m.code}`, params, fallback);
}

/** Message with separate fields: `{message, message_code, message_params}` → text. */
export function tField(text: string, code: string | null | undefined, params: Record<string, unknown> | null | undefined): string {
  return code ? tMsg({ code, params }, text) : text;
}

/** List of backend texts with a parallel list of codes. */
export function tMsgs(texts: string[], codes: (MessageCode | null)[] | null | undefined): string[] {
  return texts.map((text, i) => tMsg(codes?.[i] ?? null, text));
}

export const isAiTranslated = (lang: Lang): boolean => !REVIEWED_LANGS.includes(lang);

function readStored(): Lang | null {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    return isLang(v) ? v : null;
  } catch {
    return null;
  }
}

/** Saved choice, else the browser languages, else English. */
export function detectLanguage(): Lang {
  const stored = readStored();
  if (stored) return stored;
  const wanted = typeof navigator !== "undefined" ? (navigator.languages?.length ? navigator.languages : [navigator.language]) : [];
  for (const w of wanted) {
    if (!w) continue;
    const base = w.toLowerCase().split("-")[0]!;
    if (isLang(base)) return base;
    if (base === "no" || base === "nn") return "nb";
  }
  return "en";
}

async function load(lang: Lang): Promise<void> {
  const mod = await LOADERS[lang]();
  dict = mod.default;
  setCurrentLang(lang);
  document.documentElement.lang = LOCALES[lang].split("-")[0]!;
  for (const l of listeners) l();
}

/** Load the initial language; call before the first render. */
export function initI18n(): Promise<void> {
  return load(detectLanguage()).catch(() => load("en"));
}

/** Switch language, remember the choice. */
export async function setLanguage(lang: Lang): Promise<void> {
  try {
    localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    /* storage unavailable */
  }
  await load(lang);
}

function subscribe(cb: () => void): () => void {
  listeners.add(cb);
  return () => listeners.delete(cb);
}

/** Active language; components using it re-render on a switch. */
export function useLang(): Lang {
  return useSyncExternalStore(subscribe, currentLang);
}

export const ALL_LANGS: readonly Lang[] = LANGS;
