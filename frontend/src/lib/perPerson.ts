/** Consumption per person of a water meter (needs the number of persons of the household). */

/** Litres per meter unit (m³ → 1000, l → 1); null for units that are not volumes. */
export function litresPerUnit(unit: string): number | null {
  const u = unit.trim().toLowerCase();
  if (["m³", "m3", "cbm"].includes(u)) return 1000;
  if (["l", "liter", "litre", "ltr"].includes(u)) return 1;
  return null;
}

export interface PerPerson {
  /** consumption per person in the period, in the meter unit */
  total: number;
  /** consumption per person and day, in the meter unit */
  perDay: number;
  /** litres per person and day (null if the unit is not a volume) */
  litresPerDay: number | null;
}

export function perPerson(consumption: number, days: number, persons: number | null | undefined, unit: string): PerPerson | null {
  if (!persons || persons < 1 || days <= 0) return null;
  const total = consumption / persons;
  const perDay = total / days;
  const litres = litresPerUnit(unit);
  return { total, perDay, litresPerDay: litres === null ? null : perDay * litres };
}

/** Average water use (cold and hot together) per person and day in Germany, as the household model assumes. */
export const WATER_LITRES_PER_PERSON_DE = 125;
