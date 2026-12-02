import type { ReactNode } from "react";
import type { MeterImpact } from "../../api/types";
import { Icon, KindBadge } from "../../components/Icon";
import { t } from "../../i18n";
import { fmtNumber } from "../../lib/format";
import { CONSUMER_GROUPS, groupOf, shortLabel } from "../../lib/household";
import { isFeedIn, meterLook } from "../../lib/kinds";
import { METHOD_LABELS } from "../../lib/setup";

const amount = (v: number, unit: string) => `${fmtNumber(v, Math.abs(v) >= 100 ? 0 : 1)} ${unit}`;
const signed = (v: number, unit: string) => `${v > 0 ? "+" : "−"}${amount(Math.abs(v), unit)}`;

export interface ImpactRow {
  meter: MeterImpact;
  delta: number | null;
  /** biggest changes by consumer group: "Durchlauferhitzer +420" */
  changes: { group: string; name: string; delta: number }[];
}

/** Rows to show: the preview where there is one, with deltas against the saved setup. */
export function impactRows(saved: MeterImpact[] | undefined, preview: MeterImpact[] | undefined): ImpactRow[] {
  const list = (preview ?? saved ?? []).filter((m) => m.projected !== null);
  return list.map((m) => {
    const base = preview ? saved?.find((s) => s.meter_id === m.meter_id) : undefined;
    if (!base || base.projected === null || m.projected === null) return { meter: m, delta: null, changes: [] };
    const delta = m.projected - base.projected;
    const minimum = Math.max(0.5, Math.abs(base.projected) * 0.003);
    const groups = new Map<string, { now: number; before: number; items: Set<string>; name: string }>();
    const add = (list: MeterImpact["breakdown"], field: "now" | "before") => {
      for (const b of list) {
        const g = groupOf(b.key);
        if (g === "rest") continue;
        const e = groups.get(g) ?? { now: 0, before: 0, items: new Set<string>(), name: "" };
        // PV self-consumption is a negative part (it lowers the grid draw): compare amounts, so
        // "PV self-consumption −100 kWh" means less self-consumption and not the opposite
        e[field] += Math.abs(b.value);
        e.items.add(b.key);
        e.name = shortLabel(b);
        groups.set(g, e);
      }
    };
    add(base.breakdown, "before");
    add(m.breakdown, "now");
    const changes = [...groups.entries()]
      .map(([g, e]) => ({ group: g, name: e.items.size === 1 ? e.name : (CONSUMER_GROUPS[g]?.name ?? g), delta: e.now - e.before }))
      .filter((c) => Math.abs(c.delta) >= minimum)
      .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta))
      .slice(0, 2);
    return { meter: m, delta: Math.abs(delta) >= minimum ? delta : 0, changes };
  });
}

const tone = (row: ImpactRow) => {
  if (!row.delta) return "neutral";
  const up = row.delta > 0;
  return up === isFeedIn(row.meter.kind) ? "good" : "warn";
};

/** One line for bars: the meter that changes most, else the main meter. */
export function headline(rows: ImpactRow[]): ImpactRow | undefined {
  const changed = rows.filter((r) => r.delta);
  if (changed.length) return changed.sort((a, b) => Math.abs(b.delta! / (b.meter.projected || 1)) - Math.abs(a.delta! / (a.meter.projected || 1)))[0];
  return rows.find((r) => r.meter.role === "main") ?? rows[0];
}

export function ImpactLine({ row }: { row: ImpactRow }) {
  const m = row.meter;
  // the base load moves when the calibration re-splits the history: name the consumer that changed
  const cause = row.changes.find((c) => c.group !== "household") ?? row.changes[0];
  return (
    <span className="impact-line">
      <span className="impact-line-name">
        {m.meter_name} {m.year}
      </span>{" "}
      <strong>≈ {amount(m.projected ?? 0, m.unit)}</strong>
      {row.delta ? (
        <span className={`trend-chip tone-${tone(row)}`}>
          {cause ? t("household.impact.delta_cause", { delta: signed(row.delta, m.unit), name: cause.name }) : signed(row.delta, m.unit)}
        </span>
      ) : null}
    </span>
  );
}

export function ImpactStatus({ dirty, pending, invalid, error }: { dirty: boolean; pending: boolean; invalid: boolean; error: string | null }) {
  if (invalid)
    return (
      <span className="impact-status tone-warn">
        <Icon name="warning" size={14} /> {t("household.impact.incomplete")}
      </span>
    );
  if (error)
    return (
      <span className="impact-status tone-bad">
        <Icon name="warning" size={14} /> {error}
      </span>
    );
  if (pending)
    return (
      <span className="impact-status">
        <span className="spinner" aria-hidden="true" /> {t("household.impact.calculating")}
      </span>
    );
  return <span className="impact-status muted">{dirty ? t("household.impact.preview") : t("household.impact.saved_state")}</span>;
}

export function ImpactPanel({ rows, status, actions, loading }: { rows: ImpactRow[]; status: ReactNode; actions?: ReactNode; loading?: boolean }) {
  return (
    <section className="impact" aria-labelledby="impact-title">
      <header className="impact-head">
        <h2 id="impact-title">
          <Icon name="forecast" size={18} /> {t("household.impact.title")}
        </h2>
        <div aria-live="polite">{status}</div>
      </header>
      {loading && rows.length === 0 && <p className="muted small">{t("common.loading")}</p>}
      {!loading && rows.length === 0 && <p className="muted small">{t("household.impact.no_meters")}</p>}
      <ul className="impact-list">
        {rows.map((r) => {
          const m = r.meter;
          return (
            <li key={m.meter_id} className="impact-row">
              <KindBadge kind={m.kind} color={meterLook(m).color} icon={meterLook(m).icon} size={32} />
              <span className="impact-text">
                <span className="impact-name">
                  {m.meter_name}
                  {m.method !== "model" && <small className="muted"> · {METHOD_LABELS[m.method] ?? m.method}</small>}
                </span>
                <span className="impact-value">
                  {m.year} ≈ <strong>{amount(m.projected ?? 0, m.unit)}</strong>
                  {r.delta ? <span className={`trend-chip tone-${tone(r)}`}>{signed(r.delta, m.unit)}</span> : null}
                </span>
                {r.changes.length > 0 && (
                  <span className="impact-changes small muted">
                    {r.changes.map((c) => `${c.name} ${signed(c.delta, m.unit)}`).join(" · ")}
                  </span>
                )}
              </span>
            </li>
          );
        })}
      </ul>
      {actions && <div className="impact-actions">{actions}</div>}
    </section>
  );
}
