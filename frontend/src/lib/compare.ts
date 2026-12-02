// One rule for "change vs. the previous year/period", so tiny bases never shout "+300 %".
//
// reference = the meter's average month (mean of the monthly values of the shown/previous year),
// scaled by days for other period lengths.
//  1. |current − previous| < max(5 % of the larger value, 3 % of the reference) → "same"
//  2. previous < 20 % of the reference → absolute difference (neutral)
//  3. otherwise the percentage
// Texts live in the component that shows the change (TrendChip), not here.

export type Change = { kind: "same" } | { kind: "abs"; diff: number } | { kind: "pct"; pct: number; diff: number };

const DAYS_PER_MONTH = 365.25 / 12;

export function compareChange(
  current: number | null | undefined,
  previous: number | null | undefined,
  reference: number | null | undefined,
): Change | null {
  if (current === null || current === undefined || previous === null || previous === undefined) return null;
  const diff = current - previous;
  const ref = reference && reference > 0 ? reference : 0;
  const tolerance = Math.max(0.05 * Math.max(Math.abs(current), Math.abs(previous)), 0.03 * ref);
  if (Math.abs(diff) < tolerance || diff === 0) return { kind: "same" };
  if ((ref > 0 && Math.abs(previous) < 0.2 * ref) || previous === 0) return { kind: "abs", diff };
  return { kind: "pct", pct: (diff / Math.abs(previous)) * 100, diff };
}

/** Mean of the monthly values that exist (null without any). */
export function averageMonth(...years: ((number | null | undefined)[] | undefined)[]): number | null {
  const values = years.flatMap((y) => (y ?? []).filter((v): v is number => v !== null && v !== undefined));
  if (values.length === 0) return null;
  return values.reduce((a, v) => a + Math.abs(v), 0) / values.length;
}

/** The average month scaled to a period of `days` days. */
export const referenceFor = (monthAvg: number | null, days: number): number | null =>
  monthAvg === null ? null : (monthAvg * days) / DAYS_PER_MONTH;
