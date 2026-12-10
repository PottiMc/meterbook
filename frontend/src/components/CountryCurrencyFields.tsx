// Country and currency of a property. The country comes first: it adapts tax rates, units and
// contract fields (see lib/countries.ts) and suggests the currency.

import { useCountries } from "../api/hooks";
import { countryOptions, GENERIC_PROFILE } from "../lib/countries";
import { currencyOptions } from "../lib/propertyForm";
import { t } from "../i18n";

export function CountryCurrencyFields({
  country,
  currency,
  onChange,
  currencyHint,
}: {
  country: string;
  currency: string;
  onChange: (patch: { country?: string; currency?: string }) => void;
  currencyHint?: string;
}) {
  const { data } = useCountries();
  const profiles = data?.profiles ?? [];
  const codes = new Set(profiles.map((p) => p.code));
  const profileOf = (code: string) => profiles.find((p) => p.code === code) ?? data?.generic ?? GENERIC_PROFILE;
  const options = countryOptions(codes, country || null);
  const adapted = options.filter((o) => codes.has(o.code));
  const others = options.filter((o) => !codes.has(o.code));

  const changeCountry = (next: string) => {
    const before = profileOf(country);
    const after = profileOf(next);
    // follow the country's currency unless the currency was chosen by hand
    const follow = after.code && (!country || currency === before.currency);
    onChange(follow ? { country: next, currency: after.currency } : { country: next });
  };

  const hint = !country
    ? t("property.country_hint_none")
    : codes.has(country)
      ? t("property.country_hint_profile")
      : t("property.country_hint_generic");

  return (
    <>
      <label className="field">
        <span>{t("property.country")}</span>
        <select value={country} onChange={(e) => changeCountry(e.target.value)} autoComplete="country">
          <option value="">{t("property.country_none")}</option>
          {adapted.length > 0 && (
            <optgroup label={t("property.country_group_adapted")}>
              {adapted.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.label}
                </option>
              ))}
            </optgroup>
          )}
          <optgroup label={adapted.length ? t("property.country_group_other") : t("property.country")}>
            {others.map((c) => (
              <option key={c.code} value={c.code}>
                {c.label}
              </option>
            ))}
          </optgroup>
        </select>
        <small className="hint">{hint}</small>
      </label>
      <label className="field">
        <span>{t("property.currency")}</span>
        <select value={currency} onChange={(e) => onChange({ currency: e.target.value })}>
          {currencyOptions(currency).map((c) => (
            <option key={c.code} value={c.code}>
              {c.label}
            </option>
          ))}
        </select>
        {currencyHint && <small className="hint">{currencyHint}</small>}
      </label>
    </>
  );
}
