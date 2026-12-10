import { useContext, useState, type ReactNode } from "react";
import { useSetupMutations } from "../../api/hooks";
import type { ConsumerSensorOut, CoolingIO, EvIO, HeatingIO, HotWaterIO, HouseholdIO, OtherIO, PoolIO, PropertySetupOut, PvIO, SetupV2, SolarThermalIO, Validity } from "../../api/types";
import { HaSensorPicker } from "../../components/HaSensorPicker";
import { Icon } from "../../components/Icon";
import { ConfirmButton, ErrorBox, Switch } from "../../components/ui";
import { t, tField } from "../../i18n";
import { fmtDate, fmtNumber, todayISO } from "../../lib/format";
import { fmtDelta } from "../../lib/setup";
import { fmtTempRound } from "../../lib/temperature";
import {
  byTime,
  CHARGING_DAYS,
  choiceLabel,
  COOKING_CHOICES,
  COOLING_USAGE,
  dayBefore,
  defaultTank,
  estimatedHpKw,
  evHomeKwh,
  FLOW_TEMP_CHOICES,
  flowTempOf,
  heatDemandKwhM2,
  heatPerYear,
  HEATING_TYPES,
  HOT_WATER_LITRES,
  HOT_WATER_TYPES,
  householdEstimate,
  isHeatPump,
  METERING_CHOICES,
  newEv,
  newHeating,
  newHotWater,
  newSolarThermal,
  ORIENTATION_FACTOR,
  SOLAR_COLLECTOR_EFFICIENCY,
  SOLAR_COLLECTORS,
  newOther,
  OTHER_CARRIER,
  OTHER_PRESETS,
  OTHER_SEASON,
  presetOf,
  otherKwhYear,
  POOL_HEATING,
  PROFILE_CHOICES,
  PV_ORIENTATION,
  RENOVATION_BEFORE,
  RENOVATION_PARTS,
  sectionErrors,
  SOLAR_BACKUP,
  STANDARDS,
  tankLossPerDay,
  TANK_SIZES,
  overlappingHeatings,
  USAGE_CHOICES,
  validityState,
  WATER_USAGE_CHOICES,
  type Choice,
} from "../../lib/household";
import { MONTHS_LONG } from "../../lib/kinds";
import { WATER_LITRES_PER_PERSON_DE } from "../../lib/perPerson";
import { Derived, FormContext, Group, kwh, NumField, OptionCards, SelectField, TextField, ValidityFields } from "./form";

export interface SectionProps {
  draft: SetupV2;
  update: (fn: (s: SetupV2) => SetupV2) => void;
  today: string;
  propertyId: number;
  /** the saved setup with server-side extras (e.g. measured consumer sensors) */
  data: PropertySetupOut;
}

type ListKey = "heating" | "hot_water" | "ev" | "other";
type Item<K extends ListKey> = SetupV2[K][number];

function patchItem<K extends ListKey>(update: SectionProps["update"], key: K, index: number, p: Partial<Item<K>>) {
  update((s) => ({ ...s, [key]: (s[key] as Item<K>[]).map((x, i) => (i === index ? { ...x, ...p } : x)) }));
}
function removeItem(update: SectionProps["update"], key: ListKey, index: number) {
  update((s) => ({ ...s, [key]: (s[key] as unknown[]).filter((_, i) => i !== index) }));
}

const num = (v: number | null | undefined, d = 0) => fmtNumber(v, d);
const nextDay = (iso: string) => {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 10);
};
const withoutIcons = (choices: Choice[]) => choices.map(({ icon: _icon, ...c }) => c);

/* ---------- 1. household ---------- */

export function HouseholdSection({ draft, update }: SectionProps) {
  const h = draft.household;
  const set = (p: Partial<HouseholdIO>) => update((s) => ({ ...s, household: { ...s.household, ...p } }));
  const estimate = householdEstimate(h.persons ?? 2, h.profile, h.cooking);
  const homeoffice = h.homeoffice_days * 52 * 1.5;
  return (
    <>
      <Group title={t("household.hh.who")}>
        <div className="form-grid">
          <NumField label={t("household.hh.persons")} value={h.persons} onChange={(v) => set({ persons: v })} integer required path="household.persons" />
          <NumField label={t("household.hh.living_area")} unit="m²" value={h.living_area} onChange={(v) => set({ living_area: v })} path="household.living_area" />
          <NumField
            label={t("household.hh.homeoffice")}
            unit={t("household.unit.days_week")}
            value={h.homeoffice_days}
            onChange={(v) => set({ homeoffice_days: v ?? 0 })}
            placeholder="0"
            path="household.homeoffice_days"
            hint={t("household.hh.homeoffice_hint")}
          />
        </div>
      </Group>
      <Group title={t("household.hh.equipment")} hint={t("household.hh.equipment_hint")}>
        <OptionCards legend={t("household.hh.equipment")} hideLegend choices={PROFILE_CHOICES} value={h.profile} onChange={(v) => set({ profile: v })} variant="list" path="household.profile" />
      </Group>
      <div className="form-grid">
        <Group title={t("household.hh.cooking")}>
          <OptionCards legend={t("household.hh.cooking_legend")} hideLegend choices={COOKING_CHOICES} value={h.cooking} onChange={(v) => set({ cooking: v })} variant="pills" path="household.cooking" />
        </Group>
        <Group title={t("household.hh.water")}>
          <OptionCards legend={t("household.hh.water")} hideLegend choices={WATER_USAGE_CHOICES} value={h.water_usage} onChange={(v) => set({ water_usage: v })} variant="pills" path="household.water_usage" />
        </Group>
      </div>
      <Group title={t("household.hh.own_value")}>
        <NumField
          label={t("household.hh.base_power")}
          unit={t("household.unit.kwh_year")}
          value={h.kwh_year}
          onChange={(v) => set({ kwh_year: v })}
          placeholder={t("household.estimated", { value: num(estimate) })}
          path="household.kwh_year"
          hint={t("household.hh.base_hint")}
        />
      </Group>
      <Derived>
        {homeoffice > 0 && !h.kwh_year
          ? t("household.hh.start_homeoffice", { value: kwh(h.kwh_year ?? estimate), homeoffice: kwh(homeoffice) })
          : t("household.hh.start", { value: kwh(h.kwh_year ?? estimate) })}
      </Derived>
    </>
  );
}

/* ---------- timeline (heating, hot water) ---------- */

function periodText(v: Validity): string {
  if (v.since && v.until) return `${fmtDate(v.since)} – ${fmtDate(v.until)}`;
  if (v.since) return t("household.validity.since", { date: fmtDate(v.since) });
  if (v.until) return t("household.validity.until", { date: fmtDate(v.until) });
  return t("household.tl.always");
}
const stateLabel = (state: "current" | "past" | "future") =>
  state === "current" ? t("household.tl.current") : state === "past" ? t("household.tl.past") : t("household.tl.future");

function Timeline<T extends Validity>({
  items,
  today,
  title,
  expanded,
  onToggle,
  children,
  path,
}: {
  /** setup key, for error markers on collapsed entries */
  path: string;
  items: T[];
  today: string;
  title: (item: T) => string;
  expanded: number | null;
  onToggle: (index: number) => void;
  children: (item: T, index: number) => ReactNode;
}) {
  const { errors } = useContext(FormContext);
  return (
    <ol className="tl">
      {byTime(items)
        .reverse()
        .map(({ item, index }) => {
          const state = validityState(item, today);
          const open = expanded === index;
          const invalid = sectionErrors(errors, `${path}.${index}`).length > 0;
          return (
            <li key={index} className={`tl-item is-${state} ${open ? "is-open" : ""}`}>
              <button type="button" className="tl-head" aria-expanded={open} onClick={() => onToggle(index)}>
                <span className="tl-dot" aria-hidden="true" />
                <span className="tl-text">
                  <span className="tl-title">{title(item) || t("household.tl.no_type")}</span>
                  <span className="muted small">{periodText(item)}</span>
                </span>
                {invalid && (
                  <span className="tl-warn" title={t("household.check")}>
                    <Icon name="warning" size={16} />
                    <span className="sr-only">{t("household.check")}</span>
                  </span>
                )}
                <span className={`status-badge tone-${state === "current" ? "primary" : state === "future" ? "info" : "neutral"}`}>{stateLabel(state)}</span>
                <Icon name="chevronDown" size={18} className="tl-chevron" />
              </button>
              {open && <div className="tl-body">{children(item, index)}</div>}
            </li>
          );
        })}
    </ol>
  );
}

/** "Heating changed": ends the running entry the day before and starts a new one. */
function ChangeAction({ label, onChange, disabled, after }: { label: string; onChange: (date: string) => void; disabled?: boolean; after?: string | null }) {
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(todayISO());
  const tooEarly = !!after && !!date && date <= after;
  if (!open) {
    return (
      <button type="button" className="btn btn-ghost" onClick={() => setOpen(true)} disabled={disabled}>
        <Icon name="refresh" size={18} /> {label}
      </button>
    );
  }
  return (
    <div className="change-box">
      <label className="field">
        <span>{t("household.change.new_since")}</span>
        <input type="date" value={date} min={after ? nextDay(after) : undefined} onChange={(e) => setDate(e.target.value)} aria-invalid={tooEarly || undefined} />
      </label>
      {tooEarly && <p className="field-error">{t("household.change.too_early", { date: fmtDate(after) })}</p>}
      <p className="hint">{t("household.change.hint")}</p>
      <div className="inline-actions">
        <button type="button" className="btn btn-primary btn-sm" disabled={!date || tooEarly} onClick={() => (onChange(date), setOpen(false))}>
          {t("common.apply")}
        </button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(false)}>
          {t("common.cancel")}
        </button>
      </div>
    </div>
  );
}

/* ---------- accordion list (e-cars, other consumers) ---------- */

/** One entry open at a time; a sole entry starts open, new entries open, removals shift the index. */
function useAccordion(length: number) {
  const [open, setOpen] = useState<number | null>(length === 1 ? 0 : null);
  return {
    open,
    toggle: (i: number) => setOpen((cur) => (cur === i ? null : i)),
    added: () => setOpen(length),
    removed: (i: number) => setOpen((cur) => (cur === null || cur === i ? null : cur > i ? cur - 1 : cur)),
  };
}

function validityNote(v: Validity): string {
  if (v.until) return ` · ${t("household.validity.until", { date: fmtDate(v.until) })}`;
  if (v.since) return ` · ${t("household.validity.since", { date: fmtDate(v.since) })}`;
  return "";
}

interface AccHead {
  icon: string;
  title: string;
  sub: ReactNode;
  value: ReactNode;
}

function Accordion<T>({
  path,
  items,
  open,
  onToggle,
  head,
  children,
}: {
  /** setup key, for error markers and element ids */
  path: ListKey;
  items: T[];
  open: number | null;
  onToggle: (index: number) => void;
  head: (item: T, index: number) => AccHead;
  children: (item: T, index: number) => ReactNode;
}) {
  const { errors } = useContext(FormContext);
  return (
    <ul className="acc">
      {items.map((item, i) => {
        const h = head(item, i);
        const isOpen = open === i;
        const invalid = sectionErrors(errors, `${path}.${i}`).length > 0;
        const bodyId = `${path}-${i}-body`;
        return (
          <li key={i} className={`acc-item ${isOpen ? "is-open" : ""}`}>
            <button type="button" className="acc-head" aria-expanded={isOpen} aria-controls={bodyId} onClick={() => onToggle(i)}>
              <span className="opt-icon">
                <Icon name={h.icon} size={20} />
              </span>
              <span className="acc-text">
                <span className="acc-title">{h.title}</span>
                <span className="muted small">{h.sub}</span>
              </span>
              {invalid && (
                <span className="tl-warn" title={t("household.check")}>
                  <Icon name="warning" size={16} />
                  <span className="sr-only">{t("household.check")}</span>
                </span>
              )}
              <span className="acc-value">{h.value}</span>
              <Icon name="chevronDown" size={18} className="acc-chevron" />
            </button>
            {isOpen && (
              <div className="acc-body" id={bodyId}>
                {children(item, i)}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function useExpanded<T extends Validity>(items: T[], today: string) {
  const [expanded, setExpanded] = useState<number | null>(() => {
    const cur = items.findIndex((i) => validityState(i, today) === "current");
    return cur >= 0 ? cur : items.length ? items.length - 1 : null;
  });
  return [expanded, setExpanded] as const;
}

/* ---------- 2. heating ---------- */

export function HeatingSection({ draft, update, today }: SectionProps) {
  const items = draft.heating;
  const [expanded, setExpanded] = useExpanded(items, today);
  const running = items.findIndex((i) => !i.until && validityState(i, today) !== "future");
  const change = (date: string) => {
    update((s) => {
      const list = s.heating.map((h, i) => (i === running ? { ...h, until: dayBefore(date) } : h));
      return { ...s, heating: [...list, newHeating(s.heating[running], date)] };
    });
    setExpanded(items.length);
  };
  const simultaneous = items.some((_, i) => overlappingHeatings(items, i).length > 0);
  return (
    <>
      {simultaneous && (
        <p className="note">
          <Icon name="info" size={16} />
          <span>{t("household.heat.overlap_note")}</span>
        </p>
      )}
      {items.length === 0 ? (
        <div className="empty-inline">
          <p className="muted">{t("household.heat.none")}</p>
          <button type="button" className="btn btn-primary" onClick={() => (update((s) => ({ ...s, heating: [newHeating()] })), setExpanded(0))}>
            <Icon name="plus" size={18} /> {t("household.heat.add")}
          </button>
        </div>
      ) : items.length === 1 ? (
        <HeatingForm h={items[0]!} i={0} draft={draft} update={update} single />
      ) : (
        <Timeline path="heating" items={items} today={today} title={(h) => choiceLabel(HEATING_TYPES, h.type)} expanded={expanded} onToggle={(i) => setExpanded(expanded === i ? null : i)}>
          {(h, i) => <HeatingForm h={h} i={i} draft={draft} update={update} />}
        </Timeline>
      )}
      {items.length > 0 && (
        <div className="inline-actions">
          <ChangeAction label={t("household.heat.changed")} onChange={change} disabled={running < 0} after={items[running]?.since} />
        </div>
      )}
    </>
  );
}

function HeatingForm({ h, i, draft, update, single = false }: { h: HeatingIO; i: number; draft: SetupV2; update: SectionProps["update"]; single?: boolean }) {
  const set = (p: Partial<HeatingIO>) => patchItem(update, "heating", i, p);
  const p = `heating.${i}`;
  const hp = isHeatPump(h.type);
  const living = draft.household.living_area;
  const demand = heatDemandKwhM2(h);
  const [mode, setMode] = useState<string>(() => (h.kwh_m2 ? "certificate" : h.standard ? "standard" : "build_year"));
  const switchMode = (m: string) => {
    setMode(m);
    if (m === "build_year") set({ standard: null, kwh_m2: null });
    if (m === "standard") set({ kwh_m2: null, standard: h.standard ?? null });
    if (m === "certificate") set({ standard: null });
  };
  const renovation = h.renovation ?? { roof: false, facade: false, windows: false, basement: false };
  const rod = h.heating_rod ?? true;
  const inverter = h.inverter ?? true;
  return (
    <div className="hh-form">
      <OptionCards legend={t("household.heat.type_legend")} choices={HEATING_TYPES} value={h.type} onChange={(v) => set({ type: v })} cols={3} path={`${p}.type`} />
      {hp && (
        <OptionCards legend={t("household.heat.metering_legend")} choices={METERING_CHOICES} value={h.metering} onChange={(v) => set({ metering: v })} variant="list" path={`${p}.metering`} />
      )}

      <Group title={t("household.heat.building")}>
        <NumField
          label={t("household.heat.area")}
          unit="m²"
          value={h.area}
          onChange={(v) => set({ area: v })}
          placeholder={living ? t("household.heat.area_placeholder_value", { value: num(living) }) : t("household.heat.area_placeholder")}
          path={`${p}.area`}
        />
        <OptionCards
          legend={t("household.heat.demand_from")}
          choices={[
            { value: "build_year", label: t("household.heat.mode_year") },
            { value: "standard", label: t("household.heat.mode_standard") },
            { value: "certificate", label: t("household.heat.mode_certificate") },
          ]}
          value={mode}
          onChange={switchMode}
          variant="pills"
        />
        {mode === "build_year" && (
          <>
            <NumField
              label={t("household.heat.build_year")}
              value={h.build_year}
              onChange={(v) => set({ build_year: v })}
              integer
              placeholder={t("household.heat.build_year_placeholder")}
              path={`${p}.build_year`}
            />
            {(!h.build_year || h.build_year < RENOVATION_BEFORE) && (
              <fieldset className="check-list">
                <legend>{t("household.heat.renovated")}</legend>
                {RENOVATION_PARTS.map((r) => (
                  <label key={r.key} className="check-row">
                    <input type="checkbox" checked={renovation[r.key]} onChange={(e) => set({ renovation: { ...renovation, [r.key]: e.target.checked } })} />
                    <span>{r.label}</span>
                  </label>
                ))}
              </fieldset>
            )}
          </>
        )}
        {mode === "standard" && (
          <OptionCards
            legend={t("household.heat.mode_standard")}
            choices={STANDARDS.map((s) => ({ value: s.value, label: s.label, hint: `≈ ${s.kwh} kWh/m²·a${s.hint ? ` · ${s.hint}` : ""}` }))}
            value={h.standard}
            onChange={(v) => set({ standard: v })}
            variant="list"
            path={`${p}.standard`}
          />
        )}
        {mode === "certificate" && (
          <NumField
            label={t("household.heat.certificate_value")}
            unit="kWh/m²·a"
            value={h.kwh_m2}
            onChange={(v) => set({ kwh_m2: v })}
            path={`${p}.kwh_m2`}
            hint={t("household.heat.certificate_hint")}
          />
        )}
        <Derived icon="home">
          {t(demand.source === "default" ? "household.heat.derived_default" : "household.heat.derived", {
            demand: num(demand.value),
            heat: kwh(Math.round(heatPerYear(h, living) / 100) * 100),
          })}
        </Derived>
      </Group>

      <Group title={t("household.heat.distribution")}>
        <OptionCards
          legend={t("household.heat.distribution")}
          hideLegend
          choices={FLOW_TEMP_CHOICES}
          value={String(flowTempOf(h))}
          onChange={(v) => set({ flow_temp: Number(v), flow: v === "35" ? "underfloor" : "radiator" })}
          variant="list"
          path={`${p}.flow_temp`}
        />
        {hp && <p className="hint">{t("household.heat.flow_hint")}</p>}
      </Group>

      <Group title={t("household.heat.temperatures")}>
        <div className="form-grid">
          <NumField
            label={t("household.heat.room_temp")}
            temperature
            value={h.room_temp}
            onChange={(v) => set({ room_temp: v })}
            placeholder="20"
            path={`${p}.room_temp`}
            hint={t("household.heat.room_temp_hint", { delta: fmtDelta(1) })}
          />
          <NumField
            label={t("household.heat.limit")}
            temperature
            value={h.heating_limit}
            onChange={(v) => set({ heating_limit: v })}
            placeholder="15"
            path={`${p}.heating_limit`}
            hint={t("household.heat.limit_hint")}
          />
        </div>
      </Group>

      {overlappingHeatings(draft.heating, i).length > 0 && (
        <Group title={t("household.heat.share_title")}>
          <NumField
            label={t("household.heat.share")}
            unit="%"
            value={h.share != null ? Math.round(h.share * 100) : null}
            onChange={(v) => set({ share: v != null ? v / 100 : null })}
            placeholder={t("household.heat.share_placeholder", { value: Math.round(100 / (overlappingHeatings(draft.heating, i).length + 1)) })}
            path={`${p}.share`}
            hint={t("household.heat.share_hint")}
          />
        </Group>
      )}

      {hp && (
        <Group title={t("household.heat.hp")}>
          <div className="form-grid">
            <NumField
              label={t("household.heat.hp_power")}
              unit="kW"
              value={h.hp_power_kw}
              onChange={(v) => set({ hp_power_kw: v })}
              placeholder={t("household.estimated", { value: fmtNumber(estimatedHpKw(h, living), 0) })}
              path={`${p}.hp_power_kw`}
              hint={h.hp_power_kw ? t("household.heat.hp_power_hint") : t("household.heat.hp_power_hint_est", { value: fmtNumber(estimatedHpKw(h, living), 0) })}
            />
            <NumField
              label={t("household.heat.scop")}
              value={h.scop}
              onChange={(v) => set({ scop: v })}
              placeholder={t("household.heat.scop_placeholder")}
              path={`${p}.scop`}
              hint={t("household.heat.scop_hint")}
            />
          </div>
          <div className="switch-list">
            <Switch checked={inverter} onChange={(v) => set({ inverter: v })} label={t("household.heat.inverter")} hint={t("household.heat.inverter_hint")} />
            <Switch checked={rod} onChange={(v) => set({ heating_rod: v })} label={t("household.heat.rod")} hint={t("household.heat.rod_hint")} />
            <Switch checked={h.cooling} onChange={(v) => set({ cooling: v })} label={t("household.heat.cooling")} hint={t("household.heat.cooling_hint")} />
          </div>
          {h.cooling && (
            <div className="form-grid">
              <NumField
                label={t("household.cooling_from")}
                temperature
                value={h.cooling_limit}
                onChange={(v) => set({ cooling_limit: v })}
                placeholder="24"
                path={`${p}.cooling_limit`}
                hint={t("household.heat.cooling_limit_hint")}
              />
              <NumField
                label={t("household.cooled_area")}
                unit="m²"
                value={h.cooling_area}
                onChange={(v) => set({ cooling_area: v })}
                placeholder={t("household.heat.cooling_area_placeholder")}
                path={`${p}.cooling_area`}
              />
            </div>
          )}
        </Group>
      )}

      <Group title={t("household.period")}>
        <ValidityFields value={h} onChange={set} path={p} sinceLabel={t("household.in_operation_since")} untilLabel={t("household.form.until")} hideUntil={single && !h.until} />
      </Group>
      {!single && (
        <div className="item-actions">
          <ConfirmButton onConfirm={() => removeItem(update, "heating", i)} className="btn btn-danger-ghost btn-sm">
            <Icon name="trash" size={16} /> {t("household.delete_entry")}
          </ConfirmButton>
        </div>
      )}
    </div>
  );
}

/* ---------- 3. hot water ---------- */

export function HotWaterSection({ draft, update, today }: SectionProps) {
  const items = draft.hot_water;
  const [expanded, setExpanded] = useExpanded(items, today);
  const running = items.findIndex((i) => !i.until && validityState(i, today) !== "future");
  const change = (date: string) => {
    update((s) => {
      const list = s.hot_water.map((w, i) => (i === running ? { ...w, until: dayBefore(date) } : w));
      return { ...s, hot_water: [...list, newHotWater(s.hot_water[running], date)] };
    });
    setExpanded(items.length);
  };
  return (
    <>
      {items.length === 0 ? (
        <div className="empty-inline">
          <p className="muted">{t("household.hw.none")}</p>
          <button type="button" className="btn btn-primary" onClick={() => (update((s) => ({ ...s, hot_water: [newHotWater()] })), setExpanded(0))}>
            <Icon name="plus" size={18} /> {t("household.hw.add")}
          </button>
        </div>
      ) : items.length === 1 ? (
        <HotWaterForm w={items[0]!} i={0} draft={draft} update={update} single />
      ) : (
        <Timeline path="hot_water" items={items} today={today} title={(w) => choiceLabel(HOT_WATER_TYPES, w.type)} expanded={expanded} onToggle={(i) => setExpanded(expanded === i ? null : i)}>
          {(w, i) => <HotWaterForm w={w} i={i} draft={draft} update={update} />}
        </Timeline>
      )}
      {items.length > 0 && (
        <div className="inline-actions">
          <ChangeAction label={t("household.hw.changed")} onChange={change} disabled={running < 0} after={items[running]?.since} />
        </div>
      )}
    </>
  );
}

function HotWaterForm({ w, i, draft, update, single = false }: { w: HotWaterIO; i: number; draft: SetupV2; update: SectionProps["update"]; single?: boolean }) {
  const set = (p: Partial<HotWaterIO>) => patchItem(update, "hot_water", i, p);
  const p = `hot_water.${i}`;
  const instant = w.type === "instant_heater";
  const persons = draft.household.persons ?? 2;
  const litres = w.litres_per_person ?? HOT_WATER_LITRES[w.usage] ?? 40;
  const useful = (litres * persons * 4.186 * 35 * 365) / 3600;
  const tank = w.tank_litres ?? defaultTank(w.type);
  const loss = tankLossPerDay(tank);
  return (
    <div className="hh-form">
      <OptionCards legend={t("household.hw.type_legend")} choices={HOT_WATER_TYPES.filter((c) => c.value !== "solar" || w.type === "solar")} value={w.type} onChange={(v) => set({ type: v })} cols={3} path={`${p}.type`} />
      {w.type === "solar" && (
        <OptionCards
          legend={t("household.hw.backup_legend")}
          choices={SOLAR_BACKUP}
          value={w.backup ?? "electric_boiler"}
          onChange={(v) => set({ backup: v })}
          variant="pills"
          path={`${p}.backup`}
        />
      )}
      {(w.type === "electric_boiler" || instant) && (
        <p className="note">
          <Icon name="info" size={16} />
          <span>{instant ? t("household.hw.instant_note") : t("household.hw.boiler_note")}</span>
        </p>
      )}
      <Group title={t("household.hw.usage_title")} hint={t("household.hw.usage_note", { litres: WATER_LITRES_PER_PERSON_DE, temp: fmtTempRound(45) })}>
        <OptionCards legend={t("household.hw.usage_legend")} hideLegend choices={USAGE_CHOICES} value={w.usage} onChange={(v) => set({ usage: v })} cols={3} path={`${p}.usage`} />
        <NumField
          label={t("household.hw.own")}
          unit={t("household.unit.l_person_day")}
          value={w.litres_per_person}
          onChange={(v) => set({ litres_per_person: v })}
          placeholder={t("household.hw.own_placeholder", { value: HOT_WATER_LITRES[w.usage] ?? 40, temp: fmtTempRound(45) })}
          path={`${p}.litres_per_person`}
        />
      </Group>
      {!instant && (
        <Group title={t("household.hw.tank")}>
          <OptionCards
            legend={t("household.hw.tank_question")}
            choices={TANK_SIZES.map((l) => ({ value: String(l), label: l === 0 ? t("household.hw.tank_none") : `≈ ${l} ${t("household.unit.litres")}` }))}
            value={w.tank_litres != null ? String(w.tank_litres) : null}
            onChange={(v) => set({ tank_litres: Number(v) })}
            variant="pills"
            path={`${p}.tank_litres`}
          />
          <NumField
            label={t("household.hw.tank_size")}
            unit={t("household.unit.litres")}
            value={w.tank_litres}
            onChange={(v) => set({ tank_litres: v })}
            placeholder={t("household.assumed", { value: defaultTank(w.type) })}
            hint={w.type === "gas" ? t("household.hw.tank_hint_gas") : t("household.hw.tank_hint", { value: defaultTank(w.type) })}
          />
          <div className="switch-list">
            <Switch checked={w.circulation} onChange={(v) => set({ circulation: v })} label={t("household.hw.circulation")} hint={t("household.hw.circulation_hint")} />
          </div>
        </Group>
      )}
      {!instant && <SolarThermalFields w={w} p={p} persons={persons} useful={useful} set={set} />}
      <Derived>
        {t("household.hw.useful", { value: kwh(Math.round(useful / 10) * 10), persons })}{" "}
        {instant || tank === 0
          ? t("household.hw.no_standby")
          : t("household.hw.standby", { day: fmtNumber(loss, 1), year: kwh(Math.round((loss * 365) / 5) * 5) })}
        {w.circulation && !instant ? ` ${t("household.hw.circulation_add", { value: kwh(1.5 * 365) })}` : ""}
      </Derived>
      <Group title={t("household.period")}>
        <ValidityFields value={w} onChange={set} path={p} sinceLabel={t("household.in_operation_since")} hideUntil={single && !w.until} />
      </Group>
      {!single && (
        <div className="item-actions">
          <ConfirmButton onConfirm={() => removeItem(update, "hot_water", i)} className="btn btn-danger-ghost btn-sm">
            <Icon name="trash" size={16} /> {t("household.delete_entry")}
          </ConfirmButton>
        </div>
      )}
    </div>
  );
}

/** Solar thermal collectors that support the hot water system (and optionally the heating). */
function SolarThermalFields({ w, p, persons, useful, set }: {
  w: HotWaterIO; p: string; persons: number; useful: number; set: (patch: Partial<HotWaterIO>) => void;
}) {
  const st = w.solar_thermal ?? newSolarThermal(persons);
  const change = (patch: Partial<SolarThermalIO>) => set({ solar_thermal: { ...st, ...patch } });
  // rough yearly yield: ~1,050 kWh/m² irradiation in Germany; the model works with daily weather data
  const gross = st.area_m2 * 1050 * (SOLAR_COLLECTOR_EFFICIENCY[st.collector] ?? 0.4) * (ORIENTATION_FACTOR[st.orientation] ?? 1);
  const share = useful > 0 ? Math.min(0.7, gross / useful) : 0;
  return (
    <Group title={t("household.hw.solar")}>
      <div className="switch-list">
        <Switch checked={st.enabled} onChange={(v) => change({ enabled: v })} label={t("household.hw.solar_enabled")} hint={t("household.hw.solar_hint")} />
      </div>
      {st.enabled && (
        <>
          <NumField
            label={t("household.hw.solar_area")}
            unit="m²"
            value={st.area_m2}
            onChange={(v) => change({ area_m2: v ?? 0 })}
            placeholder={t("household.assumed", { value: Math.max(3, Math.round(persons * 1.5)) })}
            path={`${p}.solar_thermal.area_m2`}
          />
          <OptionCards legend={t("household.hw.solar_collector")} choices={SOLAR_COLLECTORS} value={st.collector} onChange={(v) => change({ collector: v })} variant="pills" path={`${p}.solar_thermal.collector`} />
          <OptionCards
            legend={t("household.hw.solar_orientation")}
            choices={PV_ORIENTATION}
            value={st.orientation}
            onChange={(v) => change({ orientation: v })}
            cols={4}
            path={`${p}.solar_thermal.orientation`}
            renderIcon={(c) => <Compass deg={PV_ORIENTATION.find((o) => o.value === c.value)?.deg ?? []} />}
          />
          <div className="switch-list">
            <Switch checked={st.heating_support} onChange={(v) => change({ heating_support: v })} label={t("household.hw.solar_heating")} hint={t("household.hw.solar_heating_hint")} />
          </div>
          <Derived icon="sun">{t("household.hw.solar_derived", { value: kwh(Math.round(gross / 50) * 50), pct: Math.round(share * 100) })}</Derived>
        </>
      )}
    </Group>
  );
}

/* ---------- 4. pool ---------- */

/** month names of the active language (computed at render time) */
const monthChoices = () => MONTHS_LONG.map((m, i) => ({ value: String(i + 1), label: m }));

export function PoolSection({ draft, update }: SectionProps) {
  const pool = draft.pool;
  const months = monthChoices();
  const set = (p: Partial<PoolIO>) => update((s) => ({ ...s, pool: { ...s.pool, ...p } }));
  const seasonMonths = ((pool.season_to - pool.season_from + 12) % 12) + 1;
  const pumpDay = (pool.pump_w / 1000) * pool.pump_hours;
  return (
    <>
      <div className="switch-list toggle-card">
        <Switch checked={pool.enabled} onChange={(v) => set({ enabled: v })} label={t("household.pool.present")} hint={t("household.pool.present_hint")} />
      </div>
      {pool.enabled && (
        <div className="hh-form">
          <Group title={t("household.pool.basin")}>
            <div className="form-grid">
              <NumField
                label={t("household.pool.volume")}
                unit="m³"
                value={pool.volume_m3}
                onChange={(v) => set({ volume_m3: v ?? 0 })}
                required
                path="pool.volume_m3"
                hint={t("household.pool.volume_hint")}
              />
              <div />
              <SelectField label={t("household.pool.season_from")} value={String(pool.season_from)} onChange={(v) => set({ season_from: Number(v) })} choices={months} path="pool.season_from" />
              <SelectField label={t("household.pool.season_to")} value={String(pool.season_to)} onChange={(v) => set({ season_to: Number(v) })} choices={months} path="pool.season_to" />
            </div>
          </Group>
          <Group title={t("household.pool.pump")}>
            <div className="form-grid">
              <NumField label={t("household.power")} unit="W" value={pool.pump_w} onChange={(v) => set({ pump_w: v ?? 0 })} required path="pool.pump_w" />
              <NumField label={t("household.runtime")} unit={t("household.unit.h_day")} value={pool.pump_hours} onChange={(v) => set({ pump_hours: v ?? 0 })} required path="pool.pump_hours" />
            </div>
            <Derived>
              {t("household.pool.pump_derived", { day: fmtNumber(pumpDay, 1), season: kwh(Math.round((pumpDay * seasonMonths * 30.4) / 10) * 10) })}
            </Derived>
          </Group>
          <Group title={t("household.pool.heating")}>
            <OptionCards legend={t("household.pool.heating_legend")} hideLegend choices={POOL_HEATING} value={pool.heating} onChange={(v) => set({ heating: v })} cols={3} path="pool.heating" />
            {pool.heating !== "none" && (
              <NumField
                label={t("household.pool.target_temp")}
                temperature
                value={pool.target_temp}
                onChange={(v) => set({ target_temp: v ?? 26 })}
                required
                path="pool.target_temp"
                hint={t("household.pool.target_temp_hint")}
              />
            )}
            <div className="switch-list">
              <Switch checked={pool.cover} onChange={(v) => set({ cover: v })} label={t("household.pool.cover")} hint={t("household.pool.cover_hint")} />
            </div>
          </Group>
          <Group title={t("household.period")}>
            <ValidityFields value={pool} onChange={set} path="pool" sinceLabel={t("household.present_since")} />
          </Group>
        </div>
      )}
    </>
  );
}

/* ---------- 5. e-mobility ---------- */

export function EvSection({ draft, update, propertyId, data }: SectionProps) {
  const list = draft.ev;
  const acc = useAccordion(list.length);
  const yearly = (ev: EvIO) => measuredYear(wallboxOf(ev, data)) ?? evHomeKwh(ev);
  const total = list.reduce((sum, ev) => sum + yearly(ev), 0);
  return (
    <>
      {list.length === 0 ? (
        <p className="muted">{t("household.ev.none")}</p>
      ) : (
        <>
          {list.length > 1 && <p className="muted small acc-summary">{t("household.ev.summary", { n: list.length, value: kwh(Math.round(total / 10) * 10) })}</p>}
          <Accordion
            path="ev"
            items={list}
            open={acc.open}
            onToggle={acc.toggle}
            head={(ev, i) => {
              const measured = measuredYear(wallboxOf(ev, data));
              return {
                icon: "car",
                title: ev.name || t("household.ev.name_n", { n: i + 1 }),
                sub: `${
                  ev.ha_entity
                    ? t("household.ev.wallbox_short")
                    : `${t("household.sum.km_year", { value: fmtNumber(ev.km_year ?? (ev.km_week ?? 0) * 52, 0) })} · ${choiceLabel(CHARGING_DAYS, ev.charging_days)}`
                }${ev.pv_surplus ? ` · ${t("household.ev.pv_surplus_short")}` : ""}${validityNote(ev)}`,
                value: (
                  <>
                    {measured !== null ? "" : "≈ "}
                    {fmtNumber(Math.round((measured ?? evHomeKwh(ev)) / 10) * 10, 0)} <small>{t("household.unit.kwh_year")}</small>
                    {measured !== null && <small> {t("household.other.measured")}</small>}
                  </>
                ),
              };
            }}
          >
            {(ev, i) => (
              <EvForm
                ev={ev}
                i={i}
                update={update}
                propertyId={propertyId}
                sensor={wallboxOf(ev, data)}
                saved={data.setup.ev.some((s) => s.ha_entity && s.ha_entity === ev.ha_entity)}
                onRemove={() => {
                  acc.removed(i);
                  removeItem(update, "ev", i);
                }}
              />
            )}
          </Accordion>
        </>
      )}
      <div className="inline-actions">
        <button
          type="button"
          className="btn btn-ghost"
          onClick={() => {
            acc.added();
            update((s) => ({ ...s, ev: [...s.ev, newEv(s.ev.length)] }));
          }}
        >
          <Icon name="plus" size={18} /> {t("household.ev.add")}
        </button>
      </div>
    </>
  );
}

/** Measured data of the wallbox sensor of an e-car (once saved and fetched). */
function wallboxOf(ev: EvIO, data: PropertySetupOut): ConsumerSensorOut | undefined {
  return ev.ha_entity ? data.consumer_sensors?.find((s) => s.entity_id === ev.ha_entity && s.unit === "kWh") : undefined;
}

function EvForm({
  ev,
  i,
  update,
  onRemove,
  propertyId,
  sensor,
  saved,
}: {
  ev: EvIO;
  i: number;
  update: SectionProps["update"];
  onRemove: () => void;
  propertyId: number;
  sensor: ConsumerSensorOut | undefined;
  /** the linked sensor is already saved (measured days can be fetched) */
  saved: boolean;
}) {
  const set = (p: Partial<EvIO>) => patchItem(update, "ev", i, p);
  const p = `ev.${i}`;
  const weekly = ev.km_week !== null && ev.km_week !== undefined;
  const surplus = (
    <div className="switch-list">
      <Switch checked={ev.pv_surplus} onChange={(v) => set({ pv_surplus: v })} label={t("household.ev.pv_surplus")} hint={t("household.ev.pv_surplus_hint")} />
    </div>
  );
  return (
    <div className="hh-form">
      <TextField label={t("common.name")} value={ev.name ?? ""} onChange={(v) => set({ name: v || null })} placeholder={t("household.ev.name_placeholder")} path={`${p}.name`} />
      <Group title={t("household.ev.ha_title")} hint={t("household.ev.ha_hint")}>
        <HaSensorPicker value={ev.ha_entity ?? ""} onChange={(v) => set({ ha_entity: v || null })} meterUnit="kWh" emptyText={t("household.ev.no_sensor")} />
        {ev.ha_entity && <SensorStatus propertyId={propertyId} sensor={sensor} saved={saved} unit="kWh" />}
      </Group>
      {ev.ha_entity ? (
        <>
          <Derived icon="sensor">{t("household.ev.measured_hint")}</Derived>
          <Group title={t("household.ev.charging")}>{surplus}</Group>
        </>
      ) : (
        <EvEstimateFields ev={ev} p={p} weekly={weekly} set={set}>
          {surplus}
        </EvEstimateFields>
      )}
      <Group title={t("household.period")} hint={t("household.ev.period_hint")}>
        <ValidityFields value={ev} onChange={set} path={p} sinceLabel={t("household.form.since")} untilLabel={t("household.ev.until_sold")} />
      </Group>
      <div className="item-actions">
        <ConfirmButton onConfirm={onRemove} className="btn btn-danger-ghost btn-sm">
          <Icon name="trash" size={16} /> {t("household.ev.remove")}
        </ConfirmButton>
      </div>
    </div>
  );
}

/** Mileage and charging details: the estimate of an e-car without a wallbox sensor. */
function EvEstimateFields({
  ev,
  p,
  weekly,
  set,
  children,
}: {
  ev: EvIO;
  p: string;
  weekly: boolean;
  set: (p: Partial<EvIO>) => void;
  /** placed at the end of the charging group (PV surplus switch) */
  children: ReactNode;
}) {
  return (
    <>
      <Group title={t("household.ev.mileage")}>
        <OptionCards
          legend={t("household.ev.mileage_legend")}
          hideLegend
          choices={[
            { value: "year", label: t("household.ev.km_per_year") },
            { value: "week", label: t("household.ev.km_per_week") },
          ]}
          value={weekly ? "week" : "year"}
          onChange={(v) => (v === "week" ? set({ km_week: Math.round((ev.km_year ?? 12000) / 52), km_year: null }) : set({ km_year: Math.round((ev.km_week ?? 230) * 52), km_week: null }))}
          variant="pills"
        />
        <div className="form-grid">
          {weekly ? (
            <NumField label={t("household.ev.km")} unit={t("household.unit.km_week")} value={ev.km_week} onChange={(v) => set({ km_week: v ?? 0 })} required path={`${p}.km_week`} />
          ) : (
            <NumField label={t("household.ev.km")} unit={t("household.unit.km_year")} value={ev.km_year} onChange={(v) => set({ km_year: v ?? 0 })} required path={`${p}.km_year`} />
          )}
          <NumField
            label={t("common.consumption")}
            unit="kWh/100 km"
            value={ev.kwh_100km}
            onChange={(v) => set({ kwh_100km: v ?? 18 })}
            required
            path={`${p}.kwh_100km`}
            hint={t("household.ev.consumption_hint")}
          />
        </div>
      </Group>
      <Group title={t("household.ev.charging")}>
        <div className="form-grid">
          <NumField
            label={t("household.ev.home_share")}
            unit="%"
            scale={100}
            value={ev.home_share}
            onChange={(v) => set({ home_share: v ?? 0 })}
            required
            path={`${p}.home_share`}
            hint={t("household.ev.home_share_hint")}
          />
          <NumField
            label={t("household.ev.losses")}
            unit="%"
            scale={100}
            value={ev.losses}
            onChange={(v) => set({ losses: v ?? 0 })}
            required
            path={`${p}.losses`}
            hint={t("household.ev.losses_hint")}
          />
        </div>
        <OptionCards legend={t("household.ev.charging_legend")} choices={CHARGING_DAYS} value={ev.charging_days} onChange={(v) => set({ charging_days: v })} variant="pills" path={`${p}.charging_days`} />
        {children}
      </Group>
    </>
  );
}

/* ---------- 6. air conditioning ---------- */

export function CoolingSection({ draft, update }: SectionProps) {
  const c = draft.cooling;
  const set = (p: Partial<CoolingIO>) => update((s) => ({ ...s, cooling: { ...s.cooling, ...p } }));
  const hpCools = draft.heating.some((h) => isHeatPump(h.type) && h.cooling && !h.until);
  return (
    <>
      <div className="switch-list toggle-card">
        <Switch checked={c.enabled} onChange={(v) => set({ enabled: v })} label={t("household.cool.present")} hint={t("household.cool.present_hint")} />
      </div>
      {hpCools && (
        <p className="note">
          <Icon name="info" size={16} />
          <span>{t("household.cool.hp_note")}</span>
        </p>
      )}
      {c.enabled && (
        <div className="hh-form">
          <div className="form-grid">
            <NumField
              label={t("household.cooled_area")}
              unit="m²"
              value={c.area}
              onChange={(v) => set({ area: v })}
              placeholder={t("household.assumed", { value: num((draft.household.living_area ?? 120) * 0.4) })}
              path="cooling.area"
            />
            <NumField label={t("household.cool.seer")} value={c.seer} onChange={(v) => set({ seer: v ?? 5 })} required path="cooling.seer" hint={t("household.cool.seer_hint")} />
            <NumField
              label={t("household.cooling_from")}
              temperature
              value={c.limit_temp}
              onChange={(v) => set({ limit_temp: v ?? 24 })}
              required
              path="cooling.limit_temp"
              hint={t("household.cool.limit_hint")}
            />
          </div>
          <Group title={t("household.cool.usage")}>
            <OptionCards legend={t("household.cool.usage")} hideLegend choices={COOLING_USAGE} value={c.usage} onChange={(v) => set({ usage: v })} cols={3} path="cooling.usage" />
          </Group>
          <Group title={t("household.period")}>
            <ValidityFields value={c} onChange={set} path="cooling" sinceLabel={t("household.present_since")} />
          </Group>
        </div>
      )}
    </>
  );
}

/* ---------- 7. PV & battery ---------- */

export function Compass({ deg }: { deg: number[] }) {
  return (
    <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true" className="compass">
      <circle cx="13" cy="13" r="11" fill="none" stroke="currentColor" strokeOpacity="0.35" strokeWidth="1.5" />
      <text x="13" y="7.2" textAnchor="middle" fontSize="5.5" fill="currentColor" fillOpacity="0.6">
        N
      </text>
      {deg.length === 0 ? (
        <path d="M6 15h14" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
      ) : (
        deg.map((d) => (
          <g key={d} transform={`rotate(${d} 13 13)`}>
            <path d="M13 13V4.5" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
            <path d="m10.4 7.4 2.6-3 2.6 3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </g>
        ))
      )}
    </svg>
  );
}

export function PvSection({ draft, update }: SectionProps) {
  const pv = draft.pv;
  const set = (p: Partial<PvIO>) => update((s) => ({ ...s, pv: { ...s.pv, ...p } }));
  return (
    <div className="hh-form">
      <div className="form-grid">
        <NumField
          label={t("household.power")}
          unit="kWp"
          value={pv.kwp || null}
          onChange={(v) => set({ kwp: v ?? 0 })}
          placeholder={t("household.pv.no_system")}
          path="pv.kwp"
          hint={t("household.pv.power_hint")}
        />
        <NumField
          label={t("household.pv.battery")}
          unit="kWh"
          value={pv.battery_kwh || null}
          onChange={(v) => set({ battery_kwh: v ?? 0 })}
          placeholder={t("household.pv.no_battery")}
          path="pv.battery_kwh"
        />
      </div>
      {pv.kwp > 0 && (
        <>
          <OptionCards
            legend={t("household.pv.orientation")}
            choices={PV_ORIENTATION}
            value={pv.orientation}
            onChange={(v) => set({ orientation: v })}
            cols={4}
            path="pv.orientation"
            renderIcon={(c) => <Compass deg={PV_ORIENTATION.find((o) => o.value === c.value)?.deg ?? []} />}
          />
          <Group title={t("household.pv.commissioning")}>
            <ValidityFields value={pv} onChange={set} path="pv" sinceLabel={t("household.in_operation_since")} hideUntil={!pv.until} />
          </Group>
          <Derived icon="sun">{t("household.pv.derived", { value: kwh(Math.round((pv.kwp * 950) / 100) * 100) })}</Derived>
        </>
      )}
    </div>
  );
}

/* ---------- 8. other consumers ---------- */

/** Measured data of a consumer's sensor (only once the saved setup links it and days were fetched). */
function sensorOf(o: OtherIO, data: PropertySetupOut): ConsumerSensorOut | undefined {
  return o.ha_entity ? data.consumer_sensors?.find((s) => s.entity_id === o.ha_entity && s.unit === (o.carrier === "water" ? "m³" : "kWh")) : undefined;
}
const MIN_MEASURED_DAYS = 7;
/** result text of a sensor refresh (the backend sends message_code/message_params along) */
const refreshMessage = (r: { message: string; message_code?: string | null; message_params?: Record<string, unknown> | null }) =>
  tField(r.message, r.message_code, r.message_params);
const measuredYear = (s: ConsumerSensorOut | undefined) =>
  s && s.days >= MIN_MEASURED_DAYS && s.per_day !== null ? (s.last_365 ?? s.per_day * 365) : null;

export function OtherSection({ draft, update, propertyId, data }: SectionProps) {
  const list = draft.other;
  const acc = useAccordion(list.length);
  const add = (o: OtherIO) => {
    acc.added();
    update((s) => ({ ...s, other: [...s.other, o] }));
  };
  const yearly = (o: OtherIO) => measuredYear(sensorOf(o, data)) ?? otherKwhYear(o);
  const totalKwh = list.filter((o) => o.carrier !== "water").reduce((sum, o) => sum + yearly(o), 0);
  const totalM3 = list.filter((o) => o.carrier === "water").reduce((sum, o) => sum + yearly(o), 0);
  return (
    <>
      <div className="preset-chips" role="group" aria-label={t("household.other.quick_add")}>
        {OTHER_PRESETS.map((pr) => (
          <button key={pr.id} type="button" className="preset-chip" onClick={() => add(newOther(pr))}>
            <Icon name={pr.icon} size={16} /> {pr.name}
          </button>
        ))}
        <button type="button" className="preset-chip is-own" onClick={() => add(newOther())}>
          <Icon name="plus" size={16} /> {t("household.other.own")}
        </button>
      </div>
      {list.length === 0 ? (
        <p className="muted">{t("household.other.none")}</p>
      ) : (
        <>
          <p className="muted small acc-summary">
            {t("household.other.summary", {
              n: list.length,
              amount:
                totalKwh > 0 && totalM3 > 0
                  ? t("household.other.and", { a: `${fmtNumber(totalKwh, 0)} kWh`, b: `${fmtNumber(totalM3, 0)} m³` })
                  : totalM3 > 0
                    ? `${fmtNumber(totalM3, 0)} m³`
                    : `${fmtNumber(totalKwh, 0)} kWh`,
            })}
          </p>
          <Accordion
            path="other"
            items={list}
            open={acc.open}
            onToggle={acc.toggle}
            head={(o) => {
              const measured = measuredYear(sensorOf(o, data));
              return {
                icon: presetOf(o.name)?.icon ?? "plug",
                title: o.name || t("household.other.new"),
                sub: `${o.ha_entity ? "Home Assistant" : choiceLabel(OTHER_SEASON, o.season)} · ${choiceLabel(OTHER_CARRIER, o.carrier)}${validityNote(o)}`,
                value: (
                  <>
                    {measured !== null ? "" : "≈ "}
                    {fmtNumber(measured ?? otherKwhYear(o), 0)}{" "}
                    <small>
                      {t("household.unit.per_year", { unit: o.carrier === "water" ? "m³" : "kWh" })}
                      {measured !== null ? ` ${t("household.other.measured")}` : ""}
                    </small>
                  </>
                ),
              };
            }}
          >
            {(o, i) => (
              <OtherForm
                o={o}
                i={i}
                update={update}
                propertyId={propertyId}
                sensor={sensorOf(o, data)}
                saved={data.setup.other.some((s) => s.ha_entity && s.ha_entity === o.ha_entity)}
                onRemove={() => {
                  acc.removed(i);
                  removeItem(update, "other", i);
                }}
              />
            )}
          </Accordion>
        </>
      )}
    </>
  );
}

function SensorStatus({ propertyId, sensor, saved, unit }: { propertyId: number; sensor: ConsumerSensorOut | undefined; saved: boolean; unit: string }) {
  const { refreshSensors } = useSetupMutations(propertyId);
  const result = refreshSensors.data;
  if (!saved) return <p className="hint">{t("household.other.after_save")}</p>;
  return (
    <div className="sensor-status">
      <p className="small">
        {sensor && sensor.days > 0 ? (
          <>
            <Icon name="check" size={14} /> {t("household.other.measured_days", { n: sensor.days, from: fmtDate(sensor.first), to: fmtDate(sensor.last) })}
            {sensor.per_day !== null && (
              <>
                {" "}
                · Ø {fmtNumber(sensor.per_day, 2)} {t("common.per_day", { unit })}
              </>
            )}
            {sensor.days < MIN_MEASURED_DAYS && ` · ${t("household.other.too_few_days")}`}
          </>
        ) : (
          <span className="muted">{t("household.other.no_values")}</span>
        )}
      </p>
      <div className="inline-actions">
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => refreshSensors.mutate()} disabled={refreshSensors.isPending}>
          <Icon name="pull" size={16} /> {refreshSensors.isPending ? t("household.other.fetching") : t("household.other.fetch")}
        </button>
        {result && <span className="small muted">{refreshMessage(result)}</span>}
      </div>
      <ErrorBox error={refreshSensors.error} />
    </div>
  );
}

function OtherForm({
  o,
  i,
  update,
  onRemove,
  propertyId,
  sensor,
  saved,
}: {
  o: OtherIO;
  i: number;
  update: SectionProps["update"];
  onRemove: () => void;
  propertyId: number;
  sensor: ConsumerSensorOut | undefined;
  /** the linked sensor is already saved (measured days can be fetched) */
  saved: boolean;
}) {
  const set = (p: Partial<OtherIO>) => patchItem(update, "other", i, p);
  const p = `other.${i}`;
  const [mode, setMode] = useState(o.kwh_year || !o.watt ? "year" : "power");
  const water = o.carrier === "water";
  const unit = water ? "m³" : "kWh";
  const measured = !!sensor && sensor.days >= MIN_MEASURED_DAYS;
  return (
    <div className="hh-form">
      <TextField label={t("common.name")} value={o.name} onChange={(v) => set({ name: v })} placeholder={t("household.other.name_placeholder")} path={`${p}.name`} />
      <Group title={t("household.other.ha_title")} hint={t("household.other.ha_hint", { unit })}>
        <HaSensorPicker
          value={o.ha_entity ?? ""}
          onChange={(v) => {
            set({ ha_entity: v || null });
            if (!v) setMode(o.kwh_year || !o.watt ? "year" : "power");
          }}
          meterUnit={unit}
          emptyText={t("household.other.no_sensor")}
        />
        {o.ha_entity && <SensorStatus propertyId={propertyId} sensor={sensor} saved={saved} unit={unit} />}
      </Group>
      {o.ha_entity ? (
        <>
          <Derived icon="sensor">
            {measured && o.kwh_year ? t("household.other.computed", { value: fmtNumber(o.kwh_year, 0), unit }) : t("household.other.computed_pending")}
          </Derived>
          <SelectField label={t("household.other.carrier")} value={o.carrier} onChange={(v) => set({ carrier: v })} choices={OTHER_CARRIER} path={`${p}.carrier`} />
        </>
      ) : (
        <EstimateFields o={o} p={p} unit={unit} mode={mode} setMode={setMode} set={set} />
      )}
      <ValidityFields value={o} onChange={set} path={p} />
      <div className="item-actions">
        <ConfirmButton onConfirm={onRemove} className="btn btn-danger-ghost btn-sm">
          <Icon name="trash" size={16} /> {t("common.remove")}
        </ConfirmButton>
      </div>
    </div>
  );
}

/** Own estimate of a consumer without a sensor: kWh per year or power × hours, season and meter. */
function EstimateFields({
  o,
  p,
  unit,
  mode,
  setMode,
  set,
}: {
  o: OtherIO;
  p: string;
  unit: string;
  mode: string;
  setMode: (m: string) => void;
  set: (p: Partial<OtherIO>) => void;
}) {
  return (
    <>
      <OptionCards
        legend={t("household.other.as")}
        choices={[
          { value: "year", label: t("household.other.per_year", { unit }) },
          { value: "power", label: t("household.other.power_hours") },
        ]}
        value={mode}
        onChange={(v) => {
          setMode(v);
          if (v === "year") set({ kwh_year: Math.round(otherKwhYear(o)) || null, watt: null, hours_per_day: null });
          else set({ kwh_year: null, watt: o.watt ?? 100, hours_per_day: o.hours_per_day ?? 24 });
        }}
        variant="pills"
      />
      {mode === "year" ? (
        <NumField label={t("common.consumption")} unit={t("household.unit.per_year", { unit })} value={o.kwh_year} onChange={(v) => set({ kwh_year: v })} path={`${p}.kwh_year`} />
      ) : (
        <div className="form-grid">
          <NumField label={t("household.power")} unit="W" value={o.watt} onChange={(v) => set({ watt: v })} path={`${p}.watt`} />
          <NumField
            label={t("household.runtime")}
            unit={t("household.unit.h_day")}
            value={o.hours_per_day}
            onChange={(v) => set({ hours_per_day: v })}
            placeholder="24"
            path={`${p}.hours_per_day`}
          />
        </div>
      )}
      <div className="form-grid">
        <SelectField label={t("household.other.when")} value={o.season} onChange={(v) => set({ season: v })} choices={withoutIcons(OTHER_SEASON).map((c) => ({ ...c, label: c.hint ? `${c.label} (${c.hint})` : c.label }))} path={`${p}.season`} />
        <SelectField label={t("household.other.carrier")} value={o.carrier} onChange={(v) => set({ carrier: v })} choices={OTHER_CARRIER} path={`${p}.carrier`} />
      </div>
    </>
  );
}
