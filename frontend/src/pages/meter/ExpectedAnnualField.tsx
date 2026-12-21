/**
 * "Yearly consumption per supplier": the figure from the advance plan. With it Meterbook estimates the
 * time before the first reading and the first weeks better than from the household details.
 */
import { t } from "../../i18n";
import { annualUnit, isFeedIn } from "../../lib/kinds";

export function ExpectedAnnualField({ kind, unit, value, onChange, wide = false }: {
  kind: string;
  unit: string;
  value: string;
  onChange: (v: string) => void;
  wide?: boolean;
}) {
  return (
    <label className={`field ${wide ? "field-wide" : ""}`}>
      <span>{t(isFeedIn(kind) ? "meter.expected_annual.label_feed_in" : "meter.expected_annual.label")}</span>
      <div className="input-unit">
        <input inputMode="decimal" value={value} onChange={(e) => onChange(e.target.value)} placeholder={t("meter.expected_annual.placeholder")} />
        <span className="unit" aria-hidden="true">
          {t("meter.expected_annual.unit", { unit: annualUnit(kind, unit) })}
        </span>
      </div>
      <small className="hint">{t("meter.expected_annual.hint")}</small>
    </label>
  );
}

/** "" → null, else the number; undefined for an invalid entry. */
export function parseAnnual(value: string, parse: (v: string) => number | null): number | null | undefined {
  if (!value.trim()) return null;
  const n = parse(value);
  return n === null || n < 0 ? undefined : n;
}
