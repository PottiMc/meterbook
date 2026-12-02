import { useEffect, useState, type FormEvent } from "react";
import { useHaLog, useHaMutations, useHaSensors, useHaSettings, useMeters } from "../api/hooks";
import type { HAPullResult, HASettings } from "../api/types";
import { Icon, IconBadge } from "../components/Icon";
import { PropertyHaCard } from "../components/PropertyHaCard";
import { SyncLog, SyncStatusBadge } from "../components/SyncLog";
import { ConfirmButton, ErrorBox, Loading, SectionHeader, Switch } from "../components/ui";
import { fmtDateTime, fmtNumber } from "../lib/format";
import { useCurrentProperty } from "../lib/property";
import { t, tField, tMsgs } from "../i18n";
import { rich } from "./meter/rich";

/** Everything about the Home Assistant connection: access, daily pull, sensors, pull log.
 * The sensor of a single meter is picked on the meter itself (HaSensorPicker). */

const LOG_PAGE = 20;

function ConnectionPill({ s }: { s: HASettings }) {
  const connected = s.mode === "addon" || s.mode === "token";
  return (
    <span className={`status-badge tone-${connected ? "good" : "neutral"}`}>
      <Icon name={connected ? "checkCircle" : "minusCircle"} size={14} />
      {connected ? t("settings.ha.connected") : t("settings.ha.not_connected")}
    </span>
  );
}

export function ConnectionCard({ s }: { s: HASettings }) {
  const { save, test } = useHaMutations();
  const [url, setUrl] = useState(s.url);
  const [token, setToken] = useState("");
  const [replacing, setReplacing] = useState(!s.has_token);
  const [saved, setSaved] = useState(false);
  useEffect(() => setReplacing(!s.has_token), [s.has_token]);

  const addon = s.mode === "addon";
  const dirty = url.trim() !== s.url || token.trim() !== "";

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const body: { url: string; token?: string } = { url: url.trim() };
    if (token.trim()) body.token = token.trim();
    test.reset();
    save.mutate(body, {
      onSuccess: () => {
        setToken("");
        setSaved(true);
      },
    });
  };

  return (
    <section className="card pad">
      <SectionHeader icon="ha" title="Home Assistant" sub={t("settings.ha.sub")} action={<ConnectionPill s={s} />} />

      {addon ? (
        <div className="connected-box">
          <IconBadge name="plug" tone="good" size={40} />
          <div>
            <strong>{t("settings.ha.addon_title")}</strong>
            <p className="muted small">{t("settings.ha.addon_text")}</p>
          </div>
        </div>
      ) : (
        <form className="stack" onSubmit={submit}>
          <label className="field">
            <span>{t("settings.ha.url")}</span>
            <input
              type="url"
              inputMode="url"
              value={url}
              onChange={(e) => {
                setSaved(false);
                setUrl(e.target.value);
              }}
              placeholder="http://homeassistant.local:8123"
              autoComplete="off"
            />
          </label>

          <div className="field">
            <span>{t("settings.ha.token")}</span>
            {s.has_token && !replacing ? (
              <div className="token-saved">
                <Icon name="lock" size={18} />
                <span>
                  <strong>{t("settings.ha.token_saved")}</strong>
                  <small className="hint block">{t("settings.ha.token_hidden")}</small>
                </span>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setReplacing(true)}>
                  <Icon name="key" size={16} /> {t("settings.ha.token_replace")}
                </button>
                <ConfirmButton
                  className="btn btn-danger-ghost btn-sm"
                  confirmLabel={t("settings.ha.token_remove_confirm")}
                  onConfirm={() => save.mutate({ token: "" })}
                >
                  <Icon name="trash" size={16} /> {t("common.remove")}
                </ConfirmButton>
              </div>
            ) : (
              <>
                <input
                  type="password"
                  value={token}
                  onChange={(e) => {
                    setSaved(false);
                    setToken(e.target.value);
                  }}
                  autoComplete="new-password"
                  placeholder={s.has_token ? t("settings.ha.token_new_placeholder") : t("settings.ha.token_placeholder")}
                />
                <small className="hint">{t("settings.ha.token_hint")}</small>
              </>
            )}
          </div>

          <div className="form-actions">
            {saved && !dirty && (
              <span className="saved">
                <Icon name="check" size={16} /> {t("common.saved")}
              </span>
            )}
            {s.has_token && replacing && (
              <button type="button" className="btn btn-ghost" onClick={() => setReplacing(false)}>
                {t("common.cancel")}
              </button>
            )}
            <button type="submit" className="btn btn-primary" disabled={save.isPending || !dirty}>
              <Icon name="check" size={18} /> {t("common.save")}
            </button>
          </div>
        </form>
      )}
      <ErrorBox error={save.error} />

      <div className="test-row">
        <button type="button" className="btn btn-ghost" onClick={() => test.mutate()} disabled={test.isPending || dirty}>
          <Icon name="plug" size={18} /> {test.isPending ? t("settings.ha.testing") : t("settings.ha.test")}
        </button>
        {dirty && <span className="muted small">{t("settings.ha.save_first")}</span>}
      </div>
      {test.data &&
        (test.data.ok ? (
          <div className="result result-good">
            <Icon name="checkCircle" size={20} />
            <div>
              <p>
                <strong>{tField(test.data.message, test.data.message_code, test.data.message_params)}</strong>
              </p>
              <p className="small">
                {[
                  test.data.location_name && t("settings.ha.location", { name: test.data.location_name }),
                  test.data.version && t("settings.ha.version", { version: test.data.version }),
                  test.data.time_zone && t("settings.ha.time_zone", { tz: test.data.time_zone }),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            </div>
          </div>
        ) : (
          <div className="result result-bad">
            <Icon name="xCircle" size={20} />
            <p>
              <strong>{t("settings.ha.no_connection")}</strong> {tField(test.data.message, test.data.message_code, test.data.message_params)}
            </p>
          </div>
        ))}
      <ErrorBox error={test.error} />
    </section>
  );
}

function PullResults({ results }: { results: HAPullResult[] }) {
  const { current } = useCurrentProperty();
  const { data: meters } = useMeters(current?.id);
  const byId = new Map((meters ?? []).map((m) => [m.id, m]));
  if (results.length === 0) {
    // an empty answer means "no linked meter" only if none is linked; otherwise nothing was due
    const linked = (meters ?? []).some((m) => m.ha_entity_id && !m.retired && !m.formula);
    return (
      <p className="muted small">
        <Icon name="info" size={14} /> {t(linked ? "settings.pull.up_to_date" : "settings.pull.nothing_due")}
      </p>
    );
  }
  return (
    <ul className="pull-results">
      {results.map((r, i) => (
        <li key={`${r.meter_id}-${i}`}>
          <SyncStatusBadge status={r.status} />
          <span className="pull-meter">
            <strong>{byId.get(r.meter_id)?.name ?? t("settings.sync.meter_fallback", { id: r.meter_id })}</strong>
            <span className="muted small">
              {fmtDateTime(r.target)} · {tField(r.message, r.message_code, r.message_params)}
            </span>
          </span>
          {r.value !== null && (
            <span className="pull-value">
              {fmtNumber(r.value, 3)} {byId.get(r.meter_id)?.unit ?? ""}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

function PullCard({ s, connected }: { s: HASettings; connected: boolean }) {
  const { save, pull } = useHaMutations();
  const [time, setTime] = useState(s.pull_time);
  const [tz, setTz] = useState(s.timezone);
  useEffect(() => setTime(s.pull_time), [s.pull_time]);

  return (
    <section className="card pad">
      <SectionHeader icon="pull" title={t("settings.pull.title")} sub={t("settings.pull.sub")} />
      <Switch
        checked={s.pull_enabled}
        onChange={(v) => save.mutate({ pull_enabled: v })}
        label={t("settings.pull.switch", { time: s.pull_time })}
        hint={t("settings.pull.switch_hint")}
      />
      <div className="form-grid compact-grid">
        <label className="field">
          <span>{t("settings.pull.time")}</span>
          <input
            type="time"
            value={time}
            onChange={(e) => setTime(e.target.value)}
            onBlur={() => {
              if (/^\d{2}:\d{2}$/.test(time) && time !== s.pull_time) save.mutate({ pull_time: time });
            }}
          />
        </label>
        <label className="field">
          <span>{t("settings.pull.timezone")}</span>
          <input
            value={tz}
            onChange={(e) => setTz(e.target.value)}
            onBlur={() => tz.trim() !== s.timezone && save.mutate({ timezone: tz.trim() })}
            placeholder={t("settings.pull.timezone_placeholder")}
          />
        </label>
      </div>

      <details className="explain-details">
        <summary>
          <Icon name="info" size={16} /> {t("settings.pull.explain_title")}
        </summary>
        <ul>
          <li>
            <Icon name="ruler" size={16} />
            <span>{t("settings.pull.explain_units")}</span>
          </li>
          <li>
            <Icon name="trendDown" size={16} />
            <span>{rich(t("settings.pull.explain_review"))}</span>
          </li>
          <li>
            <Icon name="lock" size={16} />
            <span>{t("settings.pull.explain_readonly")}</span>
          </li>
        </ul>
      </details>

      <div className="form-actions">
        <button type="button" className="btn btn-primary" onClick={() => pull.mutate(undefined)} disabled={!connected || pull.isPending}>
          <Icon name="refresh" size={18} /> {pull.isPending ? t("settings.pull.running") : t("settings.pull.now")}
        </button>
      </div>
      <p className="muted small">{connected ? t("settings.pull.now_hint", { time: s.pull_time }) : t("settings.pull.connect_first")}</p>
      {pull.data && <PullResults results={pull.data} />}
      <ErrorBox error={pull.error ?? save.error} />
    </section>
  );
}

function PushCard({ s, connected }: { s: HASettings; connected: boolean }) {
  const { current } = useCurrentProperty();
  const { save, push } = useHaMutations();
  const sensors = useHaSensors(current?.id);
  const [all, setAll] = useState(false);
  const list = sensors.data ?? [];
  const shown = all ? list : list.slice(0, 6);

  return (
    <section className="card pad">
      <SectionHeader icon="send" title={t("settings.push.title")} sub={t("settings.push.sub")} />
      <Switch
        checked={s.push_enabled}
        onChange={(v) => save.mutate({ push_enabled: v })}
        label={t("settings.push.switch")}
        hint={t("settings.push.switch_hint")}
      />

      {sensors.isLoading && <Loading label={t("settings.push.preview_loading")} />}
      <ErrorBox error={sensors.error} />
      {list.length > 0 && (
        <>
          <h3 className="subsection-title">
            {current ? t("settings.push.preview_for", { title: current.title }) : t("settings.push.preview")} <span className="count">{list.length}</span>
          </h3>
          <ul className="sensor-list">
            {shown.map((x) => (
              <li key={x.entity_id}>
                <Icon name="sensor" size={16} />
                <span className="sensor-name">
                  <span>{x.attributes.friendly_name ?? x.entity_id}</span>
                  <code>{x.entity_id}</code>
                </span>
                <span className="sensor-state">
                  {typeof x.state === "number" ? fmtNumber(x.state, 3) : String(x.state ?? "–")}{" "}
                  <small>{x.attributes.unit_of_measurement ?? ""}</small>
                </span>
              </li>
            ))}
          </ul>
          {list.length > 6 && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAll((a) => !a)}>
              <Icon name={all ? "up" : "chevronDown"} size={16} /> {all ? t("common.show_less") : t("settings.push.show_all", { n: list.length })}
            </button>
          )}
        </>
      )}
      {sensors.isSuccess && list.length === 0 && <p className="muted small">{t("settings.push.nothing")}</p>}

      <div className="form-actions">
        <button type="button" className="btn btn-ghost" onClick={() => push.mutate()} disabled={!connected || push.isPending}>
          <Icon name="send" size={18} /> {push.isPending ? t("settings.push.sending") : t("settings.push.now")}
        </button>
      </div>
      {push.data && (
        <div className={`result ${push.data.errors.length ? "result-bad" : "result-good"}`}>
          <Icon name={push.data.errors.length ? "alertCircle" : "checkCircle"} size={20} />
          <div>
            <p>{rich(t("settings.push.sent", { n: push.data.pushed }))}</p>
            {tMsgs(push.data.errors, push.data.error_codes).map((e, i) => (
              <p key={i} className="small">
                {e}
              </p>
            ))}
          </div>
        </div>
      )}
      <ErrorBox error={push.error ?? save.error} />
    </section>
  );
}

function LogCard() {
  const { current } = useCurrentProperty();
  const { data: meters } = useMeters(current?.id);
  const log = useHaLog();
  const [shown, setShown] = useState(LOG_PAGE);
  const entries = log.data ?? [];
  return (
    <section className="card pad">
      <SectionHeader icon="history" title={t("settings.log.title")} sub={t("settings.log.sub")} />
      {log.isLoading && <Loading />}
      <ErrorBox error={log.error} />
      {log.data && <SyncLog entries={entries.slice(0, shown)} meters={meters} />}
      {entries.length > shown && (
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShown((n) => n + LOG_PAGE)}>
          <Icon name="chevronDown" size={16} /> {t("settings.log.older")}
        </button>
      )}
    </section>
  );
}

export function HomeAssistant() {
  const { data: s, isLoading, error } = useHaSettings();
  const { current } = useCurrentProperty();
  const connected = s ? s.mode === "addon" || s.mode === "token" : false;
  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>Home Assistant</h1>
          <p className="muted page-sub">
            <Icon name="ha" size={16} /> {t("settings.ha_page.sub")}
          </p>
        </div>
      </header>
      {isLoading && <Loading />}
      <ErrorBox error={error} />
      {s && (
        <>
          <ConnectionCard s={s} />
          {/* a second house can have its own Home Assistant */}
          {current && <PropertyHaCard propertyId={current.id} name={current.title} />}
          <PullCard s={s} connected={connected} />
          <PushCard s={s} connected={connected} />
          <LogCard />
        </>
      )}
    </div>
  );
}
