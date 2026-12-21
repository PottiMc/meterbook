// Setup assistant, Home Assistant step, second part: take over the history of the linked meters
// from the long-term statistics (one preview per meter, one click imports all chosen).

import { useState, type FormEvent } from "react";
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { useInvalidateMeterData } from "../../api/hooks";
import type { HAHistoryPeriod, HAHistoryPreview, MeterOut } from "../../api/types";
import { KindBadge } from "../../components/Icon";
import { ErrorBox, Loading } from "../../components/ui";
import { fmtDate } from "../../lib/format";
import { meterLook } from "../../lib/kinds";
import { t, type TKey } from "../../i18n";
import { StepActions, StepHead } from "./frame";

const PERIODS: [HAHistoryPeriod, TKey][] = [
  ["day", "meter.history.period_day"],
  ["week", "meter.history.period_week"],
  ["month", "meter.history.period_month"],
];

/** Meters whose history can come from the long-term statistics: a sensor and a rising reading. */
export const historyCandidates = (meters: MeterOut[], links: Record<number, string>) =>
  meters.filter((m) => !m.retired && !m.formula && m.direction === "rising" && (links[m.id] ?? m.ha_entity_id));

/** The first day with a reading: the reading at 00:00 closes the day before. */
function firstDay(preview: HAHistoryPreview): string | null {
  if (!preview.first) return null;
  const at = new Date(preview.first.at);
  if (at.getHours() === 0 && at.getMinutes() === 0) at.setDate(at.getDate() - 1);
  return fmtDate(`${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, "0")}-${String(at.getDate()).padStart(2, "0")}`);
}

export function HistoryPart({ meters, back, next }: { meters: MeterOut[]; back: () => void; next: () => void }) {
  const qc = useQueryClient();
  const invalidate = useInvalidateMeterData();
  const [period, setPeriod] = useState<HAHistoryPeriod>("day");
  const [skipped, setSkipped] = useState<Set<number>>(new Set());

  // not under ["ha"]: invalidating the Home Assistant data must not fetch a new preview
  const previews = useQueries({
    queries: meters.map((m) => ({
      queryKey: ["ha-history-preview", m.id, period],
      queryFn: () => api.haHistoryPreview({ meter_id: m.id, period }),
      retry: false,
      staleTime: Infinity,
      gcTime: 0,
    })),
  });
  const loading = previews.some((p) => p.isLoading);
  const chosen = meters
    .map((m, i) => ({ meter: m, preview: previews[i]?.data }))
    .filter((c): c is { meter: MeterOut; preview: HAHistoryPreview } => !!c.preview && c.preview.new_readings > 0 && !skipped.has(c.meter.id));
  const total = chosen.reduce((sum, c) => sum + c.preview.new_readings, 0);

  const commit = useMutation({
    mutationFn: async () => {
      for (const c of chosen) await api.haHistoryImport(c.preview.token);
    },
    onSettled: () => {
      invalidate();
      void qc.invalidateQueries({ queryKey: ["review"] });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (chosen.length === 0) return next();
    commit.mutate(undefined, { onSuccess: next });
  };

  const toggle = (id: number, on: boolean) =>
    setSkipped((s) => {
      const out = new Set(s);
      if (on) out.delete(id);
      else out.add(id);
      return out;
    });

  return (
    <form className="wiz-step" onSubmit={submit}>
      <StepHead icon="history" title={t("setup.history.title")} lead={t("setup.history.lead")} />
      <section className="card pad">
        <label className="field wiz-history-period">
          <span>{t("meter.history.period")}</span>
          <select value={period} onChange={(e) => setPeriod(e.target.value as HAHistoryPeriod)} disabled={commit.isPending}>
            {PERIODS.map(([p, label]) => (
              <option key={p} value={p}>
                {t(label)}
              </option>
            ))}
          </select>
        </label>
        <ul className="wiz-sensors">
          {meters.map((m, i) => {
            const q = previews[i];
            const data = q?.data;
            const usable = !!data && data.new_readings > 0;
            return (
              <li key={m.id}>
                <label className="check wiz-history-meter">
                  <input
                    type="checkbox"
                    checked={usable && !skipped.has(m.id)}
                    disabled={!usable || commit.isPending}
                    onChange={(e) => toggle(m.id, e.target.checked)}
                  />
                  <KindBadge kind={m.kind} color={meterLook(m).color} icon={meterLook(m).icon} size={28} />
                  <strong>{m.name}</strong>
                </label>
                <div className="small">
                  {q?.isLoading && <Loading label={t("meter.history.loading")} />}
                  {q?.error && <ErrorBox error={q.error} />}
                  {data && data.new_readings > 0 && (
                    <>
                      <span>{t("setup.history.found", { n: data.new_readings, since: firstDay(data) ?? "–" })}</span>
                      {data.review > 0 && <span className="muted"> · {t("setup.history.review", { n: data.review })}</span>}
                    </>
                  )}
                  {data && data.new_readings === 0 && (
                    <span className="muted">{data.duplicates > 0 ? t("meter.history.all_present") : t("meter.history.nothing")}</span>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
        <p className="hint">{t("setup.history.hint")}</p>
      </section>
      <ErrorBox error={commit.error} />
      <StepActions
        onBack={back}
        onSkip={chosen.length > 0 ? next : undefined}
        skipLabel={t("setup.history.skip")}
        submitLabel={chosen.length > 0 ? t("setup.history.import", { n: total }) : undefined}
        pending={commit.isPending}
        disabled={loading}
      />
    </form>
  );
}
