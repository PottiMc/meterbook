import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { useContracts, useForecastModels, useMeterMutations, useMeters } from "../../api/hooks";
import { DIRECTIONS, METER_KINDS, type MeterOut, type MeterPatch } from "../../api/types";
import { Icon } from "../../components/Icon";
import { HaSensorPicker, MeterHaSync } from "../../components/HaSensorPicker";
import { ConfirmButton, ErrorBox, SectionHeader } from "../../components/ui";
import { t, tField } from "../../i18n";
import { fmtDate, fmtInput, parseDecimal } from "../../lib/format";
import { analyzeFormula, normalizeFormula } from "../../lib/formula";
import { defaultEnergyFactor, DIRECTION_LABELS, isWater, kindInfo } from "../../lib/kinds";
import { safeUrl } from "../../lib/url";
import { locationIdLabel, rateOfRegister, useCountryProfile } from "../../lib/countries";
import { useCurrentProperty } from "../../lib/property";
import {
  FormulaEditor,
  GardenCheck,
  hasRegisterChoice,
  isFormulaError,
  MeterTypeChoice,
  PortalField,
  RegisterChoice,
  RegisterHint,
  UnitField,
} from "./MeterFields";
import { reminderDays, ReminderSection, reminderValue } from "./ReminderFields";
import { ExpectedAnnualField, parseAnnual } from "./ExpectedAnnualField";

const numStr = (n: number | null | undefined) => fmtInput(n, 6);
const nullable = (s: string) => (s.trim() ? s.trim() : null);
/** "Name (electricity, retired)" */
const meterOption = (m: MeterOut) =>
  m.retired
    ? t("meter.settings.meter_option_retired", { name: m.name, kind: kindInfo(m.kind).label })
    : t("meter.settings.meter_option", { name: m.name, kind: kindInfo(m.kind).label });

export function SettingsTab({ meter }: { meter: MeterOut }) {
  const navigate = useNavigate();
  const { data: meters } = useMeters(meter.property_id);
  const { data: contracts } = useContracts(meter.property_id);
  const { update, remove } = useMeterMutations();
  const { properties } = useCurrentProperty();
  const { profile } = useCountryProfile(properties.find((p) => p.id === meter.property_id)?.country);
  const [model] = useForecastModels([meter.id]);
  const [saved, setSaved] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [f, setF] = useState({
    name: meter.name,
    kind: meter.kind,
    unit: meter.unit,
    direction: meter.direction,
    energy_factor: numStr(meter.energy_factor),
    share: numStr(meter.share * 100),
    meter_number: meter.meter_number ?? "",
    market_location_id: meter.market_location_id ?? "",
    decimals: meter.decimals === null ? "" : String(meter.decimals),
    seasonal: meter.seasonal,
    exclude_from_statistics: meter.exclude_from_statistics,
    retired: meter.retired,
    successor_id: meter.successor_id === null ? "" : String(meter.successor_id),
    ha_entity_id: meter.ha_entity_id ?? "",
    parent_id: meter.parent_id === null ? "" : String(meter.parent_id),
    tariff: meter.parent_id === null ? "own" : meter.tariff,
    excluded: meter.excluded_contract_ids,
    virtual: !!meter.formula,
    formula: meter.formula ?? "",
    costs_enabled: meter.costs_enabled,
    tariff_register: meter.tariff_register,
    waste_water_exempt: meter.waste_water_exempt,
    allow_negative: meter.allow_negative,
    notes: meter.notes ?? "",
    portal_url: meter.portal_url ?? "",
    temperature_dependent: meter.temperature_dependent ?? "auto",
    expected_annual: fmtInput(meter.expected_annual),
    reminder: reminderValue(meter.reading_reminder_days, meter.reading_reminder_dates),
  });
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => {
    setSaved(false);
    setF((prev) => ({ ...prev, [k]: v }));
  };
  // a new unit (or kind) brings its own energy factor (MWh → 1000), unless the factor was set by hand
  const setUnitOrKind = (k: "unit" | "kind", v: string) => {
    setSaved(false);
    setF((prev) => {
      const next = { ...prev, [k]: v };
      const current = parseDecimal(prev.energy_factor);
      const wasDefault = current !== null && Math.abs(current - defaultEnergyFactor(prev.kind, prev.unit)) < 1e-6;
      return wasDefault ? { ...next, energy_factor: numStr(defaultEnergyFactor(next.kind, next.unit)) } : next;
    });
  };

  const successorOptions = (meters ?? []).filter((m) => m.id !== meter.id);
  // no cycles: a meter's own submeters can't become its parent
  const parentOptions = successorOptions.filter((m) => m.parent_id !== meter.id);
  const parent = meters?.find((m) => String(m.id) === f.parent_id);
  const viaParent = !!parent && f.tariff === "parent";
  // tariff "parent": the parent's contracts and the parent's exclusions apply (backend billing())
  const effectiveKind = viaParent ? parent.kind : f.kind;
  const byStart = (a: { start: string | null }, b: { start: string | null }) => (b.start ?? "").localeCompare(a.start ?? "");
  const ownContracts = (contracts ?? []).filter((c) => c.kind === f.kind).sort(byStart);
  const kindContracts = (contracts ?? []).filter((c) => c.kind === effectiveKind).sort(byStart);
  const isExcluded = (id: number) => (viaParent ? parent.excluded_contract_ids.includes(id) : f.excluded.includes(id));
  const toggleExcluded = (id: number, excluded: boolean) =>
    set("excluded", excluded ? [...f.excluded, id] : f.excluded.filter((x) => x !== id));
  const formulaInfo = analyzeFormula(f.formula);
  const ratio = f.virtual && formulaInfo.linear === false;
  const serverMessage = update.error instanceof Error ? update.error.message : undefined;
  const formulaServerError = f.virtual && isFormulaError(update.error) ? (serverMessage ?? null) : null;

  // the server's reason describes the automatic choice only while the meter is on "auto"
  const auto = meter.temperature_dependent === "auto" || meter.temperature_dependent === undefined ? model?.data : undefined;
  const autoDep = auto?.auto_dependent ?? auto?.temperature_dependent;
  const autoReason = auto
    ? auto.auto_reason
      ? tField(auto.auto_reason, auto.auto_reason_code, auto.auto_reason_params)
      : tField(auto.reason, auto.reason_code, auto.reason_params)
    : undefined;
  const autoLabel = auto
    ? t("meter.settings.temp_auto_with", { answer: autoDep ? t("common.yes") : t("common.no"), reason: autoReason ?? "" })
    : t("meter.settings.temp_auto");

  // an energy meter in MWh, GJ … still on factor 1 (saved before the factor followed the unit) is billed
  // as if it counted kWh: offer the factor of its unit (gas keeps its own calorific value hint)
  const unitFactor = f.kind === "gas" ? 1 : defaultEnergyFactor(f.kind, f.unit);
  const suspectFactor = unitFactor !== 1 && parseDecimal(f.energy_factor) === 1 ? unitFactor : null;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const energy = parseDecimal(f.energy_factor);
    const share = parseDecimal(f.share);
    const decimals = f.decimals.trim() === "" ? null : Number(f.decimals);
    if (!f.name.trim()) return setErr(t("meter.err.name"));
    if (energy === null || energy <= 0) return setErr(t("meter.err.energy_factor"));
    if (share === null || share <= 0 || share > 100) return setErr(t("meter.err.share"));
    if (decimals !== null && (!Number.isInteger(decimals) || decimals < 0 || decimals > 6))
      return setErr(t("meter.err.decimals"));
    if (f.virtual && !f.formula.trim()) return setErr(t("meter.err.formula_missing"));
    if (f.virtual && formulaInfo.error) return setErr(t("meter.err.formula", { error: formulaInfo.error }));
    if (f.portal_url.trim() && !safeUrl(f.portal_url)) return setErr(t("meter.err.portal"));
    const reminderInterval = reminderDays(f.reminder);
    if (reminderInterval === undefined) return setErr(t("meter.err.reminder_days"));
    const expectedAnnual = parseAnnual(f.expected_annual, parseDecimal);
    if (expectedAnnual === undefined) return setErr(t("meter.expected_annual.err"));
    setErr(null);
    const garden = isWater(f.kind) && !!f.parent_id && f.waste_water_exempt;
    const body: MeterPatch = {
      name: f.name.trim(),
      kind: f.kind,
      unit: f.unit.trim(),
      direction: f.direction,
      energy_factor: energy,
      share: share / 100,
      meter_number: nullable(f.meter_number),
      market_location_id: nullable(f.market_location_id),
      decimals,
      seasonal: f.seasonal,
      exclude_from_statistics: f.exclude_from_statistics,
      retired: f.retired,
      successor_id: f.successor_id ? Number(f.successor_id) : null,
      ha_entity_id: nullable(f.ha_entity_id),
      parent_id: f.parent_id ? Number(f.parent_id) : null,
      tariff: f.parent_id ? f.tariff : "own",
      // the meter's own exclusions only refer to contracts of its own kind
      excluded_contract_ids: contracts ? f.excluded.filter((id) => ownContracts.some((c) => c.id === id)) : f.excluded,
      // "" clears the formula on the server
      formula: f.virtual ? normalizeFormula(f.formula.trim()) : "",
      costs_enabled: f.costs_enabled,
      tariff_register: f.virtual ? "single" : f.tariff_register,
      waste_water_exempt: garden,
      allow_negative: f.allow_negative,
      notes: nullable(f.notes),
      portal_url: nullable(f.portal_url),
      temperature_dependent: f.temperature_dependent,
      expected_annual: f.virtual ? null : expectedAnnual,
      reading_reminder_days: reminderInterval,
      reading_reminder_dates: f.reminder.dates,
    };
    update.mutate({ id: meter.id, body }, { onSuccess: () => setSaved(true) });
  };


  return (
    <form className="stack" onSubmit={submit}>
      <section className="card pad form-section">
        <SectionHeader icon="edit" title={t("meter.settings.general")} />
        <MeterTypeChoice name="meter-type" virtual={f.virtual} onChange={(v) => set("virtual", v)} />
        {f.virtual && !meter.formula && meter.reading_count > 0 && (
          <p className="note">
            <Icon name="warning" size={16} />
            <span>{t("meter.settings.virtual_readings_kept", { n: meter.reading_count })}</span>
          </p>
        )}
        <div className="form-grid">
          <label className="field field-wide">
            <span>{t("common.name")}</span>
            <input value={f.name} onChange={(e) => set("name", e.target.value)} required />
          </label>
          <label className="field">
            <span>{t("meter.field.kind")}</span>
            <select value={f.kind} onChange={(e) => setUnitOrKind("kind", e.target.value)}>
              {METER_KINDS.map((k) => (
                <option key={k} value={k}>
                  {kindInfo(k).label}
                </option>
              ))}
            </select>
          </label>
          <UnitField
            kind={f.kind}
            value={f.unit}
            onChange={(v) => setUnitOrKind("unit", v)}
            listId="settings-units"
            hint={ratio ? t("meter.field.unit_ratio_hint") : undefined}
          />
          {!f.virtual && (
            <>
              <label className="field">
                <span>{t("meter.field.meter_number")}</span>
                <input value={f.meter_number} onChange={(e) => set("meter_number", e.target.value)} />
              </label>
              <label className="field">
                <span>{locationIdLabel(profile)}</span>
                <input value={f.market_location_id} onChange={(e) => set("market_location_id", e.target.value)} />
              </label>
            </>
          )}
        </div>
      </section>

      {f.virtual && (
        <section className="card pad form-section">
          <SectionHeader icon="layers" title={t("meter.formula.label")} />
          <FormulaEditor
            value={f.formula}
            onChange={(v) => set("formula", v)}
            meters={meters ?? []}
            selfId={meter.id}
            serverError={formulaServerError}
          />
        </section>
      )}

      <section className="card pad form-section">
        <SectionHeader icon="gauge" title={t("meter.settings.calculation")} />
        {!f.virtual && (
        <div className="form-grid">
          <label className="field field-wide">
            <span>{t("meter.field.direction")}</span>
            <select value={f.direction} onChange={(e) => set("direction", e.target.value)}>
              {DIRECTIONS.map((d) => (
                <option key={d} value={d}>
                  {DIRECTION_LABELS[d]}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>{t("meter.settings.energy_factor")}</span>
            <input inputMode="decimal" value={f.energy_factor} onChange={(e) => set("energy_factor", e.target.value)} />
            <small className="hint">{f.kind === "gas" ? t("meter.settings.energy_factor_hint_gas") : t("meter.settings.energy_factor_hint")}</small>
            {suspectFactor !== null && (
              <small className="hint">
                {t("meter.settings.energy_factor_suspect", { unit: f.unit, factor: fmtInput(suspectFactor) })}{" "}
                <button type="button" className="link-btn" onClick={() => set("energy_factor", numStr(suspectFactor))}>
                  {t("meter.settings.energy_factor_apply", { factor: fmtInput(suspectFactor) })}
                </button>
              </small>
            )}
          </label>
          <label className="field">
            <span>{t("meter.settings.share")}</span>
            <input inputMode="decimal" value={f.share} onChange={(e) => set("share", e.target.value)} />
            <small className="hint">{t("meter.settings.share_hint")}</small>
          </label>
          <label className="field">
            <span>{t("meter.settings.decimals")}</span>
            <input inputMode="numeric" value={f.decimals} onChange={(e) => set("decimals", e.target.value)} placeholder={t("meter.settings.automatic")} />
          </label>
        </div>
        )}
        <div className="checks">
          <label className={`check ${ratio ? "is-readonly" : ""}`}>
            <input
              type="checkbox"
              checked={f.costs_enabled && !ratio}
              disabled={ratio}
              onChange={(e) => set("costs_enabled", e.target.checked)}
            />
            <span>
              {t("meter.field.costs_enabled")}
              {ratio && <small className="hint block">{t("meter.settings.ratio_no_costs")}</small>}
              {!ratio && f.kind === "other" && (
                <small className="hint block">{t("meter.settings.costs_other_hint")}</small>
              )}
            </span>
          </label>
          <label className="check">
            <input type="checkbox" checked={f.seasonal} onChange={(e) => set("seasonal", e.target.checked)} />
            <span>{t("meter.settings.seasonal")}</span>
          </label>
          <label className="check">
            <input type="checkbox" checked={f.exclude_from_statistics} onChange={(e) => set("exclude_from_statistics", e.target.checked)} />
            <span>{t("meter.settings.exclude_stats")}</span>
          </label>
          {!f.virtual && (
            <label className="check">
              <input type="checkbox" checked={f.allow_negative} onChange={(e) => set("allow_negative", e.target.checked)} />
              <span>
                {t("meter.settings.allow_negative")}
                <small className="hint block">{t("meter.settings.allow_negative_hint")}</small>
              </span>
            </label>
          )}
        </div>
        {!ratio && (
          <div className="form-grid temp-field" id="temperature">
            <label className="field field-wide">
              <span>{t("meter.settings.temp_dependent")}</span>
              <select value={f.temperature_dependent} onChange={(e) => set("temperature_dependent", e.target.value)}>
                <option value="auto">{autoLabel}</option>
                <option value="yes">{t("meter.settings.temp_yes")}</option>
                <option value="no">{t("meter.settings.temp_no")}</option>
              </select>
              <small className="hint">
                {t("meter.settings.temp_hint")} <Link to="/household">{t("meter.settings.household_link")}</Link>.
              </small>
            </label>
          </div>
        )}
        {!f.virtual && f.costs_enabled && (
          <div className="form-grid">
            <ExpectedAnnualField kind={f.kind} unit={f.unit} value={f.expected_annual} onChange={(v) => set("expected_annual", v)} wide />
          </div>
        )}
      </section>

      {!ratio && (
      <section className="card pad form-section">
        <SectionHeader icon={f.virtual ? "contract" : "link"} title={f.virtual ? t("meter.settings.contracts") : t("meter.settings.submeter_tariff")} />
        {!f.virtual && (
        <>
        <div className="form-grid">
          <label className="field field-wide">
            <span>{t("meter.field.parent")}</span>
            <select
              value={f.parent_id}
              onChange={(e) => {
                set("parent_id", e.target.value);
                if (!e.target.value) set("tariff", "own");
              }}
            >
              <option value="">{t("meter.settings.standalone")}</option>
              {parentOptions.map((m) => (
                <option key={m.id} value={m.id}>
                  {meterOption(m)}
                </option>
              ))}
            </select>
            <small className="hint">{t("meter.settings.parent_hint")}</small>
          </label>
        </div>
        <fieldset className="radio-group">
          <legend>{t("meter.tariff.legend")}</legend>
          <label className="radio">
            <input type="radio" name="tariff" checked={f.tariff === "own"} onChange={() => set("tariff", "own")} />
            <span>
              <strong>{t("meter.settings.tariff_own", { kind: kindInfo(f.kind).label })}</strong>
              <small className="hint">{t("meter.settings.tariff_own_hint")}</small>
            </span>
          </label>
          <label className={`radio ${parent ? "" : "is-disabled"}`}>
            <input
              type="radio"
              name="tariff"
              disabled={!parent}
              checked={f.tariff === "parent"}
              onChange={() => set("tariff", "parent")}
            />
            <span>
              <strong>{t("meter.settings.tariff_parent")}</strong>
              <small className="hint">
                {parent ? t("meter.settings.tariff_parent_hint", { name: parent.name }) : t("meter.settings.tariff_parent_disabled")}
              </small>
            </span>
          </label>
        </fieldset>
        <GardenCheck
          kind={f.kind}
          checked={f.waste_water_exempt}
          hasParent={!!parent}
          onChange={(v) => {
            set("waste_water_exempt", v);
            if (v && parent) set("tariff", "parent");
          }}
        />
        </>
        )}

        <div className={f.virtual ? "" : "exclusions"}>
          <h3 className="subsection-title">{t("meter.settings.exclude_contracts")}</h3>
          {viaParent ? (
            <p className="hint">
              {t("meter.settings.via_parent", { kind: kindInfo(effectiveKind).label, name: parent.name })}{" "}
              <Link to={`/meters/${parent.id}/settings`}>{t("meter.settings.via_parent_link", { name: parent.name })}</Link>.
            </p>
          ) : (
            <p className="hint">{t("meter.settings.exclude_hint", { kind: kindInfo(effectiveKind).label })}</p>
          )}
          {kindContracts.length === 0 ? (
            <p className="muted small">{t("meter.settings.no_contracts")}</p>
          ) : (
            <div className="checks">
              {kindContracts.map((c) => (
                <label key={c.id} className={`check ${viaParent ? "is-readonly" : ""}`}>
                  <input
                    type="checkbox"
                    disabled={viaParent}
                    checked={isExcluded(c.id)}
                    onChange={(e) => toggleExcluded(c.id, e.target.checked)}
                  />
                  <span>
                    {c.name || t("common.unnamed")}{" "}
                    <span className="muted small">
                      {c.start ? fmtDate(c.start) : "…"} – {c.end ? fmtDate(c.end) : t("meter.settings.open_end")}
                    </span>
                  </span>
                </label>
              ))}
            </div>
          )}
        </div>
      </section>
      )}

      {!f.virtual && (hasRegisterChoice(f.kind) || f.tariff_register !== "single") && (
        <section className="card pad form-section">
          <SectionHeader icon="clock" title={t("meter.settings.two_rate")} />
          <RegisterChoice name="register" value={f.tariff_register} onChange={(v) => set("tariff_register", v)} profile={profile} />
          <RegisterHint />
          {rateOfRegister(f.tariff_register) >= 2 && !(parent && f.tariff === "parent") && (
            <p className="note note-warn">
              <Icon name="warning" size={16} />
              <span>{t("meter.settings.nt_tip")}</span>
            </p>
          )}
        </section>
      )}

      {!f.virtual && (
      <section className="card pad form-section">
        <SectionHeader icon="refresh" title={t("meter.settings.replacement")} />
        <div className="form-grid">
          <label className="field field-wide">
            <span>{t("meter.settings.successor")}</span>
            <select value={f.successor_id} onChange={(e) => set("successor_id", e.target.value)}>
              <option value="">{t("meter.settings.no_successor")}</option>
              {successorOptions.map((m) => (
                <option key={m.id} value={m.id}>
                  {meterOption(m)}
                </option>
              ))}
            </select>
            <small className="hint">{t("meter.settings.successor_hint")}</small>
          </label>
        </div>
        <label className="check">
          <input type="checkbox" checked={f.retired} onChange={(e) => set("retired", e.target.checked)} />
          <span>{t("meter.settings.retired")}</span>
        </label>
      </section>
      )}

      <section className="card pad form-section">
        <SectionHeader icon="file" title={t("meter.settings.notes_portal")} />
        <div className="form-grid">
          <label className="field field-wide">
            <span>{t("common.notes")}</span>
            <textarea rows={3} value={f.notes} onChange={(e) => set("notes", e.target.value)} placeholder={t("meter.settings.notes_placeholder")} />
          </label>
          <PortalField value={f.portal_url} onChange={(v) => set("portal_url", v)} />
        </div>
      </section>

      {!f.virtual && !f.retired && (
        <ReminderSection value={f.reminder} onChange={(v) => set("reminder", v)} automatic={!!f.ha_entity_id} />
      )}

      {!f.virtual && (
      <section className="card pad form-section" id="ha">
        <SectionHeader icon="ha" title="Home Assistant" sub={t("meter.settings.ha_sub")} />
        <HaSensorPicker value={f.ha_entity_id} onChange={(v) => set("ha_entity_id", v)} meterUnit={f.unit} />
        {meter.ha_entity_id && f.ha_entity_id === meter.ha_entity_id && f.unit === meter.unit ? (
          <MeterHaSync meter={meter} />
        ) : (
          f.ha_entity_id !== (meter.ha_entity_id ?? "") && (
            <p className="hint">{t("meter.settings.ha_save_hint")}</p>
          )
        )}
      </section>
      )}

      {err && <p className="field-error">{err}</p>}
      {!formulaServerError && <ErrorBox error={update.error} />}
      {formulaServerError && <p className="field-error">{t("meter.settings.not_saved_formula")}</p>}
      <div className="form-actions sticky-actions">
        {saved && (
          <span className="saved">
            <Icon name="check" size={16} /> {t("common.saved")}
          </span>
        )}
        <button type="submit" className="btn btn-primary" disabled={update.isPending}>
          {t("meter.settings.save_changes")}
        </button>
      </div>

      <section className="card pad danger-zone">
        <SectionHeader icon="trash" title={t("meter.settings.delete")} />
        <p className="muted small">{t("meter.settings.delete_hint", { n: meter.reading_count })}</p>
        <ConfirmButton onConfirm={() => remove.mutate(meter.id, { onSuccess: () => navigate("/") })} confirmLabel={t("meter.settings.delete_confirm")}>
          <Icon name="trash" size={16} /> {t("meter.settings.delete")}
        </ConfirmButton>
        <ErrorBox error={remove.error} />
      </section>
    </form>
  );
}
