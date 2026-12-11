import { useState } from "react";
import { Link } from "react-router-dom";
import { useOnboarding, usePropertyMutations } from "../api/hooks";
import type { PropertyIn, PropertyOut } from "../api/types";
import { Icon } from "../components/Icon";
import { ErrorBox, SectionHeader } from "../components/ui";
import { fmtDateTime, moneyIcon } from "../lib/format";
import { useCurrentProperty } from "../lib/property";
import { currencyOptions } from "../lib/propertyForm";
import { t } from "../i18n";
import { LanguageCard } from "../components/Language";
import { useSystemStatus } from "../components/IntegrityBanner";

/** The stored property with another currency (all other fields as they are). */
function withCurrency(p: PropertyOut, currency: string): PropertyIn {
  const { title, object_type, living_area, household_size, street, postal_code, locality, country } = p;
  return { title, object_type, living_area, household_size, street, postal_code, locality, country, currency };
}

/** Currency of the current property, next to the language: amounts and price units follow it. */
function CurrencyCard() {
  const { current } = useCurrentProperty();
  const { update } = usePropertyMutations();
  const [saved, setSaved] = useState(false);
  const currency = current?.currency ?? "EUR";
  return (
    <section className="card pad" id="currency">
      <SectionHeader
        icon={moneyIcon(currency)}
        title={t("settings.currency.title")}
        sub={current ? t("settings.currency.sub", { name: current.title }) : undefined}
      />
      {current ? (
        <label className="field">
          <span>{t("property.currency")}</span>
          <select
            value={currency}
            disabled={update.isPending}
            onChange={(e) => {
              setSaved(false);
              update.mutate({ id: current.id, body: withCurrency(current, e.target.value) }, { onSuccess: () => setSaved(true) });
            }}
          >
            {currencyOptions(currency).map((c) => (
              <option key={c.code} value={c.code}>
                {c.label}
              </option>
            ))}
          </select>
          <small className="hint">{t("property.currency_hint")}</small>
        </label>
      ) : (
        <p className="muted small">
          {t("settings.currency.none")} <Link to="/property/new">{t("property.create")}</Link>
        </p>
      )}
      <ErrorBox error={update.error} />
      {saved && (
        <span className="saved">
          <Icon name="check" size={16} /> {t("common.saved")}
        </span>
      )}
    </section>
  );
}

function SetupCard() {
  const { data } = useOnboarding();
  const started = data?.state === "started";
  return (
    <section className="card pad">
      <SectionHeader icon="sparkles" title={t("settings.setup.title")} sub={t("settings.setup.sub")} />
      <p className="muted small">
        {started
          ? t("settings.setup.started")
          : data?.state === "done" && data.updated_at
            ? t("settings.setup.done", { when: fmtDateTime(data.updated_at) })
            : t("settings.setup.intro")}
      </p>
      <div className="form-actions">
        <Link to="/setup" state={{ from: "/settings" }} className="btn btn-primary">
          <Icon name="sparkles" size={18} /> {started ? t("settings.setup.continue") : t("settings.setup.start")}
        </Link>
      </div>
    </section>
  );
}

/** Small line at the bottom: which Meterbook version is running (from the backend). */
function AppVersion() {
  const { data } = useSystemStatus();
  if (!data?.version) return null;
  return <p className="muted small center">Meterbook · {t("settings.version", { version: data.version })}</p>;
}

export function Settings() {
  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>{t("settings.title")}</h1>
          <p className="muted page-sub">
            <Icon name="settings" size={16} /> {t("settings.sub")}
          </p>
        </div>
      </header>
      <LanguageCard />
      <CurrencyCard />
      <SetupCard />
      <AppVersion />
    </div>
  );
}
