import { useState } from "react";
import { api } from "../api/client";
import { useInvalidateMeterData } from "../api/hooks";
import type { MeterOut, ReadingBatchItem } from "../api/types";
import { fmtAmount, fmtDateTime, fmtReading, fromLocalInput, nowLocalInput, parseDecimal } from "../lib/format";
import { meterLook } from "../lib/kinds";
import { KindBadge } from "./Icon";
import { Icon } from "./Icon";
import { Sheet } from "./Sheet";
import { t, tField, tMsgs } from "../i18n";

type Mode = "value" | "consumption";

interface Row {
  input: string;
  mode: Mode;
  result?: { tone: "good" | "warn" | "bad"; text: string; warnings?: string[] };
}

interface Check {
  num: number | null;
  warn: string | null;
  hint: string | null;
}

function check(m: MeterOut, row: Row, at: string): Check {
  const num = parseDecimal(row.input);
  if (!row.input.trim()) return { num: null, warn: null, hint: null };
  if (num === null) return { num: null, warn: t("app.reading.invalid_number"), hint: null };
  const individual = m.direction === "individual";
  const sign = m.direction === "falling" ? -1 : 1;
  const iso = fromLocalInput(at);
  const after = m.last_reading_at !== null && iso >= m.last_reading_at;
  if (row.mode === "consumption" && !individual) {
    if (m.last_value === null) return { num, warn: t("app.reading.no_previous"), hint: null };
    if (num < 0 && !m.allow_negative) return { num, warn: t("app.reading.negative"), hint: null };
    const result = m.last_value + sign * num;
    return { num, warn: null, hint: t("app.reading.gives_value", { value: `${fmtReading(result, m.decimals)} ${m.unit}`.trim() }) };
  }
  if (individual || m.last_value === null || !after) return { num, warn: null, hint: null };
  const used = sign * (num - m.last_value);
  if (used < 0 && !m.allow_negative) {
    return {
      num,
      warn: t(m.direction === "falling" ? "app.reading.larger_than_last" : "app.reading.smaller_than_last", {
        value: `${fmtReading(m.last_value, m.decimals)} ${m.unit}`.trim(),
      }),
      hint: null,
    };
  }
  return { num, warn: null, hint: t("app.reading.consumption_hint", { value: `${used > 0 ? "+" : ""}${fmtAmount(used)} ${m.unit}`.trim() }) };
}

/** "Record readings": one input per active real meter, one shared date, save all at once. */
export function ReadingSheet({ open, onClose, meters }: { open: boolean; onClose: () => void; meters: MeterOut[] }) {
  return (
    <Sheet open={open} onClose={onClose} title={t("app.reading.title")} subtitle={t("app.reading.subtitle")}>
      <ReadingForm meters={meters} onClose={onClose} />
    </Sheet>
  );
}

function ReadingForm({ meters, onClose }: { meters: MeterOut[]; onClose: () => void }) {
  const [at, setAt] = useState(nowLocalInput);
  const [rows, setRows] = useState<Record<number, Row>>({});
  const [busy, setBusy] = useState(false);
  const [confirmWarn, setConfirmWarn] = useState(false);
  const invalidate = useInvalidateMeterData();

  const row = (id: number): Row => rows[id] ?? { input: "", mode: "value" };
  const patch = (id: number, p: Partial<Row>) => {
    setRows((r) => ({ ...r, [id]: { ...row(id), ...p, result: p.result } }));
    setConfirmWarn(false);
  };
  const checks = new Map(meters.map((m) => [m.id, check(m, row(m.id), at)]));
  const isDone = (id: number) => row(id).result?.tone === "good" || row(id).result?.tone === "warn";
  const pending = meters.filter((m) => row(m.id).input.trim() && !isDone(m.id));
  const invalid = pending.filter((m) => checks.get(m.id)!.num === null);
  const warned = pending.filter((m) => checks.get(m.id)!.warn);
  const savedCount = meters.filter((m) => isDone(m.id)).length;
  const hintCount = meters.filter((m) => (row(m.id).result?.warnings?.length ?? 0) > 0 || row(m.id).result?.tone === "warn").length;
  const allDone = savedCount > 0 && pending.length === 0;

  const save = async () => {
    if (!at || pending.length === 0 || invalid.length > 0) return;
    if (warned.length > 0 && !confirmWarn) {
      setConfirmWarn(true);
      return;
    }
    setBusy(true);
    const next: Record<number, Row> = { ...rows };
    const items: ReadingBatchItem[] = pending.map((m) => {
      const num = checks.get(m.id)!.num!;
      const byConsumption = row(m.id).mode === "consumption" && m.direction !== "individual";
      return byConsumption ? { meter_id: m.id, consumption: num } : { meter_id: m.id, value: num };
    });
    try {
      // one request for all meters; each item succeeds or fails on its own
      const results = await api.readingsBatch({ at: fromLocalInput(at), items });
      for (const m of pending) {
        const r = row(m.id);
        const res = results.find((x) => x.meter_id === m.id);
        if (!res) {
          next[m.id] = { ...r, result: { tone: "bad", text: t("app.reading.no_answer") } };
        } else if (!res.ok || !res.reading) {
          next[m.id] = { ...r, result: { tone: "bad", text: res.error ? tField(res.error, res.error_code, res.error_params) : t("app.reading.not_saved") } };
        } else {
          const saved = res.reading;
          const value = `${fmtReading(saved.value, m.decimals)} ${m.unit}`.trim();
          const warnings = saved.warnings ? tMsgs(saved.warnings, saved.warning_codes) : undefined;
          next[m.id] = {
            ...r,
            result:
              saved.status === "review"
                ? { tone: "warn", text: t("app.reading.saved_review", { value }), warnings }
                : { tone: "good", text: t("app.reading.saved", { value }), warnings },
          };
        }
      }
    } catch (e) {
      const text = e instanceof Error ? e.message : String(e);
      for (const m of pending) next[m.id] = { ...row(m.id), result: { tone: "bad", text } };
    }
    setRows(next);
    setBusy(false);
    setConfirmWarn(false);
    invalidate();
  };

  if (meters.length === 0) return <p className="muted">{t("app.reading.no_meters")}</p>;

  return (
    <form
      className="reading-sheet"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <label className="field">
        <span>{t("app.reading.time_for_all")}</span>
        <input type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} required />
      </label>
      <ul className="rs-list">
        {meters.map((m) => {
          const r = row(m.id);
          const c = checks.get(m.id)!;
          const individual = m.direction === "individual";
          const done = r.result?.tone === "good" || r.result?.tone === "warn";
          return (
            <li key={m.id} className={`rs-row ${done ? "is-done" : ""}`}>
              <div className="rs-head">
                <KindBadge kind={m.kind} color={meterLook(m).color} icon={meterLook(m).icon} size={40} />
                <span className="rs-text">
                  <span className="rs-name">{m.name}</span>
                  <span className="muted small">
                    {m.last_value !== null
                      ? t("app.reading.last", {
                          value: `${fmtReading(m.last_value, m.decimals)} ${m.unit}`.trim(),
                          at: fmtDateTime(m.last_reading_at),
                        })
                      : t("app.reading.none_yet")}
                  </span>
                </span>
              </div>
              <div className="rs-inputs">
                <label className="rs-input">
                  <span className="sr-only">
                    {m.name}: {r.mode === "consumption" ? t("common.consumption") : individual ? t("common.value") : t("app.reading.meter_reading")}
                  </span>
                  <input
                    inputMode="decimal"
                    autoComplete="off"
                    value={r.input}
                    disabled={done || busy}
                    placeholder={r.mode === "consumption" ? t("common.consumption") : individual ? t("common.value") : t("app.reading.new_value")}
                    aria-invalid={c.warn && !done ? true : undefined}
                    onChange={(e) => patch(m.id, { input: e.target.value })}
                  />
                  {m.unit && <span className="rs-unit">{m.unit}</span>}
                </label>
                {!individual && (
                  <div className="segmented segmented-xs" role="group" aria-label={t("app.reading.input_as", { name: m.name })}>
                    <button type="button" aria-pressed={r.mode === "value"} className={r.mode === "value" ? "active" : ""} disabled={done} onClick={() => patch(m.id, { mode: "value" })}>
                      {t("app.reading.mode_value")}
                    </button>
                    <button
                      type="button"
                      aria-pressed={r.mode === "consumption"}
                      className={r.mode === "consumption" ? "active" : ""}
                      disabled={done}
                      onClick={() => patch(m.id, { mode: "consumption" })}
                    >
                      {t("common.consumption")}
                    </button>
                  </div>
                )}
              </div>
              {r.result ? (
                <>
                  <p className={`rs-msg tone-${r.result.tone}`} role="status">
                    <Icon name={r.result.tone === "bad" ? "alertCircle" : r.result.tone === "warn" ? "review" : "checkCircle"} size={16} />
                    <span>{r.result.text}</span>
                  </p>
                  {r.result.warnings && r.result.warnings.length > 0 && (
                    <ul className="rs-hints" aria-label={t("app.reading.hints_aria")}>
                      {r.result.warnings.map((w) => (
                        <li key={w}>
                          <Icon name="warning" size={14} />
                          <span>{w}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              ) : c.warn ? (
                <p className="rs-msg tone-warn">
                  <Icon name="warning" size={16} />
                  <span>{c.warn}</span>
                </p>
              ) : c.hint ? (
                <p className="rs-msg muted">{c.hint}</p>
              ) : null}
            </li>
          );
        })}
      </ul>
      <div className="rs-actions">
        {allDone ? (
          <>
            <span className="saved">
              <Icon name="check" size={18} /> {t("app.reading.saved_count", { n: savedCount })}
              {hintCount > 0 && <span className="rs-hint-count">· {t("app.reading.with_hint", { n: hintCount })}</span>}
            </span>
            <button type="button" className="btn btn-primary btn-lg" onClick={onClose}>
              {t("common.done")}
            </button>
          </>
        ) : (
          <>
            {confirmWarn && <span className="rs-confirm small">{t("app.reading.conspicuous", { n: warned.length })}</span>}
            <button type="submit" className="btn btn-primary btn-lg" disabled={busy || pending.length === 0 || invalid.length > 0 || !at}>
              {busy ? t("common.saving") : confirmWarn ? t("app.reading.save_anyway") : pending.length > 1 ? t("app.reading.save_all", { n: pending.length }) : t("common.save")}
            </button>
          </>
        )}
      </div>
    </form>
  );
}
