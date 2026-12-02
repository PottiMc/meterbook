import { useState } from "react";
import { Link } from "react-router-dom";
import { useMeters, useReviewList, useReviewMutations } from "../api/hooks";
import type { MeterOut, ReviewReading } from "../api/types";
import { Icon, KindBadge } from "../components/Icon";
import { EmptyState, ErrorBox, Loading } from "../components/ui";
import { fmtAmount, fmtDateTime, fmtInput, fmtReading, parseDecimal } from "../lib/format";
import { kindInfo, meterLook, SOURCE_LABELS } from "../lib/kinds";
import { useCurrentProperty } from "../lib/property";
import { t } from "../i18n";

/** "Home Assistant sensor.x: 123 L; reason; reason" -> note + reasons */
function splitComment(comment: string | null): { note: string | null; reasons: string[] } {
  if (!comment) return { note: null, reasons: [] };
  const parts = comment.split("; ").map((p) => p.trim()).filter(Boolean);
  if (parts[0]?.startsWith("Home Assistant")) return { note: parts[0], reasons: parts.slice(1) };
  return { note: null, reasons: parts };
}

function ReviewCard({ r, meter }: { r: ReviewReading; meter: MeterOut | undefined }) {
  const mutation = useReviewMutations();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(() => fmtInput(r.value));
  const [err, setErr] = useState<string | null>(null);
  const info = kindInfo(meter?.kind ?? "other");
  const look = meter ? meterLook(meter) : { color: info.color, icon: "other" };
  const { note, reasons } = splitComment(r.comment);
  const diff = r.previous_value !== null ? r.value - r.previous_value : null;
  const decimals = meter?.decimals ?? null;
  const busy = mutation.isPending;

  const act = (status: "valid" | "rejected") => mutation.mutate({ id: r.id, body: { status } });
  const correct = () => {
    const v = parseDecimal(value);
    if (v === null) return setErr(t("review.enter_number"));
    setErr(null);
    mutation.mutate({ id: r.id, body: { value: v, status: "valid" } });
  };

  return (
    <li className="card review-card" style={{ ["--kind" as string]: look.color }}>
      <div className="review-head">
        <KindBadge kind={meter?.kind ?? "other"} color={look.color} icon={look.icon} size={40} />
        <div className="review-title">
          <Link to={`/meters/${r.meter_id}/readings`}>
            <strong>{r.meter_name}</strong>
          </Link>
          <span className="muted small">
            <Icon name={r.source === "home_assistant" ? "ha" : "clock"} size={13} /> {fmtDateTime(r.at)} ·{" "}
            {SOURCE_LABELS[r.source] ?? r.source}
          </span>
        </div>
      </div>

      <div className="review-values">
        <div className="review-value">
          <span className="label">{t("review.new_value")}</span>
          <strong>
            {fmtReading(r.value, decimals)} <small>{r.unit}</small>
          </strong>
        </div>
        <Icon name="arrowRight" size={18} className="review-arrow" />
        <div className="review-value is-prev">
          <span className="label">{t("review.before")}</span>
          {r.previous_value !== null ? (
            <>
              <span>
                {fmtReading(r.previous_value, decimals)} <small>{r.unit}</small>
              </span>
              <span className="muted small">{fmtDateTime(r.previous_at)}</span>
            </>
          ) : (
            <span className="muted">{t("review.no_valid_reading")}</span>
          )}
        </div>
        {diff !== null && (
          <span className={`review-diff ${diff < 0 ? "is-bad" : ""}`}>
            {diff >= 0 ? "+" : "−"}
            {fmtAmount(Math.abs(diff))} {r.unit}
          </span>
        )}
      </div>

      {reasons.length > 0 && (
        <ul className="review-reasons">
          {reasons.map((reason, i) => (
            <li key={i}>
              <Icon name="warning" size={16} /> {reason}
            </li>
          ))}
        </ul>
      )}
      {note && <p className="muted small review-note">{note}</p>}

      {editing ? (
        <div className="review-edit">
          <label className="field">
            <span>{t("review.corrected_value", { unit: r.unit })}</span>
            <input inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
          </label>
          {err && <p className="field-error">{err}</p>}
          <div className="review-actions">
            <button type="button" className="btn btn-ghost" onClick={() => setEditing(false)} disabled={busy}>
              {t("common.cancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={correct} disabled={busy}>
              <Icon name="check" size={18} /> {t("review.save_accept")}
            </button>
          </div>
        </div>
      ) : (
        <div className="review-actions">
          <button type="button" className="btn btn-danger-ghost" onClick={() => act("rejected")} disabled={busy}>
            <Icon name="close" size={18} /> {t("review.reject")}
          </button>
          <button type="button" className="btn btn-ghost" onClick={() => setEditing(true)} disabled={busy}>
            <Icon name="edit" size={18} /> {t("review.correct")}
          </button>
          <button type="button" className="btn btn-primary" onClick={() => act("valid")} disabled={busy}>
            <Icon name="check" size={18} /> {t("review.accept")}
          </button>
        </div>
      )}
      <ErrorBox error={mutation.error} />
    </li>
  );
}

export function Review() {
  const { current } = useCurrentProperty();
  const { data, isLoading, error } = useReviewList(current?.id);
  const { data: meters } = useMeters(current?.id);
  const byId = new Map((meters ?? []).map((m) => [m.id, m]));

  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>{t("review.title")}</h1>
          <p className="muted page-sub">
            <Icon name="review" size={16} /> {t("review.subtitle")}
          </p>
        </div>
      </header>

      <div className="explain">
        <Icon name="info" size={20} />
        <p>
          {t("review.explain")} <strong>{t("review.explain_strong")}</strong>
        </p>
      </div>

      {isLoading && <Loading />}
      <ErrorBox error={error} />
      {!current && <p className="muted">{t("review.no_property")}</p>}

      {data && data.length === 0 && (
        <div className="card">
          <EmptyState icon="smile" title={t("review.empty.title")} tone="good">
            <p>{t("review.empty.text")}</p>
          </EmptyState>
        </div>
      )}

      {data && data.length > 0 && (
        <>
          <p className="muted small">
            {t("review.waiting", { n: data.length })}
          </p>
          <ul className="review-list">
            {data.map((r) => (
              <ReviewCard key={r.id} r={r} meter={byId.get(r.meter_id)} />
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
