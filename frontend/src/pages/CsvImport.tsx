import { useEffect, useRef, useState, type ChangeEvent, type DragEvent, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useMeters, usePropertyMutations } from "../api/hooks";
import type { CsvMeterPreview, CsvPreviewOut } from "../api/types";
import { Icon, IconBadge, KindBadge } from "../components/Icon";
import { ErrorBox, Loading, SectionHeader } from "../components/ui";
import { fmtDate, fmtNumber } from "../lib/format";
import { kindInfo } from "../lib/kinds";
import { useCurrentProperty } from "../lib/property";
import { defaultCurrency } from "../lib/propertyForm";
import { useSubmitOnce } from "../lib/useSubmitOnce";
import { currentLang, t, tField, tMsgs, type TKey } from "../i18n";
import { rich } from "./meter/rich";

const n = (v: number) => fmtNumber(v, 0);

// Column names and samples are the file format: English, or those of the German template when the UI is German
// (both are accepted on import). Only the explanations are translated.
const COLUMNS: { name: string; de: string; icon: string; textKey: TKey; sample: string; sampleDe: string }[] = [
  { name: "meter", de: "zaehler", icon: "gauge", textKey: "import.csv.col.meter", sample: "Electricity meter", sampleDe: "Stromzähler" },
  { name: "kind", de: "art", icon: "electricity", textKey: "import.csv.col.kind", sample: "electricity", sampleDe: "Strom" },
  { name: "unit", de: "einheit", icon: "ruler", textKey: "import.csv.col.unit", sample: "kWh", sampleDe: "kWh" },
  { name: "timestamp", de: "zeitpunkt", icon: "calendar", textKey: "import.csv.col.timestamp", sample: "2026-02-01 08:00", sampleDe: "01.02.2026 08:00" },
  { name: "value", de: "stand", icon: "clock", textKey: "import.csv.col.value", sample: "12687.1", sampleDe: "12687,1" },
  { name: "comment", de: "kommentar", icon: "edit", textKey: "import.csv.col.comment", sample: "", sampleDe: "" },
];

/** Columns as the template of the active language shows them. */
const templateColumns = () => {
  const de = currentLang() === "de";
  return COLUMNS.map((c) => ({ ...c, name: de ? c.de : c.name, sample: de ? c.sampleDe : c.sample }));
};

function Explainer() {
  const de = currentLang() === "de";
  const columns = templateColumns();
  return (
    <section className="card pad">
      <SectionHeader
        icon="columns"
        title={t("import.csv.explain_title")}
        sub={t("import.csv.explain_sub")}
        action={
          <a href={api.csvTemplateUrl(de ? "de" : "en")} download={de ? "meterbook-template.de.csv" : "meterbook-template.csv"} className="btn btn-ghost btn-sm">
            <Icon name="download" size={16} /> {t("import.csv.template")}
          </a>
        }
      />
      <p className="csv-header-row" aria-label={t("import.csv.header_aria")}>
        {columns.map((c, i) => (
          <span key={c.name}>
            {i > 0 && <span className="csv-sep">;</span>}
            {c.name}
          </span>
        ))}
      </p>
      <ul className="csv-tips">
        <li>
          <Icon name="layers" size={16} />
          <span>{t("import.csv.tip_multi")}</span>
        </li>
        <li>
          <Icon name="calendar" size={16} />
          <span>{t("import.csv.tip_formats")}</span>
        </li>
        <li>
          <Icon name="columns" size={16} />
          <span>{rich(t("import.csv.tip_two_columns"))}</span>
        </li>
        <li>
          <Icon name="forecast" size={16} />
          <span>{rich(t("import.csv.tip_consumption"))}</span>
        </li>
      </ul>
      <details className="explain-details csv-details">
        <summary>
          <Icon name="columns" size={16} /> {t("import.csv.all_columns")}
        </summary>
        <div className="csv-columns">
          {columns.map((c) => (
            <div key={c.name} className="csv-col">
              <span className="csv-col-head">
                <Icon name={c.icon} size={15} /> <code>{c.name}</code>
              </span>
              <span className="csv-col-sample">{c.sample || <span className="muted">–</span>}</span>
              <span className="csv-col-text">{t(c.textKey)}</span>
            </div>
          ))}
        </div>
      </details>
    </section>
  );
}

function FirstProperty() {
  const { create } = usePropertyMutations();
  const { select } = useCurrentProperty();
  const [title, setTitle] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    create.mutate(
      {
        title: title.trim(),
        object_type: null,
        living_area: null,
        household_size: null,
        street: null,
        postal_code: null,
        locality: null,
        country: null,
        currency: defaultCurrency(),
      },
      { onSuccess: (p) => select(p.id) },
    );
  };
  return (
    <form className="first-property" onSubmit={submit}>
      <IconBadge name="building" tone="primary" size={40} />
      <div className="first-property-body">
        <strong>{t("import.csv.first_property.title")}</strong>
        <p className="muted small">{t("import.csv.first_property.text")}</p>
        <div className="input-with-action">
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t("import.csv.first_property.placeholder")} aria-label={t("import.csv.first_property.aria")} />
          <button type="submit" className="btn btn-primary" disabled={!title.trim() || create.isPending}>
            <Icon name="plus" size={18} /> {t("import.csv.first_property.create")}
          </button>
        </div>
        <ErrorBox error={create.error} />
      </div>
    </form>
  );
}

const ACTION: Record<string, { label: (m: CsvMeterPreview) => string; icon: string; tone: string }> = {
  add: { label: (m) => t("import.csv.action.add", { name: m.target_meter_name ?? m.name }), icon: "plusCircle", tone: "info" },
  create: { label: () => t("import.csv.action.create"), icon: "sparkles", tone: "accent" },
  skip: { label: () => t("import.csv.action.skip"), icon: "info", tone: "neutral" },
  error: { label: () => t("import.csv.action.error"), icon: "xCircle", tone: "bad" },
};

function MeterPlan({ m }: { m: CsvMeterPreview }) {
  const a = ACTION[m.action] ?? ACTION.error!;
  const info = kindInfo(m.kind ?? "other");
  return (
    <li className={`csv-meter ${m.action === "error" ? "is-error" : ""}`}>
      <KindBadge kind={m.kind ?? "other"} color={info.color} size={40} />
      <div className="csv-meter-main">
        <strong>{m.name}</strong>
        <span className={`status-badge tone-${a.tone}`}>
          <Icon name={a.icon} size={14} /> {a.label(m)}
        </span>
        {m.problem && <span className="field-error">{tField(m.problem, m.problem_code, m.problem_params)}</span>}
        <span className="muted small">
          {m.kind ? info.label : t("import.csv.kind_unknown")}
          {m.unit ? ` · ${m.unit}` : ""}
          {m.first && ` · ${fmtDate(m.first)} – ${fmtDate(m.last)}`}
        </span>
        {m.consumption_mode && (
          <span className="small csv-note">
            <Icon name="forecast" size={14} /> {t("import.csv.consumption_mode")}
          </span>
        )}
      </div>
      <div className="csv-meter-counts">
        <span>
          <strong>{n(m.new_readings)}</strong> <span className="muted">{t("import.csv.new")}</span>
        </span>
        {m.duplicates > 0 && (
          <span className="muted small" title={t("import.csv.duplicates_title")}>
            {t("import.csv.duplicates", { n: m.duplicates })}
          </span>
        )}
        <span className="muted small">{t("import.csv.in_file", { n: m.readings })}</span>
      </div>
    </li>
  );
}

function Preview({ data }: { data: CsvPreviewOut }) {
  const created = data.meters.filter((m) => m.action === "create").length;
  const fresh = data.meters.reduce((a, m) => a + m.new_readings, 0);
  const dup = data.meters.reduce((a, m) => a + m.duplicates, 0);
  return (
    <div className="stack">
      <section className="card pad">
        <SectionHeader icon="eye" title={t("import.csv.preview")} sub={data.filename ?? undefined} />
        <div className="mini-stats">
          <div>
            <Icon name="list" size={18} />
            <strong>{n(data.rows)}</strong>
            <span>{t("import.csv.rows")}</span>
          </div>
          <div>
            <Icon name="plusCircle" size={18} />
            <strong>{n(fresh)}</strong>
            <span>{t("import.csv.new_readings")}</span>
          </div>
          <div>
            <Icon name="sparkles" size={18} />
            <strong>{n(created)}</strong>
            <span>{t("import.csv.new_meters")}</span>
          </div>
          <div>
            <Icon name="copy" size={18} />
            <strong>{n(dup)}</strong>
            <span>{t("import.csv.duplicates_label")}</span>
          </div>
        </div>
        <ul className="csv-meters">
          {data.meters.map((m, i) => (
            <MeterPlan key={`${m.name}-${i}`} m={m} />
          ))}
        </ul>
      </section>
      {data.errors.length > 0 && (
        <section className="alert alert-error warnings">
          <h2>
            <Icon name="xCircle" size={20} /> {t("import.csv.errors_title", { n: data.errors.length })}
          </h2>
          <ul>
            {tMsgs(data.errors.slice(0, 50), data.error_codes).map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </section>
      )}
      {data.warnings.length > 0 && (
        <section className="alert alert-warn warnings">
          <h2>
            <Icon name="warning" size={20} /> {t("import.csv.warnings_title", { n: data.warnings.length })}
          </h2>
          <ul>
            {tMsgs(data.warnings.slice(0, 50), data.warning_codes).map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

export function CsvImport() {
  const qc = useQueryClient();
  const { properties, current, select } = useCurrentProperty();
  const [propertyId, setPropertyId] = useState<number | undefined>(current?.id);
  const [meterId, setMeterId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const { data: meters } = useMeters(propertyId);
  const targets = (meters ?? []).filter((m) => !m.formula);
  const once = useSubmitOnce();

  useEffect(() => {
    if (propertyId === undefined && current) setPropertyId(current.id);
  }, [current, propertyId]);

  const preview = useMutation({
    mutationFn: ({ f, pid, mid }: { f: File; pid: number; mid: number | null }) => api.csvPreview(f, pid, mid),
  });
  const commit = useMutation({
    mutationFn: ({ token, pid, mid }: { token: string; pid: number; mid: number | null }) => api.csvCommit(token, pid, mid),
    onSuccess: async (res) => {
      await qc.invalidateQueries();
      select(res.property_id);
    },
  });

  // the preview depends on property and target meter: re-run it when they change
  useEffect(() => {
    if (file && propertyId !== undefined) {
      commit.reset();
      preview.mutate({ f: file, pid: propertyId, mid: meterId ? Number(meterId) : null });
    }
  }, [file, propertyId, meterId]);

  const pick = (f: File | undefined) => {
    if (f) setFile(f);
  };
  const onChange = (e: ChangeEvent<HTMLInputElement>) => {
    pick(e.target.files?.[0]);
    e.target.value = "";
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    pick(e.dataTransfer.files[0]);
  };
  const reset = () => {
    setFile(null);
    preview.reset();
    commit.reset();
  };

  const data = preview.data;
  const blocked = !data || data.meters.some((m) => m.action === "error");
  const nothing = !!data && data.meters.every((m) => m.new_readings === 0 && m.action !== "create");
  const targetProperty = properties.find((p) => p.id === propertyId);

  if (commit.data) {
    const r = commit.data;
    return (
      <section className="card pad import-result">
        <SectionHeader icon="checkCircle" title={t("import.csv.done.title")} sub={targetProperty ? t("import.csv.done.into", { title: targetProperty.title }) : undefined} />
        <div className="mini-stats">
          <div>
            <Icon name="sparkles" size={18} />
            <strong>{n(r.created_meters)}</strong>
            <span>{t("import.csv.new_meters")}</span>
          </div>
          <div>
            <Icon name="plusCircle" size={18} />
            <strong>{n(r.readings)}</strong>
            <span>{t("import.csv.done.readings")}</span>
          </div>
          <div>
            <Icon name="minusCircle" size={18} />
            <strong>{n(r.skipped)}</strong>
            <span>{t("import.csv.done.skipped")}</span>
          </div>
        </div>
        <div className="form-actions">
          <button type="button" className="btn btn-ghost" onClick={reset}>
            <Icon name="upload" size={18} /> {t("import.csv.done.another")}
          </button>
          <Link to="/" className="btn btn-primary">
            <Icon name="dashboard" size={18} /> {t("import.to_overview")}
          </Link>
        </div>
      </section>
    );
  }

  return (
    <>
      <Explainer />

      <section className="card pad">
        <SectionHeader icon="upload" title={t("import.csv.upload.title")} sub={t("import.csv.upload.sub")} />
        {properties.length === 0 ? (
          <FirstProperty />
        ) : (
          <div className="form-grid">
            <label className="field">
              <span>{t("import.csv.property")}</span>
              <select
                value={propertyId ?? ""}
                required
                onChange={(e) => {
                  setPropertyId(Number(e.target.value));
                  setMeterId("");
                }}
              >
                {properties.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>{t("import.csv.target")}</span>
              <select value={meterId} onChange={(e) => setMeterId(e.target.value)}>
                <option value="">{t("import.csv.target_auto")}</option>
                {targets.map((m) => (
                  <option key={m.id} value={m.id}>
                    {t(m.retired ? "import.csv.target_option_retired" : "import.csv.target_option", { name: m.name, kind: kindInfo(m.kind).label })}
                  </option>
                ))}
              </select>
              <small className="hint">{t("import.csv.target_hint")}</small>
            </label>
          </div>
        )}

        {propertyId !== undefined && (
          <div
            className={`dropzone ${dragging ? "dragging" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <span className="dropzone-icon">
              <Icon name="fileCsv" size={30} />
            </span>
            {file ? (
              <p>
                <strong>{file.name}</strong> ·{" "}
                <button type="button" className="link-btn" onClick={() => inputRef.current?.click()}>
                  {t("import.csv.other_file")}
                </button>
              </p>
            ) : (
              <p>
                {t("import.csv.drop")}{" "}
                <button type="button" className="link-btn" onClick={() => inputRef.current?.click()}>
                  {t("import.pick_file")}
                </button>
              </p>
            )}
            <p className="muted small">{t("import.csv.drop_hint")}</p>
            <input ref={inputRef} type="file" accept=".csv,.txt,text/csv,text/plain" hidden onChange={onChange} />
          </div>
        )}
      </section>

      {preview.isPending && <Loading label={t("import.checking_file")} />}
      <ErrorBox error={preview.error} />

      {data && !preview.isPending && (
        <>
          <Preview data={data} />
          <ErrorBox error={commit.error} />
          {nothing && !blocked && (
            <p className="muted small">
              <Icon name="info" size={14} />{" "}
              {data.meters.some((m) => m.duplicates > 0)
                ? t("import.csv.all_present")
                : t("import.csv.no_readings")}
            </p>
          )}
          <div className="form-actions sticky-actions">
            <button type="button" className="btn btn-ghost" onClick={reset} disabled={commit.isPending}>
              {t("import.discard")}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={blocked || nothing || commit.isPending || propertyId === undefined}
              onClick={() => {
                if (propertyId === undefined) return;
                // guard against a double click importing the file twice
                once(() => commit.mutateAsync({ token: data.token, pid: propertyId, mid: meterId ? Number(meterId) : null })).catch(() => {});
              }}
            >
              <Icon name="check" size={18} /> {commit.isPending ? t("import.importing") : t("import.csv.import")}
            </button>
          </div>
          {blocked && <p className="field-error">{t("import.csv.blocked")}</p>}
        </>
      )}
    </>
  );
}
