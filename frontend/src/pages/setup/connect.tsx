// Setup assistant, second part: meters, Home Assistant, location, summary.

import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { useMutation } from "@tanstack/react-query";
import { api } from "../../api/client";
import { useHaConnection, useHaMutations, useHaSettings, useInvalidateMeterData, useMeters, useSetup, useSetupMutations } from "../../api/hooks";
import type { CountryProfile, MeterIn, MeterKind, MeterOut, PropertyOut, PropertySetupOut } from "../../api/types";
import { useCountryProfile } from "../../lib/countries";
import { HaSensorPicker } from "../../components/HaSensorPicker";
import { Icon, KindBadge } from "../../components/Icon";
import { PropertyHaCard } from "../../components/PropertyHaCard";
import { ErrorBox, Loading, Switch } from "../../components/ui";
import { fmtInput, fmtNumber, fromLocalInput, nowLocalInput, parseDecimal, todayISO } from "../../lib/format";
import { isHeatPump, summaries } from "../../lib/household";
import { defaultDirection, defaultEnergyFactor, defaultUnitFor, kindInfo, meterLook } from "../../lib/kinds";
import { useCurrentProperty } from "../../lib/property";
import { useSubmitOnce } from "../../lib/useSubmitOnce";
import { objectTypeLabel } from "../../lib/propertyForm";
import { t, type TKey } from "../../i18n";
import { ConnectionCard } from "../HomeAssistant";
import { runningIndex, StepActions, StepHead, type QuestionStep, type StepProps } from "./frame";
import { historyCandidates, HistoryPart } from "./history";

/* ---------- meters ---------- */

const METER_CHOICES: { kind: MeterKind; hint: TKey }[] = [
  { kind: "electricity", hint: "setup.meters.hint.electricity" },
  { kind: "electricity_feed_in", hint: "setup.meters.hint.electricity_feed_in" },
  { kind: "heat_pump", hint: "setup.meters.hint.heat_pump" },
  { kind: "gas", hint: "setup.meters.hint.gas" },
  { kind: "water_cold", hint: "setup.meters.hint.water_cold" },
  { kind: "water_hot", hint: "setup.meters.hint.water_hot" },
  { kind: "heat", hint: "setup.meters.hint.heat" },
  { kind: "oil", hint: "setup.meters.hint.oil" },
];

function meterBody(kind: string, profile: CountryProfile, extra: Partial<MeterIn> = {}): MeterIn {
  const info = kindInfo(kind);
  const unit = defaultUnitFor(kind, profile);
  return {
    kind,
    name: info.defaultName,
    unit,
    direction: defaultDirection(kind),
    energy_factor: defaultEnergyFactor(kind, unit),
    share: 1,
    successor_id: null,
    retired: false,
    seasonal: false,
    exclude_from_statistics: false,
    meter_number: null,
    market_location_id: null,
    decimals: null,
    ha_entity_id: null,
    parent_id: null,
    tariff: "own",
    tariff_register: "single",
    formula: null,
    costs_enabled: true,
    waste_water_exempt: false,
    allow_negative: false,
    notes: null,
    portal_url: null,
    ...extra,
  };
}

/** Kinds that fit the answers so far (only suggested, never forced). */
function suggested(data: PropertySetupOut | undefined): Set<string> {
  const out = new Set<string>(["electricity", "water_cold"]);
  if (!data) return out;
  const today = todayISO();
  const s = data.setup;
  const heat = s.heating[runningIndex(s.heating, today)];
  const water = s.hot_water[runningIndex(s.hot_water, today)];
  if (heat?.type.startsWith("gas") || water?.type === "gas") out.add("gas");
  if (isHeatPump(heat?.type) && (heat?.metering === "submeter" || heat?.metering === "separate")) out.add("heat_pump");
  if (heat?.type === "oil") out.add("oil");
  if (heat?.type === "district") out.add("heat");
  if (s.pv.kwp > 0) out.add("electricity_feed_in");
  return out;
}

export function MetersStep(props: StepProps) {
  const meters = useMeters(props.propertyId ?? undefined);
  const setup = useSetup(props.propertyId ?? undefined);
  if (meters.isLoading || setup.isLoading) return <Loading />;
  if (!meters.data) return <ErrorBox error={meters.error} />;
  return <MetersForm {...props} meters={meters.data} setup={setup.data} />;
}

function MetersForm({ propertyId, next, back, meters, setup }: StepProps & { meters: MeterOut[]; setup: PropertySetupOut | undefined }) {
  const invalidate = useInvalidateMeterData();
  const { properties } = useCurrentProperty();
  const { profile } = useCountryProfile(properties.find((p) => p.id === propertyId)?.country);
  const active = meters.filter((m) => !m.retired && !m.formula);
  const existing = (kind: string) => active.filter((m) => m.kind === kind);
  const [picked, setPicked] = useState<Set<string>>(() => new Set([...suggested(setup)].filter((k) => existing(k).length === 0)));
  const [values, setValues] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);
  const once = useSubmitOnce();
  const heat = setup ? setup.setup.heating[runningIndex(setup.setup.heating, todayISO())] : undefined;

  const toggle = (kind: string, on: boolean) =>
    setPicked((prev) => {
      const nextSet = new Set(prev);
      if (on) nextSet.add(kind);
      else nextSet.delete(kind);
      return nextSet;
    });

  const create = useMutation({
    mutationFn: async (kinds: string[]) => {
      const created: MeterOut[] = [];
      // the main electricity meter first: a heat pump submeter hangs below it
      for (const kind of [...kinds].sort((a, b) => (a === "electricity" ? -1 : b === "electricity" ? 1 : 0))) {
        let extra: Partial<MeterIn> = {};
        if (kind === "heat_pump" && heat?.metering === "submeter") {
          const main = [...existing("electricity"), ...created.filter((m) => m.kind === "electricity")].find((m) => m.parent_id === null);
          if (main) extra = { parent_id: main.id, tariff: "parent" };
        }
        const m = await api.createMeter(propertyId!, meterBody(kind, profile, extra));
        created.push(m);
        const value = values[kind]?.trim() ? parseDecimal(values[kind]!) : null;
        if (value !== null) await api.createReading(m.id, { at: fromLocalInput(nowLocalInput()), value });
      }
      return created;
    },
    onSettled: invalidate,
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const kinds = [...picked].filter((k) => existing(k).length === 0);
    const bad = kinds.find((k) => values[k]?.trim() && parseDecimal(values[k]!) === null);
    if (bad) return setErr(t("setup.meters.err_number", { meter: kindInfo(bad).label, example: fmtInput(12345.6) }));
    setErr(null);
    if (kinds.length === 0) return next();
    // a fast double click must not create the meters twice
    once(() => create.mutateAsync(kinds, { onSuccess: next })).catch(() => {});
  };

  return (
    <form className="wiz-step" onSubmit={submit}>
      <StepHead icon="gauge" title={t("setup.meters.title")} lead={t("setup.meters.lead")} />
      <ul className="wiz-meters">
        {METER_CHOICES.map(({ kind, hint }) => {
          const info = kindInfo(kind);
          const have = existing(kind);
          const on = have.length > 0 || picked.has(kind);
          const id = `wiz-meter-${kind}`;
          return (
            <li key={kind} className={`card wiz-meter ${on ? "is-on" : ""}`}>
              <label className="wiz-meter-row" htmlFor={id}>
                <input id={id} type="checkbox" checked={on} disabled={have.length > 0} onChange={(e) => toggle(kind, e.target.checked)} />
                <KindBadge kind={kind} color={info.color} size={36} />
                <span className="wiz-meter-text">
                  <strong>{info.label}</strong>
                  <span className="muted small">{have.length > 0 ? t("setup.meters.existing", { names: have.map((m) => m.name).join(", ") }) : t(hint)}</span>
                </span>
                {have.length > 0 && <Icon name="checkCircle" size={20} className="wiz-meter-have" />}
              </label>
              {have.length === 0 && picked.has(kind) && (
                <div className="wiz-meter-value">
                  <label className="field">
                    <span>{t("setup.meters.value_label")}</span>
                    <div className="input-unit">
                      <input inputMode="decimal" value={values[kind] ?? ""} onChange={(e) => setValues((v) => ({ ...v, [kind]: e.target.value }))} placeholder={t("common.example", { example: fmtInput(12345.6) })} />
                      {defaultUnitFor(kind, profile) && <span className="unit" aria-hidden="true">{defaultUnitFor(kind, profile)}</span>}
                    </div>
                  </label>
                  {kind === "heat_pump" && heat?.metering === "submeter" && <p className="hint">{t("setup.meters.submeter_note")}</p>}
                </div>
              )}
            </li>
          );
        })}
      </ul>
      <p className="note">
        <Icon name="info" size={16} />
        <span>{t("setup.meters.later_note")}</span>
      </p>
      {err && <p className="field-error">{err}</p>}
      <ErrorBox error={create.error} />
      <StepActions onBack={back} pending={create.isPending} />
    </form>
  );
}

/* ---------- Home Assistant ---------- */

export function HaStep(props: StepProps) {
  const ha = useHaSettings();
  const meters = useMeters(props.propertyId ?? undefined);
  const connection = useHaConnection(props.propertyId ?? undefined);
  // a failed request must end the loading state: the form below asks for the connection again
  // when it mounts, which made an error (e.g. an older backend without the route) load forever
  if (connection.isError || ha.isError) {
    return (
      <form className="wiz-step" onSubmit={(e) => (e.preventDefault(), props.next())}>
        <StepHead icon="ha" title={t("setup.step.ha.title")} />
        <ErrorBox error={connection.error ?? ha.error} />
        <StepActions onBack={props.back} submitLabel={t("setup.skip")} />
      </form>
    );
  }
  if (ha.isLoading || meters.isLoading || connection.isLoading) return <Loading />;
  if (!ha.data) return <ErrorBox error={ha.error} />;
  return <HaForm {...props} meters={meters.data ?? []} />;
}

function HaForm({ propertyId, next, back, meters }: StepProps & { meters: MeterOut[] }) {
  const { data: s } = useHaSettings();
  const { save } = useHaMutations();
  const invalidate = useInvalidateMeterData();
  const { properties } = useCurrentProperty();
  // each property can use its own Home Assistant (e.g. a second house) – or the installation-wide one
  const { data: conn } = useHaConnection(propertyId ?? undefined);
  const connected = conn !== undefined && conn.effective !== "none";
  const defaultMissing = conn?.mode === "default" && conn.default_mode === "none";
  const readable = meters.filter((m) => !m.retired && !m.formula);
  const [links, setLinks] = useState<Record<number, string>>(() => Object.fromEntries(readable.map((m) => [m.id, m.ha_entity_id ?? ""])));
  const changed = readable.filter((m) => (links[m.id] ?? "") !== (m.ha_entity_id ?? ""));
  // after the sensors: offer the history from the long-term statistics of Home Assistant
  const [phase, setPhase] = useState<"links" | "history">("links");
  const candidates = connected ? historyCandidates(readable, links) : [];
  const done = () => (candidates.length > 0 ? setPhase("history") : next());

  const apply = useMutation({
    mutationFn: async () => {
      for (const m of changed) await api.updateMeter(m.id, { ha_entity_id: links[m.id] || null });
    },
    onSettled: invalidate,
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (changed.length === 0) return done();
    apply.mutate(undefined, { onSuccess: done });
  };

  if (!s) return null;
  if (phase === "history") return <HistoryPart meters={candidates} back={() => setPhase("links")} next={next} />;
  return (
    <div className="wiz-step">
      <StepHead
        icon="ha"
        title={t("setup.step.ha.title")}
        lead={t("setup.ha.lead")}
      />
      {/* both have their own forms (address, token, test), so they stay outside the step's form */}
      {propertyId !== null && <PropertyHaCard propertyId={propertyId} name={properties.find((p) => p.id === propertyId)?.title ?? ""} />}
      {defaultMissing && <ConnectionCard s={s} />}

      <form className="wiz-step" onSubmit={submit}>
        {connected && (
          <section className="card pad">
            <Switch
              checked={s.pull_enabled}
              onChange={(v) => save.mutate({ pull_enabled: v })}
              label={t("settings.pull.switch", { time: s.pull_time })}
              hint={t("setup.ha.pull_hint")}
            />
            <Switch
              checked={s.push_enabled}
              onChange={(v) => save.mutate({ push_enabled: v })}
              label={t("settings.push.switch")}
              hint={t("settings.push.sub")}
            />
            <ErrorBox error={save.error} />
          </section>
        )}

        {connected && readable.length > 0 && (
          <section className="card pad">
            <h2 className="subsection-title">{t("setup.ha.sensors_title")}</h2>
            <p className="hint">{t("setup.ha.sensors_hint")}</p>
            <ul className="wiz-sensors">
              {readable.map((m) => (
                <li key={m.id}>
                  <span className="wiz-sensor-meter">
                    <KindBadge kind={m.kind} color={meterLook(m).color} icon={meterLook(m).icon} size={28} />
                    <strong>{m.name}</strong>
                  </span>
                  <HaSensorPicker propertyId={propertyId ?? undefined} value={links[m.id] ?? ""} onChange={(v) => setLinks((l) => ({ ...l, [m.id]: v }))} meterUnit={m.unit} />
                </li>
              ))}
            </ul>
          </section>
        )}

        {!connected && (
          <p className="note">
            <Icon name="info" size={16} />
            <span>{t("setup.ha.none_note")}</span>
          </p>
        )}
        <ErrorBox error={apply.error} />
        <StepActions onBack={back} onSkip={next} pending={apply.isPending} />
      </form>
    </div>
  );
}

/* ---------- location ---------- */

/** Coordinate for an input field, with the decimal mark of the active language. */
const numStr = (v: number | null | undefined) => fmtInput(v);

export function LocationStep(props: StepProps) {
  const setup = useSetup(props.propertyId ?? undefined);
  if (setup.isLoading) return <Loading />;
  if (!setup.data) return <ErrorBox error={setup.error} />;
  return <LocationForm {...props} data={setup.data} />;
}

function LocationForm({ propertyId, next, back, data }: StepProps & { data: PropertySetupOut }) {
  const ha = useHaConnection(propertyId ?? undefined);
  const { save, fromHa, refresh } = useSetupMutations(propertyId!);
  const [lat, setLat] = useState(numStr(data.latitude));
  const [lon, setLon] = useState(numStr(data.longitude));
  const [err, setErr] = useState<string | null>(null);
  const connected = ha.data !== undefined && ha.data.effective !== "none";
  const dirty = lat !== numStr(data.latitude) || lon !== numStr(data.longitude);

  // weather data take up to a minute the first time: load them in the background
  const loadWeather = () => {
    if (!refresh.isPending) refresh.mutate();
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!dirty) {
      if (data.latitude !== null && data.weather_days === 0) loadWeather();
      return next();
    }
    const la = lat.trim() ? parseDecimal(lat) : null;
    const lo = lon.trim() ? parseDecimal(lon) : null;
    if ((lat.trim() && la === null) || (lon.trim() && lo === null)) return setErr(t("household.weather.err_numbers"));
    if ((la === null) !== (lo === null)) return setErr(t("household.weather.err_both"));
    if (la !== null && Math.abs(la) > 90) return setErr(t("household.weather.err_lat"));
    if (lo !== null && Math.abs(lo) > 180) return setErr(t("household.weather.err_lon"));
    setErr(null);
    save.mutate(
      { latitude: la, longitude: lo },
      {
        onSuccess: (d) => {
          if (d.latitude !== null) loadWeather();
          next();
        },
      },
    );
  };

  return (
    <form className="wiz-step" onSubmit={submit}>
      <StepHead
        icon="mapPin"
        title={t("setup.step.location.title")}
        lead={t("setup.location.lead")}
      />
      <section className="card pad">
        {connected && (
          <div className="inline-actions">
            <button
              type="button"
              className="btn btn-primary"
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
              <Icon name="ha" size={18} /> {fromHa.isPending ? t("household.weather.from_ha_pending") : t("setup.location.from_ha")}
            </button>
          </div>
        )}
        <ErrorBox error={fromHa.error} />
        <div className="form-grid">
          <label className="field">
            <span>{t("household.weather.lat")}</span>
            <input inputMode="decimal" value={lat} onChange={(e) => setLat(e.target.value)} placeholder={t("household.weather.lat_placeholder")} />
          </label>
          <label className="field">
            <span>{t("household.weather.lon")}</span>
            <input inputMode="decimal" value={lon} onChange={(e) => setLon(e.target.value)} placeholder={t("household.weather.lon_placeholder")} />
          </label>
        </div>
        <p className="hint">{t("setup.location.coords_hint")}</p>
        <p className="note">
          <Icon name="lock" size={16} />
          <span>{t("household.weather.privacy")}</span>
        </p>
      </section>
      {err && <p className="field-error">{err}</p>}
      <ErrorBox error={save.error} />
      <StepActions onBack={back} onSkip={next} pending={save.isPending} />
    </form>
  );
}

/* ---------- summary ---------- */

export function DoneStep({ property, onEdit }: { property: PropertyOut | undefined; onEdit: (step: QuestionStep) => void }) {
  const setup = useSetup(property?.id);
  const meters = useMeters(property?.id);
  const ha = useHaSettings();
  const conn = useHaConnection(property?.id);
  const sums = setup.data ? summaries(setup.data.setup, todayISO()) : null;
  const readable = (meters.data ?? []).filter((m) => !m.retired && !m.formula);
  const linked = readable.filter((m) => m.ha_entity_id).length;
  const withHistory = readable.filter((m) => m.reading_count >= 2).length;
  const haText =
    !ha.data || !conn.data || conn.data.effective === "none"
      ? t("settings.ha.not_connected")
      : [
          conn.data.effective === "own" ? t("haconn.status.own") : t("settings.ha.connected"),
          linked ? t("setup.done.ha_linked", { linked, total: readable.length }) : null,
          ha.data.pull_enabled ? t("setup.done.ha_pull", { time: ha.data.pull_time }) : null,
        ]
          .filter(Boolean)
          .join(" · ");
  const lat = setup.data?.latitude ?? null;
  const lon = setup.data?.longitude ?? 0;
  const coord = (v: number) => fmtNumber(Math.abs(v), 2, 2);
  const loc =
    lat !== null
      ? `${t(lat >= 0 ? "setup.done.lat_n" : "setup.done.lat_s", { value: coord(lat) })}, ${t(lon >= 0 ? "setup.done.lon_e" : "setup.done.lon_w", { value: coord(lon) })}`
      : t("setup.done.not_given");
  const s = setup.data?.setup;

  const rows: { step: QuestionStep; icon: string; label: string; value: string }[] = [
    {
      step: "property",
      icon: "building",
      label: t("setup.step.property.title"),
      value: property
        ? [property.title, property.object_type && objectTypeLabel(property.object_type), property.living_area ? `${fmtNumber(property.living_area, 0)} m²` : null]
            .filter(Boolean)
            .join(" · ")
        : "–",
    },
    { step: "heating", icon: "radiator", label: t("household.section.heating"), value: sums?.heating ?? "–" },
    { step: "heating", icon: "shower", label: t("household.section.hot_water"), value: sums?.hot_water ?? "–" },
    {
      step: "household",
      icon: "users",
      label: t("household.section.household"),
      value: sums && s ? [sums.household, s.pv.kwp > 0 && sums.pv, s.ev.length > 0 && sums.ev].filter(Boolean).join(" · ") : "–",
    },
    { step: "meters", icon: "gauge", label: t("setup.step.meters.title"), value: readable.length ? readable.map((m) => m.name).join(", ") : t("setup.done.no_meters") },
    {
      step: "bills",
      icon: "receipt",
      label: t("setup.step.bills.title"),
      value: readable.length ? t("setup.done.bills_value", { n: withHistory, total: readable.length }) : "–",
    },
    { step: "ha", icon: "ha", label: t("setup.step.ha.title"), value: haText },
    { step: "location", icon: "mapPin", label: t("household.weather.location"), value: loc },
  ];

  return (
    <div className="wiz-step">
      <StepHead icon="checkCircle" title={t("setup.done.title")} lead={t("setup.done.lead")} />
      <ul className="wiz-summary card">
        {rows.map((r) => (
          <li key={`${r.step}-${r.icon}`}>
            <Icon name={r.icon} size={20} className="wiz-summary-icon" />
            <span className="wiz-summary-text">
              <span className="muted small">{r.label}</span>
              <span>{r.value}</span>
            </span>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => onEdit(r.step)}>
              <Icon name="edit" size={16} /> {t("setup.done.edit")}
            </button>
          </li>
        ))}
      </ul>

      <h2 className="subsection-title">{t("setup.done.next_title")}</h2>
      <ul className="nav-list card">
        <NextLink to="/" icon="gauge" label={t("app.reading.title")} sub={t("setup.done.next_readings_sub")} />
        <NextLink to="/contracts/new" icon="contract" label={t("contracts.form.create")} sub={t("setup.done.next_contract_sub")} />
        <NextLink to="/import" icon="upload" label={t("setup.done.next_import")} sub={t("setup.done.next_import_sub")} />
        <NextLink to="/household" icon="sliders" label={t("setup.done.next_household")} sub={t("setup.done.next_household_sub")} />
      </ul>

      <div className="wiz-actions">
        <span />
        <Link to="/" className="btn btn-primary">
          {t("setup.done.to_overview")} <Icon name="arrowRight" size={18} />
        </Link>
      </div>
    </div>
  );
}

function NextLink({ to, icon, label, sub }: { to: string; icon: string; label: string; sub: string }) {
  return (
    <li>
      <Link to={to} className="nav-row">
        <span className="nav-row-icon">
          <Icon name={icon} size={20} />
        </span>
        <span className="nav-row-text">
          <span>{label}</span>
          <span className="muted small">{sub}</span>
        </span>
        <Icon name="chevron" size={18} className="nav-row-chevron" />
      </Link>
    </li>
  );
}
