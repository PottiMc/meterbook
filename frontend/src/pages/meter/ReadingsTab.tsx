import { useState, type FormEvent } from "react";
import { useReadingMutations, useReadings } from "../../api/hooks";
import { READING_STATUSES, type MeterOut, type ReadingOut, type ReadingStatus } from "../../api/types";
import { MeterHaSync } from "../../components/HaSensorPicker";
import { Icon } from "../../components/Icon";
import { Badge, ConfirmButton, ErrorBox, Loading, SectionHeader } from "../../components/ui";
import { t, tMsgs } from "../../i18n";
import {
  fmtAmount,
  fmtDateTime,
  fmtInput,
  fmtReading,
  fromLocalInput,
  nowLocalInput,
  parseDecimal,
  toLocalInput,
} from "../../lib/format";
import { SOURCE_LABELS, STATUS_LABELS } from "../../lib/kinds";
import { useSubmitOnce } from "../../lib/useSubmitOnce";

const PAGE = 50;
const STATUS_TONE: Record<string, string> = { valid: "good", review: "warn", rejected: "bad" };

type Mode = "value" | "consumption";

interface ReadingValues {
  at: string;
  value?: number;
  consumption?: number;
  comment: string | null;
}

/** Latest valid reading before `at` (list is newest first), ignoring the reading being edited. */
function previousReading(readings: ReadingOut[] | undefined, at: string, skipId?: number): ReadingOut | undefined {
  if (!at) return undefined;
  const iso = fromLocalInput(at);
  return readings?.find((r) => r.id !== skipId && r.status === "valid" && r.at < iso);
}

function ReadingForm({
  meter,
  readings,
  editId,
  initial,
  submitLabel,
  busy,
  allowConsumption = false,
  onSubmit,
  onCancel,
}: {
  meter: MeterOut;
  readings: ReadingOut[] | undefined;
  editId?: number;
  initial: { at: string; value: string; comment: string };
  submitLabel: string;
  busy: boolean;
  allowConsumption?: boolean;
  onSubmit: (v: ReadingValues) => void;
  onCancel?: () => void;
}) {
  const [at, setAt] = useState(initial.at);
  const [value, setValue] = useState(initial.value);
  const [comment, setComment] = useState(initial.comment);
  const [mode, setMode] = useState<Mode>("value");
  const [err, setErr] = useState<string | null>(null);
  const individual = meter.direction === "individual";
  const byConsumption = allowConsumption && !individual && mode === "consumption";
  const num = parseDecimal(value);
  const prev = individual ? undefined : previousReading(readings, at, editId);
  const sign = meter.direction === "falling" ? -1 : 1;
  const digits = meter.decimals ?? 3;
  const round = (n: number) => Math.round(n * 10 ** digits) / 10 ** digits;

  let hint: { text: string; warn?: boolean } | null = null;
  if (byConsumption) {
    if (!prev) hint = { text: t("meter.readings.needs_previous_at"), warn: true };
    else if (num !== null)
      hint = {
        text: t("meter.readings.gives_reading", {
          value: `${fmtReading(round(prev.value + sign * num), meter.decimals)} ${meter.unit}`,
          last: fmtReading(prev.value, meter.decimals),
          date: fmtDateTime(prev.at),
        }),
      };
    else
      hint = {
        text: t("meter.readings.last_reading", {
          value: `${fmtReading(prev.value, meter.decimals)} ${meter.unit}`,
          date: fmtDateTime(prev.at),
        }),
      };
  } else if (prev && num !== null) {
    const used = sign * (num - prev.value);
    hint = {
      text: t("meter.readings.used_since", {
        date: fmtDateTime(prev.at),
        amount: `${used > 0 ? "+" : ""}${fmtAmount(round(used))} ${meter.unit}`,
      }),
      warn: used < 0 && !meter.allow_negative,
    };
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!at) return setErr(t("meter.readings.err_datetime"));
    if (num === null) return setErr(byConsumption ? t("meter.readings.err_consumption") : t("meter.readings.err_value"));
    if (byConsumption && !prev) return setErr(t("meter.readings.needs_previous"));
    setErr(null);
    const base = { at: fromLocalInput(at), comment: comment.trim() || null };
    onSubmit(byConsumption ? { ...base, consumption: num } : { ...base, value: num });
  };

  return (
    <form className="reading-form" onSubmit={submit}>
      {allowConsumption && !individual && (
        <div className="segmented segmented-sm field-wide" role="tablist" aria-label={t("meter.readings.input_as")}>
          <button type="button" role="tab" aria-selected={mode === "value"} className={mode === "value" ? "active" : ""} onClick={() => setMode("value")}>
            {t("meter.readings.reading")}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "consumption"}
            className={mode === "consumption" ? "active" : ""}
            onClick={() => setMode("consumption")}
          >
            {t("meter.readings.consumption_since_last")}
          </button>
        </div>
      )}
      <label className="field">
        <span>{t("meter.readings.time")}</span>
        <input type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} required />
      </label>
      <label className="field">
        <span>
          {byConsumption
            ? t("meter.readings.consumption_unit", { unit: meter.unit })
            : individual
              ? t("meter.readings.value_unit", { unit: meter.unit })
              : t("meter.readings.reading")}
        </span>
        <input
          inputMode="decimal"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={t("meter.readings.example", { example: byConsumption ? fmtInput(250) : fmtInput(12345.6) })}
          required
        />
      </label>
      {hint && <p className={`reading-hint field-wide ${hint.warn ? "is-warn" : ""}`}>{hint.text}</p>}
      <label className="field field-wide">
        <span>{t("meter.readings.comment")}</span>
        <input value={comment} onChange={(e) => setComment(e.target.value)} placeholder={t("meter.field.optional")} />
      </label>
      {err && <p className="field-error field-wide">{err}</p>}
      <div className="form-actions field-wide">
        {onCancel && (
          <button type="button" className="btn btn-ghost" onClick={onCancel}>
            {t("common.cancel")}
          </button>
        )}
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {submitLabel}
        </button>
      </div>
    </form>
  );
}

function ReadingRow({ r, meter, readings }: { r: ReadingOut; meter: MeterOut; readings: ReadingOut[] }) {
  const [editing, setEditing] = useState(false);
  const m = useReadingMutations(meter.id);
  const error = m.update.error ?? m.remove.error;

  if (editing) {
    return (
      <li className="reading-row editing">
        <ReadingForm
          meter={meter}
          readings={readings}
          editId={r.id}
          initial={{ at: toLocalInput(r.at), value: fmtInput(r.value, 10), comment: r.comment ?? "" }}
          submitLabel={t("common.save")}
          busy={m.update.isPending}
          onCancel={() => setEditing(false)}
          onSubmit={(v) => m.update.mutate({ id: r.id, body: v }, { onSuccess: () => setEditing(false) })}
        />
        <ErrorBox error={m.update.error} />
      </li>
    );
  }

  return (
    <li className={`reading-row status-${r.status}`}>
      <div className="rr-value reading-value">
        {fmtReading(r.value, meter.decimals)} <small>{meter.unit}</small>
      </div>
      <div className="rr-date muted">{fmtDateTime(r.at)}</div>
      <div className="rr-comment" title={r.comment ?? undefined}>
        {r.comment}
      </div>
      <div className="rr-source">
        <Badge>{SOURCE_LABELS[r.source] ?? r.source}</Badge>
      </div>
      <label className="rr-status">
        <span className="sr-only">{t("meter.readings.status")}</span>
        <select
          className={`status-select badge-${STATUS_TONE[r.status] ?? "neutral"}`}
          value={r.status}
          disabled={m.update.isPending}
          onChange={(e) => m.update.mutate({ id: r.id, body: { status: e.target.value as ReadingStatus } })}
        >
          {READING_STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABELS[s]}
            </option>
          ))}
        </select>
      </label>
      <div className="rr-actions">
        <button type="button" className="icon-btn icon-btn-sm" onClick={() => setEditing(true)} title={t("meter.readings.edit")} aria-label={t("meter.readings.edit")}>
          <Icon name="edit" size={16} />
        </button>
        <ConfirmButton className="icon-btn icon-btn-sm rr-delete" onConfirm={() => m.remove.mutate(r.id)} disabled={m.remove.isPending} title={t("meter.readings.delete")}>
          <Icon name="trash" size={16} />
        </ConfirmButton>
      </div>
      {error && (
        <div className="rr-error">
          <ErrorBox error={error} />
        </div>
      )}
    </li>
  );
}

/** Confirmation after saving, with the server's plausibility hints (the value is saved either way). */
function SavedNote({ reading, meter }: { reading: ReadingOut; meter: MeterOut }) {
  const warnings = tMsgs(reading.warnings ?? [], reading.warning_codes);
  const review = reading.status === "review";
  const value = `${fmtReading(reading.value, meter.decimals)} ${meter.unit}`.trim();
  if (warnings.length === 0 && !review) {
    return (
      <p className="saved saved-hints" role="status">
        <Icon name="check" size={16} /> {t("meter.readings.saved", { value })} · {fmtDateTime(reading.at)}
      </p>
    );
  }
  return (
    <div className="note note-warn saved-hints" role="status">
      <Icon name="warning" size={16} />
      <div>
        <strong>
          {t("meter.readings.saved_note", {
            value,
            review: review ? "yes" : "no",
            warn: warnings.length > 0 ? "yes" : "no",
          })}
        </strong>
        {warnings.length > 0 && (
          <ul>
            {warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        )}
        <span className="small">{t("meter.readings.saved_fix")}</span>
      </div>
    </div>
  );
}

export function ReadingsTab({ meter }: { meter: MeterOut }) {
  const { data, isLoading, error } = useReadings(meter.id);
  const once = useSubmitOnce();
  const m = useReadingMutations(meter.id);
  const [formKey, setFormKey] = useState(0);
  const [shown, setShown] = useState(PAGE);
  const [lastSaved, setLastSaved] = useState<ReadingOut | null>(null);

  return (
    <div className="stack">
      <section className="card pad">
        <SectionHeader icon="plusCircle" title={t("meter.readings.new")} />
        <ReadingForm
          key={formKey}
          meter={meter}
          readings={data}
          allowConsumption
          initial={{ at: nowLocalInput(), value: "", comment: "" }}
          submitLabel={t("meter.readings.save")}
          busy={m.create.isPending}
          onSubmit={(v) => {
            setLastSaved(null);
            // a fast double click must not save the reading twice
            once(() =>
              m.create.mutateAsync(v, {
                onSuccess: (saved) => {
                  setFormKey((k) => k + 1);
                  setLastSaved(saved);
                },
              }),
            ).catch(() => {});
          }}
        />
        <ErrorBox error={m.create.error} />
        {lastSaved && <SavedNote reading={lastSaved} meter={meter} />}
      </section>

      {meter.ha_entity_id && (
        <section className="card pad">
          <SectionHeader
            icon="ha"
            title="Home Assistant"
            sub={
              <>
                {t("meter.readings.sensor")} <code>{meter.ha_entity_id}</code> · {t("meter.readings.daily_fetch")}
              </>
            }
          />
          <MeterHaSync meter={meter} />
        </section>
      )}

      <SectionHeader icon="list" title={<>{t("meter.detail.readings")} {data && <span className="count">{data.length}</span>}</>} />
      {isLoading && <Loading />}
      <ErrorBox error={error} />
      {data && data.length === 0 && <p className="muted">{t("meter.readings.none")}</p>}
      {data && data.length > 0 && (
        <ul className="card reading-rows">
          {data.slice(0, shown).map((r) => (
            <ReadingRow key={r.id} r={r} meter={meter} readings={data} />
          ))}
        </ul>
      )}
      {data && data.length > shown && (
        <button type="button" className="btn btn-ghost" onClick={() => setShown((s) => s + PAGE)}>
          {t("meter.show_older", { n: data.length - shown })}
        </button>
      )}
    </div>
  );
}
