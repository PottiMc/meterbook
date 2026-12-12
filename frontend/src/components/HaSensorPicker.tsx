import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { useHaConnection, useHaEntities, useHaLog, useHaMutations } from "../api/hooks";
import type { HAEntity, MeterOut } from "../api/types";
import { t, tField } from "../i18n";
import { fmtNumber } from "../lib/format";
import { checkUnits, deviceClassIcon } from "../lib/haUnits";
import { useCurrentProperty } from "../lib/property";
import { HaHistoryImport } from "./HaHistoryImport";
import { Icon } from "./Icon";
import { SyncLog, SyncStatusBadge } from "./SyncLog";
import { ErrorBox, Loading } from "./ui";

function stateText(e: HAEntity): string {
  const n = Number(e.state);
  return Number.isFinite(n) && e.state.trim() !== "" ? fmtNumber(n, 3) : e.state;
}

function UnitHint({ sensorUnit, meterUnit }: { sensorUnit: string | null; meterUnit: string }) {
  const c = checkUnits(sensorUnit, meterUnit);
  if (!c.ok) {
    return (
      <span
        className="status-badge tone-bad"
        title={t("meter.ha.unit_incompatible_title", {
          sensor: sensorUnit ?? t("meter.ha.no_unit"),
          meter: meterUnit || t("meter.ha.meter_unit"),
        })}
      >
        <Icon name="warning" size={13} /> {t("meter.ha.unit_mismatch")}
      </span>
    );
  }
  return (
    <span className="status-badge tone-good" title={c.same ? t("meter.ha.same_unit") : t("meter.ha.converted_to", { unit: meterUnit })}>
      <Icon name="check" size={13} /> {c.same ? t("meter.ha.unit_ok") : `→ ${meterUnit}`}
    </span>
  );
}

function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return v;
}

const notConnected = (e: unknown) => e instanceof ApiError && e.status === 409;

function NotConnected({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="ha-off">
      <p className="ha-off-text">
        <Icon name="plug" size={18} />
        <span>
          {t("meter.ha.not_connected")} <Link to="/home-assistant">{t("meter.ha.to_settings")}</Link>
        </span>
      </p>
      <label className="field">
        <span>{t("meter.ha.entity_manual")}</span>
        <input value={value} onChange={(e) => onChange(e.target.value.trim())} placeholder={t("meter.ha.entity_placeholder")} />
      </label>
    </div>
  );
}

/** Searchable Home Assistant sensor list replacing the plain entity-id field. */
export function HaSensorPicker({
  value,
  onChange,
  meterUnit,
  emptyText,
  propertyId,
}: {
  value: string;
  onChange: (v: string) => void;
  meterUnit: string;
  /** whose Home Assistant to search (default: the current property) */
  propertyId?: number;
  /** shown while no sensor is linked */
  emptyText?: string;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [all, setAll] = useState(false);
  const debounced = useDebounced(search);
  // each property can use its own Home Assistant instance
  const { current: currentProperty } = useCurrentProperty();
  const pid = propertyId ?? currentProperty?.id;
  const connection = useHaConnection(pid);
  const connected = connection.data !== undefined && connection.data.effective !== "none";
  const list = useHaEntities(debounced, all, open && connected, pid);
  // the selected sensor's current state (search by its id, any state class)
  const selected = useHaEntities(value, true, !!value && !open && connected, pid);
  const current = selected.data?.find((e) => e.entity_id === value);
  const offline =
    connection.data?.effective === "none" || connection.isError || notConnected(list.error) || notConnected(selected.error);

  if (offline) return <NotConnected value={value} onChange={onChange} />;

  return (
    <div className="ha-picker">
      {!open && (
        <div className="ha-selected">
          {value ? (
            <>
              <span className="ha-entity-icon">
                <Icon name={deviceClassIcon(current?.device_class)} size={20} />
              </span>
              <span className="ha-entity-text">
                <strong>{current?.name ?? value}</strong>
                <code>{value}</code>
              </span>
              {current && (
                <span className="ha-entity-state">
                  {stateText(current)} <small>{current.unit ?? ""}</small>
                </span>
              )}
              {current && <UnitHint sensorUnit={current.unit} meterUnit={meterUnit} />}
              {selected.isSuccess && !current && (
                <span className="status-badge tone-warn">
                  <Icon name="warning" size={13} /> {t("meter.ha.not_found")}
                </span>
              )}
            </>
          ) : (
            <span className="ha-entity-text muted">
              <Icon name="sensor" size={18} /> {emptyText ?? t("meter.ha.empty")}
            </span>
          )}
          <span className="ha-selected-actions">
            {value && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange("")}>
                <Icon name="close" size={16} /> {t("meter.ha.unlink")}
              </button>
            )}
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(true)}>
              <Icon name="search" size={16} /> {value ? t("meter.ha.change") : t("meter.ha.choose")}
            </button>
          </span>
        </div>
      )}

      {open && (
        <div className="ha-browser">
          <div className="ha-search">
            <Icon name="search" size={18} />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t("meter.ha.search_placeholder")}
              autoFocus
              aria-label={t("meter.ha.search_label")}
            />
          </div>
          <div className="ha-browser-bar">
            <label className="check">
              <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
              <span>{t("meter.ha.show_all")}</span>
            </label>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(false)}>
              {t("common.close")}
            </button>
          </div>
          {!all && <p className="hint">{t("meter.ha.list_hint")}</p>}
          {list.isLoading && <Loading label={t("meter.ha.loading_sensors")} />}
          <ErrorBox error={list.error} />
          {list.data && list.data.length === 0 && <p className="muted small">{t("meter.ha.none_found")}</p>}
          {list.data && list.data.length > 0 && (
            <ul className="ha-list" role="listbox" aria-label={t("meter.ha.sensors")}>
              {[...list.data]
                // compatible units first, keep the server order otherwise
                .sort((a, b) => Number(!checkUnits(a.unit, meterUnit).ok) - Number(!checkUnits(b.unit, meterUnit).ok))
                .slice(0, 80)
                .map((e) => (
                  <li key={e.entity_id}>
                    <button
                      type="button"
                      role="option"
                      aria-selected={e.entity_id === value}
                      className={`ha-option ${e.entity_id === value ? "is-selected" : ""}`}
                      onClick={() => {
                        onChange(e.entity_id);
                        setOpen(false);
                      }}
                    >
                      <span className="ha-entity-icon">
                        <Icon name={deviceClassIcon(e.device_class)} size={18} />
                      </span>
                      <span className="ha-entity-text">
                        <strong>{e.name}</strong>
                        <code>{e.entity_id}</code>
                      </span>
                      <span className="ha-option-side">
                        <span className="ha-entity-state">
                          {stateText(e)} <small>{e.unit ?? ""}</small>
                        </span>
                        <UnitHint sensorUnit={e.unit} meterUnit={meterUnit} />
                      </span>
                    </button>
                  </li>
                ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

/** "Fetch value now" and the meter's sync log (for a saved sensor link). */
export function MeterHaSync({ meter }: { meter: MeterOut }) {
  const { pull } = useHaMutations();
  const [showLog, setShowLog] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const log = useHaLog(meter.id, showLog);
  const last = pull.data?.find((r) => r.meter_id === meter.id);
  return (
    <div className="ha-sync">
      <div className="ha-sync-bar">
        <button type="button" className="btn btn-ghost" onClick={() => pull.mutate(meter.id)} disabled={pull.isPending}>
          <Icon name="pull" size={18} /> {pull.isPending ? t("meter.ha.pulling") : t("meter.ha.pull_now")}
        </button>
        <button type="button" className="btn btn-ghost" onClick={() => setShowLog((s) => !s)} aria-expanded={showLog}>
          <Icon name="history" size={18} /> {t("meter.ha.log")}
        </button>
        {meter.direction === "rising" && (
          <button type="button" className="btn btn-ghost" onClick={() => setShowHistory((s) => !s)} aria-expanded={showHistory}>
            <Icon name="download" size={18} /> {t("meter.history.open")}
          </button>
        )}
      </div>
      {showHistory && <HaHistoryImport meter={meter} onClose={() => setShowHistory(false)} />}
      {last && (
        <p className="ha-sync-result">
          <SyncStatusBadge status={last.status} /> <span>{tField(last.message, last.message_code, last.message_params)}</span>
          {last.value !== null && (
            <strong>
              {fmtNumber(last.value, 3)} {meter.unit}
            </strong>
          )}
        </p>
      )}
      <ErrorBox error={pull.error} />
      {showLog && (
        <>
          {log.isLoading && <Loading />}
          <ErrorBox error={log.error} />
          {log.data && <SyncLog entries={log.data.slice(0, 20)} showMeter={false} meters={[meter]} />}
        </>
      )}
    </div>
  );
}
