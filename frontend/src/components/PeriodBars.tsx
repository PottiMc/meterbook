import { useId, type KeyboardEvent } from "react";
import { axisText, barPath, HatchDef, niceScale, useWidth } from "./charts";
import { t } from "../i18n";

export interface PeriodBar {
  key: string;
  /** axis label (short) */
  label: string;
  /** full label for screen readers / tooltips */
  title: string;
  measured: number;
  forecast: number;
  /** measured but the period is not finished (no forecast): drawn lighter */
  partial?: boolean;
}

const H = 200;
const PAD = { top: 12, right: 2, bottom: 26, left: 34 };

/** One bar per period (week, year, contract …); forecast part hatched. */
export function PeriodBars({
  bars,
  selected,
  onSelect,
  color,
  label,
}: {
  bars: PeriodBar[];
  selected: number;
  onSelect: (i: number) => void;
  color: string;
  label: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const uid = useId().replace(/:/g, "");
  const hatch = `pb-h-${uid}`;
  const n = Math.max(bars.length, 1);
  const { max, step } = niceScale(Math.max(0, ...bars.map((b) => b.measured + b.forecast)));
  const plotW = Math.max(120, width - PAD.left - PAD.right);
  const slot = plotW / n;
  const bw = Math.min(slot * 0.62, 40);
  const base = H - PAD.bottom;
  const y = (v: number) => base - (v / max) * (base - PAD.top);
  const ticks: number[] = [];
  for (let v = step; v <= max + 1e-9; v += step) ticks.push(v);
  // thin out axis labels when they would collide (~34 px per label)
  const every = Math.max(1, Math.ceil(36 / slot));

  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowRight") onSelect(Math.min(bars.length - 1, selected + 1));
    else if (e.key === "ArrowLeft") onSelect(Math.max(0, selected - 1));
    else return;
    e.preventDefault();
  };

  return (
    <div className="mc" ref={ref}>
      <svg width={width} height={H} viewBox={`0 0 ${width} ${H}`} role="group" tabIndex={0} aria-label={t("app.chart.period_aria", { label })} onKeyDown={onKey}>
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
        {bars.map((b, i) => {
          const x0 = PAD.left + i * slot;
          const bx = x0 + (slot - bw) / 2;
          const isSel = i === selected;
          const showLabel = (bars.length - 1 - i) % every === 0;
          return (
            <g key={b.key}>
              {isSel && <rect x={x0 + 1} y={PAD.top - 6} width={slot - 2} height={H - PAD.top + 5} rx={10} className="mc-sel" />}
              {b.measured > 0 && (
                <path d={barPath(bx, y(b.measured), bw, base, b.forecast > 0 ? 0 : 5)} style={{ fill: color }} fillOpacity={b.partial ? 0.55 : 1} />
              )}
              {b.forecast > 0 && (
                <path
                  d={barPath(bx, y(b.measured + b.forecast), bw, y(b.measured) + (b.measured > 0 ? 0.5 : 0), 5)}
                  fill={`url(#${hatch})`}
                  style={{ stroke: color }}
                  strokeWidth="1.2"
                  strokeDasharray="3 2.5"
                />
              )}
              {showLabel && (
                <text x={x0 + slot / 2} y={H - 8} textAnchor="middle" className={`ch-month ${isSel ? "is-selected" : ""}`}>
                  {b.label}
                </text>
              )}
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
                <title>{b.title}</title>
              </rect>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
