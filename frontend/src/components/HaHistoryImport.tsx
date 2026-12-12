import { useState } from "react";
import { Link } from "react-router-dom";
import { useHaHistoryImport } from "../api/hooks";
import type { HAHistoryPeriod, HAHistoryRow, MeterOut } from "../api/types";
import { t, tMsgs, type TKey } from "../i18n";
import { fmtDateTime, fmtNumber } from "../lib/format";
import { useSubmitOnce } from "../lib/useSubmitOnce";
import { Icon } from "./Icon";
import { ErrorBox, Loading } from "./ui";

const PERIODS: [HAHistoryPeriod, TKey][] = [
  ["day", "meter.history.period_day"],
  ["week", "meter.history.period_week"],
  ["month", "meter.history.period_month"],
];
const n = (v: number) => fmtNumber(v, 0);

function RowLine({ row, unit }: { row: HAHistoryRow; unit: string }) {
  return (
    <>
      <strong>
        {fmtNumber(row.value, 3)} {unit}
      </strong>{" "}
      <span className="muted">{fmtDateTime(row.at)}</span>
    </>
  );
}

/** Back-fill the meter's readings from the long-term statistics of Home Assistant (preview first). */
export function HaHistoryImport({ meter, onClose }: { meter: MeterOut; onClose: () => void }) {
  const { preview, commit } = useHaHistoryImport();
  const [period, setPeriod] = useState<HAHistoryPeriod>("day");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const once = useSubmitOnce();

  const check = () => {
    commit.reset();
    preview.mutate({ meter_id: meter.id, period, start: start || null, end: end || null });
  };
  const data = preview.isPending ? undefined : preview.data;

  if (commit.data) {
    const r = commit.data;
    return (
      <div className="ha-history">
        <p className="ha-sync-result">
          <Icon name="checkCircle" size={18} /> {t("meter.history.done", { n: r.readings })}
        </p>
        {r.review > 0 && (
          <p className="small">
            {t("meter.history.done_review", { n: r.review })}{" "}
            <Link to="/review">{t("meter.history.to_review")}</Link>
          </p>
        )}
        {r.skipped > 0 && <p className="muted small">{t("meter.history.done_skipped", { n: r.skipped })}</p>}
        <div className="form-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose}>
            {t("meter.history.close")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="ha-history">
      <p className="hint">{t("meter.history.intro")}</p>
      <div className="form-grid">
        <label className="field">
          <span>{t("meter.history.period")}</span>
          <select value={period} onChange={(e) => setPeriod(e.target.value as HAHistoryPeriod)}>
            {PERIODS.map(([p, label]) => (
              <option key={p} value={p}>
                {t(label)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>{t("meter.history.start")}</span>
          <input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
          <small className="hint">{t("meter.history.start_hint")}</small>
        </label>
        <label className="field">
          <span>{t("meter.history.end")}</span>
          <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
          <small className="hint">{t("meter.history.end_hint")}</small>
        </label>
      </div>
      <div className="ha-sync-bar">
        <button type="button" className="btn btn-ghost" onClick={check} disabled={preview.isPending}>
          <Icon name="search" size={18} /> {t("meter.history.check")}
        </button>
        <button type="button" className="btn btn-ghost" onClick={onClose}>
          {t("meter.history.close")}
        </button>
      </div>

      {preview.isPending && <Loading label={t("meter.history.loading")} />}
      <ErrorBox error={preview.error} />

      {data && (
        <>
          <div className="mini-stats">
            <div>
              <Icon name="plusCircle" size={18} />
              <strong>{n(data.new_readings)}</strong>
              <span>{t("meter.history.new")}</span>
            </div>
            <div>
              <Icon name="review" size={18} />
              <strong>{n(data.review)}</strong>
              <span>{t("meter.history.review")}</span>
            </div>
            <div>
              <Icon name="minusCircle" size={18} />
              <strong>{n(data.duplicates)}</strong>
              <span>{t("meter.history.duplicates")}</span>
            </div>
          </div>
          {data.first && data.last && (
            <p className="small">
              {t("meter.history.range")} <RowLine row={data.first} unit={data.unit} /> → <RowLine row={data.last} unit={data.unit} />
            </p>
          )}
          {data.statistic_unit && data.statistic_unit !== data.unit && (
            <p className="muted small">{t("meter.history.converted", { from: data.statistic_unit, to: data.unit })}</p>
          )}
          {data.empty > 0 && <p className="muted small">{t("meter.history.empty", { n: data.empty })}</p>}
          {data.flagged.length > 0 && (
            <>
              <p className="small">{t("meter.history.flagged_intro")}</p>
              <ul className="ha-history-flagged">
                {data.flagged.map((row) => (
                  <li key={row.at}>
                    <RowLine row={row} unit={data.unit} />
                    <span className="small">{tMsgs(row.reasons, row.reason_codes).join("; ")}</span>
                  </li>
                ))}
              </ul>
              {data.review > data.flagged.length && (
                <p className="muted small">{t("meter.history.flagged_more", { n: data.review - data.flagged.length })}</p>
              )}
            </>
          )}
          {data.new_readings === 0 ? (
            <p className="muted small">
              <Icon name="info" size={14} /> {data.duplicates > 0 ? t("meter.history.all_present") : t("meter.history.nothing")}
            </p>
          ) : (
            <div className="form-actions">
              <button
                type="button"
                className="btn btn-primary"
                disabled={commit.isPending}
                onClick={() => once(() => commit.mutateAsync(data.token)).catch(() => {})}
              >
                <Icon name="check" size={18} />{" "}
                {commit.isPending ? t("meter.history.importing") : t("meter.history.import", { n: data.new_readings })}
              </button>
            </div>
          )}
          <ErrorBox error={commit.error} />
        </>
      )}
    </div>
  );
}
