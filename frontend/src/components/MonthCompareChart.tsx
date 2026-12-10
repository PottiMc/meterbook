import { useId, type KeyboardEvent } from "react";
import { MONTHS_LONG, MONTHS_SHORT } from "../lib/kinds";
import { fmtNumber } from "../lib/format";
import { toTempDisplay } from "../lib/temperature";
import { axisText, barPath, HatchDef, niceScale, tempScale, useWidth } from "./charts";
import { t } from "../i18n";

export interface MonthDatum {
  /** measured part */
  measured: number;
  /** estimated rest (forecast) */
  forecast: number;
  /** projected costs of the month, null = unknown / no costs */
  costs: number | null;
  /** heatmap state: actual | partial | forecast */
  state: string;
}

export const monthTotal = (d: MonthDatum | null | undefined) => (d ? d.measured + d.forecast : null);

interface Props {
  year: number;
  cur: (MonthDatum | null)[];
  prev: (MonthDatum | null)[];
  color: string;
  unit: string;
  selected: number;
  onSelect: (month: number) => void;
  /** index of the running month when `year` is the current year */
  currentMonth: number | null;
  /** optional overlay: mean outdoor temperature per month (°C) and whether it is estimated */
  temps?: { t: number | null; est: boolean }[];
}

const H = 216;
const PAD0 = { top: 12, right: 2, bottom: 26, left: 34 };

/**
 * Grouped bars per month: previous year muted, selected year in the kind colour, forecast
 * parts hatched with a dashed outline. Tap/hover/arrow keys select a month.
 */
export function MonthCompareChart({ year, cur, prev, color, unit, selected, onSelect, currentMonth, temps }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const tempValues = (temps ?? []).map((x) => x.t).filter((v): v is number => v !== null);
  const overlay = tempValues.length > 1;
  const PAD = overlay ? { ...PAD0, right: 28 } : PAD0;
  const uid = useId().replace(/:/g, "");
  const hatch = `mc-h-${uid}`;
  const totals = [...cur, ...prev].map((d) => monthTotal(d) ?? 0);
  const { max, step } = niceScale(Math.max(...totals, 0));
  const plotW = Math.max(120, width - PAD.left - PAD.right);
  const slot = plotW / 12;
  const base = H - PAD.bottom;
  const y = (v: number) => base - (v / max) * (base - PAD.top);
  const groupW = Math.min(slot * 0.8, 44);
  const gap = Math.max(1.5, groupW * 0.08);
  const bw = (groupW - gap) / 2;
  const short = width < 430;
  const ticks: number[] = [];
  for (let v = step; v <= max + 1e-9; v += step) ticks.push(v);

  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowRight") onSelect(Math.min(11, selected + 1));
    else if (e.key === "ArrowLeft") onSelect(Math.max(0, selected - 1));
    else return;
    e.preventDefault();
  };

  return (
    <div className="mc" ref={ref}>
      <svg
        width={width}
        height={H}
        viewBox={`0 0 ${width} ${H}`}
        role="group"
        tabIndex={0}
        aria-label={t("app.chart.month_compare_aria", { year, prevYear: year - 1, unit })}
        onKeyDown={onKey}
      >
        <defs>
          <HatchDef id={hatch} color={color} />
        </defs>
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={PAD.left} x2={width - PAD.right} y1={y(tick)} y2={y(tick)} className="ch-grid" />
            <text x={PAD.left - 6} y={y(tick) + 3.5} className="ch-axis" textAnchor="end">
              {axisText(tick)}
            </text>
          </g>
        ))}
        <line x1={PAD.left} x2={width - PAD.right} y1={base} y2={base} className="ch-base" />
        {Array.from({ length: 12 }, (_, i) => {
          const x0 = PAD.left + i * slot;
          const gx = x0 + (slot - groupW) / 2;
          const p = prev[i];
          const c = cur[i];
          const pTotal = monthTotal(p);
          const isSel = i === selected;
          const isNow = i === currentMonth;
          const label = t("app.chart.month_year", { month: MONTHS_LONG[i], year });
          return (
            <g key={i} className={`mc-month ${isSel ? "is-selected" : ""}`}>
              {isSel && <rect x={x0 + 1} y={PAD.top - 6} width={slot - 2} height={H - PAD.top + 5} rx={10} className="mc-sel" />}
              {p && pTotal !== null && pTotal > 0 && (
                <path d={barPath(gx, y(pTotal), bw, base, 4)} className={`mc-prev ${p.state === "forecast" ? "is-est" : ""}`} />
              )}
              {c && c.measured > 0 && (
                <path d={barPath(gx + bw + gap, y(c.measured), bw, base, c.forecast > 0 ? 0 : 4)} style={{ fill: color }} />
              )}
              {c && c.forecast > 0 && (
                <path
                  d={barPath(gx + bw + gap, y(c.measured + c.forecast), bw, y(c.measured) + (c.measured > 0 ? 0.5 : 0), 4)}
                  fill={`url(#${hatch})`}
                  style={{ stroke: color }}
                  strokeWidth="1.2"
                  strokeDasharray="3 2.5"
                />
              )}
              <text x={x0 + slot / 2} y={H - 8} textAnchor="middle" className={`ch-month ${isSel ? "is-selected" : ""} ${isNow ? "is-now" : ""}`}>
                {short ? MONTHS_SHORT[i]![0] : MONTHS_SHORT[i]}
              </text>
              {isNow && <circle cx={x0 + slot / 2} cy={H - 2.5} r="2" style={{ fill: color }} />}
              <rect
                x={x0}
                y={0}
                width={slot}
                height={H}
                className="ch-hit"
                onPointerEnter={(e) => {
                  if (e.pointerType === "mouse") onSelect(i);
                }}
                onClick={() => onSelect(i)}
              >
                <title>{label}</title>
              </rect>
            </g>
          );
        })}
        {overlay && <TempOverlay temps={temps!} values={tempValues} x={(i) => PAD.left + i * slot + slot / 2} top={PAD.top} base={base} right={width - PAD.right} />}
      </svg>
    </div>
  );
}

/** Thin temperature line over the bars with its own temperature axis on the right. */
function TempOverlay({ temps: tempsC, values: valuesC, x, top, base, right }: { temps: { t: number | null; est: boolean }[]; values: number[]; x: (i: number) => number; top: number; base: number; right: number }) {
  // drawn in the property's unit (°C or °F)
  const temps = tempsC.map((p) => ({ ...p, t: p.t === null ? null : toTempDisplay(p.t) }));
  const values = valuesC.map(toTempDisplay);
  const { min, max, step } = tempScale(values);
  const y = (v: number) => base - ((v - min) / (max - min)) * (base - top);
  const ticks: number[] = [];
  for (let v = min; v <= max + 1e-9; v += step) ticks.push(v);
  const segs: { d: string; est: boolean }[] = [];
  for (let i = 1; i < temps.length; i++) {
    const a = temps[i - 1]!.t;
    const b = temps[i]!.t;
    if (a === null || b === null) continue;
    segs.push({ d: `M${x(i - 1).toFixed(1)} ${y(a).toFixed(1)}L${x(i).toFixed(1)} ${y(b).toFixed(1)}`, est: temps[i]!.est });
  }
  return (
    <g className="mc-temp" aria-hidden="true">
      {ticks.map((tick) => (
        <text key={tick} x={right + 4} y={y(tick) + 3.5} className="ch-axis mc-temp-axis">
          {fmtNumber(tick, 0)}°
        </text>
      ))}
      {segs.map((s, i) => (
        <path key={i} d={s.d} className={`mc-temp-line ${s.est ? "is-est" : ""}`} />
      ))}
      {temps.map((p, i) => (p.t === null ? null : <circle key={i} cx={x(i)} cy={y(p.t)} r="2.4" className={`mc-temp-dot ${p.est ? "is-est" : ""}`} />))}
    </g>
  );
}
