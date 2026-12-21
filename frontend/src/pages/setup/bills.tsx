// Setup step "Earlier bills": meter readings from old yearly bills. Every bill is a year of real
// consumption; with them the forecast knows the household's level (and with several years its seasons)
// from the first day instead of only the details.

import { useState, type FormEvent } from "react";
import { useMutation, useQueries } from "@tanstack/react-query";
import { api } from "../../api/client";
import { keys, useInvalidateMeterData, useMeters } from "../../api/hooks";
import type { MeterOut, ReadingOut } from "../../api/types";
import { Icon, KindBadge } from "../../components/Icon";
import { ErrorBox, Loading } from "../../components/ui";
import { fmtDate, fmtInput, fmtNumber, fromLocalInput, parseDecimal, todayISO } from "../../lib/format";
import { kindInfo } from "../../lib/kinds";
import { useSubmitOnce } from "../../lib/useSubmitOnce";
import { t } from "../../i18n";
import { StepActions, StepHead, type StepProps } from "./frame";
import { ExpectedAnnualField, parseAnnual } from "../meter/ExpectedAnnualField";

interface Row {
  date: string;
  value: string;
}

const emptyRow = (): Row => ({ date: "", value: "" });

/** The rows without the one of that date (at least one empty row stays). */
const dropRow = (rows: Row[], date: string): Row[] => {
  const left = rows.filter((r) => r.date !== date);
  return left.length ? left : [emptyRow()];
};

/** Meters whose readings rise with use (bills give the reading at the start and end of a period). */
const billable = (m: MeterOut) => !m.retired && !m.formula && m.direction === "rising";

export function BillsStep({ propertyId, next, back }: StepProps) {
  const meters = useMeters(propertyId ?? undefined);
  if (meters.isLoading) return <Loading />;
  if (!meters.data) return <ErrorBox error={meters.error} />;
  return <BillsForm meters={meters.data.filter(billable)} next={next} back={back} />;
}

function BillsForm({ meters, next, back }: { meters: MeterOut[]; next: () => void; back: () => void }) {
  const invalidate = useInvalidateMeterData();
  const readings = useQueries({
    queries: meters.map((m) => ({ queryKey: keys.readings(m.id), queryFn: () => api.readings(m.id) })),
  });
  const existing = (id: number): ReadingOut[] =>
    (readings[meters.findIndex((m) => m.id === id)]?.data ?? []).filter((r) => r.status === "valid");
  const [rows, setRows] = useState<Record<number, Row[]>>(() => Object.fromEntries(meters.map((m) => [m.id, [emptyRow()]])));
  const [err, setErr] = useState<string | null>(null);
  const [review, setReview] = useState<number | null>(null);
  const once = useSubmitOnce();
  // the supplier's yearly figure per meter (advance plan)
  const [annual, setAnnual] = useState<Record<number, string>>(() =>
    Object.fromEntries(meters.map((m) => [m.id, fmtInput(m.expected_annual)])));
  const today = todayISO();

  const setRow = (id: number, i: number, patch: Partial<Row>) =>
    setRows((r) => ({ ...r, [id]: (r[id] ?? []).map((row, j) => (j === i ? { ...row, ...patch } : row)) }));
  const addRow = (id: number) => setRows((r) => ({ ...r, [id]: [...(r[id] ?? []), emptyRow()] }));
  const removeRow = (id: number, i: number) =>
    setRows((r) => {
      const left = (r[id] ?? []).filter((_, j) => j !== i);
      return { ...r, [id]: left.length ? left : [emptyRow()] };
    });

  /** The entered readings per meter (oldest first), or an error text. */
  const collect = (): { meter: MeterOut; date: string; value: number }[] | string => {
    const out: { meter: MeterOut; date: string; value: number }[] = [];
    for (const m of meters) {
      const filled = (rows[m.id] ?? []).filter((r) => r.date || r.value.trim());
      const own: { date: string; value: number }[] = [];
      for (const r of filled) {
        if (!r.date || !r.value.trim()) return t("setup.bills.err_incomplete", { meter: m.name });
        const value = parseDecimal(r.value);
        if (value === null || value < 0) return t("setup.bills.err_number", { meter: m.name, value: r.value.trim() });
        if (r.date >= today) return t("setup.bills.err_future", { meter: m.name, date: fmtDate(r.date) });
        const known = existing(m.id).some((x) => x.at.slice(0, 10) === r.date);
        if (known || own.some((x) => x.date === r.date)) return t("setup.bills.err_duplicate", { meter: m.name, date: fmtDate(r.date) });
        own.push({ date: r.date, value });
      }
      // all readings of the meter in time order must not fall (a lower value later = typo or new meter)
      const all = [...own.map((o) => ({ ...o, mine: true })), ...existing(m.id).map((x) => ({ date: x.at.slice(0, 10), value: x.value, mine: false }))]
        .sort((a, b) => a.date.localeCompare(b.date));
      for (let i = 0; i + 1 < all.length; i++) {
        const [a, b] = [all[i]!, all[i + 1]!];
        if (b.value < a.value && (a.mine || b.mine)) {
          const bad = a.mine ? a : b;
          return t("setup.bills.err_order", { meter: m.name, date: fmtDate(bad.date), value: fmtNumber(bad.value, 3) });
        }
      }
      out.push(...own.sort((a, b) => a.date.localeCompare(b.date)).map((o) => ({ meter: m, ...o })));
    }
    return out;
  };

  /** Changed yearly figures per meter, or an error text. */
  const collectAnnual = (): { meter: MeterOut; value: number | null }[] | string => {
    const out: { meter: MeterOut; value: number | null }[] = [];
    for (const m of meters) {
      const value = parseAnnual(annual[m.id] ?? "", parseDecimal);
      if (value === undefined) return t("setup.bills.err_annual", { meter: m.name });
      if (value !== (m.expected_annual ?? null)) out.push({ meter: m, value });
    }
    return out;
  };

  const save = useMutation({
    mutationFn: async ({ items, annuals }: { items: { meter: MeterOut; date: string; value: number }[]; annuals: { meter: MeterOut; value: number | null }[] }) => {
      for (const a of annuals) await api.updateMeter(a.meter.id, { expected_annual: a.value });
      let flagged = 0;
      for (const item of items) {
        const r = await api.createReading(item.meter.id, { at: fromLocalInput(`${item.date}T00:00`), value: item.value });
        // saved: take it out of the form, so a retry after a later failure doesn't send it again
        // (it would be refused as a duplicate date)
        setRows((all) => ({ ...all, [item.meter.id]: dropRow(all[item.meter.id] ?? [], item.date) }));
        if (r.status === "review") flagged++;
      }
      return flagged;
    },
    onSettled: invalidate,
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (review !== null) return next();
    const items = collect();
    if (typeof items === "string") return setErr(items);
    const annuals = collectAnnual();
    if (typeof annuals === "string") return setErr(annuals);
    setErr(null);
    if (items.length === 0 && annuals.length === 0) return next();
    // a fast double click must not save the readings twice
    once(() =>
      save.mutateAsync({ items, annuals }, {
        onSuccess: (flagged) => {
          setRows(Object.fromEntries(meters.map((m) => [m.id, [emptyRow()]])));
          if (flagged > 0) setReview(flagged);
          else next();
        },
      }),
    ).catch(() => {});
  };

  return (
    <form className="wiz-step" onSubmit={submit}>
      <StepHead icon="receipt" title={t("setup.bills.title")} lead={t("setup.bills.lead")} />
      {meters.length === 0 ? (
        <p className="note">
          <Icon name="info" size={16} />
          <span>{t("setup.bills.no_meters")}</span>
        </p>
      ) : (
        <ul className="wiz-meters">
          {meters.map((m) => {
            const info = kindInfo(m.kind);
            const before = existing(m.id);
            const first = before.map((r) => r.at).sort()[0];
            const dates = [...before.map((r) => r.at.slice(0, 10)), ...(rows[m.id] ?? []).map((r) => r.date).filter((d) => d && d < today)].sort();
            const years = dates.length >= 2 ? (Date.parse(dates[dates.length - 1]!) - Date.parse(dates[0]!)) / (365.25 * 86400000) : 0;
            return (
              <li key={m.id} className="card wiz-meter is-on">
                <div className="wiz-meter-row wiz-bill-head">
                  <KindBadge kind={m.kind} color={info.color} size={36} />
                  <span className="wiz-meter-text">
                    <strong>{m.name}</strong>
                    <span className="muted small">
                      {before.length === 0
                        ? t("setup.bills.so_far_none")
                        : t("setup.bills.so_far", { n: before.length, date: fmtDate(first) })}
                      {years >= 0.9 ? ` · ${t("setup.bills.history", { years: fmtNumber(years, 1) })}` : ""}
                    </span>
                  </span>
                </div>
                <div className="wiz-meter-value wiz-bill-rows">
                  {(rows[m.id] ?? []).map((row, i) => (
                    <div key={i} className="wiz-bill-row">
                      <label className="field">
                        <span>{t("setup.bills.date")}</span>
                        <input type="date" max={today} value={row.date} onChange={(e) => setRow(m.id, i, { date: e.target.value })} />
                      </label>
                      <label className="field">
                        <span>{t("setup.bills.value")}</span>
                        <div className="input-unit">
                          <input inputMode="decimal" value={row.value} onChange={(e) => setRow(m.id, i, { value: e.target.value })} placeholder={t("setup.bills.value_placeholder")} />
                          {m.unit && <span className="unit" aria-hidden="true">{m.unit}</span>}
                        </div>
                      </label>
                      <button type="button" className="btn btn-ghost btn-sm wiz-bill-remove" onClick={() => removeRow(m.id, i)} aria-label={t("setup.bills.remove")} title={t("setup.bills.remove")}>
                        <Icon name="trash" size={16} />
                      </button>
                    </div>
                  ))}
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => addRow(m.id)}>
                    <Icon name="plus" size={16} /> {t("setup.bills.add")}
                  </button>
                  {m.costs_enabled && (
                    <ExpectedAnnualField kind={m.kind} unit={m.unit} value={annual[m.id] ?? ""} onChange={(v) => setAnnual((a) => ({ ...a, [m.id]: v }))} />
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <p className="note">
        <Icon name="info" size={16} />
        <span>{t("setup.bills.replaced")}</span>
      </p>
      {review !== null && (
        <p className="note">
          <Icon name="warning" size={16} />
          <span>{t("setup.bills.review", { n: review })}</span>
        </p>
      )}
      {err && <p className="field-error">{err}</p>}
      <ErrorBox error={save.error} />
      <StepActions onBack={back} onSkip={review === null ? next : undefined} skipLabel={t("setup.bills.skip")} pending={save.isPending} />
    </form>
  );
}
