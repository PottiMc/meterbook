import { useMemo, useState, type CSSProperties } from "react";
import type { HeatmapMonth, HeatmapOut } from "../api/types";
import { fmtAmount, fmtNumber } from "../lib/format";
import { isLightColor, MONTHS_LONG, MONTHS_SHORT } from "../lib/kinds";
import { t, tx } from "../i18n";

const DEFAULT_YEARS = 5;

/** Text for a month state (actual, partial, forecast, none); unknown states show as they are. */
const stateText = (state: string): string => tx(`app.heatmap.state.${state}`, undefined, state);

interface Active {
  year: number;
  month: number;
  value: number | null;
  state: string;
}

/** Short cell label: whole numbers from 10 up, one decimal below. */
function cellText(v: number): string {
  const abs = Math.abs(v);
  if (abs >= 10000) return `${fmtNumber(Math.trunc(v / 1000), 0)}k`;
  return abs >= 10 ? fmtAmount(Math.round(v)) : fmtAmount(Math.round(v * 10) / 10);
}

/**
 * Months × years grid. Colour intensity scales with consumption relative to the largest month
 * shown; forecast months are striped, partially measured months half striped, empty months dashed.
 * Newest year on top.
 */
/** `ratio`: values are ratios per month (e.g. a coefficient of performance) – no yearly sum. */
export function Heatmap({ data, color, ratio = false }: { data: HeatmapOut; color: string; ratio?: boolean }) {
  const [all, setAll] = useState(false);
  const [active, setActive] = useState<Active | null>(null);

  const years = useMemo(() => [...data.years].reverse(), [data.years]);
  const shown = all ? years : years.slice(0, DEFAULT_YEARS);
  // colour domain from the 5th to the 95th percentile: single outlier months don't wash out
  // the other cells, and typical months still differ visibly
  const [lo, hi] = useMemo(() => {
    const values = shown.flatMap((y) => y.months.map((c) => c.value)).filter((v): v is number => v !== null);
    if (values.length === 0) return [0, 1];
    values.sort((a, b) => a - b);
    const at = (q: number) => values[Math.min(values.length - 1, Math.floor(values.length * q))]!;
    const low = Math.max(0, at(0.05));
    const high = at(0.95);
    return high > low ? [low, high] : [0, high || 1];
  }, [shown]);

  if (years.length === 0) return null;

  const cellStyle = (c: HeatmapMonth): CSSProperties => {
    if (c.value === null || c.state === "none") return {};
    const share = Math.min(1, Math.max(0, (c.value - lo) / (hi - lo)));
    // 14 % floor so small months stay visible; strong cells get a contrasting text colour (CSS: --hm-ink)
    return { ["--t" as string]: `${Math.round(14 + share * 80)}%`, color: share > 0.62 ? "var(--hm-ink)" : undefined };
  };
  const label = (y: number, c: HeatmapMonth) =>
    c.value === null
      ? t("app.heatmap.cell_empty", { month: MONTHS_LONG[c.month - 1], year: y })
      : t("app.heatmap.cell", { month: MONTHS_LONG[c.month - 1], year: y, value: `${fmtAmount(c.value)} ${data.unit}`.trim(), state: stateText(c.state) });

  return (
    <div className={`heatmap-wrap ${isLightColor(color) ? "is-light-kind" : ""}`} style={{ ["--kind" as string]: color }}>
      <div className={`heatmap ${ratio ? "no-total" : ""}`} role="group" aria-label={ratio ? t("app.heatmap.aria_ratio") : t("app.heatmap.aria_consumption", { unit: data.unit })}>
        <div className="hm-row hm-head">
          <span className="hm-year">
            <span className="sr-only">{t("common.period.year")}</span>
          </span>
          {MONTHS_SHORT.map((m) => (
            <span key={m} className="hm-month">
              <span className="hm-month-long">{m}</span>
              <span className="hm-month-short" aria-hidden="true">
                {m[0]}
              </span>
            </span>
          ))}
          {!ratio && <span className="hm-total">Σ {data.unit}</span>}
        </div>
        {shown.map((y) => {
          const estimated = y.months.some((c) => c.state === "forecast" || c.state === "partial");
          return (
            <div key={y.year} className="hm-row">
              <span className="hm-year">
                {y.year}
              </span>
              {y.months.map((c) => {
                const isActive = active?.year === y.year && active.month === c.month;
                const set = () => setActive({ year: y.year, month: c.month, value: c.value, state: c.state });
                return (
                  <button
                    key={c.month}
                    type="button"
                   
                    className={`hm-cell hm-${c.value === null ? "none" : c.state} ${isActive ? "is-active" : ""}`}
                    style={cellStyle(c)}
                    title={label(y.year, c)}
                    aria-label={label(y.year, c)}
                    onMouseEnter={set}
                    onFocus={set}
                    onClick={set}
                  >
                    {c.value !== null && <span className="hm-value">{cellText(c.value)}</span>}
                  </button>
                );
              })}
              {!ratio && (
                <span className={`hm-total ${estimated ? "is-estimated" : ""}`}>
                  {y.total === null ? "–" : `${estimated ? "≈" : ""}${fmtAmount(y.total)}`}
                </span>
              )}
            </div>
          );
        })}
      </div>

      <p className="hm-readout" aria-live="polite">
        {active ? (
          <>
            <strong>
              {t("app.chart.month_year", { month: MONTHS_LONG[active.month - 1], year: active.year })}
            </strong>
            {": "}
            {active.value === null ? (
              t("common.no_data")
            ) : (
              <>
                {fmtAmount(active.value)} {data.unit} <span className="muted">· {stateText(active.state)}</span>
              </>
            )}
          </>
        ) : (
          <span className="muted">{t("app.heatmap.hint")}</span>
        )}
      </p>

      <div className="hm-foot">
        <ul className="hm-legend" aria-label={t("app.heatmap.legend")}>
          <li>
            <span className="hm-swatch hm-scale" /> {t("app.heatmap.legend_scale")}
          </li>
          <li>
            <span className="hm-swatch hm-partial" style={{ ["--t" as string]: "55%" }} /> {t("app.heatmap.legend_partial")}
          </li>
          <li>
            <span className="hm-swatch hm-forecast" style={{ ["--t" as string]: "55%" }} /> {t("common.forecast")}
          </li>
          <li>
            <span className="hm-swatch hm-none" /> {t("common.no_data")}
          </li>
        </ul>
        {years.length > DEFAULT_YEARS && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAll((a) => !a)} aria-pressed={all}>
            {all ? t("app.heatmap.last_years", { n: DEFAULT_YEARS }) : t("app.heatmap.all_years", { n: years.length })}
          </button>
        )}
      </div>
    </div>
  );
}
