import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useMeters, usePropertyMutations } from "../api/hooks";
import type { PropertyOut } from "../api/types";
import { Icon, KindBadge } from "../components/Icon";
import { Badge, ConfirmButton, EmptyState, ErrorBox, Loading, SectionHeader } from "../components/ui";
import { describeFormula, isRatioFormula } from "../lib/formula";
import { kindInfo, meterLook } from "../lib/kinds";
import { currencyOptions, fromForm, OBJECT_TYPES, objectTypeLabel, toForm, type PropertyForm } from "../lib/propertyForm";
import { useCurrentProperty } from "../lib/property";
import { MeterCreateForm } from "./meter/MeterCreateForm";
import { t } from "../i18n";

function PropertyFormCard({ property, onSaved }: { property?: PropertyOut; onSaved: (p: PropertyOut) => void }) {
  const { create, update } = usePropertyMutations();
  const [f, setF] = useState<PropertyForm>(() => toForm(property));
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const mutation = property ? update : create;
  const set = (k: keyof PropertyForm, v: string) => {
    setSaved(false);
    setF((prev) => ({ ...prev, [k]: v }));
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const { body, error } = fromForm(f);
    if (!body) return setErr(error ?? null);
    setErr(null);
    const done = (p: PropertyOut) => {
      setSaved(true);
      onSaved(p);
    };
    if (property) update.mutate({ id: property.id, body }, { onSuccess: done });
    else create.mutate(body, { onSuccess: done });
  };

  return (
    <form className="stack" onSubmit={submit}>
      <section className="card pad form-section">
        <SectionHeader icon="building" title={<>{t("property.section.object")}</>} />
        <div className="form-grid">
          <label className="field field-wide">
            <span>{t("common.name")}</span>
            <input value={f.title} onChange={(e) => set("title", e.target.value)} placeholder={t("property.name_placeholder")} required />
          </label>
          <label className="field">
            <span>{t("property.object_type")}</span>
            <select value={f.object_type} onChange={(e) => set("object_type", e.target.value)}>
              <option value="">{t("common.please_choose")}</option>
              {(f.object_type && !OBJECT_TYPES.includes(f.object_type) ? [f.object_type, ...OBJECT_TYPES] : OBJECT_TYPES).map((v) => (
                <option key={v} value={v}>
                  {objectTypeLabel(v)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>{t("property.living_area")}</span>
            <input inputMode="decimal" value={f.living_area} onChange={(e) => set("living_area", e.target.value)} />
          </label>
          <label className="field">
            <span>{t("property.household_size")}</span>
            <input inputMode="numeric" value={f.household_size} onChange={(e) => set("household_size", e.target.value)} />
          </label>
          <label className="field">
            <span>{t("property.currency")}</span>
            <select value={f.currency} onChange={(e) => set("currency", e.target.value)}>
              {currencyOptions(f.currency).map((c) => (
                <option key={c.code} value={c.code}>
                  {c.label}
                </option>
              ))}
            </select>
            <small className="hint">{t("property.currency_hint")}</small>
          </label>
        </div>
      </section>

      <section className="card pad form-section">
        <SectionHeader icon="home" title={<>{t("property.section.address")}</>} />
        <div className="form-grid">
          <label className="field field-wide">
            <span>{t("property.street")}</span>
            <input autoComplete="street-address" value={f.street} onChange={(e) => set("street", e.target.value)} />
          </label>
          <label className="field">
            <span>{t("property.postal_code")}</span>
            <input autoComplete="postal-code" inputMode="numeric" value={f.postal_code} onChange={(e) => set("postal_code", e.target.value)} />
          </label>
          <label className="field">
            <span>{t("property.locality")}</span>
            <input autoComplete="address-level2" value={f.locality} onChange={(e) => set("locality", e.target.value)} />
          </label>
          <label className="field">
            <span>{t("property.country")}</span>
            <input value={f.country} maxLength={2} onChange={(e) => set("country", e.target.value)} placeholder="DE" />
            <small className="hint">{t("property.country_hint")}</small>
          </label>
        </div>
        <p className="hint form-note">{t("property.local_note")}</p>
      </section>

      {err && <p className="field-error">{err}</p>}
      <ErrorBox error={mutation.error} />
      <div className="form-actions">
        {saved && property && (
          <span className="saved">
            <Icon name="check" size={16} /> {t("common.saved")}
          </span>
        )}
        <button type="submit" className="btn btn-primary" disabled={mutation.isPending}>
          {property ? t("property.save_changes") : t("property.create")}
        </button>
      </div>
    </form>
  );
}

function MeterSection({ propertyId }: { propertyId: number }) {
  const { data: meters, isLoading } = useMeters(propertyId);
  const { hash } = useLocation();
  useEffect(() => {
    if (hash === "#meters") document.getElementById("meters")?.scrollIntoView({ block: "start" });
  }, [hash]);
  return (
    <section className="stack" id="meters">
      <SectionHeader icon="gauge" title={<>{t("common.meters")}</>} />
      {isLoading && <Loading />}
      {meters && meters.length === 0 && <p className="muted">{t("property.meters.empty")}</p>}
      {meters && meters.length > 0 && (
        <ul className="nav-list card">
          {meters.map((m) => {
            const info = kindInfo(m.kind);
            const look = meterLook(m);
            const parent = meters.find((p) => p.id === m.parent_id);
            const nameOf = (id: number) => meters.find((o) => o.id === id)?.name;
            return (
              <li key={m.id}>
                <Link to={`/meters/${m.id}/settings`} className={`nav-row ${m.retired ? "is-retired" : ""}`}>
                  <KindBadge kind={m.kind} color={look.color} icon={look.icon} size={38} />
                  <span className="nav-row-text">
                    <span>
                      {m.name} {m.formula && <Badge tone="accent">{isRatioFormula(m.formula) ? t("property.meters.ratio") : t("property.meters.virtual")}</Badge>}
                    </span>
                    <span className="muted small">
                      {m.formula ? describeFormula(m.formula, nameOf) : `${info.label}${m.unit ? ` · ${m.unit}` : ""}`}
                      {parent ? ` · ${t("property.meters.part_of", { name: parent.name })}` : ""}
                      {m.retired ? ` · ${t("property.meters.retired")}` : ""}
                    </span>
                  </span>
                  <Icon name="chevron" size={18} className="nav-row-chevron" />
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      <MeterCreateForm propertyId={propertyId} />
    </section>
  );
}

function DeletePropertySection({ property }: { property: PropertyOut }) {
  const navigate = useNavigate();
  const { remove } = usePropertyMutations();
  const { data: meters } = useMeters(property.id);
  return (
    <section className="card pad danger-zone">
      <SectionHeader icon="trash" title={<>{t("property.delete")}</>} />
      <p className="muted small">{t("property.delete_hint", { title: property.title, n: meters?.length ?? 0 })}</p>
      <ConfirmButton onConfirm={() => remove.mutate(property.id, { onSuccess: () => navigate("/") })} confirmLabel={t("property.delete_confirm")}>
        <Icon name="trash" size={16} /> {t("property.delete")}
      </ConfirmButton>
      <ErrorBox error={remove.error} />
    </section>
  );
}

/** /property (current property) and /property/new */
export function PropertyPage({ isNew = false }: { isNew?: boolean }) {
  const navigate = useNavigate();
  const { current, isLoading, select } = useCurrentProperty();
  const [justCreated, setJustCreated] = useState(false);

  if (isLoading) return <Loading />;
  if (!isNew && !current) {
    return (
      <EmptyState icon="building" title={t("property.none.title")}>
        <p>{t("property.none.text")}</p>
        <Link to="/property/new" className="btn btn-primary">
          <Icon name="plus" size={18} /> {t("property.create")}
        </Link>
      </EmptyState>
    );
  }

  const property = isNew ? undefined : current;
  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>{property ? t("property.title") : t("property.title_new")}</h1>
          <p className="muted page-sub">
            <Icon name="building" size={16} /> {property ? property.title : t("property.sub_new")}
          </p>
        </div>
        {property && (
          <Link to="/property/new" className="btn btn-ghost">
            <Icon name="plus" size={18} /> {t("property.new")}
          </Link>
        )}
      </header>
      {justCreated && property && (
        <div className="alert alert-info">
          <Icon name="check" size={18} />
          <span>{t("property.created_notice")}</span>
        </div>
      )}
      <PropertyFormCard
        key={property?.id ?? "new"}
        property={property}
        onSaved={(p) => {
          if (!property) {
            select(p.id);
            setJustCreated(true);
            navigate("/property#meters");
          }
        }}
      />
      {property && (
        <>
          <MeterSection propertyId={property.id} />
          <Link to="/household" className="card nav-row">
            <span className="nav-row-icon">
              <Icon name="heat_pump" size={20} />
            </span>
            <span className="nav-row-text">
              <span>{t("property.link.household")}</span>
              <span className="muted small">{t("property.link.household_sub")}</span>
            </span>
            <Icon name="chevron" size={18} className="nav-row-chevron" />
          </Link>
          <Link to="/exceptions" className="card nav-row">
            <span className="nav-row-icon">
              <Icon name="calendar" size={20} />
            </span>
            <span className="nav-row-text">
              <span>{t("property.link.exceptions")}</span>
              <span className="muted small">{t("property.link.exceptions_sub")}</span>
            </span>
            <Icon name="chevron" size={18} className="nav-row-chevron" />
          </Link>
          <DeletePropertySection key={property.id} property={property} />
        </>
      )}
    </div>
  );
}
