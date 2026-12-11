import { useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { ImportCommitOut, ImportMode, ImportPreviewOut } from "../api/types";
import { Icon, KindBadge } from "../components/Icon";
import { Badge, ErrorBox, IconTabs, Loading, SectionHeader } from "../components/ui";
import { CsvImport } from "./CsvImport";
import { currencySymbol, fmtDate, fmtMoney, fmtNumber, fmtUnitPrice } from "../lib/format";
import { kindInfo } from "../lib/kinds";
import { useCurrentProperty } from "../lib/property";
import { useSubmitOnce } from "../lib/useSubmitOnce";
import { t, tMsgs } from "../i18n";
import { rich } from "./meter/rich";

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
    </div>
  );
}

function Preview({ data }: { data: ImportPreviewOut }) {
  const s = data.summary;
  const nameByKey = new Map(data.meters.map((m) => [m.key, m.name]));
  const n = (v: number) => fmtNumber(v, 0);
  return (
    <div className="stack">
      <section className="card pad">
        <SectionHeader icon="building" title={data.property_title} />
        {data.filename && <p className="muted small">{data.filename}</p>}
        <div className="stats">
          <Stat label={t("import.meters")} value={n(s.meters)} />
          <Stat label={t("import.readings")} value={n(s.readings)} />
          <Stat label={t("import.contracts")} value={n(s.contracts)} />
          <Stat label={t("import.ehw.duplicates_skipped")} value={n(s.skipped_duplicates)} />
        </div>
        {(s.first_reading || s.last_reading) && (
          <p className="muted small">
            {t("import.ehw.readings_range", { from: fmtDate(s.first_reading), to: fmtDate(s.last_reading) })}
          </p>
        )}
      </section>

      {data.warnings.length > 0 && (
        <section className="alert alert-warn warnings">
          <h2>
            <Icon name="warning" size={20} /> {t("import.ehw.warnings_title", { n: data.warnings.length })}
          </h2>
          <ul>
            {tMsgs(data.warnings, data.warning_codes).map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </section>
      )}

      <section className="card">
        <div className="pad-x"><SectionHeader icon="gauge" title={t("import.meters")} /></div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>{t("import.ehw.col.meter")}</th>
                <th className="num">{t("import.ehw.col.readings")}</th>
                <th>{t("import.ehw.col.period")}</th>
                <th className="num">{t("import.ehw.col.last_value")}</th>
                <th>{t("import.ehw.col.status")}</th>
              </tr>
            </thead>
            <tbody>
              {data.meters.map((m) => {
                const info = kindInfo(m.kind);
                return (
                  <tr key={m.key}>
                    <td>
                      <span className="cell-kind">
                        <KindBadge kind={m.kind} color={info.color} size={28} />
                        <span>
                          {m.name}
                          <br />
                          <span className="muted small">{info.label}</span>
                        </span>
                      </span>
                    </td>
                    <td className="num">{fmtNumber(m.readings, 0)}</td>
                    <td className="nowrap">
                      {fmtDate(m.first)} – {fmtDate(m.last)}
                    </td>
                    <td className="num nowrap">
                      {fmtNumber(m.last_value, 3)} {m.unit}
                    </td>
                    <td>
                      {m.retired ? <Badge>{t("import.retired")}</Badge> : <Badge tone="good">{t("import.ehw.active")}</Badge>}
                      {m.successor_key && (
                        <div className="muted small">→ {nameByKey.get(m.successor_key) ?? m.successor_key}</div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card">
        <div className="pad-x"><SectionHeader icon="contract" title={t("import.contracts")} /></div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>{t("import.ehw.col.contract")}</th>
                <th>{t("import.ehw.col.term")}</th>
                <th className="num">{t("import.ehw.col.unit_price")}</th>
                <th className="num">{t("import.ehw.col.base_price")}</th>
                <th className="num">{t("import.ehw.col.advance")}</th>
              </tr>
            </thead>
            <tbody>
              {data.contracts.map((c) => (
                <tr key={c.key}>
                  <td>
                    {c.name}
                    <br />
                    <span className="muted small">{kindInfo(c.kind).label}</span>
                    {c.has_price_cap && (
                      <>
                        {" "}
                        <Badge tone="info">{t("import.ehw.price_cap")}</Badge>
                      </>
                    )}
                  </td>
                  <td className="nowrap">
                    {c.start ? fmtDate(c.start) : "…"} – {c.end ? fmtDate(c.end) : t("import.ehw.open_end")}
                  </td>
                  <td className="num nowrap">{fmtUnitPrice(c.unit_price_ct)} {currencySymbol(data.currency)}</td>
                  <td className="num nowrap">{fmtMoney(c.base_price_yearly, data.currency)}</td>
                  <td className="num nowrap">{fmtMoney(c.advance_amount, data.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

function ImportResult({ res, title }: { res: ImportCommitOut; title: string }) {
  const merged = res.mode === "merge";
  const nothing = merged && res.meters + res.readings + res.contracts === 0;
  return (
    <section className="card pad import-result">
      <SectionHeader icon="checkCircle" title={merged ? t("import.ehw.result.merged") : t("import.ehw.result.created")} />
      <p className="muted">
        {nothing
          ? t("import.ehw.result.nothing", { title })
          : merged
            ? t("import.ehw.result.merged_text", { title })
            : t("import.ehw.result.created_text", { title })}
      </p>
      <div className="stats stats-3">
        <Stat label={merged ? t("import.ehw.result.new_meters") : t("import.meters")} value={fmtNumber(res.meters, 0)} />
        <Stat label={merged ? t("import.ehw.result.new_readings") : t("import.readings")} value={fmtNumber(res.readings, 0)} />
        <Stat label={merged ? t("import.ehw.result.new_contracts") : t("import.contracts")} value={fmtNumber(res.contracts, 0)} />
      </div>
      <div className="form-actions">
        <Link to="/property" className="btn btn-ghost">
          {t("import.ehw.result.view_property")}
        </Link>
        <Link to="/" className="btn btn-primary">
          {t("import.to_overview")}
        </Link>
      </div>
    </section>
  );
}

function ExistingNotice({ data, existingTitle }: { data: ImportPreviewOut; existingTitle: string | undefined }) {
  const m = data.merge;
  const empty = m !== null && m.new_meters + m.new_readings + m.new_contracts === 0;
  return (
    <section className="alert alert-info existing">
      <Icon name="warning" size={20} />
      <div className="existing-body">
        <strong>{existingTitle ? t("import.ehw.existing_named", { title: existingTitle }) : t("import.ehw.existing")}</strong>
        {m && empty && <span>{t("import.ehw.merge_nothing")}</span>}
        {m && !empty && (
          <>
            <span>{t("import.ehw.merge_adds")}</span>
            <ul className="merge-stats">
              <li>{rich(t("import.ehw.merge_meters", { n: m.new_meters }))}</li>
              <li>{rich(t("import.ehw.merge_readings", { n: m.new_readings }))}</li>
              <li>{rich(t("import.ehw.merge_contracts", { n: m.new_contracts }))}</li>
            </ul>
          </>
        )}
        <span className="small">{t("import.ehw.merge_unchanged")}</span>
      </div>
    </section>
  );
}

function EhwImport() {
  const qc = useQueryClient();
  const { select, properties } = useCurrentProperty();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const once = useSubmitOnce();

  const preview = useMutation({ mutationFn: (file: File) => api.importPreview(file) });
  const commit = useMutation({
    mutationFn: ({ token, mode }: { token: string; mode: ImportMode }) => api.importCommit(token, mode),
    onSuccess: async (res) => {
      await qc.invalidateQueries();
      select(res.property_id);
    },
  });

  const pick = (file: File | undefined) => {
    if (!file) return;
    commit.reset();
    preview.mutate(file);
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

  const data = preview.data;
  const existing = data?.existing_property_id ?? null;
  const existingTitle = properties.find((p) => p.id === existing)?.title;
  const run = (mode: ImportMode) => {
    // a fast double click must not import the file twice (disabled only applies after the next render)
    if (data) once(() => commit.mutateAsync({ token: data.token, mode })).catch(() => {});
  };
  const pendingMode = commit.isPending ? commit.variables?.mode : undefined;

  if (commit.data && data) {
    const title =
      commit.data.mode === "merge" ? (existingTitle ?? data.property_title) : data.property_title;
    return (
      <>
        <ImportResult res={commit.data} title={title} />
        <button
          type="button"
          className="btn btn-ghost"
          onClick={() => {
            commit.reset();
            preview.reset();
          }}
        >
          <Icon name="upload" size={18} /> {t("import.ehw.another_file")}
        </button>
      </>
    );
  }

  return (
    <>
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
          <Icon name="fileJson" size={30} />
        </span>
        <p>
          {t("import.ehw.drop")}{" "}
          <button type="button" className="link-btn" onClick={() => inputRef.current?.click()}>
            {t("import.pick_file")}
          </button>
        </p>
        <p className="muted small">{t("import.ehw.drop_hint")}</p>
        <input ref={inputRef} type="file" accept=".json,application/json" hidden onChange={onChange} />
      </div>

      {preview.isPending && <Loading label={t("import.checking_file")} />}
      <ErrorBox error={preview.error} />

      {data && (
        <>
          {existing !== null && <ExistingNotice data={data} existingTitle={existingTitle} />}
          <Preview data={data} />
          <ErrorBox error={commit.error} />
          <div className="form-actions sticky-actions">
            <button type="button" className="btn btn-ghost" onClick={() => preview.reset()} disabled={commit.isPending}>
              {t("import.discard")}
            </button>
            {existing !== null ? (
              <>
                <button type="button" className="btn btn-ghost" disabled={commit.isPending} onClick={() => run("new")}>
                  {pendingMode === "new" ? t("import.importing") : t("import.ehw.import_new")}
                </button>
                <button type="button" className="btn btn-primary" disabled={commit.isPending} onClick={() => run("merge")}>
                  <Icon name="check" size={18} /> {pendingMode === "merge" ? t("import.ehw.merging") : t("import.ehw.merge")}
                </button>
              </>
            ) : (
              <button type="button" className="btn btn-primary" disabled={commit.isPending} onClick={() => run("new")}>
                <Icon name="check" size={18} /> {commit.isPending ? t("import.importing") : t("import.ehw.confirm")}
              </button>
            )}
          </div>
        </>
      )}
    </>
  );
}

const SOURCES = [
  { value: "ehw", icon: "fileJson" },
  { value: "csv", icon: "fileCsv" },
] as const;

/** Tab label of an import source ("EHW+ (JSON)" is a product name). */
const sourceLabel = (value: string) => (value === "csv" ? t("import.source.csv") : "EHW+ (JSON)");
type Source = (typeof SOURCES)[number]["value"];

export function Import() {
  const [params, setParams] = useSearchParams();
  // "quelle" is the parameter's old (German) name, still read for saved links
  const source: Source = (params.get("source") ?? params.get("quelle")) === "csv" ? "csv" : "ehw";
  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>{t("import.title")}</h1>
          <p className="muted page-sub">
            <Icon name="upload" size={16} /> {t("import.sub")}
          </p>
        </div>
      </header>
      <IconTabs
        label={t("import.source_label")}
        value={source}
        onChange={(v) => setParams(v === "csv" ? { source: "csv" } : {}, { replace: true })}
        items={SOURCES.map((x) => ({ ...x, label: sourceLabel(x.value) }))}
      />
      {source === "ehw" ? <EhwImport /> : <CsvImport />}
    </div>
  );
}

