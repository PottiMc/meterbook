import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../../api/client";
import { useHaConnection, useSetupMutations, useTemperatureSensors, useWeather } from "../../api/hooks";
import type { PropertySetupOut, WeatherPoint, WeatherProvider, WeatherRefreshOut } from "../../api/types";
import { Icon } from "../../components/Icon";
import { TemperatureChart } from "../../components/TemperatureChart";
import { ErrorBox, Loading, SectionHeader } from "../../components/ui";
import { currentLocale, t, tField } from "../../i18n";
import { fmtDate, fmtInput, fmtMonthYear, fmtNumber, parseDecimal, todayISO } from "../../lib/format";
import { fmtDelta, fmtTemp, weatherService } from "../../lib/setup";
import { fmtTempDiff } from "../../lib/temperature";
import { OptionCards } from "./form";

const numStr = (v: number | null | undefined) => fmtInput(v, 6);

/* ---------- weather & location ---------- */

const notConnected = (e: unknown) => e instanceof ApiError && e.status === 409;
/** weather refresh without problems (the backend answers with exactly the code "weather.updated") */
const refreshOk = (r: WeatherRefreshOut) => r.message_code === "weather.updated";

function SensorPicker({ propertyId, value, onChange }: { propertyId: number; value: string; onChange: (v: string) => void }) {
  // the outdoor sensor comes from the Home Assistant of this property
  const ha = useHaConnection(propertyId);
  const connected = ha.data !== undefined && ha.data.effective !== "none";
  const sensors = useTemperatureSensors(connected, propertyId);
  const [search, setSearch] = useState("");
  if (ha.isLoading || sensors.isLoading) return <Loading label={t("household.weather.searching_sensors")} />;
  if (!connected || notConnected(sensors.error)) {
    return (
      <p className="note">
        <Icon name="plug" size={16} />
        <span>
          {t("household.weather.ha_not_connected")} <Link to="/home-assistant">{t("household.weather.to_settings")}</Link>
        </span>
      </p>
    );
  }
  if (sensors.error) return <ErrorBox error={sensors.error} />;
  // outdoor sensors first: Home Assistant usually has many indoor ones too (the names are user data,
  // so German "außen" is matched as well as the English words)
  const outdoor = (n: string) => (/au(ss|ß)en|outdoor|outside|exterior/i.test(n) ? 0 : 1);
  const list = [...(sensors.data ?? [])].sort((a, b) => outdoor(`${a.name} ${a.entity_id}`) - outdoor(`${b.name} ${b.entity_id}`) || a.name.localeCompare(b.name, currentLocale()));
  const q = search.trim().toLowerCase();
  const filtered = q ? list.filter((s) => `${s.name} ${s.entity_id}`.toLowerCase().includes(q)) : list;
  if (list.length === 0) return <p className="muted small">{t("household.weather.no_sensors")}</p>;
  return (
    <div className="temp-picker">
      {list.length > 8 && (
        <div className="ha-search">
          <Icon name="search" size={18} />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("household.weather.search_placeholder")}
            aria-label={t("household.weather.search_label")}
          />
        </div>
      )}
      <ul className="ha-list" role="listbox" aria-label={t("household.weather.sensors_label")}>
        {filtered.map((s) => {
          const n = Number(s.state);
          const on = s.entity_id === value;
          return (
            <li key={s.entity_id}>
              <button type="button" role="option" aria-selected={on} className={`ha-option ${on ? "is-selected" : ""}`} onClick={() => onChange(s.entity_id)}>
                <span className="ha-entity-icon">
                  <Icon name="thermometer" size={18} />
                </span>
                <span className="ha-entity-text">
                  <strong>{s.name}</strong>
                  <code>{s.entity_id}</code>
                </span>
                <span className="ha-entity-state">
                  {Number.isFinite(n) && s.state.trim() !== "" ? fmtNumber(n, 1) : s.state} <small>{s.unit ?? ""}</small>
                </span>
                {on && <Icon name="check" size={18} className="opt-check-inline" />}
              </button>
            </li>
          );
        })}
        {filtered.length === 0 && <li className="muted small">{t("household.weather.no_match")}</li>}
      </ul>
    </div>
  );
}

export function WeatherCard({ propertyId, data }: { propertyId: number; data: PropertySetupOut }) {
  const { save, fromHa, refresh } = useSetupMutations(propertyId);
  const [lat, setLat] = useState(numStr(data.latitude));
  const [lon, setLon] = useState(numStr(data.longitude));
  const [source, setSource] = useState(data.temperature_source === "ha" ? "ha" : "service");
  const [provider, setProvider] = useState<string>(data.weather_provider || "auto");
  const [entity, setEntity] = useState(data.temperature_entity ?? "");
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const year = Number(todayISO().slice(0, 4));
  const weather = useWeather(propertyId, "month", `${year}-01-01`, `${year}-12-31`);
  const dirty =
    lat !== numStr(data.latitude) ||
    lon !== numStr(data.longitude) ||
    source !== (data.temperature_source === "ha" ? "ha" : "service") ||
    provider !== (data.weather_provider || "auto") ||
    (source === "ha" && entity !== (data.temperature_entity ?? ""));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const la = lat.trim() ? parseDecimal(lat) : null;
    const lo = lon.trim() ? parseDecimal(lon) : null;
    if ((lat.trim() && la === null) || (lon.trim() && lo === null)) return setErr(t("household.weather.err_numbers"));
    if ((la === null) !== (lo === null)) return setErr(t("household.weather.err_both"));
    if (la !== null && Math.abs(la) > 90) return setErr(t("household.weather.err_lat"));
    if (lo !== null && Math.abs(lo) > 180) return setErr(t("household.weather.err_lon"));
    if (source === "ha" && !entity) return setErr(t("household.weather.err_sensor"));
    setErr(null);
    save.mutate(
      {
        latitude: la,
        longitude: lo,
        temperature_source: source as "service" | "ha",
        temperature_entity: source === "ha" ? entity : null,
        weather_provider: provider as WeatherProvider,
      },
      {
        onSuccess: (d) => {
          setLat(numStr(d.latitude));
          setLon(numStr(d.longitude));
          setSaved(true);
        },
      },
    );
  };

  const haDiff = weather.data?.ha_vs_service;
  const result = refresh.data;
  // the service in use; for "auto" the server decides by the saved location
  const service = weatherService(provider === "auto" ? data.weather_service : provider);
  const modelData = provider === "open-meteo" || (provider === "auto" && data.weather_service === "open-meteo");

  return (
    <form className="card pad form-section" onSubmit={submit}>
      <SectionHeader icon="mapPin" title={t("household.weather.location")} sub={t("household.weather.location_sub")} />
      <div className="form-grid">
        <label className="field">
          <span>{t("household.weather.lat")}</span>
          <input inputMode="decimal" value={lat} onChange={(e) => (setLat(e.target.value), setSaved(false))} placeholder={t("household.weather.lat_placeholder")} />
        </label>
        <label className="field">
          <span>{t("household.weather.lon")}</span>
          <input inputMode="decimal" value={lon} onChange={(e) => (setLon(e.target.value), setSaved(false))} placeholder={t("household.weather.lon_placeholder")} />
        </label>
      </div>
      <div className="inline-actions">
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          disabled={fromHa.isPending}
          onClick={() =>
            fromHa.mutate(undefined, {
              onSuccess: (d) => {
                setLat(numStr(d.latitude));
                setLon(numStr(d.longitude));
              },
            })
          }
        >
          <Icon name="ha" size={16} /> {fromHa.isPending ? t("household.weather.from_ha_pending") : t("household.weather.from_ha")}
        </button>
      </div>
      <ErrorBox error={fromHa.error} />
      <p className="note">
        <Icon name="lock" size={16} />
        <span>{t("household.weather.privacy")}</span>
      </p>

      <h3 className="subsection-title">{t("household.weather.service_title")}</h3>
      <OptionCards
        legend={t("household.weather.service_title")}
        hideLegend
        variant="pills"
        choices={[
          { value: "auto", label: t("household.weather.provider_auto") },
          { value: "dwd", label: t("household.weather.source_dwd") },
          { value: "open-meteo", label: "Open-Meteo" },
        ]}
        value={provider}
        onChange={(v) => (setProvider(v), setSaved(false))}
      />
      <p className="hint">
        {provider === "auto"
          ? t("household.weather.provider_auto_hint")
          : provider === "dwd"
            ? t("household.weather.provider_dwd_hint")
            : t("household.weather.provider_open_meteo_hint")}
        {provider === "auto" && data.latitude !== null && !dirty && ` ${t("household.weather.provider_for_location", { service: service.label })}`}{" "}
        {t("household.weather.provider_reload")}
      </p>

      <h3 className="subsection-title">{t("household.weather.outdoor_temp")}</h3>
      <OptionCards
        legend={t("household.weather.source_legend")}
        choices={[
          { value: "service", label: service.label, icon: "cloud", hint: modelData ? t("household.weather.source_model_hint") : t("household.weather.source_dwd_hint") },
          { value: "ha", label: t("household.weather.source_ha"), icon: "sensor", hint: t("household.weather.source_ha_hint") },
        ]}
        value={source}
        onChange={(v) => (setSource(v), setSaved(false))}
      />
      {source === "ha" && (
        <>
          <SensorPicker propertyId={propertyId} value={entity} onChange={(v) => (setEntity(v), setSaved(false))} />
          <p className="hint">{t("household.weather.ha_hint", { service: service.key })}</p>
        </>
      )}
      {haDiff !== null && haDiff !== undefined && Math.abs(haDiff) >= 0.05 && (
        <p className="note">
          <Icon name="thermometer" size={16} />
          <span>
            {t("household.weather.ha_diff", {
              diff: fmtDelta(haDiff),
              dir: haDiff > 0 ? "warmer" : "colder",
              service: service.key,
            })}
          </span>
        </p>
      )}

      {err && <p className="field-error">{err}</p>}
      <ErrorBox error={save.error} />
      <div className="form-actions">
        {saved && !dirty && (
          <span className="saved">
            <Icon name="check" size={16} /> {t("common.saved")}
          </span>
        )}
        <button type="submit" className="btn btn-primary" disabled={save.isPending || !dirty}>
          {save.isPending ? t("common.saving") : t("common.save")}
        </button>
      </div>

      <div className="weather-status">
        <div className="weather-status-text">
          <span className="weather-status-title">
            <Icon name="calendar" size={16} /> {t("household.weather.data_title")}
          </span>
          <span className="muted small">
            {data.weather_days > 0
              ? t("household.weather.days_until", { n: data.weather_days, date: fmtDate(data.weather_until) })
              : data.latitude === null
                ? t("household.weather.none_location")
                : t("household.weather.none")}
          </span>
        </div>
        <button type="button" className="btn btn-ghost" disabled={refresh.isPending || dirty || data.latitude === null} onClick={() => refresh.mutate()}>
          <Icon name="refresh" size={18} className={refresh.isPending ? "spin" : undefined} />
          {refresh.isPending ? t("common.loading") : t("household.weather.refresh")}
        </button>
      </div>
      {refresh.isPending && (
        <p className="note" role="status">
          <span className="spinner" aria-hidden="true" />
          <span>{t(source === "ha" ? "household.weather.fetching_ha" : "household.weather.fetching", { service: service.key })}</span>
        </p>
      )}
      {result && !refresh.isPending && (
        <p className={`note ${refreshOk(result) ? "" : "note-warn"}`} role="status">
          <Icon name={refreshOk(result) ? "checkCircle" : "warning"} size={16} />
          <span>
            {t(result.ha_days ? "household.weather.result_both" : "household.weather.result_service", {
              days: result.service_days,
              ha: result.ha_days,
              service: weatherService(result.service).key,
              message: tField(result.message, result.message_code, result.message_params),
            })}
          </span>
        </p>
      )}
      <ErrorBox error={refresh.error} />
      {dirty && <p className="hint">{t("household.weather.save_first")}</p>}
      {data.latitude !== null && (
        <p className="muted small">
          {t("household.weather.credit")}{" "}
          <a href={service.url} target="_blank" rel="noreferrer">
            {service.credit}
          </a>
        </p>
      )}
    </form>
  );
}

export function TemperatureCard({ propertyId, data }: { propertyId: number; data: PropertySetupOut }) {
  const nowYear = Number(todayISO().slice(0, 4));
  const [year, setYear] = useState(nowYear);
  const weather = useWeather(propertyId, "month", `${year}-01-01`, `${year}-12-31`);
  const points = useMemo(() => {
    const out: (WeatherPoint | undefined)[] = Array(12).fill(undefined);
    for (const p of weather.data?.points ?? []) if (p.start.startsWith(String(year))) out[Number(p.start.slice(5, 7)) - 1] = p;
    return out;
  }, [weather.data, year]);
  const currentMonth = year === nowYear ? Number(todayISO().slice(5, 7)) - 1 : 11;
  const [month, setMonth] = useState<number | null>(null);
  useEffect(() => setMonth(null), [year]);
  const sel = month ?? currentMonth;
  const p = points[sel];
  // first year with data: count back the stored days from the last one
  const firstYear = data.weather_until
    ? Number(new Date(Date.parse(data.weather_until) - data.weather_days * 86_400_000).toISOString().slice(0, 4))
    : nowYear;
  const diff = p && p.t_mean !== null && p.t_normal !== null ? p.t_mean - p.t_normal : null;
  const est = p && p.kind !== "measured";

  if (data.weather_days === 0 && !weather.data?.points.some((x) => x.t_mean !== null)) return null;

  return (
    <section className={`card chart-card temp-card ${weather.isFetching ? "is-fetching" : ""}`}>
      <header className="chart-card-head">
        <h2>{t("household.temp.title")}</h2>
        <div className="chart-nav">
          <button type="button" className="icon-btn icon-btn-sm" disabled={year <= firstYear} onClick={() => setYear(year - 1)} aria-label={t("household.temp.prev_year")}>
            <Icon name="back" size={18} />
          </button>
          <span className="chart-nav-label">{year}</span>
          <button type="button" className="icon-btn icon-btn-sm" disabled={year >= nowYear} onClick={() => setYear(year + 1)} aria-label={t("household.temp.next_year")}>
            <Icon name="chevron" size={18} />
          </button>
        </div>
      </header>
      <p className="legend small">
        <span className="lg-item">
          <span className="lg lg-tline" /> {year}
        </span>
        <span className="lg-item">
          <span className="lg lg-tline is-est" /> {t("household.temp.forecast")}
        </span>
        <span className="lg-item">
          <span className="lg lg-tnormal" /> {t("household.temp.normal_legend")}
        </span>
      </p>
      {weather.isLoading ? (
        <div className="chart-placeholder" aria-label={t("household.temp.chart_loading")} />
      ) : (
        <TemperatureChart points={points} year={year} selected={sel} onSelect={setMonth} />
      )}
      <ErrorBox error={weather.error} />
      {p && (
        <div className="detail-row" aria-live="polite">
          <div className="detail-left">
            <span className="detail-title">
              {fmtMonthYear(`${year}-${String(sel + 1).padStart(2, "0")}`)}
              {p.kind === "mixed"
                ? ` · ${t("household.temp.kind_mixed")}`
                : p.kind === "forecast"
                  ? ` · ${t("household.temp.forecast")}`
                  : p.kind === "normal"
                    ? ` · ${t("household.temp.kind_normal")}`
                    : ""}
            </span>
            <span className="detail-value">
              {p.t_mean === null ? t("common.no_data") : `${est ? "≈ " : "Ø "}${fmtTemp(p.t_mean)}`}
            </span>
          </div>
          <div className="detail-right">
            <span className="muted small">{t("household.temp.normal", { value: fmtTemp(p.t_normal) })}</span>
            {diff !== null && p.kind !== "normal" && Math.abs(diff) >= 0.1 && (
              <span className={`trend-chip tone-${diff > 0 ? "warn" : "info"}`}>
                {t("household.temp.diff", { diff: fmtTempDiff(Math.abs(diff)), dir: diff > 0 ? "warmer" : "colder" })}
              </span>
            )}
          </div>
        </div>
      )}
      {p && p.hdd !== null && (
        <p className="muted small temp-hdd">
          {t("household.temp.hdd", { value: fmtNumber(p.hdd, 0) })}
          {p.hdd_normal !== null ? ` ${t("household.temp.hdd_normal", { value: fmtNumber(p.hdd_normal, 0) })}` : ""}
          {p.sunshine_h !== null ? ` · ${t("household.temp.sunshine", { value: fmtNumber(p.sunshine_h, 0) })}` : ""}
        </p>
      )}
    </section>
  );
}

