import type { ForecastMethod, MeterModelOut, StatisticsOut } from "../api/types";
import { t, tx } from "../i18n";
import { fmtNumber } from "./format";
import { deltaToDisplay, tempUnit, toTempDisplay } from "./temperature";

const METHODS = ["model", "weather", "profile", "estimate"] as const;

/** Display label of a forecast method (follows the active language). */
export const methodLabel = (m: string): string => tx(`meter.method.${m}`, undefined, m);

/** Labels per forecast method; getters, so each read follows the active language. */
export const METHOD_LABELS: Record<string, string> = Object.defineProperties(
  {} as Record<string, string>,
  Object.fromEntries(METHODS.map((m) => [m, { get: () => methodLabel(m), enumerable: true }])),
);

export interface WeatherServiceInfo {
  /** "dwd" | "open-meteo": the `service` select value of the weather texts */
  key: string;
  label: string;
  /** attribution with link target, shown under the weather data */
  credit: string;
  url: string;
}

/** The weather service a property uses (unknown or missing: the DWD). */
export function weatherService(key: string | null | undefined): WeatherServiceInfo {
  return key === "open-meteo"
    ? { key, label: "Open-Meteo", credit: "Open-Meteo.com (CC BY 4.0)", url: "https://open-meteo.com" }
    : { key: "dwd", label: t("household.weather.source_dwd"), credit: "Deutscher Wetterdienst via Bright Sky", url: "https://brightsky.dev" };
}

const n = (v: number | null | undefined, digits = 2) => fmtNumber(v, Math.abs(v ?? 0) >= 10 ? 1 : digits);

/** One line in plain language: how the forecast of a meter is computed. */
export function methodText(
  method: ForecastMethod | string | undefined,
  model: { base_load: number | null; per_degree_day: number | null; base_temp: number | null; r2: number | null; days: number | null } | null,
  unit: string,
  estimateSource?: string | null,
): string {
  if (method === "weather" && model && model.base_load !== null && model.per_degree_day !== null) {
    const u = unit ? ` ${unit}` : "";
    const parts = [
      t("meter.method_text.weather", {
        base: `${n(model.base_load)}${u}`,
        // degree days count in the display unit: per °F day is 5/9 of per °C day
        per_hdd: `${n(model.per_degree_day / deltaToDisplay(1))}${u}`,
        temp: fmtTemp(model.base_temp),
      }),
    ];
    if (model.r2 !== null) parts.push(t("meter.method_text.r2", { pct: Math.round(model.r2 * 100) }));
    if (model.days) parts.push(t("meter.method_text.days", { n: model.days }));
    return parts.join(" · ");
  }
  if (method === "model") return t("meter.method_text.model");
  if (method === "estimate") return t("meter.method_text.estimate", { basis: estimateSource ?? "household" });
  return t("meter.method_text.profile");
}

/** Model fields of the statistics answer in the shape of the forecast-model endpoint. */
export function modelOf(stats: StatisticsOut): Pick<MeterModelOut, "base_load" | "per_degree_day" | "base_temp" | "r2" | "days"> | null {
  const m = stats.weather_model;
  return m ? { base_load: m.base_load, per_degree_day: m.per_degree_day, base_temp: m.base_temp, r2: m.r2, days: m.days } : null;
}

/** "+1,8 °C" (or °F for a property in a Fahrenheit country) */
export const fmtDelta = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : "±"}${fmtNumber(deltaToDisplay(Math.abs(v)), 1)} ${tempUnit()}`;
/** "12,3 °C" (or °F) of a temperature in °C */
export const fmtTemp = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${fmtNumber(toTempDisplay(v), 1)} ${tempUnit()}`);
