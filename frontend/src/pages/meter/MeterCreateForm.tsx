import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useMeterMutations, useMeters } from "../../api/hooks";
import { DIRECTIONS, METER_KINDS, type MeterIn } from "../../api/types";
import { Icon } from "../../components/Icon";
import { ErrorBox } from "../../components/ui";
import { t } from "../../i18n";
import { analyzeFormula, normalizeFormula } from "../../lib/formula";
import { defaultDirection, defaultEnergyFactor, defaultUnitFor, DIRECTION_LABELS, isWater, kindInfo } from "../../lib/kinds";
import { useCountryProfile } from "../../lib/countries";
import { useSubmitOnce } from "../../lib/useSubmitOnce";
import { useCurrentProperty } from "../../lib/property";
import {
  FormulaEditor,
  GardenCheck,
  hasRegisterChoice,
  isFormulaError,
  MeterTypeChoice,
  RegisterChoice,
  RegisterHint,
  UnitField,
} from "./MeterFields";

export function MeterCreateForm({ propertyId }: { propertyId: number }) {
  const { data: meters } = useMeters(propertyId);
  const { create } = useMeterMutations();
  const once = useSubmitOnce();
  const { properties } = useCurrentProperty();
  const { profile } = useCountryProfile(properties.find((p) => p.id === propertyId)?.country);
  const [virtual, setVirtual] = useState(false);
  const [formula, setFormula] = useState("");
  const [kind, setKind] = useState<string>("electricity");
  const [name, setName] = useState(kindInfo("electricity").defaultName);
  const [unit, setUnit] = useState(kindInfo("electricity").defaultUnit);
  const [direction, setDirection] = useState(defaultDirection("electricity"));
  const [number, setNumber] = useState("");
  const [parentId, setParentId] = useState("");
  const [tariff, setTariff] = useState("own");
  const [register, setRegister] = useState("single");
  const [garden, setGarden] = useState(false);
  const [costs, setCosts] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [created, setCreated] = useState<{ id: number; name: string; virtual: boolean } | null>(null);

  const info = analyzeFormula(formula);
  const ratio = virtual && info.linear === false;
  const parent = meters?.find((m) => String(m.id) === parentId);
  const serverMessage = create.error instanceof Error ? create.error.message : undefined;
  const formulaServerError = virtual && isFormulaError(create.error) ? (serverMessage ?? null) : null;

  const changeKind = (k: string) => {
    const old = kindInfo(kind);
    const next = kindInfo(k);
    // only replace values the user hasn't customised
    if (!name.trim() || name === old.defaultName) setName(next.defaultName);
    const oldUnit = defaultUnitFor(kind, profile);
    if (!unit.trim() || unit === oldUnit || unit === old.defaultUnit) setUnit(defaultUnitFor(k, profile));
    if (direction === defaultDirection(kind)) setDirection(defaultDirection(k));
    // "Sonstiges" is often something without a price (km, mm, °C)
    if (k === "other") setCosts(false);
    else if (kind === "other") setCosts(true);
    if (!hasRegisterChoice(k)) setRegister("single");
    if (!isWater(k)) setGarden(false);
    setKind(k);
  };

  const changeParent = (id: string) => {
    setParentId(id);
    if (!id) {
      setTariff("own");
      setGarden(false);
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return setErr(t("meter.err.name"));
    if (!unit.trim() && !ratio) return setErr(t("meter.err.unit"));
    if (virtual && !formula.trim()) return setErr(t("meter.err.formula_missing"));
    if (virtual && info.error) return setErr(t("meter.err.formula", { error: info.error }));
    setErr(null);
    const isGarden = !virtual && isWater(kind) && !!parentId && garden;
    const body: MeterIn = {
      kind,
      name: name.trim(),
      unit: unit.trim(),
      direction: virtual ? "rising" : direction,
      energy_factor: virtual ? 1 : defaultEnergyFactor(kind, unit.trim()),
      share: 1,
      successor_id: null,
      retired: false,
      seasonal: false,
      exclude_from_statistics: false,
      meter_number: virtual ? null : number.trim() || null,
      market_location_id: null,
      decimals: null,
      ha_entity_id: null,
      parent_id: virtual || !parentId ? null : Number(parentId),
      tariff: !virtual && parentId ? (isGarden ? "parent" : tariff) : "own",
      tariff_register: virtual ? "single" : register,
      formula: virtual ? normalizeFormula(formula.trim()) : null,
      costs_enabled: ratio ? false : costs,
      waste_water_exempt: isGarden,
      allow_negative: false,
      notes: null,
      portal_url: null,
    };
    // a fast double click must not create the meter twice (the error shows via create.error)
    once(() =>
      create.mutateAsync(
        { propertyId, body },
        {
          onSuccess: (m) => {
            setCreated({ id: m.id, name: m.name, virtual: !!m.formula });
            setNumber("");
            setParentId("");
            setTariff("own");
            setGarden(false);
            setFormula("");
            setName(kindInfo(kind).defaultName);
          },
        },
      ),
    ).catch(() => {});
  };

  return (
    <form className="card pad form-section" onSubmit={submit}>
      <h3 className="subsection-title">{t("meter.create.title")}</h3>
      <MeterTypeChoice name="new-meter-type" virtual={virtual} onChange={setVirtual} />
      <div className="form-grid">
        <label className="field">
          <span>{t("meter.field.kind")}</span>
          <select value={kind} onChange={(e) => changeKind(e.target.value)}>
            {METER_KINDS.map((k) => (
              <option key={k} value={k}>
                {kindInfo(k).label}
              </option>
            ))}
          </select>
          {virtual && <small className="hint">{t("meter.create.kind_virtual_hint")}</small>}
        </label>
        <label className="field">
          <span>{t("common.name")}</span>
          <input value={name} onChange={(e) => setName(e.target.value)} required />
        </label>
        <UnitField
          kind={kind}
          value={unit}
          onChange={setUnit}
          listId="new-meter-units"
          hint={ratio ? t("meter.field.unit_ratio_hint") : undefined}
        />
        {!virtual && (
          <>
            <label className="field">
              <span>{t("meter.field.meter_number")}</span>
              <input value={number} onChange={(e) => setNumber(e.target.value)} placeholder={t("meter.field.optional")} />
            </label>
            <label className="field">
              <span>{t("meter.field.direction")}</span>
              <select value={direction} onChange={(e) => setDirection(e.target.value)}>
                {DIRECTIONS.map((d) => (
                  <option key={d} value={d}>
                    {DIRECTION_LABELS[d]}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>{t("meter.field.parent")}</span>
              <select value={parentId} onChange={(e) => changeParent(e.target.value)}>
                <option value="">{t("meter.create.standalone")}</option>
                {(meters ?? [])
                  .filter((m) => !m.retired && !m.formula)
                  .map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
              </select>
            </label>
          </>
        )}
      </div>

      {virtual && (
        <FormulaEditor value={formula} onChange={setFormula} meters={meters ?? []} serverError={formulaServerError} />
      )}

      {!virtual && parent && (
        <fieldset className="radio-group">
          <legend>{t("meter.tariff.legend")}</legend>
          <div className="radio-row">
            <label className="radio">
              <input type="radio" name="new-tariff" checked={tariff === "own" && !garden} disabled={garden} onChange={() => setTariff("own")} />
              <span>
                <strong>{t("meter.tariff.own")}</strong>
                <small className="hint">{t("meter.create.tariff_own_hint")}</small>
              </span>
            </label>
            <label className="radio">
              <input type="radio" name="new-tariff" checked={tariff === "parent" || garden} onChange={() => setTariff("parent")} />
              <span>
                <strong>{t("meter.tariff.parent")}</strong>
                <small className="hint">{t("meter.create.tariff_parent_hint", { name: parent.name })}</small>
              </span>
            </label>
          </div>
        </fieldset>
      )}

      {!virtual && hasRegisterChoice(kind) && (
        <details className="subsection collapsible-inline" open={register !== "single"}>
          <summary>{t("meter.create.two_rate")}</summary>
          <RegisterChoice name="new-register" value={register} onChange={setRegister} profile={profile} />
          <RegisterHint />
        </details>
      )}

      <div className="checks">
        {!virtual && (
          <GardenCheck
            kind={kind}
            checked={garden}
            hasParent={!!parent}
            onChange={(v) => {
              setGarden(v);
              if (v) setTariff("parent");
            }}
          />
        )}
        {!ratio && (kind === "other" || !costs) && (
          <label className="check">
            <input type="checkbox" checked={costs} onChange={(e) => setCosts(e.target.checked)} />
            <span>{t("meter.field.costs_enabled")}</span>
          </label>
        )}
      </div>

      {err && <p className="field-error">{err}</p>}
      {!formulaServerError && <ErrorBox error={create.error} />}
      <div className="form-actions">
        {created && (
          <span className="saved">
            <Icon name="check" size={16} /> {t("meter.create.created", { name: created.name })}{" "}
            {created.virtual ? (
              <Link to={`/meters/${created.id}`}>{t("meter.create.view_stats")}</Link>
            ) : (
              <Link to={`/meters/${created.id}/readings`}>{t("meter.create.first_reading")}</Link>
            )}
          </span>
        )}
        <button type="submit" className="btn btn-primary" disabled={create.isPending}>
          <Icon name="plus" size={18} /> {t("meter.create.title")}
        </button>
      </div>
    </form>
  );
}
