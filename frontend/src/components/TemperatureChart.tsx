import type { KeyboardEvent } from "react";
import type { WeatherPoint } from "../api/types";
import { t } from "../i18n";
import { fmtMonthYear } from "../lib/format";
import { MONTHS_SHORT } from "../lib/kinds";
import { toTempDisplay } from "../lib/temperature";
import { tempScale, useWidth } from "./charts";

const H = 200;
const PAD = { top: 14, right: 6, bottom: 26, left: 34 };

const estimated = (p: WeatherPoint | undefined) => !!p && p.kind !== "measured";

/**
 * Monthly mean temperature of one year (solid; forecast or normal months dashed with hollow dots)
 * against the long-term normal (grey dashed). Tap/hover/arrow keys select a month.
 */
export function TemperatureChart({
  points: pointsC,
  year,
  selected,
  onSelect,
}: {
  points: (WeatherPoint | undefined)[];
  year: number;
  selected: number;
  onSelect: (i: number) => void;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  // drawn in the property's unit (°C or °F)
  const conv = (v: number | null | undefined) => (v === null || v === undefined ? v : toTempDisplay(v));
  const points = pointsC.map((p) => (p ? { ...p, t_mean: conv(p.t_mean) ?? null, t_normal: conv(p.t_normal) ?? null } : p));
  const values = points.flatMap((p) => [p?.t_mean, p?.t_normal]).filter((v): v is number => v !== null && v !== undefined);
  const { min, max, step } = tempScale(values);
  const plotW = Math.max(120, width - PAD.left - PAD.right);
  const slot = plotW / 12;
  const base = H - PAD.bottom;
  const y = (v: number) => base - ((v - min) / (max - min)) * (base - PAD.top);
  const cx = (i: number) => PAD.left + i * slot + slot / 2;
  const ticks: number[] = [];
  for (let v = min; v <= max + 1e-9; v += step) ticks.push(v);
  const short = width < 430;

  // this year: solid between measured months, dashed into estimated ones
  const segs: { d: string; dashed: boolean }[] = [];
  for (let i = 1; i < 12; i++) {
    const a = points[i - 1];
    const b = points[i];
    if (a?.t_mean == null || b?.t_mean == null) continue;
    segs.push({
      d: `M${cx(i - 1).toFixed(1)} ${y(a.t_mean).toFixed(1)}L${cx(i).toFixed(1)} ${y(b.t_mean).toFixed(1)}`,
      dashed: estimated(b),
    });
  }
  const normal = points
    .map((p, i) => (p?.t_normal == null ? null : `${cx(i).toFixed(1)} ${y(p.t_normal).toFixed(1)}`))
    .reduce<string>((d, pt) => (pt === null ? d : `${d}${d ? "L" : "M"}${pt}`), "");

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
        aria-label={t("household.temp.chart_aria", { year })}
        onKeyDown={onKey}
      >
        {ticks.map((v) => (
          <g key={v}>
            <line x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} className={v === 0 && min < 0 ? "ch-base" : "ch-grid"} />
            <text x={PAD.left - 6} y={y(v) + 3.5} className="ch-axis" textAnchor="end">
              {v}°
            </text>
          </g>
        ))}
        {Array.from({ length: 12 }, (_, i) =>
          i === selected ? <rect key={i} x={PAD.left + i * slot + 1} y={PAD.top - 8} width={slot - 2} height={H - PAD.top + 7} rx={10} className="tc-sel" /> : null,
        )}
        {normal && <path d={normal} className="tc-normal" />}
        {segs.map((s, i) => (
          <path key={i} d={s.d} className={`tc-line ${s.dashed ? "is-est" : ""}`} />
        ))}
        {points.map((p, i) =>
          p?.t_mean == null ? null : (
            <circle key={i} cx={cx(i)} cy={y(p.t_mean)} r={i === selected ? 4.2 : 3} className={`tc-dot ${estimated(p) ? "is-est" : ""}`} />
          ),
        )}
        {Array.from({ length: 12 }, (_, i) => (
          <g key={i}>
            <text x={cx(i)} y={H - 8} textAnchor="middle" className={`ch-month ${i === selected ? "is-selected" : ""}`}>
              {short ? MONTHS_SHORT[i]![0] : MONTHS_SHORT[i]}
            </text>
            <rect
              x={PAD.left + i * slot}
              y={0}
              width={slot}
              height={H}
              className="ch-hit"
              onPointerEnter={(e) => {
                if (e.pointerType === "mouse") onSelect(i);
              }}
              onClick={() => onSelect(i)}
            >
              <title>{fmtMonthYear(`${year}-${String(i + 1).padStart(2, "0")}`)}</title>
            </rect>
          </g>
        ))}
      </svg>
    </div>
  );
}
