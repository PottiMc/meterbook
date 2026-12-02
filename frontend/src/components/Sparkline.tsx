import type { HeatmapYear } from "../api/types";
import { fmtAmount } from "../lib/format";
import { t } from "../i18n";

// Tiny cumulative year chart for the overview cards: this year solid, forecast dashed,
// last year as a thin grey line. Pure SVG, drawn at its CSS pixel size.

const isLeap = (y: number) => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;

/** Day offset (0-based) at the start of each month, plus the year length at index 12. */
function monthStarts(year: number): number[] {
  const len = [31, isLeap(year) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  const out = [0];
  for (const l of len) out.push(out[out.length - 1]! + l);
  return out;
}

/** "2026-11-26T…" -> day of year (end of that day) */
function dayOfYear(iso: string, year: number): number {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (y !== year) return y! < year ? 0 : monthStarts(year)[12]!;
  return monthStarts(year)[m! - 1]! + d!;
}

type Pt = [number, number]; // [day, cumulative]

function cumulative(y: HeatmapYear): Pt[] {
  const starts = monthStarts(y.year);
  const first = y.months.findIndex((m) => m.value !== null && m.state !== "none");
  if (first < 0) return [];
  const pts: Pt[] = [[starts[first]!, 0]];
  let sum = 0;
  for (let i = first; i < 12; i++) {
    const m = y.months[i]!;
    if (m.value === null || m.state === "none") break;
    sum += m.value;
    pts.push([starts[i + 1]!, sum]);
  }
  return pts;
}

export interface SparklineProps {
  /** unique per meter (gradient id) */
  id: number;
  /** this year's months (value + state) */
  cur: HeatmapYear | undefined;
  /** last year's months */
  prev: HeatmapYear | undefined;
  year: number;
  measured: number;
  projected: number;
  /** last reading (ISO) – where measured turns into forecast; null: today */
  splitAt: string | null;
  today: string;
  color: string;
  unit: string;
  width?: number;
  height?: number;
}

export function Sparkline({ id, cur, prev, year, measured, projected, splitAt, today, color, unit, width = 88, height = 36 }: SparklineProps) {
  const W = width;
  const H = height;
  if (!cur) return <span className="sparkline is-empty" style={{ width: W, height: H }} aria-hidden="true" />;

  const starts = monthStarts(year);
  const yearLen = starts[12]!;
  const prevPts = prev ? cumulative(prev).map(([d, v]): Pt => [(d / monthStarts(year - 1)[12]!) * yearLen, v]) : [];
  const first = cur.months.findIndex((m) => m.value !== null && m.state !== "none");
  if (first < 0) return <span className="sparkline is-empty" style={{ width: W, height: H }} aria-hidden="true" />;

  const todayDay = dayOfYear(today, year);
  const split = Math.max(Math.min(splitAt ? dayOfYear(splitAt, year) : todayDay, todayDay), starts[first]!);
  let splitMonth = 11;
  for (let i = 0; i < 12; i++) {
    if (split < starts[i + 1]!) {
      splitMonth = i;
      break;
    }
  }
  const solid: Pt[] = [[starts[first]!, 0]];
  let sum = 0;
  for (let i = first; i < splitMonth; i++) {
    sum += cur.months[i]!.value ?? 0;
    solid.push([starts[i + 1]!, sum]);
  }
  const measuredY = Math.max(sum, measured);
  solid.push([split, measuredY]);

  const dashed: Pt[] = [[split, measuredY]];
  let fsum = sum;
  for (let i = splitMonth; i < 12; i++) {
    const m = cur.months[i]!;
    if (m.value === null || m.state === "none") break;
    fsum += m.value;
    if (starts[i + 1]! > split) dashed.push([starts[i + 1]!, Math.max(fsum, measuredY)]);
  }
  const hasForecast = dashed.length > 1 && projected - measured > 0.0001;
  if (hasForecast) dashed[dashed.length - 1] = [dashed[dashed.length - 1]![0], projected];

  const prevEnd = prevPts[prevPts.length - 1]?.[1] ?? 0;
  const yMax = Math.max(1e-9, hasForecast ? projected : measuredY, prevEnd) * 1.06;
  const pad = 2.5;
  const x = (d: number) => pad + (d / yearLen) * (W - 2 * pad);
  const y = (v: number) => H - pad - (v / yMax) * (H - 2 * pad);
  const line = (pts: Pt[]) => pts.map(([d, v], i) => `${i ? "L" : "M"}${x(d).toFixed(1)} ${y(v).toFixed(1)}`).join("");
  const area = `${line(solid)}L${x(split).toFixed(1)} ${H}L${x(solid[0]![0]).toFixed(1)} ${H}Z`;
  const gid = `sp-${id}-${W}`;
  const desc = t("app.sparkline.desc", {
    year,
    measured: `${fmtAmount(measured)} ${unit}`.trim(),
    forecast: hasForecast ? "yes" : "no",
    projected: `${fmtAmount(projected)} ${unit}`.trim(),
    prev: prevPts.length ? "yes" : "no",
    prevYear: year - 1,
    prevValue: `${fmtAmount(prevEnd)} ${unit}`.trim(),
  });

  return (
    <svg className="sparkline" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={desc}>
      <defs>
        <linearGradient id={gid} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" style={{ stopColor: color }} stopOpacity="0.22" />
          <stop offset="1" style={{ stopColor: color }} stopOpacity="0" />
        </linearGradient>
      </defs>
      {prevPts.length > 1 && <path d={line(prevPts)} className="sp-prev" />}
      <path d={area} fill={`url(#${gid})`} />
      {hasForecast && <path d={line(dashed)} className="sp-forecast" style={{ stroke: color }} />}
      <path d={line(solid)} className="sp-cur" style={{ stroke: color }} />
      <circle cx={x(split)} cy={y(measuredY)} r="2.4" style={{ fill: color }} className="sp-dot" />
    </svg>
  );
}

/** Ratio meters: twelve tiny bars of this year's monthly values. */
export function MiniBars({ cur, color, width = 88, height = 36 }: { cur: HeatmapYear | undefined; color: string; width?: number; height?: number }) {
  if (!cur) return <span className="sparkline is-empty" style={{ width, height }} aria-hidden="true" />;
  const max = Math.max(1e-9, ...cur.months.map((m) => m.value ?? 0));
  const slot = width / 12;
  return (
    <svg className="sparkline" width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      {cur.months.map((m, i) => {
        if (m.value === null || m.state === "none") return null;
        const h = Math.max(1.5, (m.value / max) * (height - 4));
        const est = m.state !== "actual";
        return <rect key={i} x={i * slot + slot * 0.18} y={height - h} width={slot * 0.64} height={h} rx="1.5" style={{ fill: color }} fillOpacity={est ? 0.35 : 0.9} />;
      })}
    </svg>
  );
}
