import type { MeterKind } from "../api/types";
import { t, tList, tx, type TKey } from "../i18n";

export interface KindInfo {
  /** translated name of the kind (read at render time, follows the active language) */
  readonly label: string;
  /** CSS colour (also used in charts) */
  color: string;
  defaultUnit: string;
  /** unit contract prices refer to ("energy unit": gas is metered in m³ but billed per kWh) */
  priceUnit: string;
  /** suggested name for a new meter (translated) */
  readonly defaultName: string;
}

function info(kind: MeterKind, color: string, defaultUnit: string, priceUnit: string): KindInfo {
  return {
    get label() {
      return tx(`common.kind.${kind}`, undefined, kind);
    },
    get defaultName() {
      return tx(`common.kind_name.${kind}`, undefined, kind);
    },
    color,
    defaultUnit,
    priceUnit,
  };
}

// Identity colours live in styles/tokens.css (--kind-*, tuned for light and dark); `color` is the
// CSS variable, usable in style props and SVG `style` (not in SVG presentation attributes).
export const KIND_INFO: Record<MeterKind, KindInfo> = {
  electricity: info("electricity", "var(--kind-electricity)", "kWh", "kWh"),
  electricity_feed_in: info("electricity_feed_in", "var(--kind-feed-in)", "kWh", "kWh"),
  heat_pump: info("heat_pump", "var(--kind-heat-pump)", "kWh", "kWh"),
  water_cold: info("water_cold", "var(--kind-water-cold)", "m³", "m³"),
  water_hot: info("water_hot", "var(--kind-water-hot)", "m³", "m³"),
  gas: info("gas", "var(--kind-gas)", "m³", "kWh"),
  heat: info("heat", "var(--kind-heat)", "kWh", "kWh"),
  oil: info("oil", "var(--kind-oil)", "l", "l"),
  other: info("other", "var(--kind-other)", "", ""),
};

export function kindInfo(kind: string): KindInfo {
  return KIND_INFO[kind as MeterKind] ?? { label: kind, color: "var(--kind-other)", defaultUnit: "", priceUnit: "", defaultName: kind };
}

/** Light kinds (amber, teal, green …) get dark text on strong fills (heatmap cells). */
const LIGHT_KINDS = new Set(["var(--kind-electricity)", "var(--kind-feed-in)", "var(--kind-heat-pump)", "var(--kind-gas)", "var(--kind-garden)", "var(--kind-other)"]);
export const isLightColor = (color: string) => LIGHT_KINDS.has(color);

/** Fields of a meter that decide its look (works for MeterOut and similar shapes). */
interface MeterLike {
  kind: string;
  formula?: string | null;
  parent_id?: number | null;
  waste_water_exempt?: boolean | null;
}

/** Garden meter: a water submeter whose water does not go into the sewer. */
export const isGardenMeter = (m: MeterLike) => isWater(m.kind) && !!m.parent_id && !!m.waste_water_exempt;

/**
 * Identity of a concrete meter: colour and icon. Virtual meters (formula) and garden meters get
 * their own colour; everything else follows its kind.
 */
export function meterLook(m: MeterLike): { color: string; icon: string } {
  if (m.formula) return { color: "var(--kind-virtual)", icon: m.kind };
  if (isGardenMeter(m)) return { color: "var(--kind-garden)", icon: "leaf" };
  return { color: kindInfo(m.kind).color, icon: m.kind };
}

export const isFeedIn = (kind: string) => kind === "electricity_feed_in";
export const isWater = (kind: string) => kind === "water_cold" || kind === "water_hot";

/** Typical calorific value × z-number of natural gas in kWh per m³ (same value as the backend, domain/setup.py). */
export const GAS_KWH_PER_M3 = 10.5;

/** Typical kWh per gas meter unit (m³, 100 cubic feet, cubic foot). */
const GAS_KWH_PER_UNIT: Record<string, number> = {
  "m³": GAS_KWH_PER_M3,
  m3: GAS_KWH_PER_M3,
  cbm: GAS_KWH_PER_M3,
  smc: GAS_KWH_PER_M3,
  ccf: 30.4,
  hcf: 30.4,
  "ft³": 0.304,
};

/** kWh per unit of an energy meter that does not count kWh (as backend/domain/units.py GROUPS). */
const KWH_PER_ENERGY_UNIT: Record<string, number> = {
  wh: 0.001,
  kwh: 1,
  mwh: 1000,
  gwh: 1_000_000,
  mj: 1 / 3.6,
  gj: 1000 / 3.6,
  therm: 29.3071,
  thm: 29.3071,
};

const ENERGY_KINDS = new Set(["electricity", "electricity_feed_in", "heat_pump", "gas", "heat"]);

/**
 * Default energy factor (kWh per meter unit) for a new meter or a changed unit: gas metered by volume
 * gets the typical calorific value (the household model and kWh prices need it); an energy meter in
 * Wh, MWh, MJ or GJ the conversion to kWh (prices are per kWh, the backend bills meter value × factor);
 * everything else counts 1:1. A stored factor is never changed by this.
 */
export function defaultEnergyFactor(kind: string, unit: string = kindInfo(kind).defaultUnit): number {
  const u = unit.trim().toLowerCase();
  if (kind === "gas" && GAS_KWH_PER_UNIT[u] !== undefined) return GAS_KWH_PER_UNIT[u];
  return ENERGY_KINDS.has(kind) ? (KWH_PER_ENERGY_UNIT[u] ?? 1) : 1;
}

/** Unit of a new meter of this kind in the property's country (gallons and ccf in the US). */
export function defaultUnitFor(kind: string, profile: { water_unit: string; gas_unit: string }): string {
  if (kind === "water_cold" || kind === "water_hot") return profile.water_unit;
  if (kind === "gas") return profile.gas_unit;
  return kindInfo(kind).defaultUnit;
}

/** Label of a contract price unit: the kind's usual unit, the meter unit, or the named unit. */
export function priceUnitLabel(kind: string, priceUnit: string | null | undefined, meterUnit?: string): string {
  if (!priceUnit) return isWater(kind) || kind === "oil" ? meterUnit || kindInfo(kind).priceUnit : kindInfo(kind).priceUnit;
  if (priceUnit === "meter") return meterUnit || kindInfo(kind).defaultUnit;
  if (priceUnit === "kgal") return t("common.unit_kgal");
  return priceUnit;
}

/** Whether the energy factor matters for this kind/unit (meter unit differs from the price unit). */
export function needsEnergyFactor(kind: string, unit: string = kindInfo(kind).defaultUnit): boolean {
  const priceUnit = kindInfo(kind).priceUnit;
  return !!priceUnit && unit.trim() !== priceUnit;
}

/** Sensible counting direction for a new meter of this kind. */
export const defaultDirection = (kind: string) => (kind === "oil" ? "falling" : "rising");

/** "monthly", "every 2 months", … for an advance payment interval in months. */
export function advanceInterval(months: number | null | undefined): string {
  switch (months) {
    case null:
    case undefined:
      return "";
    case 1:
      return t("common.interval.monthly");
    case 3:
      return t("common.interval.quarterly");
    case 6:
      return t("common.interval.half_yearly");
    case 12:
      return t("common.interval.yearly");
    default:
      return t("common.interval.every", { n: months });
  }
}

/** A read-only array whose items follow the active language (key holds "a|b|c"). */
function liveList(key: TKey): readonly string[] {
  return new Proxy([] as string[], {
    get(_target, prop) {
      const list = tList(key);
      const v: unknown = Reflect.get(list, prop);
      return typeof v === "function" ? (v as (...a: unknown[]) => unknown).bind(list) : v;
    },
    has: (_target, prop) => Reflect.has(tList(key), prop),
    ownKeys: () => Reflect.ownKeys(tList(key)),
    getOwnPropertyDescriptor: (_target, prop) => Reflect.getOwnPropertyDescriptor(tList(key), prop),
  });
}

/** "Jan" … "Dez" in the active language. */
export const MONTHS_SHORT = liveList("common.months_short");
/** "January" … "December" in the active language. */
export const MONTHS_LONG = liveList("common.months_long");
/** "Mo" … "So" (Monday first) in the active language. */
export const WEEKDAYS_SHORT = liveList("common.weekdays_short");

/** Object whose values are translations of `${prefix}.${key}`, read at access time. */
function liveLabels(prefix: string, keys: string[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const k of keys) {
    Object.defineProperty(out, k, { enumerable: true, get: () => tx(`${prefix}.${k}`, undefined, k) });
  }
  return out;
}

export const DIRECTION_LABELS = liveLabels("common.direction", ["rising", "falling", "individual"]);
export const STATUS_LABELS = liveLabels("common.status", ["valid", "review", "rejected"]);
export const SOURCE_LABELS = liveLabels("common.source", ["manual", "import", "home_assistant"]);
export const PERIOD_LABELS = liveLabels("common.period", ["year", "contract", "month", "week", "day", "custom"]);

/** Unit of the supplier's yearly figure (advance plan): kWh for gas, else the meter unit. */
export const annualUnit = (kind: string, unit: string) => (kind === "gas" ? "kWh" : unit);
