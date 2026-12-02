import { useState } from "react";
import type { MeterOut, SyncLogEntry } from "../api/types";
import { fmtDateTime, fmtNumber } from "../lib/format";
import { Icon } from "./Icon";
import { t, tField, type TKey } from "../i18n";

export const SYNC_STATUS: Record<string, { labelKey: TKey; icon: string; tone: string }> = {
  ok: { labelKey: "settings.sync.status.ok", icon: "checkCircle", tone: "good" },
  review: { labelKey: "settings.sync.status.review", icon: "alertCircle", tone: "warn" },
  skipped: { labelKey: "settings.sync.status.skipped", icon: "minusCircle", tone: "neutral" },
  error: { labelKey: "settings.sync.status.error", icon: "xCircle", tone: "bad" },
};

export function SyncStatusBadge({ status }: { status: string }) {
  const s = SYNC_STATUS[status];
  return (
    <span className={`status-badge tone-${s?.tone ?? "neutral"}`}>
      <Icon name={s?.icon ?? "info"} size={14} />
      {s ? t(s.labelKey) : status}
    </span>
  );
}

const LOG_PAGE = 6;

/** Sync log as a compact list (cards on mobile, table-like rows on wide screens). */
export function SyncLog({
  entries,
  meters,
  showMeter = true,
}: {
  entries: SyncLogEntry[];
  meters?: MeterOut[];
  showMeter?: boolean;
}) {
  const byId = new Map((meters ?? []).map((m) => [m.id, m]));
  // the newest entries first; older ones on request (the log can be long)
  const [shown, setShown] = useState(LOG_PAGE);
  if (entries.length === 0) {
    return (
      <p className="muted small log-empty">
        <Icon name="history" size={16} /> {t("settings.sync.empty")}
      </p>
    );
  }
  return (
    <>
    <ul className="sync-log">
      {entries.slice(0, shown).map((e) => {
        const meter = byId.get(e.meter_id);
        return (
          <li key={e.id} className="sync-row">
            <SyncStatusBadge status={e.status} />
            <div className="sync-main">
              <span className="sync-title">
                {showMeter && <strong>{meter?.name ?? t("settings.sync.meter_fallback", { id: e.meter_id })}</strong>}
                <span className="muted">{t("settings.sync.for", { when: fmtDateTime(e.target) })}</span>
              </span>
              {e.message && <span className="sync-message">{tField(e.message ?? "", e.message_code, e.message_params)}</span>}
              <span className="sync-meta muted small">
                <code>{e.entity_id}</code> · {t("settings.sync.fetched", { when: fmtDateTime(e.at) })}
              </span>
            </div>
            <div className="sync-values">
              {e.raw_value !== null && (
                <span className="muted small" title={t("settings.sync.raw_title")}>
                  {e.raw_value} {e.raw_unit ?? ""}
                </span>
              )}
              {e.value !== null && (
                <span className="sync-converted" title={t("settings.sync.converted_title")}>
                  <Icon name="arrowRight" size={12} /> {fmtNumber(e.value, 3)} {meter?.unit ?? ""}
                </span>
              )}
            </div>
          </li>
        );
      })}
    </ul>
    {entries.length > shown && (
      <button type="button" className="btn btn-ghost btn-sm sync-more" onClick={() => setShown((n) => n + LOG_PAGE * 2)}>
        <Icon name="chevronDown" size={16} /> {t("meter.show_older", { n: entries.length - shown })}
      </button>
    )}
    </>
  );
}
