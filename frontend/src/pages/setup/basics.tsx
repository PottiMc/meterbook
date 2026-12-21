// Setup assistant, first part: welcome, property, heating & hot water, household & devices.

import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { usePropertyMutations, useSetup } from "../../api/hooks";
import type { PropertyOut, SetupV2 } from "../../api/types";
import { Icon } from "../../components/Icon";
import { ErrorBox, Loading, Switch } from "../../components/ui";
import { fmtInput, todayISO } from "../../lib/format";
import { useSubmitOnce } from "../../lib/useSubmitOnce";
import {
  DEFAULT_STANDARD,
  FLOW_TEMP_CHOICES,
  flowTempOf,
  HEATING_TYPES,
  HOT_WATER_TYPES,
  isHeatPump,
  METERING_CHOICES,
  newEv,
  newHeating,
  newHotWater,
  PROFILE_CHOICES,
  PV_ORIENTATION,
  STANDARDS,
  type Choice,
} from "../../lib/household";
import { CountryCurrencyFields } from "../../components/CountryCurrencyFields";
import { RestoreFromFile } from "../../components/RestoreFromFile";
import { fromForm, OBJECT_TYPES, objectTypeLabel, toForm, type PropertyForm } from "../../lib/propertyForm";
import { FormContext, Group, NumField, OptionCards, SelectField } from "../household/form";
import { Compass } from "../household/sections";
import { rich } from "../meter/rich";
import { t } from "../../i18n";
import { runningIndex, StepActions, StepHead, STEPS, stepSub, stepTitle, useFieldErrors, useSetupSaver, type StepProps } from "./frame";

/* ---------- welcome ---------- */

export function StartStep({
  firstRun,
  current,
  target,
  onTarget,
  onStart,
  onLater,
}: {
  firstRun: boolean;
  current: PropertyOut | undefined;
  target: "current" | "new";
  onTarget: (t: "current" | "new") => void;
  onStart: () => void;
  onLater: () => void;
}) {
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onStart();
  };
  return (
    <form className="wiz-step" onSubmit={submit}>
      <StepHead
        icon="sparkles"
        title={firstRun ? t("setup.welcome.title_first") : t("setup.welcome.title_again")}
        lead={firstRun ? t("setup.welcome.lead_first") : t("setup.welcome.lead_again")}
      />

      <ol className="wiz-preview card">
        {STEPS.map((s, i) => (
          <li key={s.id}>
            <span className="wiz-preview-num">{i + 1}</span>
            <Icon name={s.icon} size={20} className="wiz-preview-icon" />
            <span className="wiz-preview-text">
              <strong>{stepTitle(s.id)}</strong>
              <span className="muted small">{stepSub(s.id)}</span>
            </span>
          </li>
        ))}
      </ol>

      {current && (
        <OptionCards
          legend={t("setup.welcome.target_legend")}
          variant="list"
          choices={[
            { value: "current", label: t("setup.welcome.target_current", { title: current.title }), icon: "home", hint: t("setup.welcome.target_current_hint") },
            { value: "new", label: t("setup.welcome.target_new"), icon: "plus", hint: t("setup.welcome.target_new_hint") },
          ]}
          value={target}
          onChange={(v) => onTarget(v === "new" ? "new" : "current")}
        />
      )}

      {firstRun && (
        <p className="note">
          <Icon name="upload" size={16} />
          <span>{rich(t("setup.welcome.import"), { link: (c) => <Link to="/import">{c}</Link> })}</span>
        </p>
      )}

      {/* moving from another installation (e.g. stable → beta add-on): take everything over at once */}
      <section className="card pad wiz-restore">
        <strong>{t("setup.welcome.restore_title")}</strong>
        <p className="muted small">{rich(t("setup.welcome.restore_text"))}</p>
        <RestoreFromFile replaces={current !== undefined} />
      </section>

      <StepActions onSkip={onLater} skipLabel={t("setup.later")} submitLabel={t("setup.welcome.start")} />
    </form>
  );
}

/* ---------- property ---------- */

export function PropertyStep({ property, next, back, onCreated }: StepProps & { property: PropertyOut | undefined; onCreated: (p: PropertyOut) => void }) {
  const { create, update } = usePropertyMutations();
  const saver = useSetupSaver();
  const once = useSubmitOnce();
  const [f, setF] = useState<PropertyForm>(() => toForm(property));
  const [err, setErr] = useState<string | null>(null);
  const mutation = property ? update : create;
  const set = (k: keyof PropertyForm, v: string) => setF((prev) => ({ ...prev, [k]: v }));
  const pending = mutation.isPending || saver.isPending;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const { body, error } = fromForm(f);
    if (!body) return setErr(error ?? null);
    setErr(null);
    // the household setup keeps its own copy of persons and living area: keep both in step
    const syncSetup = (id: number) =>
      saver.mutate(
        {
          propertyId: id,
          change: (s) => ({
            ...s,
            household: {
              ...s.household,
              persons: body.household_size ?? s.household.persons,
              living_area: body.living_area ?? s.household.living_area,
            },
          }),
        },
        { onSuccess: next },
      );
    if (property) update.mutate({ id: property.id, body }, { onSuccess: () => syncSetup(property.id) });
    else
      // a fast double click must not create the property twice
      once(() =>
        create.mutateAsync(body, {
          onSuccess: (p) => {
            onCreated(p);
            syncSetup(p.id);
          },
        }),
      ).catch(() => {});
  };

  return (
    <form className="wiz-step" onSubmit={submit}>
      <StepHead icon="building" title={property ? t("setup.property.title_edit") : t("setup.property.title_new")} lead={t("setup.property.lead")} />
      <section className="card pad">
        <div className="form-grid">
          <CountryCurrencyFields country={f.country} currency={f.currency} onChange={(patch) => setF((prev) => ({ ...prev, ...patch }))} />
        </div>
      </section>

      <section className="card pad">
        <div className="form-grid">
          <label className="field field-wide">
            <span>{t("common.name")}</span>
            <input value={f.title} onChange={(e) => set("title", e.target.value)} placeholder={t("property.name_placeholder")} required autoFocus={!property} />
          </label>
        </div>
        <OptionCards
          legend={t("property.object_type")}
          variant="pills"
          choices={(f.object_type && !OBJECT_TYPES.includes(f.object_type) ? [f.object_type, ...OBJECT_TYPES] : OBJECT_TYPES).map((v) => ({ value: v, label: objectTypeLabel(v) }))}
          value={f.object_type}
          onChange={(v) => set("object_type", v)}
        />
        <div className="form-grid">
          <label className="field">
            <span>{t("property.living_area")}</span>
            <input inputMode="decimal" value={f.living_area} onChange={(e) => set("living_area", e.target.value)} placeholder={t("common.example", { example: 120 })} />
          </label>
          <label className="field">
            <span>{t("property.household_size")}</span>
            <input inputMode="numeric" value={f.household_size} onChange={(e) => set("household_size", e.target.value)} placeholder={t("common.example", { example: 3 })} />
          </label>
        </div>
        <p className="hint">{t("setup.property.basis_hint")}</p>
      </section>

      <section className="card pad">
        <div className="form-grid">
          <label className="field">
            <span>{t("property.postal_code")}</span>
            <input autoComplete="postal-code" inputMode="numeric" value={f.postal_code} onChange={(e) => set("postal_code", e.target.value)} />
          </label>
          <label className="field">
            <span>{t("property.locality")}</span>
            <input autoComplete="address-level2" value={f.locality} onChange={(e) => set("locality", e.target.value)} />
          </label>
        </div>
        <p className="hint">{t("property.local_note")}</p>
      </section>

      {err && <p className="field-error">{err}</p>}
      <ErrorBox error={mutation.error ?? saver.error} />
      <StepActions onBack={back} pending={pending} />
    </form>
  );
}

/* ---------- heating & hot water ---------- */

/** "Not given" entry of a select (a function, so the label follows the active language). */
const unknownChoice = (): Choice => ({ value: "", label: t("setup.heating.unknown") });

export function HeatingStep(props: StepProps) {
  const setup = useSetup(props.propertyId ?? undefined);
  if (setup.isLoading) return <Loading />;
  if (!setup.data) return <ErrorBox error={setup.error} />;
  return <HeatingForm {...props} setup={setup.data.setup} />;
}

function HeatingForm({ propertyId, next, back, setup }: StepProps & { setup: SetupV2 }) {
  const today = todayISO();
  const saver = useSetupSaver();
  const { ctx, invalid } = useFieldErrors();
  const heat = setup.heating[runningIndex(setup.heating, today)];
  const water = setup.hot_water[runningIndex(setup.hot_water, today)];
  const [type, setType] = useState(heat?.type ?? "");
  const [metering, setMetering] = useState(heat?.metering ?? "main");
  const [flowTemp, setFlowTemp] = useState(String(heat ? flowTempOf(heat) : 35));
  const [standard, setStandard] = useState(heat?.standard ?? "");
  const [buildYear, setBuildYear] = useState<number | null>(heat?.build_year ?? null);
  const [hotWater, setHotWater] = useState(water?.type ?? "");
  const hp = isHeatPump(type);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!type && !hotWater) return next();
    saver.mutate(
      {
        propertyId: propertyId!,
        change: (s) => {
          let heating = s.heating;
          if (type) {
            const temp = Number(flowTemp);
            const patch = {
              type,
              metering: hp ? metering : "main",
              standard: standard || null,
              build_year: buildYear,
              ...(hp ? { flow_temp: temp, flow: temp <= 35 ? "underfloor" : "radiator" } : {}),
            };
            const i = runningIndex(heating, today);
            heating = i >= 0 ? heating.map((h, j) => (j === i ? { ...h, ...patch } : h)) : [...heating, { ...newHeating(), ...patch }];
          }
          let hot = s.hot_water;
          if (hotWater) {
            const i = runningIndex(hot, today);
            const patch = (backup: string | null) => ({ type: hotWater, backup: hotWater === "solar" ? (backup ?? "heating") : backup });
            hot = i >= 0 ? hot.map((w, j) => (j === i ? { ...w, ...patch(w.backup) } : w)) : [...hot, { ...newHotWater(), ...patch(null) }];
          }
          return { ...s, heating, hot_water: hot };
        },
      },
      { onSuccess: next },
    );
  };

  return (
    <FormContext.Provider value={ctx}>
      <form className="wiz-step" onSubmit={submit}>
        <StepHead icon="radiator" title={t("setup.step.heating.title")} lead={t("setup.heating.lead")} />
        <section className="card pad">
          <OptionCards legend={t("setup.heating.type_legend")} choices={HEATING_TYPES} value={type} onChange={setType} cols={3} />
          {hp && (
            <>
              <OptionCards legend={t("household.heat.metering_legend")} variant="list" choices={METERING_CHOICES} value={metering} onChange={setMetering} />
              <OptionCards legend={t("household.heat.distribution")} choices={FLOW_TEMP_CHOICES} value={flowTemp} onChange={setFlowTemp} cols={3} />
            </>
          )}
          {type && (
            <Group title={t("setup.heating.building")} hint={t("setup.heating.building_hint")}>
              <div className="form-grid">
                <NumField
                  label={t("household.heat.build_year")}
                  value={buildYear}
                  onChange={setBuildYear}
                  integer
                  placeholder={t("household.heat.build_year_placeholder")}
                  path="heating.build_year"
                />
                <SelectField
                  label={t("setup.heating.condition")}
                  value={standard}
                  onChange={setStandard}
                  choices={[unknownChoice(), ...STANDARDS.map((s) => ({ value: s.value, label: s.hint ? `${s.label} (${s.hint})` : s.label }))]}
                />
              </div>
              {!standard && !buildYear && (
                <p className="hint">{t("setup.heating.default_standard", { standard: STANDARDS.find((s) => s.value === DEFAULT_STANDARD)?.label ?? "" })}</p>
              )}
            </Group>
          )}
        </section>

        <section className="card pad">
          <OptionCards legend={t("household.hw.type_legend")} choices={HOT_WATER_TYPES} value={hotWater} onChange={setHotWater} cols={3} />
        </section>

        {(heat || water) && (
          <p className="note">
            <Icon name="info" size={16} />
            <span>{t("setup.heating.changed_note")}</span>
          </p>
        )}
        <ErrorBox error={saver.error} />
        <StepActions onBack={back} onSkip={next} pending={saver.isPending} disabled={invalid} />
      </form>
    </FormContext.Provider>
  );
}

/* ---------- household & devices ---------- */

export function HouseholdStep(props: StepProps) {
  const setup = useSetup(props.propertyId ?? undefined);
  if (setup.isLoading) return <Loading />;
  if (!setup.data) return <ErrorBox error={setup.error} />;
  return <HouseholdForm {...props} setup={setup.data.setup} />;
}

function HouseholdForm({ propertyId, next, back, setup }: StepProps & { setup: SetupV2 }) {
  const saver = useSetupSaver();
  const { ctx, invalid } = useFieldErrors();
  const [profile, setProfile] = useState(setup.household.profile || "average");
  const [pv, setPv] = useState(setup.pv.kwp > 0);
  const [kwp, setKwp] = useState<number | null>(setup.pv.kwp || null);
  const [battery, setBattery] = useState<number | null>(setup.pv.battery_kwh || null);
  // without a system yet the stored orientation is only the default: let the user choose
  const [orientation, setOrientation] = useState(setup.pv.kwp > 0 ? setup.pv.orientation : "");
  const [ev, setEv] = useState(setup.ev.length > 0);
  const [km, setKm] = useState<number | null>(setup.ev[0]?.km_year ?? (setup.ev[0]?.km_week ? setup.ev[0].km_week * 52 : 12000));
  const [pool, setPool] = useState(setup.pool.enabled);
  const [cooling, setCooling] = useState(setup.cooling.enabled);
  const [err, setErr] = useState<string | null>(null);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (pv && !kwp) return setErr(t("setup.household.err_pv"));
    if (pv && !orientation) return setErr(t("setup.household.err_pv_orientation"));
    setErr(null);
    saver.mutate(
      {
        propertyId: propertyId!,
        change: (s) => ({
          ...s,
          household: { ...s.household, profile },
          pv: { ...s.pv, kwp: pv ? (kwp ?? 0) : 0, battery_kwh: pv ? (battery ?? 0) : 0, ...(pv ? { orientation } : {}) },
          ev: ev ? (s.ev.length ? s.ev.map((x, i) => (i === 0 ? { ...x, km_year: km ?? 12000, km_week: null } : x)) : [{ ...newEv(0), km_year: km ?? 12000 }]) : [],
          pool: { ...s.pool, enabled: pool },
          cooling: { ...s.cooling, enabled: cooling },
        }),
      },
      { onSuccess: next },
    );
  };

  return (
    <FormContext.Provider value={ctx}>
      <form className="wiz-step" onSubmit={submit}>
        <StepHead icon="users" title={t("setup.step.household.title")} lead={t("setup.household.lead")} />
        <section className="card pad">
          <OptionCards legend={t("setup.household.profile_legend")} variant="list" choices={PROFILE_CHOICES} value={profile} onChange={setProfile} />
        </section>

        <section className="card pad wiz-toggles">
          <div className="wiz-toggle">
            <Switch checked={pv} onChange={setPv} label={<><Icon name="solarPanel" size={18} /> {t("setup.household.pv")}</>} hint={t("setup.household.pv_hint")} />
            {pv && (
              <div className="wiz-toggle-body">
                <div className="form-grid">
                  <NumField label={t("household.power")} unit="kWp" value={kwp} onChange={setKwp} placeholder={t("common.example", { example: fmtInput(9.8) })} path="pv.kwp" />
                  <NumField label={t("household.pv.battery")} unit="kWh" value={battery} onChange={setBattery} placeholder={t("household.pv.no_battery")} path="pv.battery_kwh" />
                </div>
                <OptionCards
                  legend={t("household.pv.orientation")}
                  choices={PV_ORIENTATION}
                  value={orientation}
                  onChange={setOrientation}
                  cols={4}
                  path="pv.orientation"
                  renderIcon={(c) => <Compass deg={PV_ORIENTATION.find((o) => o.value === c.value)?.deg ?? []} />}
                />
              </div>
            )}
          </div>
          <div className="wiz-toggle">
            <Switch checked={ev} onChange={setEv} label={<><Icon name="car" size={18} /> {t("setup.household.ev")}</>} />
            {ev && (
              <div className="form-grid wiz-toggle-body">
                <NumField label={t("household.ev.mileage")} unit={t("household.unit.km_year")} value={km} onChange={setKm} placeholder="12000" path="ev.km_year" />
                {setup.ev.length > 1 && <p className="hint">{t("setup.household.ev_more", { n: setup.ev.length })}</p>}
              </div>
            )}
          </div>
          <div className="wiz-toggle">
            <Switch checked={pool} onChange={setPool} label={<><Icon name="pool" size={18} /> {t("household.section.pool")}</>} hint={t("setup.household.pool_hint")} />
          </div>
          <div className="wiz-toggle">
            <Switch checked={cooling} onChange={setCooling} label={<><Icon name="fan" size={18} /> {t("household.section.cooling")}</>} hint={t("setup.household.cooling_hint")} />
          </div>
        </section>

        {err && <p className="field-error">{err}</p>}
        <ErrorBox error={saver.error} />
        <StepActions onBack={back} pending={saver.isPending} disabled={invalid} />
      </form>
    </FormContext.Provider>
  );
}
