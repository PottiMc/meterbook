import { useState, type FormEvent } from "react";
import { useExceptionMutations, useExceptions, useMeters } from "../../api/hooks";
import { EXCEPTION_KINDS, type ExceptionIn, type ExceptionOut, type MeterOut } from "../../api/types";
import { Icon } from "../../components/Icon";
import { Badge, ConfirmButton, ErrorBox, Loading, SectionHeader } from "../../components/ui";
import { daysInclusive, fmtDate, todayISO } from "../../lib/format";
import { t, tx } from "../../i18n";
import { useSubmitOnce } from "../../lib/useSubmitOnce";

/** Display name of an exception kind (the raw value if unknown). */
export const exceptionKindLabel = (kind: string): string => tx(`property.exceptions.kind.${kind}`, undefined, kind);
const EXCEPTION_TONE: Record<string, string> = { holiday: "info", damage: "bad", other: "neutral" };
/** Label suggestion when the label field is still empty or untouched ("other" has none). */
const defaultLabel = (kind: string): string => tx(`property.exceptions.default_label.${kind}`, undefined, "");

interface Draft {
  label: string;
  kind: string;
  start: string;
  end: string;
  meter: string;
}

const toDraft = (e?: ExceptionOut): Draft => ({
  label: e?.label ?? defaultLabel("holiday"),
  kind: e?.kind ?? "holiday",
  start: e?.start ?? todayISO(),
  end: e?.end ?? todayISO(),
  meter: e?.meter_id === null || e?.meter_id === undefined ? "" : String(e.meter_id),
});

function fromDraft(d: Draft): { body?: ExceptionIn; error?: string } {
  if (!d.label.trim()) return { error: t("property.exceptions.error.label_missing") };
  if (!d.start || !d.end) return { error: t("property.exceptions.error.dates_missing") };
  if (d.end < d.start) return { error: t("property.exceptions.error.end_before_start") };
  return { body: { label: d.label.trim(), kind: d.kind, start: d.start, end: d.end, meter_id: d.meter ? Number(d.meter) : null } };
}

function ExceptionForm({
  initial,
  meters,
  busy,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial: Draft;
  meters: MeterOut[];
  busy: boolean;
  submitLabel: string;
  onSubmit: (body: ExceptionIn) => void;
  onCancel?: () => void;
}) {
  const [d, setD] = useState(initial);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: keyof Draft, v: string) => setD((prev) => ({ ...prev, [k]: v }));
  const changeKind = (kind: string) =>
    setD((prev) => ({
      ...prev,
      kind,
      // keep a custom label, replace a suggested one
      label: !prev.label.trim() || EXCEPTION_KINDS.some((k) => defaultLabel(k) === prev.label) ? defaultLabel(kind) : prev.label,
    }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const { body, error } = fromDraft(d);
    if (!body) return setErr(error ?? null);
    setErr(null);
    onSubmit(body);
  };
  return (
    <form onSubmit={submit}>
      <div className="form-grid">
        <label className="field">
          <span>{t("property.exceptions.kind")}</span>
          <select value={d.kind} onChange={(e) => changeKind(e.target.value)}>
            {EXCEPTION_KINDS.map((k) => (
              <option key={k} value={k}>
                {exceptionKindLabel(k)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>{t("property.exceptions.label")}</span>
          <input value={d.label} onChange={(e) => set("label", e.target.value)} placeholder={t("property.exceptions.label_placeholder")} />
        </label>
        <label className="field">
          <span>{t("property.exceptions.start")}</span>
          <input type="date" value={d.start} onChange={(e) => set("start", e.target.value)} />
        </label>
        <label className="field">
          <span>{t("property.exceptions.end")}</span>
          <input type="date" value={d.end} min={d.start} onChange={(e) => set("end", e.target.value)} />
        </label>
        <label className="field field-wide">
          <span>{t("property.exceptions.applies_to")}</span>
          <select value={d.meter} onChange={(e) => set("meter", e.target.value)}>
            <option value="">{t("property.exceptions.whole_property_all")}</option>
            {meters.map((m) => (
              <option key={m.id} value={m.id}>
                {m.retired ? t("property.exceptions.meter_retired", { name: m.name }) : m.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {err && <p className="field-error">{err}</p>}
      <div className="form-actions form-actions-top">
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

function ExceptionRow({ e, meters, propertyId }: { e: ExceptionOut; meters: MeterOut[]; propertyId: number }) {
  const { update, remove } = useExceptionMutations(propertyId);
  const [editing, setEditing] = useState(false);
  const meter = meters.find((m) => m.id === e.meter_id);
  if (editing) {
    return (
      <li className="card pad">
        <ExceptionForm
          initial={toDraft(e)}
          meters={meters}
          busy={update.isPending}
          submitLabel={t("common.save")}
          onCancel={() => setEditing(false)}
          onSubmit={(body) => update.mutate({ id: e.id, body }, { onSuccess: () => setEditing(false) })}
        />
        <ErrorBox error={update.error} />
      </li>
    );
  }
  const days = daysInclusive(e.start, e.end);
  return (
    <li className="card list-row">
      <div className="list-row-main">
        <strong>
          {e.label} <Badge tone={EXCEPTION_TONE[e.kind] ?? "neutral"}>{exceptionKindLabel(e.kind)}</Badge>
        </strong>
        <span className="muted small">
          {fmtDate(e.start)} – {fmtDate(e.end)} ({t("common.days", { n: days })}) · {meter ? meter.name : t("property.exceptions.whole_property")}
        </span>
      </div>
      <div className="list-row-actions">
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(true)} aria-label={t("property.exceptions.edit_aria", { label: e.label })}>
          <Icon name="edit" size={16} />
        </button>
        <ConfirmButton className="btn btn-danger-ghost btn-sm" confirmLabel={t("common.delete")} title={t("property.exceptions.delete_title")} onConfirm={() => remove.mutate(e.id)}>
          <Icon name="trash" size={16} />
        </ConfirmButton>
      </div>
      <ErrorBox error={remove.error} />
    </li>
  );
}

export function ExceptionsSection({ propertyId }: { propertyId: number }) {
  const { data, isLoading, error } = useExceptions(propertyId);
  const { data: meters } = useMeters(propertyId);
  const { create } = useExceptionMutations(propertyId);
  // a fast double click must not create the period twice
  const once = useSubmitOnce();
  const [formKey, setFormKey] = useState(0);
  const [adding, setAdding] = useState(false);
  return (
    <section className="stack" id="exceptions">
      <div>
        <SectionHeader icon="flag" title={<>{t("property.exceptions.title")}</>} />
        <p className="muted small">{t("property.exceptions.intro")}</p>
      </div>
      {isLoading && <Loading />}
      <ErrorBox error={error} />
      {data && data.length > 0 && (
        <ul className="contract-list">
          {data.map((e) => (
            <ExceptionRow key={e.id} e={e} meters={meters ?? []} propertyId={propertyId} />
          ))}
        </ul>
      )}
      {adding ? (
        <div className="card pad">
          <h3 className="subsection-title">{t("property.exceptions.new")}</h3>
          <ExceptionForm
            key={formKey}
            initial={toDraft()}
            meters={meters ?? []}
            busy={create.isPending}
            submitLabel={t("property.exceptions.create")}
            onCancel={() => setAdding(false)}
            onSubmit={(body) =>
              once(() =>
                create.mutateAsync(body, {
                  onSuccess: () => {
                    setFormKey((k) => k + 1);
                    setAdding(false);
                  },
                }),
              ).catch(() => {})
            }
          />
          <ErrorBox error={create.error} />
        </div>
      ) : (
        <button type="button" className="btn btn-ghost add-btn" onClick={() => setAdding(true)}>
          <Icon name="plus" size={18} /> {t("property.exceptions.add")}
        </button>
      )}
    </section>
  );
}
