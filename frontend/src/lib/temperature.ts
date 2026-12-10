// Temperatures are stored and computed in °C; properties in a Fahrenheit country show °F
// (the country profiles' "temperature" setting, backend domain/countries.py).

import { currentRegion } from "../i18n";
import { fmtNumber } from "./format";

/** Countries and territories that use °F in daily life. */
const FAHRENHEIT = new Set(["US", "PR", "GU", "VI", "AS", "MP", "UM", "LR", "BS", "BZ", "KY", "PW", "FM", "MH"]);

/** Whether the current property's country shows temperatures in °F. */
export const fahrenheit = (): boolean => FAHRENHEIT.has(currentRegion() ?? "");

/** "°C" or "°F" */
export const tempUnit = (): string => (fahrenheit() ? "°F" : "°C");

/** A temperature in °C in the display unit. */
export const toTempDisplay = (c: number): number => (fahrenheit() ? (c * 9) / 5 + 32 : c);

/** A temperature typed in the display unit, in °C. */
export const fromTempDisplay = (v: number): number => (fahrenheit() ? ((v - 32) * 5) / 9 : v);

/** A temperature difference in K in the display unit. */
export const deltaToDisplay = (d: number): number => (fahrenheit() ? (d * 9) / 5 : d);

/** "45 °C" / "113 °F" for round reference values (flow, hot water). */
export const fmtTempRound = (c: number): string => `${fmtNumber(Math.round(toTempDisplay(c)), 0)} ${tempUnit()}`;

/** "1,8 °C" for the size of a difference, without a sign. */
export const fmtTempDiff = (d: number): string => `${fmtNumber(deltaToDisplay(d), 1)} ${tempUnit()}`;
