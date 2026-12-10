// Catalogue, defaults, summaries and checks of the household setup (version 2).
// Values and limits mirror backend/src/meterbook/household_api.py and domain/model_defaults.py.

import type { ApiError } from "../api/client";
import type { BreakdownItem, CoolingIO, EvIO, HeatingIO, HotWaterIO, OtherIO, PoolIO, PvIO, SetupV2, SolarThermalIO, Validity } from "../api/types";
import { currentLocale, hasKey, t, tField, tx } from "../i18n";
import { fmtNumber, fmtPercent } from "./format";
import { fmtTempRound } from "./temperature";
import { MONTHS_SHORT } from "./kinds";

export interface Choice {
  value: string;
  label: string;
  icon?: string;
  hint?: string;
}

/* ---------- choices ---------- */

/**
 * A choice whose label (key "household.<group>.<value>") and optional hint ("….hint") are read
 * at render time, so the tables below follow the active language.
 */
function choice<X extends object = object>(group: string, value: string, icon?: string, extra?: X): Choice & X {
  const key = `household.${group}.${value}`;
  const c = {
    value,
    icon,
    get label() {
      return tx(key, undefined, value);
    },
    get hint() {
      const temp = extra && "temp" in extra && typeof extra.temp === "number" ? fmtTempRound(extra.temp) : undefined;
      return hasKey(`${key}.hint`) ? tx(`${key}.hint`, temp === undefined ? undefined : { temp }) : undefined;
    },
  };
  return Object.assign(c, extra) as Choice & X;
}

export const HEATING_TYPES: Choice[] = [
  choice("heating_type", "hp_air", "wind"),
  choice("heating_type", "hp_ground", "layers"),
  choice("heating_type", "hp_water", "drop"),
  choice("heating_type", "gas_condensing", "gas"),
  choice("heating_type", "gas_old", "gas"),
  choice("heating_type", "oil", "oil"),
  choice("heating_type", "pellets", "logs"),
  choice("heating_type", "district", "radiator"),
  choice("heating_type", "electric_direct", "electricity"),
  choice("heating_type", "night_storage", "battery"),
];
export const HEAT_PUMP_TYPES = ["hp_air", "hp_ground", "hp_water"];
export const isHeatPump = (type: string | null | undefined) => !!type && HEAT_PUMP_TYPES.includes(type);

export const METERING_CHOICES: Choice[] = [
  choice("metering", "main", "electricity"),
  choice("metering", "submeter", "heat_pump"),
  choice("metering", "separate", "contract"),
];

/** building standard → typical heat demand kWh/m²·a */
export const STANDARDS: (Choice & { kwh: number })[] = [
  choice("standard", "unrenovated", undefined, { kwh: 200 }),
  choice("standard", "partly_renovated", undefined, { kwh: 140 }),
  choice("standard", "renovated", undefined, { kwh: 100 }),
  choice("standard", "new_2002", undefined, { kwh: 70 }),
  choice("standard", "new_2016", undefined, { kwh: 50 }),
  choice("standard", "kfw55", undefined, { kwh: 40 }),
  choice("standard", "kfw40", undefined, { kwh: 30 }),
  choice("standard", "passive_house", undefined, { kwh: 15 }),
];
export const DEFAULT_STANDARD = "renovated";

export const FLOW_CHOICES: Choice[] = [choice("flow", "underfloor", "grid"), choice("flow", "radiator", "radiator")];

export const FLOW_TEMP_CHOICES: (Choice & { temp: number })[] = [
  choice("flow_temp", "35", "grid", { temp: 35 }),
  choice("flow_temp", "45", "radiator", { temp: 45 }),
  choice("flow_temp", "55", "radiator", { temp: 55 }),
];
/** flow temperature of an entry (old entries only have `flow`) */
export const flowTempOf = (h: { flow: string; flow_temp?: number | null }) => h.flow_temp ?? (h.flow === "radiator" ? 55 : 35);

type RenovationKey = "roof" | "facade" | "windows" | "basement";
const renovationPart = (key: RenovationKey) => ({
  key,
  get label() {
    return tx(`household.renovation.${key}`, undefined, key);
  },
});
export const RENOVATION_PARTS: { key: RenovationKey; readonly label: string }[] = [
  renovationPart("roof"),
  renovationPart("facade"),
  renovationPart("windows"),
  renovationPart("basement"),
];

/** typical heat demand by construction year (model_defaults.HEAT_DEMAND_BY_YEAR) */
const HEAT_DEMAND_BY_YEAR: [number, number][] = [
  [1948, 210], [1968, 190], [1978, 175], [1983, 150], [1994, 130], [2001, 110], [2008, 80], [2015, 60], [2020, 50], [9999, 40],
];
const RENOVATION_SAVINGS = { roof: 0.15, facade: 0.2, windows: 0.1, basement: 0.05 };
/** only older buildings get the renovation discount */
export const RENOVATION_BEFORE = 1995;

/** Specific heat demand kWh/m²·a and where it comes from: certificate > standard > year > default. */
export function heatDemandKwhM2(h: HeatingIO): { value: number; source: "certificate" | "standard" | "build_year" | "default" } {
  if (h.kwh_m2) return { value: h.kwh_m2, source: "certificate" };
  const std = STANDARDS.find((s) => s.value === h.standard);
  if (std) return { value: std.kwh, source: "standard" };
  if (h.build_year) {
    let v = HEAT_DEMAND_BY_YEAR.find(([y]) => h.build_year! <= y)![1];
    if (h.build_year < RENOVATION_BEFORE && h.renovation) {
      const r = h.renovation;
      v *= 1 - RENOVATION_PARTS.reduce((a, p) => a + (r[p.key] ? RENOVATION_SAVINGS[p.key] : 0), 0);
    }
    return { value: v, source: "build_year" };
  }
  return { value: 100, source: "default" };
}

/** Heat per year (kWh) for the heated area, with the room-temperature correction of the model. */
export const heatPerYear = (h: HeatingIO, livingArea: number | null) =>
  (h.area ?? livingArea ?? 120) * heatDemandKwhM2(h).value * (1 + 0.06 * ((h.room_temp ?? 20) - 20));

/** Heat pump size the model assumes without a value: yearly heat / 2000 full-load hours, at least 3 kW. */
export const estimatedHpKw = (h: HeatingIO, livingArea: number | null) => Math.max(3, heatPerYear(h, livingArea) / 2000);

export const HOT_WATER_TYPES: Choice[] = [
  choice("hot_water_type", "heating", "radiator"),
  choice("hot_water_type", "heat_pump", "heat_pump"),
  choice("hot_water_type", "electric_boiler", "boiler"),
  choice("hot_water_type", "instant_heater", "shower"),
  choice("hot_water_type", "gas", "gas"),
  choice("hot_water_type", "solar", "sun"),
];
export const SOLAR_BACKUP: Choice[] = [
  choice("solar_backup", "heating", "radiator"),
  choice("solar_backup", "electric_boiler", "electricity"),
  choice("solar_backup", "gas", "gas"),
];
export const SOLAR_COLLECTORS: Choice[] = [choice("solar_collector", "flat"), choice("solar_collector", "tube")];
/** usable heat per m² collector and kWh/m² irradiation (backend: SOLAR_COLLECTOR_EFFICIENCY) */
export const SOLAR_COLLECTOR_EFFICIENCY: Record<string, number> = { flat: 0.4, tube: 0.5 };
/** backend PV_ORIENTATION_FACTOR */
export const ORIENTATION_FACTOR: Record<string, number> = { south: 1.12, southeast: 1.08, southwest: 1.08, east_west: 0.98, east: 0.95, west: 0.95, flat: 1.0, north: 0.75 };
export const newSolarThermal = (persons: number | null | undefined): SolarThermalIO => ({
  enabled: false,
  area_m2: Math.max(3, Math.round((persons ?? 2) * 1.5)),
  collector: "flat",
  orientation: "south",
  heating_support: false,
});
export const HOT_WATER_LITRES: Record<string, number> = { low: 25, normal: 40, high: 60 };
export const USAGE_CHOICES: Choice[] = [choice("hw_usage", "low"), choice("hw_usage", "normal"), choice("hw_usage", "high")];
/** default tank size the model assumes if none is given */
export const defaultTank = (type: string) => (type === "electric_boiler" ? 80 : 300);
/** standby loss of a hot-water tank, kWh per day (model_defaults.tank_loss_kwh_per_day) */
export const tankLossPerDay = (litres: number) => (litres > 0 ? 0.3 + 0.004 * litres : 0);
/** quick choices for the tank size (litres); 0 = no tank, e.g. a gas combi boiler */
export const TANK_SIZES = [0, 120, 300, 500];

/** Do two validity periods overlap (open ends count as forever)? */
export const periodsOverlap = (a: { since?: string | null; until?: string | null }, b: { since?: string | null; until?: string | null }) =>
  (a.since ?? "0000") <= (b.until ?? "9999") && (b.since ?? "0000") <= (a.until ?? "9999");

/** Index list of heatings that run at the same time as heating i. */
export const overlappingHeatings = (list: { since?: string | null; until?: string | null }[], i: number) =>
  list.map((_, j) => j).filter((j) => j !== i && periodsOverlap(list[i]!, list[j]!));

export const PROFILE_CHOICES: Choice[] = [
  choice("profile", "low", "leaf"),
  choice("profile", "average", "home"),
  choice("profile", "high", "plug"),
];
export const HOUSEHOLD_KWH: Record<number, number> = { 1: 2300, 2: 3000, 3: 3600, 4: 4000, 5: 4700 };
export const PROFILE_FACTOR: Record<string, number> = { low: 0.75, average: 1, high: 1.3 };
/** base load estimate of the model (kWh/year) without home office and cooking corrections */
export const householdEstimate = (persons: number, profile: string, cooking = "electric") =>
  ((HOUSEHOLD_KWH[Math.min(persons, 5)] ?? 4700) + Math.max(0, persons - 5) * 600) * (PROFILE_FACTOR[profile] ?? 1) - (cooking === "gas" ? 250 : 0);

export const COOKING_CHOICES: Choice[] = [choice("cooking", "electric", "electricity"), choice("cooking", "gas", "gas")];
export const WATER_USAGE_CHOICES: Choice[] = [choice("water_usage", "low"), choice("water_usage", "normal"), choice("water_usage", "high")];

export const POOL_HEATING: Choice[] = [
  choice("pool_heating", "none", "minusCircle"),
  choice("pool_heating", "heat_pump", "heat_pump"),
  choice("pool_heating", "electric", "electricity"),
  choice("pool_heating", "solar", "sun"),
  choice("pool_heating", "house_heat_pump", "home"),
];

export const CHARGING_DAYS: Choice[] = [choice("charging", "daily"), choice("charging", "weekdays"), choice("charging", "weekends")];

export const COOLING_USAGE: Choice[] = [choice("cooling_usage", "rarely"), choice("cooling_usage", "normal"), choice("cooling_usage", "often")];

/** PV orientation; `deg` = compass direction of the panels (0 = north, 90 = east) */
export const PV_ORIENTATION: (Choice & { deg: number[] })[] = [
  choice("pv_orientation", "south", undefined, { deg: [180] }),
  choice("pv_orientation", "southeast", undefined, { deg: [135] }),
  choice("pv_orientation", "southwest", undefined, { deg: [225] }),
  choice("pv_orientation", "east_west", undefined, { deg: [90, 270] }),
  choice("pv_orientation", "east", undefined, { deg: [90] }),
  choice("pv_orientation", "west", undefined, { deg: [270] }),
  choice("pv_orientation", "flat", undefined, { deg: [] as number[] }),
  choice("pv_orientation", "north", undefined, { deg: [0] }),
];

export const OTHER_SEASON: Choice[] = [
  choice("other_season", "all_year"),
  choice("other_season", "winter"),
  choice("other_season", "summer"),
  choice("other_season", "weekdays"),
];
export const OTHER_CARRIER: Choice[] = [
  choice("other_carrier", "electricity"),
  choice("other_carrier", "heat_pump"),
  choice("other_carrier", "gas"),
  choice("other_carrier", "water"),
];

export interface OtherPreset {
  id: string;
  /** translated name (also the name of a new consumer) */
  readonly name: string;
  icon: string;
  data: Partial<OtherIO>;
}
const preset = (id: string, icon: string, data: Partial<OtherIO>): OtherPreset => ({
  id,
  icon,
  data,
  get name() {
    return tx(`household.preset.${id}`, undefined, id);
  },
});
export const OTHER_PRESETS: OtherPreset[] = [
  preset("sauna", "heat", { kwh_year: 600, season: "winter" }),
  preset("aquarium", "drop", { watt: 80, hours_per_day: 24 }),
  preset("freezer", "snowflake", { kwh_year: 250 }),
  preset("fridge2", "snowflake", { kwh_year: 150 }),
  preset("server", "layers", { watt: 40, hours_per_day: 24 }),
  preset("workshop", "settings", { kwh_year: 300, season: "weekdays" }),
  preset("pond_pump", "drop", { watt: 60, hours_per_day: 24, season: "summer" }),
  preset("hot_tub", "pool", { kwh_year: 1500 }),
];
/** Preset a consumer was created from (by its name in the active language; only used for the icon). */
export const presetOf = (name: string) => OTHER_PRESETS.find((pr) => pr.name === name);

export const choiceLabel = (choices: Choice[], value: string | null | undefined) =>
  choices.find((c) => c.value === value)?.label ?? value ?? "";

/* ---------- defaults for new entries ---------- */

export const newHeating = (prev?: HeatingIO, since: string | null = null): HeatingIO => ({
  since,
  until: null,
  type: "",
  metering: "main",
  area: prev?.area ?? null,
  standard: prev?.standard ?? null,
  kwh_m2: prev?.kwh_m2 ?? null,
  room_temp: prev?.room_temp ?? null,
  heating_limit: prev?.heating_limit ?? null,
  flow: prev?.flow ?? "underfloor",
  flow_temp: prev?.flow_temp ?? null,
  build_year: prev?.build_year ?? null,
  renovation: prev?.renovation ?? { roof: false, facade: false, windows: false, basement: false },
  hp_power_kw: null,
  scop: null,
  heating_rod: true,
  inverter: true,
  cooling: false,
  cooling_limit: null,
  cooling_area: null,
  share: null,
});

export const newHotWater = (prev?: HotWaterIO, since: string | null = null): HotWaterIO => ({
  since,
  until: null,
  type: "",
  usage: prev?.usage ?? "normal",
  litres_per_person: prev?.litres_per_person ?? null,
  tank_litres: null,
  circulation: false,
  backup: null,
  solar_thermal: prev?.solar_thermal ? { ...prev.solar_thermal } : undefined,
});

export const newEv = (n: number): EvIO => ({
  since: null,
  until: null,
  name: n > 0 ? t("household.ev.name_n", { n: n + 1 }) : t("household.ev.name"),
  km_year: 12000,
  km_week: null,
  kwh_100km: 18,
  home_share: 0.8,
  losses: 0.1,
  charging_days: "daily",
  ha_entity: null,
  pv_surplus: false,
});

export const newOther = (preset?: OtherPreset): OtherIO => ({
  since: null,
  until: null,
  name: preset?.name ?? "",
  kwh_year: null,
  watt: null,
  hours_per_day: null,
  season: "all_year",
  carrier: "electricity",
  ha_entity: null,
  ...preset?.data,
});

/* ---------- validity ---------- */

export type ValidityState = "current" | "past" | "future";

export function validityState(v: Validity, today: string): ValidityState {
  if (v.until && v.until < today) return "past";
  if (v.since && v.since > today) return "future";
  return "current";
}

/** The day before an ISO date. */
export function dayBefore(iso: string): string {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() - 1);
  return d.toISOString().slice(0, 10);
}

/** "05/2026" (month and year in the order of the active locale) */
export const fmtMonthYear = (iso: string | null | undefined) =>
  iso
    ? new Intl.DateTimeFormat(currentLocale(), { month: "2-digit", year: "numeric", timeZone: "UTC" }).format(new Date(`${iso.slice(0, 7)}-01T00:00:00Z`))
    : "";

/** "seit 05/2026", "bis 04/2026", "05/2026–08/2026" or "" */
export function validityText(v: Validity): string {
  if (v.since && v.until) return t("household.validity.range", { from: fmtMonthYear(v.since), to: fmtMonthYear(v.until) });
  if (v.since) return t("household.validity.since", { date: fmtMonthYear(v.since) });
  if (v.until) return t("household.validity.until", { date: fmtMonthYear(v.until) });
  return "";
}

/** Entries sorted along time: oldest first, open start first. */
export function byTime<T extends Validity>(items: T[]): { item: T; index: number }[] {
  return items
    .map((item, index) => ({ item, index }))
    .sort((a, b) => (a.item.since ?? "").localeCompare(b.item.since ?? "") || (a.item.until ?? "9999").localeCompare(b.item.until ?? "9999"));
}

/** The entry active today (else the latest one). */
export function currentOf<T extends Validity>(items: T[], today: string): T | undefined {
  return items.find((i) => validityState(i, today) === "current") ?? byTime(items).at(-1)?.item;
}

/* ---------- summaries (one line per section) ---------- */

const n0 = (v: number | null | undefined) => fmtNumber(v, 0);
const join = (parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" · ");

export const monthRange = (from: number, to: number) => `${MONTHS_SHORT[from - 1]}–${MONTHS_SHORT[to - 1]}`;

export const evKmYear = (ev: EvIO) => (ev.km_week ? ev.km_week * 52 : (ev.km_year ?? 12000));
/** kWh per year charged at home incl. losses (as the model computes it) */
export const evHomeKwh = (ev: EvIO) => (evKmYear(ev) / 100) * ev.kwh_100km * ev.home_share * (1 + ev.losses);

export const otherKwhYear = (o: OtherIO) => {
  if (o.kwh_year) return o.kwh_year;
  const days = ({ winter: 182, summer: 183, weekdays: 261 } as Record<string, number>)[o.season] ?? 365;
  return ((o.watt ?? 0) / 1000) * (o.hours_per_day ?? 24) * days;
};

export function summaries(s: SetupV2, today: string): Record<string, string> {
  const h = s.household;
  const heat = currentOf(s.heating, today);
  const water = currentOf(s.hot_water, today);
  const futureHeat = s.heating.find((x) => validityState(x, today) === "future");
  const pool: PoolIO = s.pool;
  const cool: CoolingIO = s.cooling;
  const pv: PvIO = s.pv;
  /** "Air heat pump since 05/2026" while the entry is the current one */
  const named = (name: string, v: Validity) =>
    v.since && validityState(v, today) === "current" ? t("household.sum.name_since", { name, date: fmtMonthYear(v.since) }) : name;
  return {
    household: join([
      h.persons ? t("household.sum.persons", { n: h.persons }) : t("household.sum.persons_missing"),
      h.living_area ? `${n0(h.living_area)} m²` : null,
      h.kwh_year ? t("household.sum.kwh_year", { value: n0(h.kwh_year) }) : t("household.sum.profile", { profile: h.profile }),
    ]),
    heating: heat
      ? join([
          named(choiceLabel(HEATING_TYPES, heat.type) || t("household.sum.type_missing"), heat),
          validityState(heat, today) === "past" && t("household.sum.not_active"),
          isHeatPump(heat.type) && heat.cooling && t("household.sum.cools"),
          futureHeat && futureHeat !== heat && t("household.sum.from", { date: fmtMonthYear(futureHeat.since), name: choiceLabel(HEATING_TYPES, futureHeat.type) }),
        ])
      : t("household.sum.no_heating"),
    hot_water: water
      ? join([
          named(choiceLabel(HOT_WATER_TYPES, water.type) || t("household.sum.type_missing"), water),
          water.litres_per_person
            ? t("household.sum.litres_person", { value: n0(water.litres_per_person) })
            : water.usage !== "normal" && t("household.sum.water_usage", { usage: water.usage }),
        ])
      : t("household.sum.not_given"),
    pool: pool.enabled
      ? join([
          `${fmtNumber(pool.volume_m3, 1)} m³`,
          monthRange(pool.season_from, pool.season_to),
          pool.heating === "none" ? t("household.sum.pool_no_heating") : choiceLabel(POOL_HEATING, pool.heating),
        ])
      : t("household.sum.no_pool"),
    ev: s.ev.length
      ? s.ev.length === 1
        ? join([
            s.ev[0]!.name || t("household.ev.name"),
            s.ev[0]!.ha_entity ? t("household.ev.wallbox_short") : t("household.sum.km_year", { value: n0(evKmYear(s.ev[0]!)) }),
            validityText(s.ev[0]!),
          ])
        : t("household.sum.vehicles", { n: s.ev.length, km: n0(s.ev.reduce((a, e) => a + evKmYear(e), 0)) })
      : t("household.sum.no_ev"),
    cooling: cool.enabled
      ? join([`${n0(cool.area ?? (h.living_area ?? 120) * 0.4)} m²`, `SEER ${fmtNumber(cool.seer, 1)}`, t("household.sum.cooling_usage", { usage: cool.usage })])
      : t("household.sum.no_cooling"),
    pv: pv.kwp > 0
      ? join([
          `${fmtNumber(pv.kwp, 1)} kWp ${choiceLabel(PV_ORIENTATION, pv.orientation)}`,
          pv.battery_kwh > 0 ? t("household.sum.battery", { value: fmtNumber(pv.battery_kwh, 1) }) : t("household.sum.no_battery"),
          pv.since && t("household.validity.since", { date: fmtMonthYear(pv.since) }),
        ])
      : t("household.sum.no_pv"),
    other: s.other.length ? s.other.map((o) => o.name || t("household.sum.unnamed")).join(", ") : t("household.sum.none"),
  };
}

/* ---------- checks (mirror the backend limits, so errors show before saving) ---------- */

export type Errors = Record<string, string>;

export function validate(s: SetupV2): Errors {
  const e: Errors = {};
  const range = (path: string, v: number | null | undefined, min: number | null, max: number | null, opts: { exclusiveMin?: boolean } = {}) => {
    if (v === null || v === undefined) return;
    if (min !== null && (opts.exclusiveMin ? v <= min : v < min))
      e[path] = opts.exclusiveMin ? t("household.err.greater_than", { min: fmtNumber(min) }) : t("household.err.at_least", { min: fmtNumber(min) });
    else if (max !== null && v > max) e[path] = t("household.err.at_most", { max: fmtNumber(max) });
  };
  const order = (path: string, v: Validity) => {
    if (v.since && v.until && v.until < v.since) e[`${path}.until`] = t("household.err.before_since");
  };
  const h = s.household;
  if (!h.persons) e["household.persons"] = t("household.err.required");
  range("household.persons", h.persons, 1, 20);
  range("household.living_area", h.living_area, 0, null, { exclusiveMin: true });
  range("household.homeoffice_days", h.homeoffice_days, 0, 7);
  range("household.kwh_year", h.kwh_year, 0, null, { exclusiveMin: true });
  s.heating.forEach((x, i) => {
    const p = `heating.${i}`;
    if (!x.type) e[`${p}.type`] = t("household.err.choose_type");
    range(`${p}.area`, x.area, 0, null, { exclusiveMin: true });
    range(`${p}.kwh_m2`, x.kwh_m2, 0, 500, { exclusiveMin: true });
    range(`${p}.room_temp`, x.room_temp, 15, 26);
    range(`${p}.heating_limit`, x.heating_limit, 10, 20);
    range(`${p}.share`, x.share ?? null, 0, 1, { exclusiveMin: true });
    range(`${p}.cooling_limit`, x.cooling_limit, 18, 35);
    range(`${p}.cooling_area`, x.cooling_area, 0, null, { exclusiveMin: true });
    range(`${p}.build_year`, x.build_year, 1800, Number(new Date().getFullYear()) + 2);
    range(`${p}.hp_power_kw`, x.hp_power_kw, 0, 100, { exclusiveMin: true });
    range(`${p}.scop`, x.scop, 1, 8);
    order(p, x);
  });
  s.hot_water.forEach((x, i) => {
    const p = `hot_water.${i}`;
    if (!x.type) e[`${p}.type`] = t("household.err.choose_type");
    range(`${p}.litres_per_person`, x.litres_per_person, 0, 300, { exclusiveMin: true });
    range(`${p}.tank_litres`, x.tank_litres, 0, 5000);
    if (x.solar_thermal?.enabled) range(`${p}.solar_thermal.area_m2`, x.solar_thermal.area_m2, 0, 200, { exclusiveMin: true });
    order(p, x);
  });
  const pool = s.pool;
  if (pool.enabled) {
    range("pool.volume_m3", pool.volume_m3, 0, null, { exclusiveMin: true });
    range("pool.pump_w", pool.pump_w, 0, null);
    range("pool.pump_hours", pool.pump_hours, 0, 24);
    range("pool.target_temp", pool.target_temp, 15, 35);
    order("pool", pool);
  }
  s.ev.forEach((x, i) => {
    const p = `ev.${i}`;
    range(`${p}.km_year`, x.km_year, 0, null);
    range(`${p}.km_week`, x.km_week, 0, null);
    range(`${p}.kwh_100km`, x.kwh_100km, 0, 100, { exclusiveMin: true });
    range(`${p}.home_share`, x.home_share, 0, 1);
    range(`${p}.losses`, x.losses, 0, 0.5);
    order(p, x);
  });
  if (s.cooling.enabled) {
    range("cooling.area", s.cooling.area, 0, null, { exclusiveMin: true });
    range("cooling.seer", s.cooling.seer, 0, 15, { exclusiveMin: true });
    range("cooling.limit_temp", s.cooling.limit_temp, 18, 32);
    order("cooling", s.cooling);
  }
  range("pv.kwp", s.pv.kwp, 0, 1000);
  range("pv.battery_kwh", s.pv.battery_kwh, 0, 1000);
  order("pv", s.pv);
  s.other.forEach((x, i) => {
    const p = `other.${i}`;
    if (!x.name.trim()) e[`${p}.name`] = t("household.err.name");
    // with a Home Assistant sensor the yearly value is computed from its measurements
    if (!x.kwh_year && !x.watt && !x.ha_entity) e[`${p}.kwh_year`] = t("household.err.kwh_or_power");
    range(`${p}.kwh_year`, x.kwh_year, 0, null);
    range(`${p}.watt`, x.watt, 0, null);
    range(`${p}.hours_per_day`, x.hours_per_day, 0, 24);
    order(p, x);
  });
  return e;
}

/** setup key of each section id (the ids are the setup keys; "weather" has none) */
export const SECTION_KEY: Record<string, keyof SetupV2> = {
  household: "household",
  heating: "heating",
  hot_water: "hot_water",
  pool: "pool",
  ev: "ev",
  cooling: "cooling",
  pv: "pv",
  other: "other",
};

const PYDANTIC: Record<string, (ctx: Record<string, unknown>) => string> = {
  less_than_equal: (c) => t("household.err.at_most", { max: fmtNumber(Number(c.le)) }),
  less_than: (c) => t("household.err.less_than", { max: fmtNumber(Number(c.lt)) }),
  greater_than_equal: (c) => t("household.err.at_least", { min: fmtNumber(Number(c.ge)) }),
  greater_than: (c) => t("household.err.greater_than", { min: fmtNumber(Number(c.gt)) }),
  missing: () => t("household.err.missing"),
  float_parsing: () => t("household.err.not_number"),
  int_parsing: () => t("household.err.not_integer"),
};

/**
 * 422 error of PUT /setup or POST /setup/preview → errors by path ("heating.1.room_temp").
 * Messages without a field go to "_" (or "<section>" when they name one, e.g. the `path` param
 * "heating.type" of household.unknown_value).
 */
export function serverErrors(error: ApiError): Errors {
  const e: Errors = {};
  const detail = error.detail;
  if (typeof detail === "string") {
    const path = typeof error.params?.path === "string" ? error.params.path : (/^([a-z_]+)\.[a-z_]+:/.exec(detail)?.[1] ?? null);
    // error.message is already translated via the message code (see api/client.ts)
    e[path ? path.split(".")[0]! : "_"] = error.message;
  } else if (Array.isArray(detail)) {
    for (const d of detail as { loc?: (string | number)[]; msg?: string; type?: string; ctx?: Record<string, unknown> }[]) {
      const loc = (d.loc ?? []).filter((l) => l !== "body" && l !== "setup");
      const msg = (d.type && PYDANTIC[d.type]?.(d.ctx ?? {})) || d.msg || t("household.err.invalid");
      e[loc.length ? loc.join(".") : "_"] = msg;
    }
  }
  return e;
}

/** Errors of one section (by setup key prefix). */
export const sectionErrors = (errors: Errors, key: string) => Object.keys(errors).filter((k) => k === key || k.startsWith(`${key}.`));

/* ---------- consumer groups (breakdown keys) ---------- */

/** key prefix → plain name, colour slot (fixed order = stack order) */
const group = (id: string, slot: number) => ({
  slot,
  get name() {
    return tx(`household.group.${id}`, undefined, id);
  },
});
export const CONSUMER_GROUPS: Record<string, { readonly name: string; slot: number }> = {
  household: group("household", 1),
  heating: group("heating", 2),
  hp_cooling: group("hp_cooling", 3),
  air_conditioning: group("air_conditioning", 3),
  hot_water: group("hot_water", 4),
  pool: group("pool", 5),
  ev: group("ev", 6),
  other: group("other", 7),
  submeter: group("submeter", 8),
  pv: group("pv", 0),
  rest: group("rest", 9),
};
export const groupOf = (key: string) => key.split(":")[0]!;
export const slotOf = (key: string) => CONSUMER_GROUPS[groupOf(key)]?.slot ?? 9;

type LabelledItem = Pick<BreakdownItem, "key" | "label" | "label_code" | "label_params">;

/** Translated label of a breakdown item or model factor from the backend. */
export const itemLabel = (b: Pick<BreakdownItem, "label" | "label_code" | "label_params">) => tField(b.label, b.label_code, b.label_params);

/** Short name of a breakdown item for sentences: "Instantaneous water heater", "Family car", "Pool". */
export function shortLabel(b: LabelledItem): string {
  const g = groupOf(b.key);
  // backend label "Hot water: via the heating"
  if (g === "hot_water" && b.label_params?.type === "heating") return t("household.short.hot_water_heating");
  const label = itemLabel(b);
  const i = label.indexOf(": ");
  return i >= 0 ? label.slice(i + 2) : label;
}

/* ---------- plain sentences for the calibrated model ---------- */

/** section of the setup page that holds the details behind a consumer key */
export const SECTION_OF_GROUP: Record<string, string> = {
  household: "household",
  heating: "heating",
  hp_cooling: "heating",
  hot_water: "hot_water",
  pool: "pool",
  ev: "ev",
  air_conditioning: "cooling",
  pv: "pv",
  other: "other",
};

/**
 * "Base load 42 % higher than the average for 2 people" – only for factors clearly away
 * from 1 (below 0.85 or above 1.15); null otherwise.
 */
export function factorSentence(f: LabelledItem & { factor: number }, setup: SetupV2 | undefined): string | null {
  const g = groupOf(f.key);
  if (g === "submeter" || g === "rest") return null;
  if (f.factor >= 0.85 && f.factor <= 1.15) return null;
  const label = itemLabel(f);
  // heating and hot water are named by their group ("Heating" instead of "Heating: air heat pump")
  const name = g === "household" ? t("household.factor.base_load") : g === "heating" || g === "hot_water" ? CONSUMER_GROUPS[g]!.name : label;
  if (f.factor <= 0.21) return t("household.factor.hidden", { name });
  if (f.factor >= 3.9) return t("household.factor.multiple", { name });
  const pct = fmtPercent(Math.round(Math.abs(f.factor - 1) * 100), 0);
  const dir = f.factor > 1 ? "more" : "less";
  const idx = Number(f.key.split(":")[1] ?? 0);
  const persons = setup?.household.persons ?? 2;
  switch (g) {
    case "household":
      return setup?.household.kwh_year ? t("household.factor.base_own", { pct, dir }) : t("household.factor.base_avg", { pct, dir, persons });
    case "heating": {
      const h = setup?.heating[idx];
      if (!h) return t("household.factor.heating", { pct, dir });
      const src = heatDemandKwhM2(h).source;
      if (src === "certificate") return t("household.factor.heating_certificate", { pct, dir });
      if (src === "standard") return t("household.factor.heating_standard", { pct, dir, standard: h.standard ?? "" });
      if (src === "build_year") return t("household.factor.heating_year", { pct, dir, year: h.build_year });
      return t("household.factor.heating_default", { pct, dir });
    }
    case "hot_water": {
      const w = setup?.hot_water[idx];
      return w?.litres_per_person
        ? t("household.factor.hot_water_litres", { pct, dir, persons, litres: fmtNumber(w.litres_per_person, 0) })
        : t("household.factor.hot_water_usage", { pct, dir, persons, usage: w?.usage ?? "normal" });
    }
    case "ev":
      return t("household.factor.ev", { name: label, pct, dir });
    case "pv":
      return t("household.factor.pv", { pct, dir });
    case "other":
      return t("household.factor.other", { name: label, pct, dir });
    default:
      return t("household.factor.default", { name, pct, dir });
  }
}

/** Accuracy of the daily forecast in % (100 − mean deviation per day relative to the mean day), or null. */
export function forecastAccuracy(m: { mae: number | null; mean_per_day?: number | null }): number | null {
  if (m.mae === null || !m.mean_per_day || m.mean_per_day <= 0) return null;
  return Math.max(0, Math.min(100, Math.round((1 - m.mae / m.mean_per_day) * 100)));
}

/** "Forecast accuracy 80 % · about 1.8 kWh difference per day" */
export function qualityText(m: { mae: number | null; mean_per_day?: number | null; days: number }, unit: string): string {
  if (m.days < 14 || m.mae === null) return t("household.quality.too_few");
  const value = `${fmtNumber(m.mae, m.mae >= 10 ? 0 : 1)} ${unit}`.trim();
  const pct = forecastAccuracy(m);
  if (pct === null) return t("household.quality.difference", { value });
  return t(pct >= 60 ? "household.quality.accuracy" : "household.quality.accuracy_low", { pct: fmtPercent(pct, 0), value });
}
