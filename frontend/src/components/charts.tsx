import { useLayoutEffect, useRef, useState } from "react";
import { fmtCompact, fmtNumber } from "../lib/format";

// Shared bits of the inline-SVG charts (no charting library: a few rects and paths are
// lighter than ECharts and render at the container's real pixel size, so text stays crisp).

/** Width of an element, following resizes. */
export function useWidth<T extends HTMLElement>(fallback = 340) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    setWidth(el.clientWidth || fallback);
    const ro = new ResizeObserver(([entry]) => {
      const w = Math.round(entry?.contentRect.width ?? 0);
      if (w > 0) setWidth(w);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [fallback]);
  return [ref, width] as const;
}

/** Bar with rounded top corners only (y = top edge, base = bottom edge). */
export function barPath(x: number, y: number, w: number, base: number, r = 4): string {
  const h = base - y;
  if (h <= 0.5 || w <= 0) return "";
  const rr = Math.min(r, w / 2, h);
  return (
    `M${x.toFixed(1)} ${base.toFixed(1)}V${(y + rr).toFixed(1)}` +
    `Q${x.toFixed(1)} ${y.toFixed(1)} ${(x + rr).toFixed(1)} ${y.toFixed(1)}` +
    `H${(x + w - rr).toFixed(1)}Q${(x + w).toFixed(1)} ${y.toFixed(1)} ${(x + w).toFixed(1)} ${(y + rr).toFixed(1)}` +
    `V${base.toFixed(1)}Z`
  );
}

/** Diagonal hatching in the kind colour for forecast parts. */
export function HatchDef({ id, color }: { id: string; color: string }) {
  return (
    <pattern id={id} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="6" height="6" style={{ fill: color }} fillOpacity="0.16" />
      <line x1="0" y1="0" x2="0" y2="6" style={{ stroke: color }} strokeOpacity="0.7" strokeWidth="2" />
    </pattern>
  );
}

/** "Nice" axis maximum and step for ~3 grid lines. */
export function niceScale(max: number, lines = 3): { max: number; step: number } {
  if (!(max > 0)) return { max: 1, step: 1 / lines };
  const raw = max / lines;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const norm = raw / mag;
  const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10) * mag;
  return { max: step * Math.ceil(max / step), step };
}

/** Compact axis label in the UI locale: 1200 -> "1,2k" (de) / "1.2k" (en). */
export function axisText(v: number): string {
  if (Math.abs(v) >= 10000) return `${fmtNumber(Math.round(v / 1000), 0)}k`;
  return fmtCompact(v);
}

/** Axis range for temperatures (may be negative): nice 5-degree steps. */
export function tempScale(values: number[]): { min: number; max: number; step: number } {
  if (values.length === 0) return { min: 0, max: 20, step: 5 };
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const step = hi - lo > 24 ? 10 : 5;
  const min = Math.floor(Math.min(lo, 0) / step) * step;
  const max = Math.max(min + step, Math.ceil(hi / step) * step);
  return { min, max, step };
}
